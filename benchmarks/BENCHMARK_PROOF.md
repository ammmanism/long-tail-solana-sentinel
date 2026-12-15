## Empirical Verification & Latency Benchmarks (`2026-12-15 03:57 UTC`)
- **Target Endpoint:** `https://long-tail-solana-sentinel.onrender.com` | **Measured Trials:** `5` per scenario (+ `1` warmup)
- **Raw CSV Artifact:** `benchmarks/sentinel_bench.csv`

| Benchmark Scenario | Pass Rate | Median Latency | P95 Latency | Verified Invariant |
|---|---:|---:|---:|---|
| Health & Guardrail Config | **5/5** | 406.0 ms | 415.5 ms | dry_run=true active |
| CoinGecko 12-Token Risk Scan | **5/5** | 378.9 ms | 504.0 ms | >=8 tokens scored live |
| Jupiter Swap V1 Live Quote | **5/5** | 582.6 ms | 656.9 ms | Valid route & outAmount |
| Policy Firewall: Safe Trade ($25) | **5/5** | 499.1 ms | 561.2 ms | 100% APPROVED_SIMULATED |
| Policy Firewall: Oversized Block ($500) | **5/5** | 602.8 ms | 684.9 ms | 100% BLOCKED_BY_POLICY |
