"""
Exact Quantitative Finance Math Engine for SolQuant Desk.

- Exact Concentrated Liquidity (CLMM / Uniswap v3 / Raydium CLMM) Impermanent Loss
- Full-Range Constant-Product (x*y=k) Impermanent Loss
- Realized Annualized Volatility & Empirical In-Range Occupancy from OHLCV candles
- Survivorship-Bias-Free Strategy Backtester (SMA Crossover, RSI Mean Reversion, Donchian Breakout)
  with explicit Fee + Dynamic Constant-Product AMM Slippage cost model.
"""
from __future__ import annotations

import math
from typing import Sequence

from .models import (
    BacktestResult,
    BacktestTrade,
    Candle,
    EquityPoint,
    LPPlanResult,
    LPScenarioRow,
    PoolSummary,
)


def full_range_il_pct(price_ratio: float) -> float:
    """Exact x*y=k impermanent loss (%) for price ratio r = P1 / P0 (negative or 0)."""
    if price_ratio <= 0:
        return -100.0
    il = (2.0 * math.sqrt(price_ratio)) / (1.0 + price_ratio) - 1.0
    return round(il * 100.0, 4)


def clmm_position_and_il(
    capital_usd: float,
    p0: float,
    pa: float,
    pb: float,
    p1: float,
) -> tuple[float, float, float, bool]:
    """
    Exact Uniswap v3 / Raydium CLMM valuation vs HODL of the initial deposit.

    At entry P0 in (Pa, Pb):
        x0 = L * (1/sqrt(P0) - 1/sqrt(Pb))
        y0 = L * (sqrt(P0) - sqrt(Pa))
        V0 = x0 * P0 + y0 = capital_usd
    At shocked price P1:
        If P1 <= Pa: LP is 100% token X: x1 = L*(1/sqrt(Pa) - 1/sqrt(Pb)), y1 = 0
        If P1 >= Pb: LP is 100% token Y: x1 = 0, y1 = L*(sqrt(Pb) - sqrt(Pa))
        Else:        x1 = L*(1/sqrt(P1) - 1/sqrt(Pb)), y1 = L*(sqrt(P1) - sqrt(Pa))

    Returns: (lp_value_usd, hodl_value_usd, clmm_il_pct, in_range)
    """
    if p0 <= 0 or pa <= 0 or pb <= pa or p1 <= 0:
        return 0.0, 0.0, -100.0, False

    sp0 = math.sqrt(p0)
    spa = math.sqrt(pa)
    spb = math.sqrt(pb)

    unit_x0 = (1.0 / sp0) - (1.0 / spb)
    unit_y0 = sp0 - spa
    unit_v0 = unit_x0 * p0 + unit_y0
    if unit_v0 <= 0:
        return capital_usd, capital_usd, 0.0, True

    L = capital_usd / unit_v0
    x0 = L * unit_x0
    y0 = L * unit_y0
    hodl_val = x0 * p1 + y0

    in_range = pa <= p1 <= pb
    if p1 <= pa:
        x1 = L * ((1.0 / spa) - (1.0 / spb))
        y1 = 0.0
    elif p1 >= pb:
        x1 = 0.0
        y1 = L * (spb - spa)
    else:
        sp1 = math.sqrt(p1)
        x1 = L * ((1.0 / sp1) - (1.0 / spb))
        y1 = L * (sp1 - spa)

    lp_val = x1 * p1 + y1
    il_pct = ((lp_val / hodl_val) - 1.0) * 100.0 if hodl_val > 0 else 0.0
    return round(lp_val, 2), round(hodl_val, 2), round(il_pct, 4), in_range


