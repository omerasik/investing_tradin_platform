# Financial data provider matrix (Massive, Databento, Alpha Vantage, Finnhub)

Status: research, 2026-12-18. Complements `docs/DATA_PROVIDER_MATRIX.md` (which records the
permanent `NO_PAID_MARKET_DATA_SUBSCRIPTIONS` decision and the P3A preflight) and does not
supersede it. Reading documentation is not acceptance of terms; no account was opened and no
endpoint was called.

## What could and could not be verified

The owner allowed read-only fetches of the four provider documentation hosts mid-session
(2026-12-18). Pages were fetched with plain GET, no account, no API key, no terms accepted, no
endpoint called. Several pages are JavaScript-rendered and their plan tables were **not**
readable from the raw HTML; those cells stay UNVERIFIED rather than being filled from memory.

| Question | Source | Result |
|---|---|---|
| Which endpoints exist | Pinned SDK source | **VERIFIED** (existence only) |
| Alpha Vantage free limit, premium prices | `alphavantage.co/premium/` | **VERIFIED** (below) |
| Alpha Vantage terms | `alphavantage.co/terms_of_service/` (PDF) | **VERIFIED** (below) |
| Finnhub redistribution / personal-use / deletion terms | `finnhub.io/terms-of-service` | **VERIFIED** (below) |
| Finnhub free-tier limit and plan table | `finnhub.io/pricing`, `/docs/api/rate-limit` | **UNVERIFIED**: JS-rendered, no plan data in HTML |
| Massive plan table, free-tier limits, history depth | `massive.com/pricing` | **UNVERIFIED**: plan cards load dynamically ("Loading...") |
| Massive partner-data price | `massive.com/pricing` | **VERIFIED**: Benzinga, TMX, ETF Global $99 per month per dataset |
| Massive terms structure | `massive.com/legal/terms` | **VERIFIED** structure only (below); clause text of the per-product terms not read |
| Databento pricing and terms | `databento.com/pricing`, `/legal/terms-of-use` | **UNVERIFIED**: pricing JS-rendered; website ToS read but the commercial rights live in a separate User Agreement not published there |

Fetched copies are scratch artefacts (not committed). Anything below marked VERIFIED can be
re-checked at the quoted URL on 2026-12-18; terms change.

### Verified provider facts

* **Alpha Vantage** (official): "the majority of our API endpoints can be accessed for free",
  standard limit **25 API requests per day**. Premium: 75 / 150 / 300 / 600 / 1,200 requests per
  minute at $49.99 / $99.99 / $149.99 / $199.99 / $249.99 per month (annual tier list $499 /
  $999 / $1,499 / $1,999 / $2,499). Real-time and 15-minute-delayed US data and historical index
  data require a premium plan plus a separate entitlement step in its "Alpha X Terminal". Terms
  (PDF): licence is for "personal, non-commercial use"; use is **commercial** if it goes beyond
  "investment analysis, research, testing, monitoring ... private and individual in nature", is on
  behalf of an entity, makes information available to others, or the user is affiliated with a
  financial-industry firm. The terms text contains **no explicit storage/caching clause**
  (searched `cach`, `stor`); that silence is not a grant. This platform's research use is
  plausibly "personal" only while it stays a private single-owner tool.
* **Finnhub** (official terms): users agree "to not redistribute or share access to data or
  derived results from the data ... with anyone or any 3rd party without written approval";
  listed plans are "strictly for personal use"; a personal plan "can't be used by any business
  even internally"; excluded if a securities professional, using data for a business, or
  deducting the expense as a business expense; **"All data must be deleted should your
  subscription to that data ends."** The deletion clause is incompatible with immutable evidence
  retention unless a written agreement says otherwise: any Finnhub-derived row would have to be
  deletable, which this platform's append-only evidence tiers forbid. Treat Finnhub as BLOCKED
  for persisted evidence.
* **Massive**: separate Terms of Service for "Individual Use" and "Business Use" products; a free
  API key exists (README: "free tier ... usage limitations"; pricing page "Get a free API key").
  Pay-per-call over x402 exists (billable; must never be used). Flat Files (S3 CSV) exist for
  crypto, forex, futures, indices. Limits, delay and history of the free key: UNVERIFIED.
