"""LLM Tool-Calling Loop With Deterministic Fallback (works with no LLM key)."""
import json
from typing import Any
import httpx
from app.coingecko_engine import discover_long_tail_solana, get_token_signal, scan_solana_universe
from app.config import settings
from app.policy_engine import evaluate_and_simulate_trade
from app.solana_router import get_jupiter_route, get_wallet_sol_balance

SYSTEM_PROMPT = """You are Long-Tail Capital Sentinel, a risk disciplined autonomous Solana AI agent.
Workflow:
1. Always call CoinGecko tools first (scan_solana_universe or discover_long_tail_solana) to gather live data.
2. Inspect live Jupiter routing and price impact before proposing any trade.
3. Submit every trade proposal through evaluate_and_simulate_trade so the deterministic policy firewall validates it.
4. Report exact numbers (price, 24h change, volume/MCap, Sentinel Score, Jupiter hops, policy decision). Never invent figures."""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "scan_solana_universe",
            "description": "Scan tracked Solana tokens with live CoinGecko price, 1h/24h/7d change, volume/MCap, FDV/MCap, and Sentinel Safety Scores.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "discover_long_tail_solana",
            "description": "Fetch live top Solana ecosystem long-tail tokens by volume directly from CoinGecko.",
            "parameters": {
                "type": "object",
                "properties": {"limit": {"type": "integer", "default": 10}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_wallet_sol_balance",
            "description": "Fetch live native SOL balance for a Solana public key.",
            "parameters": {
                "type": "object",
                "properties": {"pubkey": {"type": "string"}},
                "required": ["pubkey"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_and_simulate_trade",
            "description": "Run a proposed Solana swap through CoinGecko volatility/liquidity checks, Jupiter routing, and the deterministic policy firewall.",
            "parameters": {
                "type": "object",
                "properties": {
                    "input_symbol": {"type": "string"},
                    "output_symbol": {"type": "string"},
                    "amount_ui": {"type": "number"},
                    "slippage_bps": {"type": "integer", "default": 50},
                    "rationale": {"type": "string"},
                },
                "required": ["input_symbol", "output_symbol", "amount_ui", "rationale"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_token_signal",
            "description": "Get the live CoinGecko Sentinel signal (score + risk verdict) for one allowlisted symbol.",
            "parameters": {
                "type": "object",
                "properties": {"symbol": {"type": "string"}},
                "required": ["symbol"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_jupiter_route",
            "description": "Get a live Jupiter quote (expected output, price impact, route hops) for a pair/amount.",
            "parameters": {
                "type": "object",
                "properties": {
                    "input_symbol": {"type": "string"},
                    "output_symbol": {"type": "string"},
                    "amount_ui": {"type": "number"},
                    "slippage_bps": {"type": "integer", "default": 50},
                },
                "required": ["input_symbol", "output_symbol", "amount_ui"],
            },
        },
    },
]


async def _exec_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    try:
        if name == "scan_solana_universe":
            return await scan_solana_universe()
        if name == "discover_long_tail_solana":
            return await discover_long_tail_solana(int(args.get("limit", 10)))
        if name == "get_wallet_sol_balance":
            return await get_wallet_sol_balance(args["pubkey"])
        if name == "get_token_signal":
            return await get_token_signal(args["symbol"])
        if name == "get_jupiter_route":
            return await get_jupiter_route(
                args["input_symbol"], args["output_symbol"],
                float(args["amount_ui"]), int(args.get("slippage_bps", 50)),
            )
        if name == "evaluate_and_simulate_trade":
            return await evaluate_and_simulate_trade(
                input_symbol=args["input_symbol"],
                output_symbol=args["output_symbol"],
                amount_ui=float(args["amount_ui"]),
                slippage_bps=int(args.get("slippage_bps", 50)),
                rationale=str(args.get("rationale", "")),
            )
        return {"error": f"Unknown tool: {name}"}
    except Exception as exc:
        return {"error": str(exc)}


async def _deterministic_fallback(goal: str, pubkey: str) -> dict[str, Any]:
    """Runs cleanly even without an LLM API key so judges can test live CoinGecko + Jupiter + Policy immediately."""
    try:
        universe = await scan_solana_universe()
    except Exception as exc:
        return {
            "mode": "deterministic_sentinel_fallback",
            "final_plan": f"CoinGecko universe scan failed ({exc}). Check COINGECKO_API_KEY / rate limits, then retry. Goal was: {goal}",
            "tool_trace": [{"tool": "scan_solana_universe", "result": {"error": str(exc)}}],
        }
    if not universe.get("tokens"):
        return {
            "mode": "deterministic_sentinel_fallback",
            "final_plan": "CoinGecko returned no tokens for the tracked Solana universe; retry shortly (rate limit?) before judging.",
            "tool_trace": [{"tool": "scan_solana_universe", "result": {"count": 0}}],
        }
    bal = await get_wallet_sol_balance(pubkey)
    allowed = [t for t in universe["tokens"] if t["risk_verdict"] == "ALLOW" and t["symbol"] not in ("USDC",)]
    top = allowed[0] if allowed else universe["tokens"][0]
    sim = await evaluate_and_simulate_trade("USDC", top["symbol"], 25.0, 50, f"Deterministic Sentinel allocation for goal: {goal}")
    return {
        "mode": "deterministic_sentinel_fallback",
        "final_plan": (
            f"Evaluated {universe['count']} live Solana tokens via CoinGecko. "
            f"Top policy-compliant candidate: {top['symbol']} (Sentinel Score {top['sentinel_score']}/100, "
            f"24h {top['change_24h_pct']:+.2f}%). Simulated 25 USDC -> {top['symbol']} via Jupiter: "
            f"{sim['decision']} (expected {sim.get('expected_out_amount')} {top['symbol']}, "
            f"impact {sim.get('price_impact_pct')}%)."
        ),
        "tool_trace": [
            {"tool": "get_wallet_sol_balance", "result": bal},
            {"tool": "scan_solana_universe", "result": {"top_3": universe["tokens"][:3]}},
            {"tool": "evaluate_and_simulate_trade", "result": sim},
        ],
    }


async def run_sentinel_agent(goal: str, wallet_pubkey: str | None = None, max_turns: int = 5) -> dict[str, Any]:
    pubkey = wallet_pubkey or settings.default_wallet_pubkey
    if not settings.llm_api_key:
        return await _deterministic_fallback(goal, pubkey)

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Wallet: {pubkey}\nGoal: {goal}"},
    ]
    trace: list[dict[str, Any]] = []
    headers = {"Authorization": f"Bearer {settings.llm_api_key}", "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=35.0) as client:
            for _ in range(max_turns):
                resp = await client.post(
                    f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                    headers=headers,
                    json={
                        "model": settings.llm_model,
                        "messages": messages,
                        "tools": TOOLS,
                        "tool_choice": "auto",
                        "temperature": 0.1,
                    },
                )
                resp.raise_for_status()
                msg = resp.json()["choices"][0]["message"]
                messages.append(msg)

                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    return {"mode": "llm_agent", "model": settings.llm_model, "final_plan": msg.get("content", ""), "tool_trace": trace}

                for tc in tool_calls:
                    fn = tc["function"]["name"]
                    fn_args = json.loads(tc["function"].get("arguments") or "{}")
                    result = await _exec_tool(fn, fn_args)
                    trace.append({"tool": fn, "args": fn_args, "result": result})
                    messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(result)})
    except Exception as exc:
        fb = await _deterministic_fallback(goal, pubkey)
        fb["llm_fallback_reason"] = str(exc)
        return fb

    return {"mode": "llm_agent", "final_plan": "Max tool turns reached.", "tool_trace": trace}