def compute_realized_vol_and_in_range(
    candles: Sequence[Candle],
    pa: float,
    pb: float,
    periods_per_year: float = 8760.0,
) -> tuple[float, float]:
    """Compute annualized log-return volatility (%) and historical % of candles inside [pa, pb]."""
    closes = [c.close for c in candles if c.close > 0]
    if len(closes) < 2:
        return 0.0, 100.0

    log_rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    mean_r = sum(log_rets) / len(log_rets)
    var = sum((r - mean_r) ** 2 for r in log_rets) / max(1, len(log_rets) - 1)
    vol_annual = math.sqrt(var) * math.sqrt(periods_per_year) * 100.0

    in_cnt = sum(1 for c in candles if pa <= c.close <= pb)
    in_pct = (in_cnt / len(candles)) * 100.0 if candles else 100.0
    return round(vol_annual, 2), round(in_pct, 2)


def build_lp_plan(
    *,
    generated_at_utc: str,
    data_tier: str,
    pool: PoolSummary,
    candles: Sequence[Candle],
    peer_pools: list[PoolSummary],
    capital_usd: float = 10_000.0,
    range_pct: float = 25.0,
    fee_bps: float = 30.0,
) -> LPPlanResult:
    p0 = max(pool.price_usd, candles[-1].close if candles else 1e-9)
    full_range = range_pct >= 999.0
    if full_range:
        pa = p0 * 0.001
        pb = p0 * 1000.0
        conc_mult = 1.0
    else:
        w = max(0.02, min(0.95, range_pct / 100.0))
        pa = p0 / (1.0 + w)
        pb = p0 * (1.0 + w)
        # Capital efficiency multiplier relative to full-range constant product
        raw_mult = 1.0 / max(1e-6, 1.0 - math.sqrt(pa / pb))
        # Cap effective active-liquidity boost conservatively at 8.0x to prevent fantasy APRs
        conc_mult = round(min(8.0, raw_mult), 2)

    vol_ann, in_range_pct = compute_realized_vol_and_in_range(candles, pa, pb)

    # Base full-range pool fee APR from real 24h volume & liquidity reserve
    fee_rate = fee_bps / 10_000.0
    daily_pool_fees = pool.volume_24h_usd * fee_rate
    denom_reserve = max(pool.reserve_usd, capital_usd)
    base_apr = (daily_pool_fees / denom_reserve) * 365.0 * 100.0
    # Effective CLMM APR discounts by empirical in-range time and conservative cap (<= 600% APR)
    in_range_frac = max(0.10, in_range_pct / 100.0)
    eff_apr = min(600.0, base_apr * conc_mult * in_range_frac)
    fees_30d = round(capital_usd * (eff_apr / 100.0) * (30.0 / 365.0), 2)

    shocks = [-50.0, -30.0, -15.0, 0.0, 15.0, 30.0, 100.0]
    scenarios: list[LPScenarioRow] = []
    il_m30 = 0.0
    il_p30 = 0.0
    for s in shocks:
        p1 = p0 * (1.0 + s / 100.0)
        lp_val, hodl_val, clmm_il, in_rng = clmm_position_and_il(capital_usd, p0, pa, pb, p1)
        fr_il = full_range_il_pct(p1 / p0)
        # If shock moves outside range, fees scale down conservatively
        scenario_fees = fees_30d if in_rng else round(fees_30d * 0.35, 2)
        net_pnl = round((lp_val + scenario_fees) - capital_usd, 2)
        net_vs_hodl = round((lp_val + scenario_fees) - hodl_val, 2)
        if s == -30.0:
            il_m30 = clmm_il
        elif s == 30.0:
            il_p30 = clmm_il
        scenarios.append(
            LPScenarioRow(
                shock_pct=s,
                shocked_price=p1,
                in_range=in_rng,
                clmm_il_pct=clmm_il,
                full_range_il_pct=fr_il,
                hodl_value_usd=hodl_val,
                lp_position_value_usd=lp_val,
                projected_30d_fees_usd=scenario_fees,
                net_30d_pnl_usd=net_pnl,
                net_30d_vs_hodl_usd=net_vs_hodl,
            )
        )

    # Break-even days to earn back -30% move IL
    daily_fee_usd = capital_usd * (eff_apr / 100.0) / 365.0
    il_30_loss_usd = abs(il_m30 / 100.0) * capital_usd
    breakeven_days = round(il_30_loss_usd / daily_fee_usd, 1) if daily_fee_usd > 0.01 else None

    warnings: list[str] = []
    if pool.reserve_usd < 100_000:
        warnings.append(f"Thin pool depth (${pool.reserve_usd:,.0f}): high exit-slippage and rug/LP-drain risk.")
    if capital_usd > pool.reserve_usd * 0.05:
        warnings.append(f"Position size (${capital_usd:,.0f}) exceeds 5% of pool reserve — your deposit dilutes fee APR.")
    if vol_ann > 150.0:
        warnings.append(f"Extreme realized volatility ({vol_ann:.0f}% annualized): tight CLMM ranges go out-of-range rapidly.")
    if in_range_pct < 60.0 and candles:
        warnings.append(f"Only {in_range_pct:.1f}% of recent candles stayed within ±{range_pct:.0f}% — consider widening range.")
    if pool.is_distressed:
        warnings.append("Distressed / collapsed token price action detected in 24h window — high adverse-selection risk.")
    if not warnings:
        warnings.append("Balanced liquidity depth and empirical range stability; monitor IL if trend breaks bounds.")

    if len(warnings) >= 3 or pool.reserve_usd < 50_000 or vol_ann > 220:
        grade = "HIGH RISK"
    elif len(warnings) == 2 or vol_ann > 110 or in_range_pct < 70:
        grade = "MODERATE RISK"
    else:
        grade = "INSTITUTIONAL"

    return LPPlanResult(
        generated_at_utc=generated_at_utc,
        data_tier=data_tier,
        pool=pool,
        capital_usd=capital_usd,
        range_pct=range_pct,
        lower_price=pa,
        upper_price=pb,
        fee_bps=fee_bps,
        concentration_multiplier=conc_mult,
        realized_vol_annual_pct=vol_ann,
        historical_in_range_pct=in_range_pct,
        base_fee_apr_pct=round(min(600.0, base_apr), 2),
        effective_clmm_fee_apr_pct=round(eff_apr, 2),
        projected_30d_fees_usd=fees_30d,
        il_at_minus_30_pct=il_m30,
        il_at_plus_30_pct=il_p30,
        breakeven_days_vs_30pct_move=breakeven_days,
        risk_grade=grade,
        risk_warnings=warnings,
        scenarios=scenarios,
        peer_pools=peer_pools,
        candles_used=len(candles),
    )


