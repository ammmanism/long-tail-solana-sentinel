# Long-Tail Solana Capital Sentinel

[![Live App](https://img.shields.io/badge/Live%20App-OnRender-lightgrey)](https://long-tail-solana-sentinel.onrender.com)
[![CI](https://github.com/ammmanism/long-tail-solana-sentinel/actions/workflows/ci.yml/badge.svg)](https://github.com/ammmanism/long-tail-solana-sentinel/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-service-green)
![Solana](https://img.shields.io/badge/Solana-Mainnet%20RPC-9945FF)
![Jupiter Swap V1](https://img.shields.io/badge/Jupiter-Swap%20V1-54B8FF)
![CoinGecko API](https://img.shields.io/badge/CoinGecko-API%20v3-8D9E67)

**A non-custodial autonomous Solana capital agent that scores live long-tail tokens with CoinGecko data and only simulates swaps that pass a deterministic, non-LLM policy firewall in front of Jupiter Swap V1 routing.**

*Built during the Superteam × CoinGecko Long Tail hackathon (December 2026).*

## Architecture

```mermaid
flowchart LR
    A[CoinGecko Live Data<br/>prices, 24h change, volume, MCap, FDV] --> B[Deterministic Risk Scorer<br/>Sentinel Score 0-100 + risk flags]
    B --> C[LLM Agent Orchestrator<br/>tool calling, or deterministic fallback]
    C --> D[Non-LLM Policy Firewall<br/>caps on notional, slippage, impact, volatility]
    D -->|approved, dry-run| E[Jupiter Swap V1 Quote / Simulate<br/>route hops + price impact inspection]
    D -->|violation| X[BLOCKED_BY_POLICY<br/>audit logged]
```

## How CoinGecko API is Used

Price and market data provided by [CoinGecko API](https://www.coingecko.com/en/api). The same attribution line is displayed in the dashboard UI above the market table.

**Exact endpoints called** (`app/coingecko_engine.py`, `app/coingecko_tools.py`):

| Endpoint | Purpose |
|---|---|
| `GET /coins/markets?vs_currency=usd&ids=<12 Solana token ids>&price_change_percentage=1h,24h,7d&order=volume_desc` | Batched live scan of the tracked Solana universe in one call |
| `GET /coins/markets?vs_currency=usd&category=solana-ecosystem&order=volume_desc&per_page<=25&page=1&price_change_percentage=24h` | Long-tail discovery: top Solana ecosystem movers by volume |
| `GET /search/trending` | Trending tokens feed for the `/market/trending/long-tail` endpoint |

Auth is optional: a Demo key is sent as `x-cg-demo-api-key` (Pro keys use `x-cg-pro-api-key`); reads also work unauthenticated at low rate limits. Responses are cached server-side for **45 seconds** (`CACHE_TTL_SEC = 45.0`), so dashboard refreshes and policy checks reuse one fetch instead of hammering the API.

**Live risk scoring formula** (deterministic, per token, in `_score_token_row`):

- Start at 70 points.
- −30 if 24h volume < $1,000,000 (`min_24h_volume_usd`).
- −25 if |24h change| > 18% (`max_24h_volatility_pct`).
- −20 if FDV/MCap > 4.0 (`max_fdv_to_mcap`, dilution trap check).
- +12 if volume/MCap ≥ 0.05 (healthy active turnover).
- +10 if 0 < 24h change ≤ 12% and 7d change > 0 (controlled uptrend, no blow-off spike).
- Clamp to 0–100. Any risk flag ⇒ verdict `BLOCK_RISK`, otherwise `ALLOW`.

**Traceability:** every response carries `fetched_at_utc`; the dashboard labels its data table with the CoinGecko attribution and a Data Traceability note; every policy decision is appended to an in-memory audit log exposed at `GET /api/audit-log`. Prices, changes, ratios and quotes are always the fetched live values — never LLM-invented figures.

**Spot-vs-Quote fusion:** the policy engine also compares Jupiter V1's implied execution price (`in_amount × CoinGecko input spot ÷ expected_out`) against CoinGecko's live spot price for the target token. If the deviation exceeds **2.0%**, the swap is blocked with a named `Spot-vs-Quote deviation` violation, and `spot_vs_quote_deviation_pct` is reported in every policy decision JSON — so CoinGecko and Jupiter data cross-validate each other on every simulation.

## How Solana is Used

- **Solana Mainnet RPC:** `POST getBalance` (commitment `confirmed`) against `SOLANA_RPC_URL` (default `https://api.mainnet-beta.solana.com`) powers the wallet card and the agent's balance tool. Read-only; no signing keys exist in this service.
- **SPL token mint resolution:** a verified allowlist (`SOLANA_UNIVERSE` in `app/config.py`) maps each symbol to its Solana mainnet mint, decimals and CoinGecko id (SOL, USDC, JUP, RAY, PYTH, JTO, BONK, WIF, RENDER, HNT, ORCA, DRIFT). Pairs outside the allowlist are refused before any routing call.
- **Jupiter Swap V1 routing:** `GET https://api.jup.ag/swap/v1/quote` with `inputMint`, `outputMint`, raw `amount` (UI amount × 10^decimals) and `slippageBps`. The response's `outAmount` is converted back to UI units, `priceImpactPct` is converted to percent and checked against the 2% cap, and `routePlan` hops (e.g. Meteora DLMM) are surfaced in the decision.
- **Spot-vs-Quote sanity check:** Jupiter's implied execution price (derived from `inAmount`/`outAmount` and the CoinGecko input-leg spot) is compared against the CoinGecko live spot price of the output token; a deviation above **2.0%** is a policy violation that blocks the simulation (`spot_vs_quote_deviation_pct` in the decision JSON).
- **Non-custodial deterministic capital limits:** the service never signs or submits a swap transaction. It quotes and simulates only, in `dry_run` mode by default, behind hard caps enforced by the policy firewall regardless of what any LLM proposes: max trade $100 notional, max slippage 100 bps, max price impact 2%, max 24h volatility 18%, minimum 24h volume $1M, max FDV/MCap 4.0. Violations return `BLOCKED_BY_POLICY` with named reasons.

## Empirical Benchmarks

Measured with `bench_and_proof.py` against the live app (raw per-trial data: [`benchmarks/sentinel_bench.csv`](benchmarks/sentinel_bench.csv)):

| Benchmark Scenario | Pass Rate | Median Latency | P95 Latency | Verified Invariant |
|---|---:|---:|---:|---|
| Health & Guardrail Config | **5/5** | 1.6 ms | 2.7 ms | dry_run=true active |
| CoinGecko 12-Token Risk Scan | **5/5** | 3.7 ms | 26.0 ms | >=8 tokens scored live |
| Jupiter Swap V1 Live Quote | **5/5** | 476.8 ms | 521.3 ms | Valid route & outAmount |
| Policy Firewall: Safe Trade ($25) | **5/5** | 512.4 ms | 544.1 ms | 100% APPROVED_SIMULATED |
| Policy Firewall: Oversized Block ($500) | **5/5** | 554.3 ms | 558.7 ms | 100% BLOCKED_BY_POLICY |

Note: CoinGecko scan latencies benefit from the server-side 45s server cache after warmup; Jupiter and policy latencies are real network time. Re-run against the live deployment: `python bench_and_proof.py --base-url https://long-tail-solana-sentinel.onrender.com --runs 5` and paste the refreshed table from `benchmarks/BENCHMARK_PROOF.md`.

## Screenshots

![Universe scan](screenshots/01-universe.png)
![Safe trade simulation](screenshots/02-safe-trade.png)
![Policy block](screenshots/03-policy-block.png)

## Run locally (3 commands)

```powershell
Copy-Item .env.example .env      # Windows PowerShell
cp .env.example .env             # macOS / Linux
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```

Then open http://127.0.0.1:8000 — no keys required (CoinGecko free tier + deterministic agent fallback). Optional: `python demo_verify.py` runs the 5-point judge check, and `python bench_and_proof.py --runs 5` regenerates the benchmark table and CSV.

## Repository layout

```
app/
  config.py              settings + verified Solana mint allowlist + safety caps
  coingecko_engine.py    batched universe scan, Sentinel scoring, long-tail discovery (45s cache)
  coingecko_tools.py     single-symbol volatility guard + trending feed
  solana_router.py       Solana RPC balance + Jupiter Swap V1 quotes
  policy_engine.py       deterministic non-LLM policy firewall + audit log
  agent_orchestrator.py  LLM tool-calling loop with deterministic fallback
  main.py                FastAPI routes + dashboard serving
static/index.html        zero-build judge dashboard (with CoinGecko attribution)
tests/                   deterministic pytest suite (zero live network)
benchmarks/              bench_and_proof.py outputs (CSV + proof table)
.github/workflows/       CI (secret scan, render.yaml validation, pytest) + keep-warm ping
render.yaml              Render free-tier blueprint (health check /health)
```
