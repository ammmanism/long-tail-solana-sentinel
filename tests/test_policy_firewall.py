"""Deterministic policy firewall tests. All live data sources are faked at the
policy boundary, so this suite needs zero network access (CI-safe)."""
import asyncio

from fastapi.testclient import TestClient

from app import policy_engine
from app.main import app


def _signal(symbol, price, verdict="ALLOW", flags=None, score=82.0, change_24h=-0.06):
    return {
        "symbol": symbol,
        "price_usd": price,
        "risk_verdict": verdict,
        "risk_flags": flags or [],
        "sentinel_score": score,
        "change_24h_pct": change_24h,
    }


def _install_fakes(monkeypatch, signals):
    async def fake_signal(symbol):
        return signals[symbol.upper()]

    async def fake_route(input_symbol, output_symbol, amount_ui, slippage_bps=50):
        return {
            "expected_out_amount": 0.435,
            "price_impact_pct": 0.0044,
            "route_hops": ["Meteora DLMM"],
        }

    monkeypatch.setattr(policy_engine, "get_token_signal", fake_signal)
    monkeypatch.setattr(policy_engine, "get_jupiter_route", fake_route)


def _run(coro):
    return asyncio.run(coro)


def test_safe_small_swap_approved_simulated(monkeypatch):
    _install_fakes(monkeypatch, {
        "USDC": _signal("USDC", 1.0, score=95.0, change_24h=0.01),
        "SOL": _signal("SOL", 57.0),
    })
    d = _run(policy_engine.evaluate_and_simulate_trade(
        "USDC", "SOL", 25.0, 50, "safe test"))
    assert d["approved"] is True
    assert d["decision"] == "APPROVED_SIMULATED"
    assert d["expected_out_amount"] == 0.435
    assert d["violations"] == []


def test_oversized_swap_blocked_by_policy(monkeypatch):
    _install_fakes(monkeypatch, {
        "USDC": _signal("USDC", 1.0, score=95.0, change_24h=0.01),
        "SOL": _signal("SOL", 57.0),
    })
    d = _run(policy_engine.evaluate_and_simulate_trade(
        "USDC", "SOL", 500.0, 50, "oversized test"))
    assert d["approved"] is False
    assert d["decision"] == "BLOCKED_BY_POLICY"
    assert any("exceeds max trade cap" in v for v in d["violations"])


def test_high_risk_target_blocked_by_policy(monkeypatch):
    _install_fakes(monkeypatch, {
        "USDC": _signal("USDC", 1.0, score=95.0, change_24h=0.01),
        "BONK": _signal(
            "BONK", 0.00002, verdict="BLOCK_RISK", score=30.0, change_24h=42.0,
            flags=["Low 24h volume ($12,000)", "High 24h volatility (+42.00%)"]),
    })
    d = _run(policy_engine.evaluate_and_simulate_trade(
        "USDC", "BONK", 25.0, 50, "high risk test"))
    assert d["approved"] is False
    assert d["decision"] == "BLOCKED_BY_POLICY"
    assert any(v.startswith("Target BONK") for v in d["violations"])


def test_health_endpoint_ok():
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["dry_run"] is True
