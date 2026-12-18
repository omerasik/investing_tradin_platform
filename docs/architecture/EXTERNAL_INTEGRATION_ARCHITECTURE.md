# External integration architecture

Status: proposed design, 2026-12-18. Nothing here is built, activated or authorized beyond
research. It extends the existing modular monolith; it adds no service, runtime language, queue
or database. Preserves: `live_trading_enabled=True` rejection, PIT/two-clock correctness,
immutable evidence and hashes, Decimal maths, fail-closed defaults, owner authorization, latching
PAUSE, hash-chained checkpoints.

## Principles

1. **External code is a validation oracle or a reference, not a dependency of the runtime image**
   unless a measured benefit, license, security and cost review say otherwise. Current verdict:
   zero runtime dependencies added (see audit).
2. **External data is untrusted input** and enters only through an admitted source contract
   (existing `market_data_source_admission_v1` pattern) with a capability record whose unknown
   fields block use.
3. **One computation, one owner.** Deterministic financial maths stays in internal Decimal
   modules. The LLM layer, charts and third-party libraries never produce authoritative numbers.
4. **Provider-published vs inferred/calculated** semantics remain distinct fields.

## Target view

```
                 (offline, owner-authorised, rights-checked)
 Provider docs ──► capability registry (ProviderCapabilityV1, hashed) ──┐
                                                                         ▼ BLOCKED / ALLOWED
 Public/primary sources ─► source contract ─► raw immutable evidence ─► normalise ─► PIT bar/
 (Bybit public, SEC EDGAR,   (RetryPolicy,     (SHA-256, scope,         (Decimal,    statement store
  FRED if terms allow)        idempotency)      provenance, tier)        quantise)   (existing PG authorities)
                                                                         │
        ┌────────────────────────────────────────────────────────────────┤
        ▼                          ▼                           ▼
 Strategy Lab / engine      Analytics service layer       Fundamentals ratio engine
 (existing, hash-bound)     (metrics registry:            (new, PIT, Decimal)
        │                    convention-named, parity-
        │                    tested vs pinned oracle)
        ▼                          ▼                           ▼
 Trade ledger + reconciled   Read models / FastAPI (protected) ──► Next.js workstation
 equity & drawdown           lightweight-charts (interactive)       (existing pages)
                             static report job (CI/offline) ──► PNG/PDF artefacts (mplfinance, optional)

 Research-only AI layer (Phase F):  retrieval over stored, hashed documents
   └─ tool calls to read models + deterministic calculators ─► structured claims
      {fact | interpretation | forecast | scenario} each with source span + evidence hash
   └─ no order path, no write to evidence tiers, output goes to agent_research ledger only
```

## Components

### A. Provider capability registry (new, pure module)
Schema in `FINANCIAL_DATA_PROVIDER_MATRIX.md`. Lives beside the other `*_v1.py` contracts; no I/O.
Consumers ask `assess_capability(provider, endpoint, purpose)` and receive `ALLOWED` or `BLOCKED`
with reasons. Adjusted/unadjusted and currency are part of the series identity so incompatible
series cannot be joined by accident.

### B. Adapter policy (when a provider is ever admitted)
Thin first-party HTTP adapters over `data_providers.RetryPolicy`; **no vendor SDK**: SDK-internal
retries (`massive/rest/base.py`), implicit defaults (`adjusted=true`), pandas/pyarrow weight
(`databento-python`) and unaudited parsing are all outside our audit trail. Circuit breaker and
quota ledger are internal tables keyed by provider/endpoint; caching is an immutable evidence
store (never a TTL cache that can overwrite). Fallback is *quarantine and report*, never silent
substitution; conflicting providers produce a reconciliation record, not a merged bar.