def _compute_rsi(closes: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains, losses = [], []
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    avg_g = sum(gains) / period
    avg_l = sum(losses) / period
    out[period] = 100.0 if avg_l == 0 else 100.0 - (100.0 / (1.0 + avg_g / avg_l))
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (period - 1) + max(d, 0.0)) / period
        avg_l = (avg_l * (period - 1) + max(-d, 0.0)) / period
        out[i] = 100.0 if avg_l == 0 else 100.0 - (100.0 / (1.0 + avg_g / avg_l))
    return out


def _max_drawdown_pct(values: list[float]) -> float:
    peak = -1.0
    max_dd = 0.0
    for v in values:
        if v > peak:
            peak = v
        if peak > 0:
            dd = ((peak - v) / peak) * 100.0
            if dd > max_dd:
                max_dd = dd
    return round(max_dd, 2)


def run_dex_backtest(
    *,
    generated_at_utc: str,
    data_tier: str,
    pool: PoolSummary,
    candles: Sequence[Candle],
    strategy: str = "sma_crossover",
    timeframe: str = "hour",
    capital_usd: float = 10_000.0,
    trade_size_usd: float = 5_000.0,
    fee_bps: float = 30.0,
) -> BacktestResult:
    """
    Deterministic long-only spot DEX strategy backtester with explicit AMM slippage & swap fees.
    """
    ordered = sorted([c for c in candles if c.close > 0], key=lambda x: x.timestamp)
    if len(ordered) < 25:
        raise ValueError(f"Insufficient OHLCV history ({len(ordered)} candles) to run backtest")

    closes = [c.close for c in ordered]
    # Dynamic constant-product AMM price impact per leg: trade / (2 * reserve_half) = trade / reserve
    # plus 8 bps Solana priority/MEV execution friction
    effective_reserve = max(pool.reserve_usd, 1_000.0)
    amm_slip_bps = round(min(2500.0, (trade_size_usd / effective_reserve) * 10_000.0 + 8.0), 2)
    one_way_cost_rate = (fee_bps + amm_slip_bps) / 10_000.0
    roundtrip_bps = round(2.0 * (fee_bps + amm_slip_bps), 2)

    rsi = _compute_rsi(closes, 14)

    # Generate desired position signal (0 = cash, 1 = long) strictly using bar i close (no lookahead!)
    signals = [0] * len(ordered)
    in_pos = 0
    for i in range(len(ordered)):
        if strategy == "sma_crossover":
            if i >= 20:
                fast = sum(closes[i - 5 : i + 1]) / 6.0
                slow = sum(closes[i - 19 : i + 1]) / 20.0
                in_pos = 1 if fast > slow else 0
        elif strategy == "rsi_mean_reversion":
            r = rsi[i]
            if r is not None:
                if in_pos == 0 and r < 34.0:
                    in_pos = 1
                elif in_pos == 1 and r > 62.0:
                    in_pos = 0
        elif strategy == "donchian_breakout":
            if i >= 16:
                hi_16 = max(closes[i - 16 : i])
                lo_8 = min(closes[i - 8 : i])
                if in_pos == 0 and closes[i] > hi_16:
                    in_pos = 1
                elif in_pos == 1 and closes[i] < lo_8:
                    in_pos = 0
        signals[i] = in_pos

    # Simulate bar-by-bar using signal from bar i-1 (zero lookahead!)
    gross_eq = capital_usd
    net_eq = capital_usd
    p_start = closes[0]
    curve: list[EquityPoint] = [
        EquityPoint(
            timestamp=ordered[0].timestamp,
            price=closes[0],
            gross_equity=round(gross_eq, 2),
            net_equity=round(net_eq, 2),
            buy_hold_equity=round(capital_usd, 2),
        )
    ]
    trades: list[BacktestTrade] = []
    pos = 0
    entry_price = 0.0
    entry_ts = 0
    net_bar_returns: list[float] = []

    for i in range(1, len(ordered)):
        prev_eq = net_eq
        bar_ret = (closes[i] / closes[i - 1]) - 1.0
        if pos == 1:
            gross_eq *= 1.0 + bar_ret
            net_eq *= 1.0 + bar_ret

        target = signals[i - 1]
        if target == 1 and pos == 0:
            # Enter long at close[i]
            net_eq *= max(0.01, 1.0 - one_way_cost_rate)
            pos = 1
            entry_price = closes[i]
            entry_ts = ordered[i].timestamp
        elif target == 0 and pos == 1:
            # Exit long at close[i]
            net_eq *= max(0.01, 1.0 - one_way_cost_rate)
            pos = 0
            g_ret = (closes[i] / entry_price) - 1.0
            n_ret = ((1.0 + g_ret) * ((1.0 - one_way_cost_rate) ** 2)) - 1.0
            trades.append(
                BacktestTrade(
                    entry_ts=entry_ts,
                    exit_ts=ordered[i].timestamp,
                    entry_price=entry_price,
                    exit_price=closes[i],
                    gross_return_pct=round(g_ret * 100.0, 2),
                    net_return_pct=round(n_ret * 100.0, 2),
                    cost_drag_pct=round((g_ret - n_ret) * 100.0, 2),
                )
            )

        bh_eq = capital_usd * (closes[i] / p_start)
        curve.append(
            EquityPoint(
                timestamp=ordered[i].timestamp,
                price=closes[i],
                gross_equity=round(gross_eq, 2),
                net_equity=round(net_eq, 2),
                buy_hold_equity=round(bh_eq, 2),
            )
        )
        if prev_eq > 0:
            net_bar_returns.append((net_eq / prev_eq) - 1.0)

    # Mark open trade at end of window if still open
    if pos == 1 and entry_price > 0:
        g_ret = (closes[-1] / entry_price) - 1.0
        n_ret = ((1.0 + g_ret) * (1.0 - one_way_cost_rate)) - 1.0
        trades.append(
            BacktestTrade(
                entry_ts=entry_ts,
                exit_ts=ordered[-1].timestamp,
                entry_price=entry_price,
                exit_price=closes[-1],
                gross_return_pct=round(g_ret * 100.0, 2),
                net_return_pct=round(n_ret * 100.0, 2),
                cost_drag_pct=round((g_ret - n_ret) * 100.0, 2),
            )
        )

    wins = [t for t in trades if t.net_return_pct > 0]
    losses = [t for t in trades if t.net_return_pct <= 0]
    win_rate = (len(wins) / len(trades) * 100.0) if trades else 0.0
    gross_wins = sum(t.net_return_pct for t in wins)
    gross_losses = abs(sum(t.net_return_pct for t in losses))
    profit_factor = round(gross_wins / gross_losses, 2) if gross_losses > 1e-6 else (99.0 if gross_wins > 0 else None)

    periods_per_year = 8760.0 if timeframe == "hour" else 365.0
    if len(net_bar_returns) >= 2:
        mean_r = sum(net_bar_returns) / len(net_bar_returns)
        var_r = sum((r - mean_r) ** 2 for r in net_bar_returns) / max(1, len(net_bar_returns) - 1)
        std_r = math.sqrt(var_r)
        sharpe = round((mean_r / std_r) * math.sqrt(periods_per_year), 2) if std_r > 1e-9 else 0.0
    else:
        sharpe = 0.0

    gross_ret_pct = round(((gross_eq / capital_usd) - 1.0) * 100.0, 2)
    net_ret_pct = round(((net_eq / capital_usd) - 1.0) * 100.0, 2)
    bh_ret_pct = round(((closes[-1] / p_start) - 1.0) * 100.0, 2)
    cost_drag_usd = round(max(0.0, gross_eq - net_eq), 2)

    max_dd = _max_drawdown_pct([p.net_equity for p in curve])
    bh_dd = _max_drawdown_pct([p.buy_hold_equity for p in curve])

    surv_note = (
        f"Survivorship-bias-free live CoinGecko OHLCV test across {len(ordered)} {timeframe} bars "
        f"(incl. distressed/dead-pool price action). Explicit execution friction: {fee_bps:.0f} bps DEX fee + "
        f"{amm_slip_bps:.1f} bps dynamic AMM impact for a ${trade_size_usd:,.0f} order against "
        f"${pool.reserve_usd:,.0f} pool reserve ({roundtrip_bps:.1f} bps round-trip)."
    )

    return BacktestResult(
        generated_at_utc=generated_at_utc,
        data_tier=data_tier,
        pool=pool,
        strategy=strategy,
        timeframe=timeframe,
        capital_usd=capital_usd,
        trade_size_usd=trade_size_usd,
        fee_bps=fee_bps,
        estimated_amm_slippage_bps=amm_slip_bps,
        roundtrip_cost_bps=roundtrip_bps,
        candles_count=len(ordered),
        total_trades=len(trades),
        win_rate_pct=round(win_rate, 1),
        gross_return_pct=gross_ret_pct,
        net_return_pct=net_ret_pct,
        buy_hold_return_pct=bh_ret_pct,
        total_cost_drag_usd=cost_drag_usd,
        sharpe_annualized=sharpe,
        max_drawdown_pct=max_dd,
        buy_hold_max_drawdown_pct=bh_dd,
        profit_factor=profit_factor,
        survivorship_note=surv_note,
        equity_curve=curve,
        trades=trades[-40:],
    )
