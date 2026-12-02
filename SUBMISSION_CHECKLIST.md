# Superteam Earn Submission Checklist — Track 3: Trading & Financial Markets

- **Track:** CoinGecko Long Tail Hackathon — **Track 3: Trading & Financial Markets** (`$6,250 USDC` pool: 1st `$3,000`, 2nd `$2,000`, 3rd `$1,250`)
- **Project Name:** SolQuant Desk
- **Distinctness vs Track 1 & Track 2:**
  - Track 1 (`SolTail Sentinel`): AI Agents — MCP + zero-hallucination DD chat + Solana Actions/Blink.
  - Track 2 (`SolPulse Media Studio`): Analytics, Data & Media — Macro/HHI observatory + 1200×630 SVG infographic engine + 5-tweet X thread & RSS feed.
  - Track 3 (`SolQuant Desk`): Trading & Financial Markets — Exact Uniswap v3/Raydium CLMM IL planner, survivorship-bias-free AMM-slippage backtester, and live cross-venue perp funding & spot-basis desk.
- **Deadline:** `2026-12-15 23:59 UTC` (Winners announced `2026-12-22`)

## Pre-Submission Checklist

- [x] 100% live CoinGecko Market, Derivatives & Solana Onchain API data
- [x] Exact mathematical unit tests (`tests/test_solquant.py`) verifying CLMM IL, constant-product IL, slippage drag, and live endpoints
- [x] Zero secrets / `.env` files committed
- [x] Public GitHub repo (`https://github.com/ChangChang-JiuJiu/solquant-desk`) + MIT License + `Dockerfile` + `render.yaml`
- [ ] Click Render 1-Click Deploy (`https://render.com/deploy?repo=https://github.com/ChangChang-JiuJiu/solquant-desk`) for public HTTPS link
- [ ] Record 60–90s demo video (storyboard below) and submit on Superteam Earn Track 3 page before `2026-12-15 23:59 UTC`

## 90-Second Demo Video Storyboard

1. **0:00 – 0:30 (CLMM LP Position Planner):** Select a live Solana pool (e.g., `SOL` or `JUP` or a tokenized RWA pool), set `$10,000` capital and `±25%` range, show Realized Volatility + Historical In-Range %, interactive **CLMM IL vs 30d Fee Payoff SVG curve**, and Cross-DEX pool comparator.
2. **0:30 – 1:00 (Survivorship-Bias-Free Backtester):** Pick a distressed or volatile Solana pool, increase Trade Size from `$500` to `$15,000`, run SMA Crossover / RSI Mean Reversion, and show how Gross Return vs Net Return diverges due to explicit dynamic AMM slippage!
3. **1:00 – 1:30 (Perp Funding & Spot-Basis Monitor):** Switch to Tab 3 showing live CoinGecko perpetual contracts, Cross-Venue Funding Arbitrage spread cards, and Cash-and-Carry / Negative-Funding divergence alerts.
