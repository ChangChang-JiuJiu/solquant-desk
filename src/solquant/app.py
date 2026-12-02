"""FastAPI server for SolQuant Desk (Superteam CoinGecko Track 3: Trading & Financial Markets)."""
from __future__ import annotations

from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .data_client import SolQuantClient, utc_now
from .math_engine import build_lp_plan, run_dex_backtest

load_dotenv()

STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"

app = FastAPI(
    title="SolQuant Desk",
    description="Solana CLMM LP Position Planner, Survivorship-Bias-Free DEX Backtester & Cross-Venue Perp Funding/Basis Monitor powered by CoinGecko API",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
)

client = SolQuantClient()


@app.get("/", include_in_schema=False)
async def serve_ui() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict:
    return {
        "status": "ok",
        "service": "solquant-desk",
        "data_tier": client.data_tier,
    }


@app.get("/api/pools")
async def featured_pools(refresh: bool = False):
    try:
        pools = await client.get_featured_pools(force=refresh)
        return {"generated_at_utc": utc_now(), "data_tier": client.data_tier, "pools": pools}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"CoinGecko pool discovery error: {exc}") from exc


@app.get("/api/lp/plan")
async def lp_plan(
    query: str = Query("SOL", description="Solana pool address, token mint, or symbol (e.g. SOL, JUP, BONK, RAY)"),
    capital_usd: float = Query(10000.0, ge=100.0, le=50_000_000.0),
    range_pct: float = Query(25.0, ge=2.0, le=1000.0),
    fee_bps: float = Query(30.0, ge=1.0, le=500.0),
):
    try:
        pool, peers = await client.resolve_pool_and_peers(query)
        candles = await client.get_pool_ohlcv(pool.pool_address, timeframe="hour", limit=168)
        return build_lp_plan(
            generated_at_utc=utc_now(),
            data_tier=client.data_tier,
            pool=pool,
            candles=candles,
            peer_pools=peers,
            capital_usd=capital_usd,
            range_pct=range_pct,
            fee_bps=fee_bps,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"CoinGecko LP planner error: {exc}") from exc


@app.get("/api/backtest")
async def backtest_pool(
    query: str = Query("SOL", description="Solana pool address, token mint, or symbol"),
    strategy: str = Query("sma_crossover", pattern="^(sma_crossover|rsi_mean_reversion|donchian_breakout)$"),
    timeframe: str = Query("hour", pattern="^(hour|day)$"),
    capital_usd: float = Query(10000.0, ge=100.0, le=10_000_000.0),
    trade_size_usd: float = Query(5000.0, ge=50.0, le=5_000_000.0),
    fee_bps: float = Query(30.0, ge=1.0, le=500.0),
):
    try:
        pool, _ = await client.resolve_pool_and_peers(query)
        limit = 200 if timeframe == "hour" else 120
        candles = await client.get_pool_ohlcv(pool.pool_address, timeframe=timeframe, limit=limit)
        return run_dex_backtest(
            generated_at_utc=utc_now(),
            data_tier=client.data_tier,
            pool=pool,
            candles=candles,
            strategy=strategy,
            timeframe=timeframe,
            capital_usd=capital_usd,
            trade_size_usd=trade_size_usd,
            fee_bps=fee_bps,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"CoinGecko backtester error: {exc}") from exc


@app.get("/api/derivatives")
async def derivatives(asset: str = Query("", description="Optional asset or exchange filter, e.g. SOL, BTC, ETH"), refresh: bool = False):
    try:
        return await client.get_derivatives_snapshot(asset_filter=asset, force=refresh)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"CoinGecko derivatives error: {exc}") from exc
