"""5-Point Pre-Submission Judge Check. Run with server up: python demo_verify.py"""
import json
import urllib.request

BASE = "http://127.0.0.1:8000"


def req(path: str, payload: dict | None = None):
    data = json.dumps(payload).encode("utf-8") if payload else None
    r = urllib.request.Request(f"{BASE}{path}", data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(r, timeout=25) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main():
    print("1. Checking /health ...")
    st, d = req("/health")
    assert st == 200 and d["dry_run"] is True
    print("   [PASS] Dry-run guard active.")

    print("2. Checking /api/universe (Live CoinGecko) ...")
    st, d = req("/api/universe")
    assert st == 200 and d["count"] >= 8
    print(f"   [PASS] Scored {d['count']} Solana tokens. Top pick: {d['tokens'][0]['symbol']} ({d['tokens'][0]['sentinel_score']}/100)")

    print("3. Checking /api/policy/simulate SAFE trade ($25 USDC -> SOL) ...")
    st, d = req("/api/policy/simulate", {"input_symbol": "USDC", "output_symbol": "SOL", "amount_ui": 25.0, "slippage_bps": 50})
    assert st == 200 and d["expected_out_amount"] is not None, f"no Jupiter amount (violations={d['violations']})"
    print(f"   [PASS] Decision: {d['decision']} | Out: {d['expected_out_amount']} SOL | Hops: {d['route_hops']}")

    print("4. Checking /api/policy/simulate BLOCKED trade ($500 USDC -> SOL) ...")
    st, d = req("/api/policy/simulate", {"input_symbol": "USDC", "output_symbol": "SOL", "amount_ui": 500.0, "slippage_bps": 50})
    assert st == 200 and d["approved"] is False and d["decision"] == "BLOCKED_BY_POLICY"
    print(f"   [PASS] Firewall blocked oversized swap: {d['violations'][0]}")

    print("5. Checking /api/agent/run ...")
    st, d = req("/api/agent/run", {"goal": "Find the top liquid Solana asset and simulate a 25 USDC allocation."})
    assert st == 200 and "final_plan" in d
    print(f"   [PASS] Agent mode={d.get('mode')} | Plan: {d['final_plan'][:120]}...")
    print("\nALL 5 PRE-SUBMISSION JUDGE CHECKS PASSED!")


if __name__ == "__main__":
    main()