* **Databento**: pricing and entitlements not readable here; usage-billed per the platform's own
  prior preflight (`databento_cost_preflight.py`); outside the no-paid decision.

## Endpoint existence, from SDK source at the pinned SHAs

`Y` = a client method exists in the pinned SDK. It says nothing about plan, entitlement or data
quality.

| Capability | Massive `massive/rest` | Databento `historical` | Alpha Vantage `alpha_vantage/*.py` | Finnhub `finnhub/client.py` |
|---|---|---|---|---|
| Equity OHLCV daily/intraday | Y `list_aggs`, `get_aggs` (`adjusted` param, default true) | Y `timeseries` (schemas incl. ohlcv) | Y `get_daily`, `get_intraday`, `get_*_adjusted` | Y `stock_candles` |
| Forex | Y `get_last_forex_quote`, `get_real_time_currency_conversion` | dataset-dependent (UNVERIFIED) | Y `foreignexchange.py` | Y `forex_candles`, `forex_rates` |
| Crypto | Y `get_last_crypto_trade`, `get_snapshot_crypto_book` | dataset-dependent | Y `cryptocurrencies.py` | Y `crypto_candles` |
| Commodities | futures products only | futures (CME etc. datasets) | Y `commodities.py` | not found in client |
| Indices / ETFs | Y `get_snapshot_indices`, `etf_global.py` | dataset-dependent | partial | Y `indices_const`, `etfs_*` |
| Futures | Y `futures.py` | Y (e.g. GLBX) | — | — |
| Tick / quotes / trades | Y `list_trades`, `list_quotes` | Y schemas `MBO`, `MBP_10`, `TBBO`, `CBBO_1S`, `OHLCV_1D` (`databento/common/constants.py`) | — | Y `stock_tick`, `stock_nbbo`, `last_bid_ask` |
| Order book | Y crypto book snapshot | Y (MBO/MBP) | — | — |
| Fundamentals / statements | Y `list_financials_*` | — | Y `fundamentaldata.py` | Y `financials`, `financials_reported`, `company_basic_financials` |
| Earnings, estimates | Y Benzinga earnings | — | Y `get_earnings_*` | Y `company_earnings`, `*_estimates` |
| Dividends, splits, corporate actions | Y `list_dividends`, `list_splits`, `get_ticker_events` | Y reference/corporate-actions (UNVERIFIED depth) | Y `get_dividends`, `get_splits` | Y `stock_dividends`, `stock_splits` |
| Analyst ratings, price targets | Y Benzinga ratings/analysts | — | — | Y `recommendation_trends`, `price_target`, `upgrade_downgrade` |
| News | Y `list_ticker_news`, Benzinga | — | Y `get_news_sentiment` | Y `company_news`, `general_news`, `news_sentiment` |
| Insider transactions | Y `list_stocks_insider_activity` | — | — | Y `stock_insider_transactions`, `stock_insider_sentiment` |
| Institutional ownership | — found | — | — | Y `institutional_ownership`, `institutional_portfolio`, `fund_ownership` |
| US congressional trading | — found | — | — | Y `congressional_trading` |
| SEC filings | Y `list_stocks_filings_*` incl. risk factors | — | — | Y `filings`, `sec_sentiment_analysis` |
| Economic data / calendar | Y `economy.py` (inflation, treasury, labor) | — | Y `econindicators.py` | Y `economic_data`, `calendar_economic` |
| Alternative data | Y short interest/volume, TMX events | — | — | Y patents, lobbying, USA spending, ESG, supply chain |
| Technical indicators server-side | Y `get_sma/ema/rsi/macd` | — | Y 40+ | Y `technical_indicator` |

Implication: server-side indicators and "adjusted" defaults are conveniences we must not
consume. Indicators are computed internally from stored bars (determinism, provenance);
adjusted/unadjusted series are stored separately and never mixed.

## Rights and quotas summary

