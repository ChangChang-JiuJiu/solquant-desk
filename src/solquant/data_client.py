"""
Live CoinGecko Market, Derivatives & Solana Onchain Data Client for SolQuant Desk.

- Zero mock data: fetches live Solana pools (incl. tokenized RWA/equities & distressed pools),
  real pool OHLCV candles, and live cross-venue perpetual funding/basis/open-interest tickers.
- Built-in rate-limit pacer + 150s TTL cache + 429 exponential backoff.
- Auto-upgrades to CoinGecko Pro / Analyst API when COINGECKO_PRO_API_KEY is set.
"""
from __future__ import annotations

import asyncio
import os
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import httpx

from .models import (
    Candle,
    DerivativesSnapshot,
    FundingArbOpportunity,
    PerpTicker,
    PoolSummary,
)

USER_AGENT = "SolQuant-Desk/1.0 (Superteam CoinGecko Trading & Financial Markets)"

KNOWN_SOLANA_MINTS: dict[str, str] = {
    "SOL": "So11111111111111111111111111111111111111112",
    "WSOL": "So11111111111111111111111111111111111111112",
    "JUP": "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN",
    "BONK": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
    "RAY": "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R",
    "WIF": "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm",
    "PYTH": "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3",
    "JTO": "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL",
    "USDC": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
}

RWA_HINTS = ("XSTOCK", ".BX", "NVDA", "TSLA", "AAPL", "SPY", "QQQ", "GOLD", "PAXG", "ONDO", "OUSG", "BRK")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sf(v: Any, default: float = 0.0) -> float:
    if v is None or v == "":
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


