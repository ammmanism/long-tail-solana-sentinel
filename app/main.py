"""Serves API + Live Judge Dashboard (v2 routes + Module A CoinGecko routes)."""
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from app.agent_orchestrator import run_sentinel_agent
from app.coingecko_engine import discover_long_tail_solana, get_token_signal, scan_solana_universe
from app.coingecko_tools import get_coingecko_market_signal, get_solana_trending_long_tail
from app.config import settings
from app.policy_engine import EXECUTION_AUDIT_LOG, evaluate_and_simulate_trade
from app.solana_router import get_jupiter_route, get_wallet_sol_balance

app = FastAPI(title="Long-Tail Solana Capital Sentinel", version="2.0.0")
STATIC_INDEX = Path(__file__).resolve().parent.parent / "static" / "index.html"


class AgentGoalRequest(BaseModel):
    goal: str
    wallet_pubkey: str | None = None


class TradeSimRequest(BaseModel):
    input_symbol: str = "USDC"
    output_symbol: str = "JUP"
    amount_ui: float = 25.0
    slippage_bps: int = 50
    rationale: str = "Manual policy stress-test"


@app.get("/")
async def dashboard():
    return FileResponse(STATIC_INDEX)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "dry_run": settings.dry_run,
        "policy": {
            "max_trade_usdc": settings.max_trade_usdc,
            "max_slippage_bps": settings.max_slippage_bps,
            "max_price_impact_pct": settings.max_price_impact_pct,
            "max_24h_volatility_pct": settings.max_24h_volatility_pct,
            "min_24h_volume_usd": settings.min_24h_volume_usd,
        },
    }


# --- Module A: CoinGecko volatility-guard routes ---
@app.get("/market/{symbol}")
async def market_signal(symbol: str):
    return await get_coingecko_market_signal(symbol)


@app.get("/market/trending/long-tail")
async def trending_long_tail():
    return await get_solana_trending_long_tail()


# --- v2 Sentinel routes ---
# P0-C: CoinGecko upstream 429/timeout previously escaped as a bare HTTP 500.
# Degrade to structured 503 JSON (same {"error": ...} schema coingecko_tools
# already uses) so the dashboard and judges get a readable, retryable response.
_UPSTREAM_HINT = "CoinGecko upstream rate limit or network error — retry shortly."


@app.get("/api/universe")
async def api_universe():
    try:
        return await scan_solana_universe()
    except Exception as exc:
        return JSONResponse(status_code=503, content={"error": str(exc), "hint": _UPSTREAM_HINT})


@app.get("/api/long-tail")
async def api_long_tail(limit: int = 12):
    try:
        return await discover_long_tail_solana(limit)
    except Exception as exc:
        return JSONResponse(status_code=503, content={"error": str(exc), "hint": _UPSTREAM_HINT})


@app.get("/api/token/{symbol}")
async def api_token(symbol: str):
    try:
        return await get_token_signal(symbol)
    except Exception as exc:
        return JSONResponse(status_code=503, content={"error": str(exc), "hint": _UPSTREAM_HINT})


@app.get("/api/wallet/{pubkey}")
async def api_wallet(pubkey: str):
    return await get_wallet_sol_balance(pubkey)


@app.get("/api/quote")
async def api_quote(input_symbol: str = "USDC", output_symbol: str = "SOL", amount: float = 25.0):
    return await get_jupiter_route(input_symbol, output_symbol, amount)


@app.post("/api/policy/simulate")
async def api_simulate(req: TradeSimRequest):
    return await evaluate_and_simulate_trade(
        req.input_symbol, req.output_symbol, req.amount_ui, req.slippage_bps, req.rationale
    )


@app.post("/api/agent/run")
async def api_agent_run(req: AgentGoalRequest):
    return await run_sentinel_agent(req.goal, req.wallet_pubkey)


@app.get("/api/audit-log")
async def api_audit_log():
    return {"count": len(EXECUTION_AUDIT_LOG), "entries": list(reversed(EXECUTION_AUDIT_LOG[-25:]))}
