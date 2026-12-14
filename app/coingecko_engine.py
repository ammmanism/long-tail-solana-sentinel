"""Long-Tail Discovery + Quantitative Risk Scoring (CoinGecko v3, 45s cache)."""
import datetime as dt
import time
from typing import Any
import httpx
from app.config import SOLANA_UNIVERSE, settings

_CACHE: dict[str, tuple[float, Any]] = {}
CACHE_TTL_SEC = 45.0


def _cg_base_and_headers() -> tuple[str, dict[str, str]]:
    headers = {"Accept": "application/json", "User-Agent": "LongTailSolanaSentinel/2.0"}
    if settings.coingecko_is_pro and settings.coingecko_api_key:
        headers["x-cg-pro-api-key"] = settings.coingecko_api_key
        return "https://pro-api.coingecko.com/api/v3", headers
    if settings.coingecko_api_key:
        headers["x-cg-demo-api-key"] = settings.coingecko_api_key
    return "https://api.coingecko.com/api/v3", headers


async def _cached_get(path: str, params: dict[str, Any] | None = None) -> Any:
    key = f"{path}:{sorted((params or {}).items())}"
    now = time.monotonic()
    if key in _CACHE and (now - _CACHE[key][0]) < CACHE_TTL_SEC:
        return _CACHE[key][1]

    base, headers = _cg_base_and_headers()
    async with httpx.AsyncClient(timeout=14.0) as client:
        resp = await client.get(f"{base}{path}", headers=headers, params=params)
        resp.raise_for_status()
        data = resp.json()
    _CACHE[key] = (now, data)
    return data


def _score_token_row(sym: str, row: dict[str, Any]) -> dict[str, Any]:
    price = float(row.get("current_price") or 0.0)
    mcap = float(row.get("market_cap") or 0.0)
    fdv = float(row.get("fully_diluted_valuation") or mcap)
    vol_24h = float(row.get("total_volume") or 0.0)
    chg_1h = float(row.get("price_change_percentage_1h_in_currency") or 0.0)
    chg_24h = float(row.get("price_change_percentage_24h_in_currency") or row.get("price_change_percentage_24h") or 0.0)
    chg_7d = float(row.get("price_change_percentage_7d_in_currency") or 0.0)

    vol_mcap_ratio = round(vol_24h / mcap, 4) if mcap > 0 else 0.0
    fdv_mcap_ratio = round(fdv / mcap, 2) if mcap > 0 else 1.0

    # Deterministic Long-Tail Safety & Momentum Score (0-100)
    risk_flags = []
    score = 70.0
    if vol_24h < settings.min_24h_volume_usd:
        risk_flags.append(f"Low 24h volume (${vol_24h:,.0f})")
        score -= 30.0
    if abs(chg_24h) > settings.max_24h_volatility_pct:
        risk_flags.append(f"High 24h volatility ({chg_24h:+.2f}%)")
        score -= 25.0
    if fdv_mcap_ratio > settings.max_fdv_to_mcap:
        risk_flags.append(f"High FDV/MCap dilution ({fdv_mcap_ratio}x)")
        score -= 20.0
    if vol_mcap_ratio >= 0.05:
        score += 12.0  # Healthy active turnover
    if 0 < chg_24h <= 12.0 and chg_7d > 0:
        score += 10.0  # Controlled uptrend without blow-off spike

    score = round(max(0.0, min(100.0, score)), 1)
    verdict = "ALLOW" if not risk_flags else "BLOCK_RISK"

    return {
        "symbol": sym,
        "name": row.get("name", sym),
        "coingecko_id": row.get("id"),
        "mint": SOLANA_UNIVERSE[sym]["mint"],
        "price_usd": price,
        "change_1h_pct": round(chg_1h, 2),
        "change_24h_pct": round(chg_24h, 2),
        "change_7d_pct": round(chg_7d, 2),
        "volume_24h_usd": round(vol_24h, 2),
        "market_cap_usd": round(mcap, 2),
        "vol_to_mcap": vol_mcap_ratio,
        "fdv_to_mcap": fdv_mcap_ratio,
        "sentinel_score": score,
        "risk_verdict": verdict,
        "risk_flags": risk_flags,
    }


async def scan_solana_universe() -> dict[str, Any]:
    """Pulls live CoinGecko market metrics for the entire tracked Solana universe in 1 batched call."""
    cg_to_sym = {meta["cg_id"]: sym for sym, meta in SOLANA_UNIVERSE.items()}
    rows = await _cached_get(
        "/coins/markets",
        params={
            "vs_currency": "usd",
            "ids": ",".join(cg_to_sym.keys()),
            "price_change_percentage": "1h,24h,7d",
            "order": "volume_desc",
        },
    )
    scored = [_score_token_row(cg_to_sym[r["id"]], r) for r in rows if r.get("id") in cg_to_sym]
    scored.sort(key=lambda x: x["sentinel_score"], reverse=True)
    return {
        "source": "CoinGecko API v3 /coins/markets",
        "count": len(scored),
        "tokens": scored,
        "fetched_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }


async def get_token_signal(symbol: str) -> dict[str, Any]:
    sym = symbol.upper()
    if sym not in SOLANA_UNIVERSE:
        return {"error": f"Unknown symbol '{sym}'. Supported: {list(SOLANA_UNIVERSE)}"}
    universe = await scan_solana_universe()
    for t in universe["tokens"]:
        if t["symbol"] == sym:
            return t
    return {"error": f"No live CoinGecko row found for {sym}"}


async def discover_long_tail_solana(limit: int = 10) -> dict[str, Any]:
    """Pulls CoinGecko's live solana-ecosystem category sorted by volume to surface long-tail movers."""
    rows = await _cached_get(
        "/coins/markets",
        params={
            "vs_currency": "usd",
            "category": "solana-ecosystem",
            "order": "volume_desc",
            "per_page": min(limit, 25),
            "page": 1,
            "price_change_percentage": "24h",
        },
    )
    out = []
    for r in rows:
        mcap = float(r.get("market_cap") or 0.0)
        vol = float(r.get("total_volume") or 0.0)
        chg = float(r.get("price_change_percentage_24h") or 0.0)
        out.append({
            "symbol": (r.get("symbol") or "").upper(),
            "name": r.get("name"),
            "coingecko_id": r.get("id"),
            "price_usd": r.get("current_price"),
            "change_24h_pct": round(chg, 2),
            "volume_24h_usd": round(vol, 2),
            "market_cap_usd": round(mcap, 2),
            "vol_to_mcap": round(vol / mcap, 4) if mcap > 0 else 0.0,
            "routable_in_sentinel": (r.get("symbol") or "").upper() in SOLANA_UNIVERSE,
        })
    return {
        "source": "CoinGecko API v3 /coins/markets?category=solana-ecosystem",
        "count": len(out),
        "movers": out,
        "fetched_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
