#!/usr/bin/env python3
"""
Empirical Benchmark & Proof-Table Generator for Long-Tail Solana Capital Sentinel.
Runs repeatable trials against localhost or your live Render URL, records raw latencies
to benchmarks/sentinel_bench.csv, and emits a copy-paste Markdown table for hackathon
READMEs, Superteam India Grant pitches, and PR descriptions.

Usage:
  python bench_and_proof.py --base-url http://127.0.0.1:8000 --runs 5
  python bench_and_proof.py --base-url https://long-tail-solana-sentinel.onrender.com --runs 5
"""
import argparse
import csv
import datetime as dt
import json
import statistics
import time
import urllib.request
from pathlib import Path

SCENARIOS = [
    {
        "name": "Health & Guardrail Config",
        "method": "GET",
        "path": "/health",
        "payload": None,
        "verify": lambda d: d.get("status") == "ok" and d.get("dry_run") is True,
        "expect_label": "dry_run=true active",
    },
    {
        "name": "CoinGecko 12-Token Risk Scan",
        "method": "GET",
        "path": "/api/universe",
        "payload": None,
        "verify": lambda d: int(d.get("count", 0)) >= 8,
        "expect_label": ">=8 tokens scored live",
    },
    {
        "name": "Jupiter Swap V1 Live Quote",
        "method": "GET",
        "path": "/api/quote?input_symbol=USDC&output_symbol=SOL&amount=25",
        "payload": None,
        "verify": lambda d: float(d.get("expected_out_amount") or 0) > 0 and "error" not in d,
        "expect_label": "Valid route & outAmount",
    },
    {
        "name": "Policy Firewall: Safe Trade ($25)",
        "method": "POST",
        "path": "/api/policy/simulate",
        "payload": {"input_symbol": "USDC", "output_symbol": "SOL", "amount_ui": 25.0, "slippage_bps": 50, "rationale": "Benchmark safe trade"},
        "verify": lambda d: d.get("approved") is True and d.get("decision") == "APPROVED_SIMULATED",
        "expect_label": "100% APPROVED_SIMULATED",
    },
    {
        "name": "Policy Firewall: Oversized Block ($500)",
        "method": "POST",
        "path": "/api/policy/simulate",
        "payload": {"input_symbol": "USDC", "output_symbol": "SOL", "amount_ui": 500.0, "slippage_bps": 50, "rationale": "Benchmark adversarial notional"},
        "verify": lambda d: d.get("approved") is False and d.get("decision") == "BLOCKED_BY_POLICY",
        "expect_label": "100% BLOCKED_BY_POLICY",
    },
]


def invoke(base_url: str, method: str, path: str, payload: dict | None) -> tuple[float, int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(f"{base_url.rstrip('/')}{path}", data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=30) as resp:
        status = resp.status
        body = json.loads(resp.read().decode("utf-8"))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return elapsed_ms, status, body


def p95(vals: list[float]) -> float:
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round(0.95 * (len(s) - 1)))))
    return s[idx]


def main():
    p = argparse.ArgumentParser(description="Empirical Benchmark & Proof-Table Generator")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--warmup", type=int, default=1)
    p.add_argument("--out-dir", default="benchmarks")
    args = p.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "sentinel_bench.csv"
    md_path = out_dir / "BENCHMARK_PROOF.md"

    raw_rows = []
    summary = []
    print(f"\n=== EMPIRICAL BENCHMARK HARNESS ({args.base_url} | {args.runs} measured runs + {args.warmup} warmup) ===")

    for sc in SCENARIOS:
        for _ in range(args.warmup):
            try:
                invoke(args.base_url, sc["method"], sc["path"], sc["payload"])
            except Exception:
                pass

        latencies = []
        passed = 0
        for run_idx in range(1, args.runs + 1):
            try:
                ms, status, body = invoke(args.base_url, sc["method"], sc["path"], sc["payload"])
                ok = (status == 200) and bool(sc["verify"](body))
            except Exception:
                ms, status, ok = 0.0, 0, False
            latencies.append(ms)
            if ok:
                passed += 1
            raw_rows.append([sc["name"], run_idx, status, ok, f"{ms:.2f}"])

        med = statistics.median(latencies) if latencies else 0.0
        p95_val = p95(latencies) if latencies else 0.0
        summary.append((sc["name"], f"{passed}/{args.runs}", f"{med:.1f} ms", f"{p95_val:.1f} ms", sc["expect_label"]))
        print(f"  {sc['name']:<40} | Pass: {passed}/{args.runs} | Median: {med:6.1f} ms | P95: {p95_val:6.1f} ms")

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["scenario", "run_index", "http_status", "verified_pass", "latency_ms"])
        w.writerows(raw_rows)

    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    md_lines = [
        f"## Empirical Verification & Latency Benchmarks (`{ts}`)",
        f"- **Target Endpoint:** `{args.base_url}` | **Measured Trials:** `{args.runs}` per scenario (+ `{args.warmup}` warmup)",
        f"- **Raw CSV Artifact:** `benchmarks/sentinel_bench.csv`\n",
        "| Benchmark Scenario | Pass Rate | Median Latency | P95 Latency | Verified Invariant |",
        "|---|---:|---:|---:|---|",
    ]
    for name, pr, med, p95_s, inv in summary:
        md_lines.append(f"| {name} | **{pr}** | {med} | {p95_s} | {inv} |")

    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"\n[DONE] CSV saved -> {csv_path}")
    print(f"       Paste-ready Markdown table saved -> {md_path}\n")


if __name__ == "__main__":
    main()
