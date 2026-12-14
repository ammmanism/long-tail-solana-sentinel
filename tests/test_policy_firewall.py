"""Deterministic policy firewall tests. All live data sources are faked at the
policy boundary, so this suite needs zero network access (CI-safe).

Covers Pass-2 fixes:
- P0-A: NaN / inf / -inf / 1e308 never raise HTTP 500 (router + endpoints).
- P0-B: COINGECKO_IS_PRO routes /market/* and the engine to the Pro URL with
  x-cg-pro-api-key; Demo/default routes to api.coingecko.com with the demo header.
- P0-C: CoinGecko upstream exceptions degrade to structured 503 JSON, not 500.
- P2 #1: Spot-vs-Quote deviation > 2.0% blocks; <= 2.0% passes with the metric reported.
"""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app import coingecko_tools
from app import main as main_module
from app import policy_engine
from app.coingecko_engine import _cg_base_and_headers
from app.config import settings
from app.main import app
from app.solana_router import get_jupiter_route

client = TestClient(app)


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
    # implied 25/0.435 = 57.47 vs spot 57.0 -> ~0.83% deviation, allowed
    assert d["spot_vs_quote_deviation_pct"] is not None
    assert d["spot_vs_quote_deviation_pct"] == pytest.approx(0.83, abs=0.01)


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
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["dry_run"] is True


# --- P0-A: no HTTP 500 on NaN / inf / -inf / 1e308 ---

@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), 1e308])
def test_jupiter_route_rejects_nonfinite_amounts(bad):
    d = _run(get_jupiter_route("USDC", "SOL", bad))
    assert "error" in d
    assert d["error"] in (
        "Amount must be a positive finite number.",
        "Amount exceeds supported numeric precision.",
    )


@pytest.mark.parametrize("q", ["NaN", "inf", "-inf", "1e308"])
def test_quote_endpoint_no_500_on_bad_amounts(q):
    r = client.get(f"/api/quote?input_symbol=USDC&output_symbol=SOL&amount={q}")
    assert r.status_code == 200
    assert "error" in r.json()


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), 1e308])
def test_simulate_endpoint_no_500_on_bad_amounts(bad):
    # Raw JSON body: TestClient's json= encoder refuses NaN/inf literals, but
    # raw sockets (and our earlier live probes) can send them, so the server
    # must survive them. json.loads accepts NaN / Infinity literals.
    raw = '{"input_symbol":"USDC","output_symbol":"SOL","amount_ui":' \
          + ("NaN" if bad != bad else ("Infinity" if bad == float("inf") else ("-Infinity" if bad == float("-inf") else repr(bad)))) \
          + ',"slippage_bps":50,"rationale":"bad amount probe"}'
    r = client.post("/api/policy/simulate", content=raw,
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 200
    body = r.json()
    assert body["approved"] is False
    assert body["decision"] == "BLOCKED_BY_POLICY"
    # nan/inf/-inf fail the finite-amount guard; finite-but-huge 1e308 fails on
    # numeric precision and/or the notional cap instead. All are clean blocks.
    assert any(
        ("positive finite" in v) or ("numeric precision" in v) or ("max trade cap" in v)
        for v in body["violations"]
    )


# --- P0-B: CoinGecko key-tier routing (Pro vs Demo) ---

def test_cg_tier_routing_pro_and_demo(monkeypatch):
    monkeypatch.setattr(settings, "coingecko_api_key", "tier-test-key", raising=False)

    monkeypatch.setattr(settings, "coingecko_is_pro", True, raising=False)
    base, headers = _cg_base_and_headers()
    assert base == "https://pro-api.coingecko.com/api/v3"
    assert headers.get("x-cg-pro-api-key") == "tier-test-key"

    monkeypatch.setattr(settings, "coingecko_is_pro", False, raising=False)
    base, headers = _cg_base_and_headers()
    assert base == "https://api.coingecko.com/api/v3"
    assert headers.get("x-cg-demo-api-key") == "tier-test-key"


def test_coingecko_tools_honor_pro_tier(monkeypatch):
    """P0-B regression: /market/* must use the tier router, not Demo-only headers."""
    monkeypatch.setattr(settings, "coingecko_api_key", "tier-test-key", raising=False)
    monkeypatch.setattr(settings, "coingecko_is_pro", True, raising=False)
    captured = {}

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return [{
                "current_price": 1.0, "price_change_percentage_24h": 0.0,
                "total_volume": 9_000_000.0, "market_cap": 1_000_000_000.0,
            }]

    class FakeClient:
        def __init__(self, timeout=None):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, headers=None, params=None):
            captured["url"], captured["headers"] = url, headers
            return FakeResp()

    monkeypatch.setattr(coingecko_tools.httpx, "AsyncClient", FakeClient)
    d = _run(coingecko_tools.get_coingecko_market_signal("SOL"))
    assert "pro-api.coingecko.com" in captured["url"]
    assert captured["headers"].get("x-cg-pro-api-key") == "tier-test-key"
    assert d["risk_verdict"] == "ALLOW"


# --- P0-C: upstream CoinGecko errors degrade to structured 503 JSON ---

def test_universe_upstream_error_returns_503_json(monkeypatch):
    async def boom():
        raise RuntimeError("429 Too Many Requests from CoinGecko")

    monkeypatch.setattr(main_module, "scan_solana_universe", boom)
    r = client.get("/api/universe")
    assert r.status_code == 503
    body = r.json()
    assert "429" in body["error"]
    assert "hint" in body


def test_token_signal_upstream_error_returns_503_json(monkeypatch):
    async def boom(symbol):
        raise RuntimeError("upstream timeout")

    monkeypatch.setattr(main_module, "get_token_signal", boom)
    r = client.get("/api/token/SOL")
    assert r.status_code == 503
    body = r.json()
    assert "error" in body and "hint" in body


# --- P2 #1: Spot-vs-Quote deviation gate ---

def test_spot_vs_quote_deviation_blocks(monkeypatch):
    # implied 25/0.435 = 57.47 vs CoinGecko spot 50.0 -> ~14.9% deviation > 2.0%
    _install_fakes(monkeypatch, {
        "USDC": _signal("USDC", 1.0, score=95.0, change_24h=0.01),
        "SOL": _signal("SOL", 50.0),
    })
    d = _run(policy_engine.evaluate_and_simulate_trade(
        "USDC", "SOL", 25.0, 50, "deviation test"))
    assert d["approved"] is False
    assert d["decision"] == "BLOCKED_BY_POLICY"
    assert any("Spot-vs-Quote deviation" in v for v in d["violations"])
    assert d["spot_vs_quote_deviation_pct"] == pytest.approx(14.94, abs=0.02)


def test_spot_vs_quote_within_limit_passes(monkeypatch):
    # implied 25/0.435 = 57.4713 vs spot 57.2 -> 0.474% deviation, allowed
    _install_fakes(monkeypatch, {
        "USDC": _signal("USDC", 1.0, score=95.0, change_24h=0.01),
        "SOL": _signal("SOL", 57.2),
    })
    d = _run(policy_engine.evaluate_and_simulate_trade(
        "USDC", "SOL", 25.0, 50, "tight quote test"))
    assert d["approved"] is True
    assert d["decision"] == "APPROVED_SIMULATED"
    assert d["spot_vs_quote_deviation_pct"] == pytest.approx(0.47, abs=0.01)
