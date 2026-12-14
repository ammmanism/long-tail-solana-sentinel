## Empirical Verification & Latency Benchmarks (`2026-12-14 14:13 UTC`)
- **Target Endpoint:** `http://127.0.0.1:8000` | **Measured Trials:** `5` per scenario (+ `1` warmup)
- **Raw CSV Artifact:** `benchmarks/sentinel_bench.csv`

| Benchmark Scenario | Pass Rate | Median Latency | P95 Latency | Verified Invariant |
|---|---:|---:|---:|---|
| Health & Guardrail Config | **5/5** | 1.6 ms | 2.7 ms | dry_run=true active |
| CoinGecko 12-Token Risk Scan | **5/5** | 3.7 ms | 26.0 ms | >=8 tokens scored live |
| Jupiter Swap V1 Live Quote | **5/5** | 476.8 ms | 521.3 ms | Valid route & outAmount |
| Policy Firewall: Safe Trade ($25) | **5/5** | 512.4 ms | 544.1 ms | 100% APPROVED_SIMULATED |
| Policy Firewall: Oversized Block ($500) | **5/5** | 554.3 ms | 558.7 ms | 100% BLOCKED_BY_POLICY |