| Provider | Free access | Persisting raw data | Redistribution | Commercial | Net status |
|---|---|---|---|---|---|
| Alpha Vantage | 25 requests/day (VERIFIED) | not stated in terms (UNVERIFIED rights) | not read as granted | personal/non-commercial only; commercial needs contact | BLOCKED for evidence tiers until owner accepts the terms and records storage position; usable only as an engineering fixture source |
| Finnhub | free plan exists per site; limits UNVERIFIED | **must delete on subscription end** | **forbidden** without written approval | personal only | BLOCKED for persisted evidence |
| Massive | free key exists; limits UNVERIFIED | UNVERIFIED | UNVERIFIED | Individual vs Business ToS split | BLOCKED pending free-plan table + Individual ToS clause read |
| Databento | not free (usage-billed per prior preflight) | UNVERIFIED | restricted by User Agreement | UNVERIFIED | BLOCKED by the standing no-paid decision |

Unverified for all four: historical depth, exchange entitlements/delay of free tiers,
attribution requirements, geographic restrictions. Provider-supplied adjusted prices, ratings
and consensus are provider-published values and stay separate from internally calculated ones.

## Existing acquisition architecture (what a registry must fit)

Read by file name and header; not audited line by line:

* `data_providers.py` — `HttpResponse`, `RetryPolicy`, `ProviderConfigurationError`.
* `market_data_source_admission_v1.py`, `evidence_tier_authority_v1.py`,
  `real_market_data_provenance_v1.py` — source admission and tier ceilings (T0..T4).
* `historical_acquisition.py`, `scheduled_historical_acquisition_v1.py`,
  `historical_bar_bridge.py`, `provider_ingestion.py` — acquisition, ingestion, sealing.
* Provider modules: `databento_provider.py`, `bybit_crypto_provider.py`,
  `alpaca_equities_pilot_v1.py` (offline fixture contract), `bybit_native_daily_bars_v1.py`,
  `binance_vision_um_daily_bars_v1.py`, `sec_edgar.py`, `macro_data.py`.
* `corporate_actions.py`, `ohlcv_volume_semantics.py`, `knowledge_time_doctrine_v1.py`.

## Proposed provider capability registry (design, not built)

A pure, offline, hash-identified record per (provider, endpoint), validated by a fail-closed
contract in the style of the existing `*_v1.py` modules:

```
ProviderCapabilityV1 {
  provider_id, sdk_or_http_contract_id, endpoint_id, schema_id
  entitlement:   {plan_required, evidence_url, evidence_retrieved_at, evidence_sha256}  # UNVERIFIED => unusable
  rights:        {storage, caching, redistribution, attribution, commercial, geo}        # each: ALLOWED|DENIED|UNVERIFIED
  quota:         {unit, per_minute, per_day, burst}                                      # null => not authorized to call
  coverage:      {asset_classes, markets, history_start, delay_seconds|REALTIME}
  semantics:     {adjustment: RAW|SPLIT_ADJ|SPLIT_DIV_ADJ|UNKNOWN, timestamp: BAR_OPEN|BAR_CLOSE|UNKNOWN,
                  currency, exchange_mic, published_vs_inferred}
  evidence_tier_ceiling, billing: FREE|USAGE_BILLED|SUBSCRIPTION|UNKNOWN
}
```

Fail-closed rules: any `UNVERIFIED`/`UNKNOWN` in a field a request depends on yields `BLOCKED`,
never "ready"; `billing != FREE` is refused under the standing decision; `adjustment=UNKNOWN`
cannot be stored as price evidence; two series with different `adjustment` or `currency` are
never joined without an explicit, recorded conversion. Quota management, circuit breakers and
dedup should reuse `RetryPolicy` and the existing idempotency keys rather than SDK-internal
retries (the Massive SDK's `urllib3.Retry` in `massive/rest/base.py` is invisible to our audit
trail).

## Test plan the matrix must pass before any provider is activated (not yet run)

Missing data, stale data, 429/timeouts, malformed bodies, duplicate rows, conflicting responses
between providers (resolved by "quarantine, never merge"), adjusted-vs-raw mismatch, DST/early
close timestamps, currency mismatch. All with offline fixtures first (the P3A pattern).

## Recommendation

No provider is activated by this document. Priority order for evidence gathering, under the
no-paid rule: (1) public, license-clear sources already in scope (Bybit public, SEC EDGAR, FRED
if terms allow); (2) Alpha Vantage free tier as an engineering fixture/cross-check source only
(25 requests/day, personal use, storage position still to be recorded); Finnhub excluded for
persisted evidence by its deletion and no-redistribution clauses; (3) Massive; (4) Databento only if the owner revisits
the no-paid decision.
