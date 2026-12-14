"""Solana RPC balance + Jupiter swap-API quote engine (live host: api.jup.ag)."""
import datetime as dt
import math
from typing import Any
import httpx
from app.config import SOLANA_UNIVERSE, settings


async def get_wallet_sol_balance(pubkey: str) -> dict[str, Any]:
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "getBalance",
        "params": [pubkey, {"commitment": "confirmed"}],
    }
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(settings.solana_rpc_url, json=payload)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        # RPC must degrade to an error dict so /agent and /policy never 500 on infra hiccups
        return {"pubkey": pubkey, "error": f"Solana RPC request failed: {exc}"}

    if "error" in data:
        return {"pubkey": pubkey, "error": data["error"]}
    lamports = int(data.get("result", {}).get("value", 0))
    return {
        "pubkey": pubkey,
        "lamports": lamports,
        "sol": round(lamports / 1_000_000_000, 6),
        "rpc": settings.solana_rpc_url,
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }


async def get_jupiter_route(
    input_symbol: str,
    output_symbol: str,
    amount_ui: float,
    slippage_bps: int = 50,
) -> dict[str, Any]:
    in_sym, out_sym = input_symbol.upper(), output_symbol.upper()
    if in_sym not in SOLANA_UNIVERSE or out_sym not in SOLANA_UNIVERSE:
        return {"error": f"Pair {in_sym}->{out_sym} not in verified Solana mint allowlist."}
    if in_sym == out_sym:
        return {"error": "Input and output tokens must differ."}
    # P0-A: NaN / inf / non-numeric / bool amounts previously raised at the
    # int() conversion below and surfaced as HTTP 500. Guard before converting.
    if (
        isinstance(amount_ui, bool)
        or not isinstance(amount_ui, (int, float))
        or not math.isfinite(amount_ui)
        or amount_ui <= 0
    ):
        return {"error": "Amount must be a positive finite number."}

    in_meta = SOLANA_UNIVERSE[in_sym]
    out_meta = SOLANA_UNIVERSE[out_sym]
    try:
        raw_in = int(round(amount_ui * (10 ** in_meta["decimals"])))
    except (ValueError, OverflowError, TypeError):
        # e.g. 1e308 * 10**decimals overflows to infinity
        return {"error": "Amount exceeds supported numeric precision."}

    params = {
        "inputMint": in_meta["mint"],
        "outputMint": out_meta["mint"],
        "amount": str(raw_in),
        "slippageBps": str(slippage_bps),
    }
    headers = {"Accept": "application/json"}
    if settings.jupiter_api_key:
        headers["x-api-key"] = settings.jupiter_api_key
    try:
        async with httpx.AsyncClient(timeout=14.0) as client:
            resp = await client.get(settings.jupiter_quote_url, params=params, headers=headers)
            resp.raise_for_status()
            quote = resp.json()
    except Exception as exc:
        # Dead-host/DNS/401 must become a policy-visible error, not an unhandled 500
        return {"error": f"Jupiter quote request failed ({settings.jupiter_quote_url}): {exc}"}

    out_raw = int(quote.get("outAmount", 0))
    out_ui = out_raw / (10 ** out_meta["decimals"])
    impact_pct = round(float(quote.get("priceImpactPct") or 0.0) * 100.0, 4)
    hops = [
        step.get("swapInfo", {}).get("label", "AMM")
        for step in (quote.get("routePlan") or [])
    ]

    return {
        "pair": f"{in_sym}->{out_sym}",
        "input_mint": in_meta["mint"],
        "output_mint": out_meta["mint"],
        "in_amount": amount_ui,
        "expected_out_amount": round(out_ui, 6),
        "price_impact_pct": impact_pct,
        "slippage_bps": slippage_bps,
        "route_hops": hops,
        "hop_count": len(hops),
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
