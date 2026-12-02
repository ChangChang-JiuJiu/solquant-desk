"""Unit & live integration tests for SolQuant Desk (CoinGecko Track 3)."""
from __future__ import annotations

import math
from fastapi.testclient import TestClient

from solquant.app import app
from solquant.math_engine import clmm_position_and_il, full_range_il_pct


def test_exact_amm_and_clmm_il_math():
    # Standard x*y=k IL at 2x price move must be exact: 2*sqrt(2)/3 - 1 = -5.7191%
    il_2x = full_range_il_pct(2.0)
    expected = (2.0 * math.sqrt(2.0) / 3.0 - 1.0) * 100.0
    assert abs(il_2x - expected) < 1e-3

    # At entry P1 == P0, CLMM IL must be exactly 0% and LP value == HODL == capital
    lp_val, hodl_val, il_pct, in_rng = clmm_position_and_il(10_000.0, 100.0, 80.0, 125.0, 100.0)
    assert in_rng is True
    assert abs(lp_val - 10_000.0) < 0.05
    assert abs(hodl_val - 10_000.0) < 0.05
    assert abs(il_pct) < 1e-3

    # Outside range downward (P1 = 50 < Pa = 80), CLMM IL must be strictly worse than full-range IL
    _, _, clmm_il_dn, in_rng_dn = clmm_position_and_il(10_000.0, 100.0, 80.0, 125.0, 50.0)
    assert in_rng_dn is False
    assert clmm_il_dn < full_range_il_pct(0.5) < 0.0


def test_live_solquant_end_to_end():
    c = TestClient(app)

    h = c.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    # 1. Live featured Solana pools
    pools_res = c.get("/api/pools")
    assert pools_res.status_code == 200
    pools_data = pools_res.json()
    assert len(pools_data["pools"]) >= 10

    # 2. Live LP Position Planner on SOL
    lp_res = c.get("/api/lp/plan?query=SOL&capital_usd=10000&range_pct=25&fee_bps=30")
    assert lp_res.status_code == 200
    lp = lp_res.json()
    assert lp["pool"]["reserve_usd"] > 0
    assert lp["candles_used"] >= 24
    assert len(lp["scenarios"]) == 7
    assert lp["il_at_minus_30_pct"] < 0
    assert len(lp["peer_pools"]) >= 1

    # 3. Live Survivorship-Free DEX Backtester on SOL
    bt_res = c.get("/api/backtest?query=SOL&strategy=sma_crossover&timeframe=hour&capital_usd=10000&trade_size_usd=5000&fee_bps=30")
    assert bt_res.status_code == 200
    bt = bt_res.json()
    assert bt["candles_count"] >= 25
    assert bt["roundtrip_cost_bps"] > 60.0
    assert len(bt["equity_curve"]) == bt["candles_count"]
    assert bt["gross_return_pct"] >= bt["net_return_pct"]

    # 4. Live Cross-Venue Perp Funding & Basis Monitor
    deriv_res = c.get("/api/derivatives")
    assert deriv_res.status_code == 200
    d = deriv_res.json()
    assert d["total_contracts"] >= 20
    assert d["total_open_interest_usd"] > 1e9
    assert len(d["tickers"]) >= 20
