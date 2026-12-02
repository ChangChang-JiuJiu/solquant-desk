"""Pydantic models for SolQuant Desk (Superteam CoinGecko Track 3: Trading & Financial Markets)."""
from __future__ import annotations

from pydantic import BaseModel, Field


class Candle(BaseModel):
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class PoolSummary(BaseModel):
    pool_address: str
    name: str
    dex: str
    base_symbol: str
    quote_symbol: str
    base_token_address: str
    price_usd: float
    reserve_usd: float
    volume_24h_usd: float
    change_24h_pct: float | None = None
    turnover_24h: float
    is_tokenized_rwa: bool = False
    is_distressed: bool = False
    geckoterminal_url: str


class LPScenarioRow(BaseModel):
    shock_pct: float
    shocked_price: float
    in_range: bool
    clmm_il_pct: float
    full_range_il_pct: float
    hodl_value_usd: float
    lp_position_value_usd: float
    projected_30d_fees_usd: float
    net_30d_pnl_usd: float
    net_30d_vs_hodl_usd: float


class LPPlanResult(BaseModel):
    generated_at_utc: str
    data_tier: str
    pool: PoolSummary
    capital_usd: float
    range_pct: float
    lower_price: float
    upper_price: float
    fee_bps: float
    concentration_multiplier: float
    realized_vol_annual_pct: float
    historical_in_range_pct: float
    base_fee_apr_pct: float
    effective_clmm_fee_apr_pct: float
    projected_30d_fees_usd: float
    il_at_minus_30_pct: float
    il_at_plus_30_pct: float
    breakeven_days_vs_30pct_move: float | None = None
    risk_grade: str
    risk_warnings: list[str]
    scenarios: list[LPScenarioRow]
    peer_pools: list[PoolSummary]
    candles_used: int


class BacktestTrade(BaseModel):
    entry_ts: int
    exit_ts: int
    entry_price: float
    exit_price: float
    gross_return_pct: float
    net_return_pct: float
    cost_drag_pct: float


class EquityPoint(BaseModel):
    timestamp: int
    price: float
    gross_equity: float
    net_equity: float
    buy_hold_equity: float


class BacktestResult(BaseModel):
    generated_at_utc: str
    data_tier: str
    pool: PoolSummary
    strategy: str
    timeframe: str
    capital_usd: float
    trade_size_usd: float
    fee_bps: float
    estimated_amm_slippage_bps: float
    roundtrip_cost_bps: float
    candles_count: int
    total_trades: int
    win_rate_pct: float
    gross_return_pct: float
    net_return_pct: float
    buy_hold_return_pct: float
    total_cost_drag_usd: float
    sharpe_annualized: float
    max_drawdown_pct: float
    buy_hold_max_drawdown_pct: float
    profit_factor: float | None = None
    survivorship_note: str
    equity_curve: list[EquityPoint]
    trades: list[BacktestTrade]


class PerpTicker(BaseModel):
    market: str
    exchange_id: str
    symbol: str
    index_id: str
    coin_id: str | None = None
    is_rwa: bool = False
    price: float
    index_price: float | None = None
    change_24h_pct: float | None = None
    funding_rate_8h_pct: float
    funding_rate_annual_pct: float
    basis_pct: float
    spread_pct: float
    open_interest_usd: float
    volume_24h_usd: float
    signal: str


class FundingArbOpportunity(BaseModel):
    asset: str
    long_venue: str
    long_funding_annual_pct: float
    short_venue: str
    short_funding_annual_pct: float
    annualized_spread_pct: float
    combined_oi_usd: float
    note: str


class DerivativesSnapshot(BaseModel):
    generated_at_utc: str
    data_tier: str
    total_contracts: int
    total_open_interest_usd: float
    total_volume_24h_usd: float
    avg_funding_annual_pct: float
    divergence_alerts: list[str]
    arb_opportunities: list[FundingArbOpportunity]
    tickers: list[PerpTicker]
