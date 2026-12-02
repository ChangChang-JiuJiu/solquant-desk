# SolQuant Desk

> **Institutional Solana CLMM LP Position Planner, Survivorship-Bias-Free DEX Backtester & Cross-Venue Perp Funding/Basis Monitor — Powered by CoinGecko API.**
> Built for the **Superteam Earn × CoinGecko Long Tail Hackathon — Track 3: Trading & Financial Markets**.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/ChangChang-JiuJiu/solquant-desk)

---

## Core Principle: *"The Numbers Must Be Right, and the Risk Visible."*

Long-tail trading tools often hide impermanent loss, ignore AMM slippage on thin Solana pools, or cherry-pick surviving winners. **SolQuant Desk** puts exact quantitative math and execution friction front-and-center across three live desks powered strictly by CoinGecko Market, Derivatives, and Solana Onchain APIs:

1. **Concentrated Liquidity (CLMM) & AMM LP Position Planner (`/api/lp/plan`)**
   - Supports any Solana pool address, mint, or symbol (`SOL`, `JUP`, `BONK`, `RAY`, `WIF`, tokenized stocks/RWA pools, or long-tail memecoins).
   - Computes **Exact Uniswap v3 / Raydium CLMM Impermanent Loss** vs **Full-Range `x*y=k` IL** across 7 price shock scenarios (`-50%` to `+100%`).
   - Derives **Realized Annualized Volatility** and **Historical In-Range Occupancy %** directly from live hourly CoinGecko OHLCV candles.
   - Displays **Cross-DEX Peer Pool Comparison** (Raydium, Meteora, Orca, PumpSwap) with position-dilution and thin-depth risk warnings.
2. **Survivorship-Bias-Free DEX Strategy Backtester (`/api/backtest`)**
   - Tests **SMA Crossover**, **RSI Mean Reversion**, and **Donchian Channel Breakout** with zero lookahead bias on real Solana pool OHLCV history — including distressed and crashed pools retained by CoinGecko.
   - Explicitly models **DEX Swap Fee (bps)** + **Dynamic Constant-Product AMM Price Impact** (`trade_size / pool_reserve`) + priority/MEV buffer, plotting **Net Equity vs Gross Equity vs Buy & Hold** side by side so traders immediately see execution cost drag.
3. **Cross-Venue Perp Funding, Open Interest & Spot-Basis Monitor (`/api/derivatives`)**
   - Streams live perpetual contracts from CoinGecko `/api/v3/derivatives?include_tickers=unexpired`.
   - Computes **Annualized Funding Rate (APR)**, **Spot-Perp Basis %**, **Cash-and-Carry / Crowded-Short Divergence Alerts**, and **Cross-Venue Funding Arbitrage Spreads** (Long lowest-funding venue vs Short highest-funding venue).

---

## Architecture

```mermaid
flowchart LR
    CG1["CoinGecko Solana Onchain API<br/>(/pools, /trending_pools, /tokens/.../pools, /ohlcv)"] --> Client["SolQuantClient<br/>150s TTL Cache + Rate Pacer"]
    CG2["CoinGecko Derivatives API<br/>(/api/v3/derivatives)"] --> Client
    Client --> LP["CLMM Math Engine<br/>Exact v3 IL · Realized Vol · In-Range %"]
    Client --> BT["Execution-Aware Backtester<br/>Zero-Lookahead · Dynamic AMM Slippage"]
    Client --> Deriv["Funding & Basis Desk<br/>Cross-Venue Arb Spreads · OI Alerts"]
    LP --> UI["SolQuant Quant Terminal<br/>(static/index.html)"]
    BT --> UI
    Deriv --> UI
```

---

## Quickstart (Local)

Works immediately on CoinGecko live public endpoints and upgrades automatically when `COINGECKO_PRO_API_KEY` is provided in `.env`.

```bash
cp .env.example .env
uv sync --extra dev
uv run pytest -v
uv run uvicorn solquant.app:app --host 127.0.0.1 --port 8082
```

Open `http://127.0.0.1:8082`.

## Data Attribution & License

- **100% Live Data**: Zero mock prices, zero synthetic candles, zero hardcoded funding rates.
- **Data provided by [CoinGecko](https://www.coingecko.com/en/api)**.
- Licensed under MIT (`LICENSE`).
