"""Deterministic Non-LLM Capital Guardrails (policy firewall)."""
import datetime as dt
import math
from typing import Any
from app.coingecko_engine import get_token_signal
from app.config import settings
from app.solana_router import get_jupiter_route

EXECUTION_AUDIT_LOG: list[dict[str, Any]] = []


async def evaluate_and_simulate_trade(
    input_symbol: str,
    output_symbol: str,
    amount_ui: float,
    slippage_bps: int = 50,
    rationale: str = "",
) -> dict[str, Any]:
    """
    Hard deterministic policy firewall.
    Even if an LLM proposes an aggressive or prompt-injected trade, this engine
    independently queries CoinGecko + Jupiter and blocks policy violations.
    """
    in_sym, out_sym = input_symbol.upper(), output_symbol.upper()
    violations: list[str] = []

    # P0-A: NaN / inf / non-numeric amounts previously reached the router's
    # int() conversion as HTTP 500. Reject here, sanitize the amount so all
    # downstream arithmetic and the JSON response stay clean, then let the
    # router guard add its own violation -> BLOCKED_BY_POLICY (never a 500).
    try:
        amount_ok = (
            isinstance(amount_ui, (int, float))
            and not isinstance(amount_ui, bool)
            and math.isfinite(amount_ui)
            and amount_ui > 0
        )
    except Exception:
        amount_ok = False
    if not amount_ok:
        violations.append("Amount must be a positive finite number.")
        amount_ui = 0.0

    if slippage_bps > settings.max_slippage_bps:
        violations.append(f"Slippage {slippage_bps} bps exceeds cap {settings.max_slippage_bps} bps")

    # 1. CoinGecko Market & Risk Checks on BOTH legs (input leg was previously unchecked)
    try:
        in_sig = await get_token_signal(in_sym)
    except Exception as exc:
        in_sig = {"error": f"CoinGecko signal failed for {in_sym}: {exc}"}
    try:
        out_sig = await get_token_signal(out_sym)
    except Exception as exc:
        out_sig = {"error": f"CoinGecko signal failed for {out_sym}: {exc}"}
    if "error" in in_sig:
        violations.append(in_sig["error"])
    if "error" in out_sig:
        violations.append(out_sig["error"])

    est_usd_notional = 0.0
    if "price_usd" in in_sig:
        est_usd_notional = round(amount_ui * float(in_sig["price_usd"]), 2)
        if est_usd_notional > settings.max_trade_usdc:
            violations.append(f"Notional ${est_usd_notional:.2f} exceeds max trade cap ${settings.max_trade_usdc:.2f}")

    if in_sig.get("risk_verdict") == "BLOCK_RISK":
        violations.extend([f"Source {in_sym}: {f}" for f in in_sig.get("risk_flags", [])])
    if out_sig.get("risk_verdict") == "BLOCK_RISK":
        violations.extend([f"Target {out_sym}: {f}" for f in out_sig.get("risk_flags", [])])

    # 2. Live Jupiter Route & Price Impact Check
    route = await get_jupiter_route(in_sym, out_sym, amount_ui, slippage_bps)
    if "error" in route:
        violations.append(route["error"])
    elif float(route.get("price_impact_pct", 0.0)) > settings.max_price_impact_pct:
        violations.append(
            f"Jupiter price impact {route['price_impact_pct']}% exceeds cap {settings.max_price_impact_pct}%"
        )

    # 3. Spot-vs-Quote sanity: fuse CoinGecko spot with Jupiter's implied
    # execution price. Guards zero/missing values; never divides by zero.
    spot_vs_quote_deviation_pct = None
    try:
        in_spot = float(in_sig.get("price_usd") or 0.0)
        out_spot = float(out_sig.get("price_usd") or 0.0)
        expected_out = float(route.get("expected_out_amount") or 0.0)
        if in_spot > 0 and out_spot > 0 and expected_out > 0 and amount_ui > 0:
            implied_price = (amount_ui * in_spot) / expected_out
            spot_vs_quote_deviation_pct = round(abs(implied_price - out_spot) / out_spot * 100.0, 2)
            if spot_vs_quote_deviation_pct > 2.0:
                violations.append(
                    f"Spot-vs-Quote deviation {spot_vs_quote_deviation_pct}% exceeds 2.0% limit (CoinGecko spot vs Jupiter V1 quote)"
                )
    except (ValueError, OverflowError, ZeroDivisionError):
        spot_vs_quote_deviation_pct = None

    # Keep the audit trail clean: the policy guard and the router guard can
    # emit the same message for one bad amount; dedupe without reordering.
    violations = list(dict.fromkeys(violations))

    approved = len(violations) == 0
    decision = {
        "decision": ("APPROVED_SIMULATED" if settings.dry_run else "APPROVED_FOR_SIGNER") if approved else "BLOCKED_BY_POLICY",
        "approved": approved,
        "dry_run": settings.dry_run,
        "pair": f"{in_sym}->{out_sym}",
        "in_amount": amount_ui,
        "est_usd_notional": est_usd_notional,
        "expected_out_amount": route.get("expected_out_amount"),
        "price_impact_pct": route.get("price_impact_pct"),
        "route_hops": route.get("route_hops", []),
        "target_sentinel_score": out_sig.get("sentinel_score"),
        "target_24h_change_pct": out_sig.get("change_24h_pct"),
        "spot_vs_quote_deviation_pct": spot_vs_quote_deviation_pct,
        "violations": violations,
        "rationale": rationale,
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    EXECUTION_AUDIT_LOG.append(decision)
    return decision