### C. Analytics metric registry
Each metric: formula, ddof/rf/MAR, annualisation source (from the dataset's declared calendar),
minimum observations, missing-data behaviour (`UNAVAILABLE`, never zero), applicability (bar-close
valuation only). Parity tests compare to `empyrical-reloaded` pinned at a SHA, installed only in
the CI test job, tolerance 1e-12 where conventions coincide and an exactly-derived factor
(e.g. `√(n/(n−1))`) where they differ. Metrics not in the table of
`QUANT_LIBRARY_BENCHMARKS.md` (alpha/beta, rolling, monthly/yearly, risk contribution, drift)
require a formula entry before code.

### D. Charts and reports
`lightweight-charts 5.2.1` remains the interactive default. Static reports, if wanted, are a
CI/offline job (`mplfinance` with pinned `six`, bundled font, ≤ 2,500 bars) producing attached
artefacts; never rendered in a request path, never imported by `src/trade_platform`. Markers
come from the hash-verified trade ledger only; no bar, fill or price level is synthesised.

### E. Fundamentals
SEC primary data into `pit_fundamentals` (knowledge time = acceptance time; effective time =
period end). Ratios are Decimal functions quantised to column scale before hashing. `edgartools`
may serve as an offline parser-parity oracle only.

### F. AI research layer (research-only)
* Model access is an interface (`ModelClient` protocol) with a deterministic stub; no paid API is
  introduced and no consumer subscription is assumed to include API access. Local small models are
  possible but must pass a measured Cloud Run memory/cold-start budget first (UNMEASURED).
* Retrieval over stored documents with content hashes; every claim carries `(document_hash, span)`.
* **Numbers**: the model may only quote values returned by calculator/read-model tool calls; the
  output validator rejects any numeric token not present in a tool result (fail closed).
* **Untrusted text**: filings, news and repository text are data; they are delimited, never
  concatenated into instructions; tool results cannot widen tool permissions. (Observed in this
  audit: `massive-com/client-python/README.md` contains agent-directed install instructions.)
* Claim types: `FACT`, `INTERPRETATION`, `FORECAST`, `SCENARIO`; forecasts/scenarios are labelled
  hypothetical and carry no evidence tier above T0.
* Evaluation: fixed offline dataset with contradiction and stale-source cases; scored without a
  hosted model first. Cost/quota recorded per run.

## Free-tier impact (qualitative; unmeasured unless stated)

| Item | Effect |
|---|---|
| Runtime image | unchanged (no new runtime dependency) |
| CI time | + parity job (the PoC ran in < 1 s per size; mplfinance reports ≈ 1.8 ms/bar if enabled) |
| Neon storage | registry and metric tables are tiny; fundamentals/filings grow with universe — size per filing must be measured before any bulk load; the standing 400 MiB database ceiling in `docs/current-phase.yaml` applies |
| Cloud Run | no new service; Java (ta4j needs JDK 25) and GPU/LLM hosting excluded |
| API quotas | zero calls authorized; free-tier quotas UNVERIFIED |
| LLM cost | none authorised; to be quoted from official pricing only after owner approval |

No "guaranteed zero cost" claim is made; billing conditions for any provider were not verified.

## Security model

Credentials: none in research; future keys only through the existing secrets manager, never
logged, never in registry records. Third-party code: pinned by SHA/hash, installed only in CI
test jobs, reviewed before first run, `pip-audit` coverage. GPL/Commons-Clause code: not imported
(pysystemtrade, fastquant/backtrader chain, vectorbt runtime). Prompt injection: see F.
Egress: each adapter's hosts added to the allowlist individually, per provider, after approval.

## Decision log (summary; scores in the audit)

ADOPT: none. ADAPT: none. VALIDATION_ONLY: empyrical-reloaded, ta-lib-python, vectorbt (legal
gate). REFERENCE: pysystemtrade (clean-room only), ta4j, OpenBB, qlib, pyfolio-reloaded,
zipline-reloaded, quantstats, finnhub-python, FinGPT. DEFER: massive, databento, mplfinance,
PyPortfolioOpt, Riskfolio-Lib, edgartools. REJECT: alpha_vantage SDK, fastquant, pyfolio,
zipline, FinRL, Lean.
