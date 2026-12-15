## Empirical Verification & Latency Benchmarks (`2026-12-15 03:48 UTC`)
- **Target Endpoint:** `https://long-tail-solana-sentinel.onrender.com` | **Measured Trials:** `5` per scenario (+ `1` warmup)
- **Raw CSV Artifact:** `benchmarks/sentinel_bench.csv`

| Benchmark Scenario | Pass Rate | Median Latency | P95 Latency | Verified Invariant |
|---|---:|---:|---:|---|
| Health & Guardrail Config | **5/5** | 414.8 ms | 1216.1 ms | dry_run=true active |
| CoinGecko 12-Token Risk Scan | **5/5** | 384.8 ms | 412.8 ms | >=8 tokens scored live |
| Jupiter Swap V1 Live Quote | **5/5** | 598.6 ms | 677.5 ms | Valid route & outAmount |
| Policy Firewall: Safe Trade ($25) | **5/5** | 558.5 ms | 664.5 ms | 100% APPROVED_SIMULATED |
| Policy Firewall: Oversized Block ($500) | **5/5** | 639.3 ms | 691.9 ms | 100% BLOCKED_BY_POLICY |