class SolQuantClient:
    def __init__(self) -> None:
        self.pro_key = os.getenv("COINGECKO_PRO_API_KEY", "").strip()
        self.demo_key = os.getenv("COINGECKO_DEMO_API_KEY", "").strip()
        self.cg_base = "https://pro-api.coingecko.com/api/v3" if self.pro_key else "https://api.coingecko.com/api/v3"
        self.onchain_base = (
            "https://pro-api.coingecko.com/api/v3/onchain"
            if self.pro_key
            else "https://api.geckoterminal.com/api/v2"
        )
        self._cache: dict[str, tuple[float, Any]] = {}
        self._ttl = 150.0
        self._sem = asyncio.Semaphore(3 if self.pro_key else 1)
        self._min_gap = 0.05 if self.pro_key else 0.70
        self._last_ts = 0.0

    @property
    def data_tier(self) -> str:
        return "coingecko_pro" if self.pro_key else "coingecko_live_free"

    def _headers(self, for_cg: bool = False) -> dict[str, str]:
        h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if self.pro_key:
            h["x-cg-pro-api-key"] = self.pro_key
        elif for_cg and self.demo_key:
            h["x-cg-demo-api-key"] = self.demo_key
        return h

    async def _fetch_json(self, url: str, *, for_cg: bool = False, force: bool = False) -> Any:
        now = time.monotonic()
        if not force and url in self._cache:
            ts, data = self._cache[url]
            if now - ts < self._ttl:
                return data

        async with self._sem:
            if not force and url in self._cache:
                ts, data = self._cache[url]
                if time.monotonic() - ts < self._ttl:
                    return data
            last_err: Exception | None = None
            for attempt in range(4):
                wait_for = self._min_gap - (time.monotonic() - self._last_ts)
                if wait_for > 0:
                    await asyncio.sleep(wait_for)
                self._last_ts = time.monotonic()
                try:
                    async with httpx.AsyncClient(timeout=22.0) as client:
                        resp = await client.get(url, headers=self._headers(for_cg=for_cg))
                        if resp.status_code == 429:
                            await asyncio.sleep(1.5 * (attempt + 1))
                            continue
                        resp.raise_for_status()
                        payload = resp.json()
                        self._cache[url] = (time.monotonic(), payload)
                        return payload
                except Exception as exc:
                    last_err = exc
                    await asyncio.sleep(0.8 * (attempt + 1))
            if url in self._cache:
                return self._cache[url][1]
            raise RuntimeError(f"CoinGecko upstream failed for {url}: {last_err}")

    def _parse_pool(self, row: dict[str, Any]) -> PoolSummary | None:
        attr = row.get("attributes") or {}
        rel = row.get("relationships") or {}
        addr = attr.get("address") or ""
        if not addr:
            return None
        name = (attr.get("name") or "UNKNOWN / SOL").strip()
        dex_id = ((rel.get("dex") or {}).get("data") or {}).get("id") or "solana-dex"
        base_id = ((rel.get("base_token") or {}).get("data") or {}).get("id") or ""
        base_mint = base_id.split("_", 1)[1] if "_" in base_id else base_id

        parts = [p.strip() for p in name.split("/")]
        base_sym = parts[0] if parts else name
        quote_sym = parts[1].split(" ")[0] if len(parts) > 1 else "SOL"

        price = _sf(attr.get("base_token_price_usd"))
        reserve = _sf(attr.get("reserve_in_usd"))
        vol24 = _sf((attr.get("volume_usd") or {}).get("h24"))
        chg_raw = (attr.get("price_change_percentage") or {}).get("h24")
        chg24 = _sf(chg_raw) if chg_raw not in (None, "") else None
        turnover = round(vol24 / reserve, 2) if reserve > 0 else 0.0

        upper_name = name.upper()
        is_rwa = any(h in upper_name for h in RWA_HINTS)
        is_distressed = (chg24 is not None and chg24 <= -40.0) or (reserve < 25_000 and vol24 < 5_000)

        return PoolSummary(
            pool_address=addr,
            name=name,
            dex=dex_id,
            base_symbol=base_sym,
            quote_symbol=quote_sym,
            base_token_address=base_mint,
            price_usd=price,
            reserve_usd=reserve,
            volume_24h_usd=vol24,
            change_24h_pct=chg24,
            turnover_24h=turnover,
            is_tokenized_rwa=is_rwa,
            is_distressed=is_distressed,
            geckoterminal_url=f"https://www.geckoterminal.com/solana/pools/{addr}",
        )

    async def get_featured_pools(self, force: bool = False) -> list[PoolSummary]:
        """Fetch live curated universe: top Solana pools + trending (incl. tokenized RWA & distressed long-tail)."""
        top_raw = await self._fetch_json(f"{self.onchain_base}/networks/solana/pools?page=1", force=force)
        trend_raw = await self._fetch_json(f"{self.onchain_base}/networks/solana/trending_pools?page=1", force=force)

        by_addr: dict[str, PoolSummary] = {}
        for block in (top_raw, trend_raw):
            for row in block.get("data") or []:
                p = self._parse_pool(row)
                if p and p.price_usd > 0 and p.reserve_usd > 1_000:
                    by_addr[p.pool_address] = p

        pools = list(by_addr.values())
        pools.sort(key=lambda x: x.volume_24h_usd, reverse=True)
        return pools[:30]

    async def resolve_pool_and_peers(self, query: str) -> tuple[PoolSummary, list[PoolSummary]]:
        """Resolve a pool address, token mint, or symbol (e.g. SOL, JUP, BONK) to primary pool + cross-DEX peers."""
        q = query.strip()
        upper = q.upper()

        # 1. Known symbol -> canonical Solana mint -> top pools across DEXes
        if upper in KNOWN_SOLANA_MINTS:
            mint = KNOWN_SOLANA_MINTS[upper]
            raw = await self._fetch_json(f"{self.onchain_base}/networks/solana/tokens/{mint}/pools?page=1")
            peers = [p for r in (raw.get("data") or []) if (p := self._parse_pool(r)) and p.reserve_usd > 1000]
            if peers:
                peers.sort(key=lambda x: x.volume_24h_usd, reverse=True)
                return peers[0], peers[:8]

        # 2. Try direct Solana pool address lookup
        if len(q) >= 30 and " " not in q:
            try:
                raw = await self._fetch_json(f"{self.onchain_base}/networks/solana/pools/{q}")
                p = self._parse_pool(raw.get("data") or {})
                if p:
                    peers = [p]
                    if p.base_token_address:
                        try:
                            pr = await self._fetch_json(
                                f"{self.onchain_base}/networks/solana/tokens/{p.base_token_address}/pools?page=1"
                            )
                            peers = [
                                x for r in (pr.get("data") or []) if (x := self._parse_pool(r)) and x.reserve_usd > 1000
                            ] or [p]
                        except Exception:
                            pass
                    peers.sort(key=lambda x: x.volume_24h_usd, reverse=True)
                    return p, peers[:8]
            except Exception:
                pass

            # Try as Solana token mint
            try:
                raw = await self._fetch_json(f"{self.onchain_base}/networks/solana/tokens/{q}/pools?page=1")
                peers = [p for r in (raw.get("data") or []) if (p := self._parse_pool(r)) and p.reserve_usd > 1000]
                if peers:
                    peers.sort(key=lambda x: x.volume_24h_usd, reverse=True)
                    return peers[0], peers[:8]
            except Exception:
                pass

        # 3. Search CoinGecko Solana pools by keyword
        search_raw = await self._fetch_json(
            f"{self.onchain_base}/search/pools?query={httpx.URL('').copy_with(params={'q': q}).params['q']}&network=solana"
        )
        matches = [p for r in (search_raw.get("data") or []) if (p := self._parse_pool(r)) and p.price_usd > 0]
        if matches:
            matches.sort(key=lambda x: x.volume_24h_usd, reverse=True)
            return matches[0], matches[:8]

        raise ValueError(f"Could not find a live Solana pool matching '{query}'")

    async def get_pool_ohlcv(self, pool_address: str, timeframe: str = "hour", limit: int = 168) -> list[Candle]:
        tf = "day" if timeframe == "day" else "hour"
        lim = max(30, min(300, limit))
        url = f"{self.onchain_base}/networks/solana/pools/{pool_address}/ohlcv/{tf}?aggregate=1&limit={lim}&currency=usd"
        raw = await self._fetch_json(url)
        rows = ((raw.get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
        candles = [
            Candle(
                timestamp=int(r[0]),
                open=_sf(r[1]),
                high=_sf(r[2]),
                low=_sf(r[3]),
                close=_sf(r[4]),
                volume=_sf(r[5]),
            )
            for r in rows
            if len(r) >= 6 and _sf(r[4]) > 0
        ]
        candles.sort(key=lambda c: c.timestamp)
        return candles

    async def get_derivatives_snapshot(self, asset_filter: str = "", force: bool = False) -> DerivativesSnapshot:
        """Fetch live cross-venue perpetual funding rates, spot-perp basis & open interest from CoinGecko."""
        raw = await self._fetch_json(
            f"{self.cg_base}/derivatives?include_tickers=unexpired", for_cg=True, force=force
        )
        rows = raw if isinstance(raw, list) else []

        tickers: list[PerpTicker] = []
        by_asset: dict[str, list[PerpTicker]] = defaultdict(list)

        for r in rows:
            if (r.get("contract_type") or "").lower() != "perpetual":
                continue
            price = _sf(r.get("price"))
            if price <= 0:
                continue
            idx_p = _sf(r.get("index")) if r.get("index") not in (None, "") else None
            # CoinGecko funding_rate is in percent per 8h interval (e.g. 0.01 = +0.01% per 8h = 10.95% APR)
            fr_8h = _sf(r.get("funding_rate"))
            fr_ann = round(fr_8h * 3.0 * 365.0, 2)

            raw_basis = r.get("basis")
            if raw_basis not in (None, ""):
                basis_pct = round(_sf(raw_basis), 4)
            elif idx_p and idx_p > 0:
                basis_pct = round(((price - idx_p) / idx_p) * 100.0, 4)
            else:
                basis_pct = 0.0

            oi = _sf(r.get("open_interest"))
            vol = _sf(r.get("volume_24h"))
            spread = _sf(r.get("spread"))
            idx_id = (r.get("index_id") or r.get("symbol") or "UNKNOWN").upper()
            chg_raw = r.get("price_percentage_change_24h")
            chg24 = round(_sf(chg_raw), 2) if chg_raw not in (None, "") else None
            is_rwa = bool(r.get("rwa_id")) or any(h in idx_id for h in ("XAU", "XAG", "PAXG", "NVDA", "TSLA", "SPY"))

            # Signal classification
            if fr_ann >= 20.0 and basis_pct >= 0.05:
                sig = "CASH-AND-CARRY (+FUNDING / +BASIS)"
            elif fr_ann <= -15.0:
                sig = "CROWDED SHORTS (NEG FUNDING)"
            elif abs(basis_pct) >= 0.25:
                sig = "SPOT-PERP BASIS DISLOCATION"
            elif fr_ann >= 12.0:
                sig = "ELEVATED LONG CARRY"
            else:
                sig = "NEUTRAL"

            t = PerpTicker(
                market=str(r.get("market") or "Unknown"),
                exchange_id=str(r.get("exchange_id") or "unknown"),
                symbol=str(r.get("symbol") or idx_id),
                index_id=idx_id,
                coin_id=r.get("coin_id"),
                is_rwa=is_rwa,
                price=price,
                index_price=idx_p,
                change_24h_pct=chg24,
                funding_rate_8h_pct=round(fr_8h, 5),
                funding_rate_annual_pct=fr_ann,
                basis_pct=basis_pct,
                spread_pct=round(spread, 4),
                open_interest_usd=oi,
                volume_24h_usd=vol,
                signal=sig,
            )
            tickers.append(t)
            if oi >= 500_000:
                by_asset[idx_id].append(t)

        # Compute cross-venue funding arbitrage spreads
        arbs: list[FundingArbOpportunity] = []
        for asset, lst in by_asset.items():
            if len(lst) < 2:
                continue
            lst_sorted = sorted(lst, key=lambda x: x.funding_rate_annual_pct)
            lo = lst_sorted[0]
            hi = lst_sorted[-1]
            spread_ann = round(hi.funding_rate_annual_pct - lo.funding_rate_annual_pct, 2)
            if spread_ann >= 2.0:
                arbs.append(
                    FundingArbOpportunity(
                        asset=asset,
                        long_venue=lo.market,
                        long_funding_annual_pct=lo.funding_rate_annual_pct,
                        short_venue=hi.market,
                        short_funding_annual_pct=hi.funding_rate_annual_pct,
                        annualized_spread_pct=spread_ann,
                        combined_oi_usd=round(lo.open_interest_usd + hi.open_interest_usd, 2),
                        note=f"Long {asset} perp on {lo.market} ({lo.funding_rate_annual_pct:+.1f}%/yr) vs Short on {hi.market} ({hi.funding_rate_annual_pct:+.1f}%/yr).",
                    )
                )
        arbs.sort(key=lambda x: x.annualized_spread_pct, reverse=True)

        # Filter tickers if asset requested
        if asset_filter.strip():
            af = asset_filter.strip().upper()
            filtered = [t for t in tickers if af in t.index_id or af in t.symbol.upper() or af in t.market.upper()]
        else:
            filtered = tickers

        filtered.sort(key=lambda x: x.open_interest_usd, reverse=True)
        total_oi = sum(t.open_interest_usd for t in filtered)
        total_vol = sum(t.volume_24h_usd for t in filtered)
        avg_fr = round(sum(t.funding_rate_annual_pct for t in filtered) / len(filtered), 2) if filtered else 0.0

        alerts: list[str] = []
        for t in filtered:
            if t.signal != "NEUTRAL" and len(alerts) < 5:
                alerts.append(
                    f"[{t.index_id} · {t.market}] {t.signal} — Funding {t.funding_rate_annual_pct:+.1f}% APR, Basis {t.basis_pct:+.3f}%, OI ${t.open_interest_usd/1e6:,.1f}M"
                )
        if not alerts and filtered:
            top = filtered[0]
            alerts.append(
                f"Funding regimes balanced across top venues; highest OI contract is {top.symbol} on {top.market} (${top.open_interest_usd/1e9:.2f}B OI, {top.funding_rate_annual_pct:+.1f}% APR)."
            )

        return DerivativesSnapshot(
            generated_at_utc=utc_now(),
            data_tier=self.data_tier,
            total_contracts=len(filtered),
            total_open_interest_usd=round(total_oi, 2),
            total_volume_24h_usd=round(total_vol, 2),
            avg_funding_annual_pct=avg_fr,
            divergence_alerts=alerts,
            arb_opportunities=arbs[:8],
            tickers=filtered[:50],
        )
