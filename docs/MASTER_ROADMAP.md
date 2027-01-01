# Master Roadmap

The one canonical plan for this product: where it stands, what is missing, the order of work and when a
phase counts as done. Assessed on `main` at `4dfa48b`, 2026-12-22; statuses and counts checked against the code on 2026-12-26.

- What is being worked on now: [`current-phase.yaml`](current-phase.yaml).
- Requirement IDs (RQ-xxx), the previous delivery plan (phases 1A to 4) and all per-cycle evidence:
  [`MASTER_ROADMAP_HISTORY.md`](MASTER_ROADMAP_HISTORY.md), kept verbatim. Module docstrings and issues
  that cite "the consolidated delivery plan" mean that file. Records of finished modules are in [`archive/`](archive/).
- Update this file in the PR that changes a status. Do not add another roadmap or per-phase reports.

This plan authorizes no provider call, spending, deployment, production migration, holdout opening or
trading. Those stay with the owner ([section 8](#8-owner-decisions)).

## 0. Delivery plan of 2026-12-30

Assessed on `main` at `340982f` (all checks green, PR #480 merged). This section sets order and dates; the rows it names keep their
acceptance criteria further down. Dates are targets, not promises. **No milestone here is started until the owner selects it.**

### Operational evidence of 2026-12-30

| Fact | Evidence class |
| :--- | :--- |
| The pilot's daily job was activated from Google Cloud Shell; two scheduler-triggered executions succeeded; three snapshots exist | OWNER_REPORTED. Not verified here (no Google Cloud access). Verify with `gcloud run jobs executions list --job=pilot-daily`, the job's image digest and `pilot_job.py --verify` |
| The hosted terminal was not updated; no production database migration | OWNER_REPORTED; consistent with GitHub: the last successful `deploy-cloudrun` run is of 2026-12-15 (`f22f806`) |
| No 2027 price has been ingested | None exists yet. The first day, 2027-01-01, is published on 2027-01-02 |
| Image and commit the pilot job runs | Insufficient data to verify. `pilot_job.py` exists only from `340982f` |

The Lite application on `main` requires schema `0068` (`terminal_lite_v1`). The owner's Cloud Shell output showed the hosted database at
schema `0067`, so compatibility is not established: showing the pilot there needs a deploy, a read-only volume (`deploy/cloudrun/README.md` 13)
and, if `0067` is confirmed, a migration to `0068`, each with its own approval.

**Update of 2027-01-01.** M2 (A-6.3) is merged (PR #483, `dd4c73d`): recorded prices and an uncalibrated luck test, exploratory only. No locked
check window was built, because no unused history is left. The tables below keep the assessment of 2026-12-30 except where they say otherwise.

### State by class

| Class | Contents |
| :--- | :--- |
| Deployed and operational | Hosted terminal of 2026-12-15 (synthetic fixture, one real BTCUSDT day); pilot job (owner-reported, no 2027 data yet). Nothing is ready for daily use |
| Real historical data verified | SEC filings (20 companies), share prices (21), BTC/ETH/SOL with funding, campaigns and trials (all rejected), A-5, A-7 replay, A-9, portfolio value and risk |
| Implemented, not independently verified | A-1 on the owner's real archive, `my_terminal.py` first start (never on the owner's Windows computer), forward tracking and pilot on real 2027 days, opportunity ranking, paper chain |
| Synthetic only | A-11 calibration, paper trading |
| Blocked | P0-6 (owner steps), A-8 (D6, A-7), paper and signals (no admitted strategy), assistant (budget), real-time prices (no authorized live source), news (no source with rights) |
| Not implemented | R-1 to R-5 (only parts: research register, saved tests, fade rule, timed search), virtual investment account, virtual trading accounts, assistant, macro and calendars, broker execution |

| Row | State | Essential for |
| :--- | :--- | :--- |
| A-1 | Built and drilled on representative files; the owner's archive not imported | Level 1 |
| A-6 | 6.1 to 6.3 built; recorded prices since 2027-01-01, exploratory; not run by the owner | Level 2 |
| A-7 | Mark-price accounting replayed on real data; tiers, gap fills, Binance basis open | Level 2 |
| A-8 | Not built as a joined programme | Level 2 (FTMO) |
| A-9 | Done, rule rejected; survivorship and short history remain | Done |
| A-10 | No declared test | Optional while the page claims no value |
| A-11 | Acceptance failed (9.5 % false alarms under volatility shifts) | Level 2: before any pass counts |
| P0-6 | Open | Only for a hosted terminal with current functions |
| P2 | P2-1, P2-2 (without factors) done; P2-3, P2-5, P2-8 partly; P2-4, P2-7 not; P2-6 only rebalancing | P2-6 level 1; P2-4, P2-7 later |
| P3 | P3-1 to P3-5, P3-7 done; P3-6, P3-8 partly; P3-9 not | P3-9 optional |
| P4 | P4-1 built, exploratory; P4-2 to P4-4 not | P4-2 and P4-4 essential; P4-3 optional |
| R-1 to R-5 | Not built | Level 2 |

Software tests show behaviour. No result shows financial performance: every declared rule tried on real data was rejected.

### Completion levels

| Level | Means | Engineering target | Operational acceptance | Financial evidence |
| :--- | :--- | :--- | :--- | :--- |
| 1 Personal investment and research terminal | Own computer, real data, overview, virtual investment account, research pages, backups | 2027-01-22 (medium) | 30 days of use and a restore drill: from 2027-02-21 | None needed; none claimed |
| 2 Autonomous research and simulated trading | Recorded-data campaigns, R-1 to R-5, virtual trading accounts, FTMO simulation, assistant | 2027-03-12 (low to medium) | A further 30 days unattended | Only from days after a rule was fixed; months to years |
| 3 Real-money execution | Gate 7 | Not planned | - | Gate 6 first, then separate approval |

### Constraints that set the plan

1. **The frozen tracking names `rule-strategy-engine-v2` in its declaration.** From 2027-01-01 the open parts of A-7 are a new engine version
   beside v2; v2 and its kernel stay as they are for the tracking and the pilot.
2. **No unused history is left for a new BTC, ETH or SOL idea.** To 2026-07-31 it was used, 2026-08-20 to 2026-12-31 stays closed, and 2027
   onward belongs to the tracking as an unseen final test. A new candidate can get evidence only from forward days at its own stricter level,
   or from markets or periods not yet used.
3. **Prices arrive a day late.** Decisions are end of day. Real-time support needs a live source and its terms.
4. **The Google trial ends 2027-03-11**, days after February's funding is published. The hosting choice falls by 2027-03-01.
5. **Massive's terms must be read again by 2027-03-24** (D8).

### Critical path

Owner starts the own terminal (D2) -> overview -> virtual investment account. Separately: A-6.3 -> R-1 and R-4 -> R-2, R-3, R-5.
A-11 and A-7 decide what a pass may be called, not whether the workflow runs: until they are accepted every result is exploratory.

### Milestones

Engineering time is agent working days, estimated from the merge pace of PRs #468 to #480; owner waits and observation are apart.

| ID | Window 2027 | Scope and natural PRs | Needs | Engineering, confidence | External wait | Acceptance and validation | Usable afterwards |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| M0 Pilot observation | 01-02 to 01-09 | No code unless a run fails | Evidence above | 0; data from 01-02 medium | 7 days | 7 days of runs without `PILOT_FAILED`, `--verify` passes, days counted as seen in time | Daily virtual record; in the web page only after D3 |
| **M1 Daily use on the own computer** | 01-04 to 01-08 | (1) first-start check and fixes on Windows; (2) Overview on the existing summary page: pilot, data age, failed jobs, portfolio, running research, decisions waiting; TR and EN | D2 | 1 to 3 days, medium to low (never run on Windows) | Owner runs one command | One-command start, survives a restart, no manual database step, restore drill; unit, `tsc`, E2E | Real filings, prices, portfolio, history tests, one front page |
| M2 Campaigns on recorded prices (A-6.3) | 01-04 to 01-15 | (1) recorded datasets with marks and funding under the register; (2) luck test and locked check window; (3) terminal page and report; (4) acceptance | A-3 done | 2 to 4 days, medium | Compute hours | Same identity from command and page; used windows refused; holdout refused; exact checks agree; independent review | A real-data campaign started and watched in the terminal, exploratory |
| M3 Reliability (A-11, A-7) | 01-04 to 01-22 | (1) confirmation whose mean does not come from the selection time, new protocol and seeds; (2) acceptance run; (3) engine v3 gap fills; (4) declared maintenance tiers | Constraint 1 | 3 to 6 days, low to medium that A-11 passes | At least 23 core-hours per acceptance run | A-11 and A-7 rows; a failure stays recorded | Results that say what they may be called |
| M4 Virtual investment account | 01-11 to 01-22 | (1) account and contribution ledger (one migration); (2) add, reduce, exit, hold proposals with reason and "do nothing"; (3) benchmark with the same cash flows; (4) point-in-time backtest of the rule; (5) page | M1; amount and rule by 01-08 | 3 to 5 days, medium | - | Hand-computed ledger matches; later data change no earlier proposal; no order object | A virtual account that explains its proposals |
| M5 Autonomous research v1 | 01-18 to 01-29 | R-1 one memory of ideas; R-4 schedule and budget; candidate list, shadow admission, fading shown | M2; M3 for any non-exploratory label | 3 to 5 days, medium | - | Repeat ideas refused by trades; a run stops at budget with a complete report; unattended run equals a hand run | Research runs on the own computer and reports daily |
| M6 Virtual trading accounts and FTMO (A-8) | 02-01 to 02-12 | Separate research-follow and prop-simulation accounts, trade history, exposure and drawdown, pause and stop; joined phases with uncertainty | D6, daily limit; M3 | 3 to 6 days, medium to low | FTMO costs for crypto not readable: stated as unknown | Each limit blocks on a missing input; windows that share no prices counted | Accounts to watch; not paper trading |
| M7 Assistant and seven areas | 02-08 to 02-26 | (1) read-only tools over stored evidence; (2) question set and grounding tests; (3) assistant page; (4) navigation regrouped | M4, M5; budget and data consent | 4 to 6 days, medium to low | - | No figure without a source in the test set; no write or order tool | Questions in Turkish or English |
| M8 Learning and challengers (R-2, R-3, R-5) | 02-15 to 03-12 | One PR each, then calibration | M5 | 4 to 7 days, low to medium | Challengers need new days | Planted edge found with fewer tries at the same false-alarm level; way back tested | The loop proposes its next questions |
| M9 Pilot review and hosting | 03-08 to 03-10 | Review of operation only; export; hosting choice | February funding published | 0.5 day, high | Publisher | Every day accounted for, seen in time or later; no rule changed from the outcome | Decision on where it runs after 03-11 |

The frozen protocol is unchanged: warm-up to 2027-01-29, active 2027-01-30 to 2027-02-28, operational observation only, one judgement of the
tracking after 2029-01-27.

Against the provisional targets: early January holds for ingestion (from 01-02), not for seeing it in the hosted page without D3; mid-January
holds for campaigns, not for an accepted A-11; end of January holds for an exploratory workflow without R-2; February holds for accounts and
simulation, while paper trading does not (no admitted strategy) and the assistant may slip into March; the pilot review is 03-08, not end of February.

### The autonomous research loop

| Step | Mechanism | State |
| :--- | :--- | :--- |
| 1 Acquire and validate data | Archive and filing readers, gap and hash checks | Built for crypto, shares, filings |
| 2 Changing conditions | Declared volatility, trend and change-point filters as strategy conditions. The unfounded scales of `regime_engine_v2` are not used | M5, M8 |
| 3, 4 Hypotheses from components | Rule grammar, library, `auto_search_v1` mutation | Built |
| 5 Search | Exhaustive screen of small grids; seeded sampling for large ones | Built |
| 6 Screening and exact | Compiled kernel, then the exact engine on the leaders | Built |
| 7 Account for every try | Ledger and register | Built; one idea memory is R-1 |
| 8, 9 Costs, robustness, rejection | Doubled costs, walk-forward, neighbours, max-T, PBO, deflated Sharpe | Built; A-11 open; campaign luck test is M2 |
| 10 Prospective observation | `auto_follow_v1`: monthly, at most five, level 0.05/(k(k+1)) | Built, not yet run on new days |
| 11, 12 Fading, incumbent and challenger | `strategy_fade_v1`; R-5 | Partly; M8 |
| 13 Retire and learn | Recorded reasons guide the next mutations (R-2) | M8 |

No Bayesian optimization (the grids are cheap enough to evaluate completely) and no machine learning until it is a challenger to a simple rule
with every try counted. The process may change its ideas, never its gates, levels, windows or the rules of a running evaluation; a changed
method is a new version with a new protocol and new seeds.

### Compute

Four cores, invented prices. "Measured" is the run size named; every other cell is arithmetic and assumes the same speed and perfect scaling.

| Evaluations | Screen with statistics, 2,415 bars (26,509/s, measured at 9.92 million) | Campaign runner, about 7,000 bars (8,000/s, measured at 310,662) | Store | Exact engine, 2,415 bars (36/s a process, measured 2026-12-30) | Exact, 9,778 bars (8/s a process) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 million | 40 s | 2 min | 66 MB | 1.9 h | 8.6 h |
| 10 million | 6 min | 21 min | 0.7 GB | 19 h | 3.6 days |
| 100 million | 63 min | 3.5 h | 7 GB | 8 days | 36 days |
| 1 billion | 10.5 h | 34 h | 66 GB | 80 days | 1 year |

The exact engine checks leaders; it does not run a campaign. The exact speeds come from 8 test hypotheses in one process for 20 s each.
The library has 763,420 settings for one market and a campaign holds 48.9 million evaluations; more tries raise the bar luck sets.

### Accounts

| Account | Fed by | Fills | Label |
| :--- | :--- | :--- | :--- |
| Real holdings | The owner's recorded transactions | Already happened | Actual |
| Virtual investment | Contributions and owner-approved proposals | Next session open, never a price already seen | Simulation |
| Research follow | A fixed, unadmitted rule | Next bar | Forward observation |
| Prop simulation | A rule under a firm's dated limits | As research follow | Simulation |
| Paper | An admitted strategy only | Paper OMS | Paper |

Licensed share prices are read, never copied into an append-only ledger; a purge therefore removes the value history.

Before a strategy is paper traded: an owner-declared admission rule; gates 1 and P3; the open paper findings of section 3 (evidence freshness,
resume after a gap, kill-switch scopes and command, fees and contract size in order risk); D5 and a cost model (OR-6); a timely price source;
the durable paper chain wired. A later broker milestone adds: order states from intent to fill, cancel and rejection; idempotency keys against
duplicates; reconciliation with the broker as the record; recovery that sends nothing until reconciled; kill switch; separate approval.

### Assistant

Read-only tools over stored results, portfolio, register and job state. Every figure carries its source, time and label; without one the answer
is that data is insufficient. A new hypothesis becomes a draft declaration that the owner starts. Text from documents is data, never an
instruction. Before a model API is used the owner decides what may be sent, and Massive's terms are checked for sending prices to it.

### Infrastructure and cost

| Workload | Where | Cost |
| :--- | :--- | :--- |
| Data updates, portfolio evaluation, research, large campaigns, evidence | Own computer | No cloud cost; runs only while on |
| Pilot and daily observation | Cloud Run job, Scheduler, bucket | Inside free allowances apart from cents (README 13, an estimate) |
| Hosted terminal | Cloud Run, Neon Free (0.5 GB), read-only | Cents; unsuitable for campaign stores or large history |
| Backups | Database copy at each start (14 kept) and the evidence export, copied to a second device or drive | 0; a restore drill each quarter |
| Assistant | Model API | Assumed 900 questions a month of 20,000 tokens in and 1,500 out, list prices cached 2026-12-10: about 2.5 USD (`claude-haiku-5-5`) to 54 USD (`claude-sonnet-5-6`) |

After 2027-03-11 the trial's resources stop unless billing is upgraded. Choose by 2027-03-01: upgrade with a 5 EUR budget alert (alerts do not
cap spending), or move the daily job to the own computer and keep the bucket's copy.

### Parallel work

At most two feature PRs and one migration at a time; `api.py`, `operator_dashboard.py`, `styles.css` and the Turkish dictionary in one PR at a time.

| Lane | Milestones | Touches |
| :--- | :--- | :--- |
| Research | M2, M5, M8 | campaign, search and register modules (SQLite; no PostgreSQL migration) |
| Reliability | M3 | A-11 is independent; engine v3 must not change the files the tracking uses |
| Accounts | M4, M6 | migrations, API, web |
| Operation | M0, M1, M9 | scripts, deploy notes |

M7 waits for the read paths of M4 and M5.

### Owner decisions, by date

| By 2027 | Decision |
| :--- | :--- |
| 01-04 | D2: first start on the own computer. D3 (only to see the pilot in the hosted page): deploy, read-only volume and, at schema `0067`, a migration |
| 01-08 | Virtual account: amount, monthly contribution, universe, rule, benchmark, currency |
| 01-29 | D6 program and account size; D5 daily limit |
| 02-01 | Assistant budget and what may be sent to a model |
| 02-12 | Paper admission rule (minimum forward evidence); no default is set here |
| 03-01 | Hosting after the trial |
| When wanted | Import the private archive (A-1); a live price source; markets beyond BTC, ETH and SOL |

### Next milestone

**M1, daily use on the own computer.** It unblocks the investment pages and the account, starts the 30 days of level 1 and needs no new data
right. M2 may run beside it.

**M1, state on 2026-12-30.** Selected by the owner. In the code and tried in a Linux container with a real Docker database: one-command start,
restart with backup, `--restore-drill`, a second start refused before it touches the database, and the Overview on `/summary` (EN and TR). The
automatic search was replaced in that trial, so that no request went to a price provider. **Open:** the first start on the owner's Windows
computer; M1 is not accepted before it.

## 1. Where the product stands

**Stage: a strong research and evidence engine with a terminal in front of it that runs on real data only where the owner starts it.**
The code is about 141,000 lines of Python in 293 modules, 57 terminal pages and 80 migrations. The hosted terminal
serves a synthetic fixture and one real BTCUSDT day. No equity price, filing, macro series or strategy
result from a real source is available in it. The own terminal (`scripts/my_terminal.py`) reads real filings and share prices; its first start on the
owner's computer is still to come.

| Finding | Evidence |
| :--- | :--- |
| Data, not features, is the main blocker | Filings of 20 companies, two years of share prices and six years of BTC, ETH and SOL were read and work. They are not on the hosted terminal (D3) and not yet on the owner's computer (D2) |
| The hosted release is behind `main` | The owner's Cloud Shell output showed the hosted database at schema `0067`; the Lite application requires `0068` (`terminal_lite_v1`), so compatibility with the hosted database is not established. Head is `0080`; the hosted API is read-only, so portfolios, watch list, saved screens, journal and ideas cannot be used there. The release checklist is ready, nothing was executed (`docs/DEPLOYMENT_RUNBOOK.md`) |
| Much code has no user path | Counted again on 2026-12-26 from the import graph: 53 of 299 modules (about 26,700 lines) are reached neither by the API nor by a script, including attribution. The investment backtest has a script since then (A-9). The older count here was 23 modules |
| Execution and risk code had optimistic errors | Section 3 |
| No strategy is admitted | 981 ideas were tested on real BTC, ETH and SOL prices on 2026-12-24 and all rejected (P3-4). No opened holdout. One rejected rule is followed forward with virtual money from 2027-01-01 (P3-8). Nothing here may be called profitable |

### Module status

Status describes the whole target module, not whether some code exists.

| Module | Status | What works | What is missing |
| :--- | :--- | :--- | :--- |
| A Market data | PARTIALLY COMPLETE | Provenance, sealing, PIT storage, two clocks, quality checks; real SEC filings, share prices with splits and dividends (Massive), BTC, ETH and SOL with funding (Binance Vision) | FX and macro sources; daily prices on the owner's computer (D2) and on the hosted terminal (D3) |
| B Market intelligence | NOT STARTED (macro core and regime engine exist, fixtures only) | PIT macro store, regime engine | Overview, macro dashboard, calendars, breadth, sectors |
| C Investment research | PARTIALLY COMPLETE | Fundamentals workspace, ratio engine, real filings of 20 companies (local only), DCF and reverse DCF with typed assumptions, theses | Filings on the hosted system (D3), comparables, ownership filings |
| D Screener | PARTIALLY COMPLETE (V1 merged, PR #392) | Fundamentals filters, comparison, missing data never zero, saved watch list, saved screens | Price and technical filters, history |
| E Portfolio | PARTIALLY COMPLETE | Ledger with income, fees and splits, cost basis, P/L, money-weighted return, allocation, concentration, several currencies, rebalancing, stress test | Prices on the computer where the terminal is used; factor exposure |
| F Trading terminal | PARTIALLY COMPLETE | Candlestick chart with replay and drawn lines, up to four charts side by side, technical indicators, trade explorer, trade planner, trade journal, price alerts on recorded closes | Saved chart layouts; crypto prices that renew themselves |
| G Strategy lab | PARTIALLY COMPLETE | SDK with three families, versioned studies, robustness, comparison; strategies as data with 17 signals, a builder page that tests them on recorded prices, a log of saved tests with your decision, the same for strategies over several markets | Funding in the builder page; the real crypto prices in the terminal |
| H Backtesting | PARTIALLY COMPLETE | Vectorized and event engines, purged walk-forward, costs, CSCV/PBO, deflated Sharpe, trade ledger; exact rule engine with a compiled search kernel that must agree with it | Portfolio-level runs; a recorded funding history (the engine takes one since P3-6); historical universes |
| I Large-scale research | PARTIALLY COMPLETE | Discovery campaigns: 324 declared hypotheses, search-wide test against luck, locked check window, every rejection kept, resume after a stop; measured up to 9,924,460 variants | First campaigns on real data ran on 2026-12-24: everything rejected (P3-4). Open: campaigns in the terminal |
| J Risk | PARTIALLY COMPLETE | Pre-trade checks, kill switch, VaR and shortfall, stress, limits; liquidation price from typed numbers; how deep an account can fall at a typed risk per trade (`drawdown_odds_v1`, exact odds) | Portfolio risk page on real holdings |
| K Prop firm | PARTIALLY COMPLETE | Versioned rulebook, evaluator (offline); page that tries a saved strategy under typed rules; saved rules with versions; challenge odds page | A named firm (D6) |
| L Paper and execution | PARTIALLY COMPLETE; real execution DEFERRED | Paper OMS, incubation, reconciliation, idempotency, audit | An admitted strategy; forward data |
| M AI layer | DEFERRED | Retrieval and answer-evaluation contracts | Real documents first, then a model and a budget |
| N Opportunities | PARTIALLY COMPLETE | Review queue; idea log with evidence, counterargument, expiry and outcome; how often the owner was right | Real evidence and outcomes from price history (D2) |
| O Performance | PARTIALLY COMPLETE | Benchmark, attribution, rolling, calendar, drawdown analytics on backtests | The same analytics on the user's portfolio; paper against backtest |
| P Alerts and automation | PARTIALLY COMPLETE | Outbox, scheduler, inert rule plans, daily summary page with open problems and data age | Alerts on crypto (D3); messages outside the terminal |
| Q UI and UX | PARTIALLY COMPLETE, all pages redesigned (section 4) | One token set for both themes, nine areas instead of 29 loose pages, instrument search, plain-language Home, Learn, Settings, system status; English or Turkish (owner's request of 2026-12-25): a button in the top bar and in Settings, every element of every page goes through one dictionary (`web/i18n`), and a text without Turkish stays English, never hidden; 5076 of 5169 texts have Turkish, the rest are names, code and keys; what a person typed stays as written | Saved workspaces |
| R Infrastructure | PARTIALLY COMPLETE | CI (8 to 14 min), keyless deploy, supply-chain checks, restore drill | A release that matches `main`, scheduled backups, monitoring |

**Production-ready today:** no user-facing module. The parts that meet that bar as engineering are the audit
trail, migrations, authentication, evidence identities, and the build and supply-chain gates.

## 2. Principles that decide scope

1. Real data and daily use come before new analytics. A new engine needs a page and a source, or it waits.
2. Missing evidence is shown as missing. No default carries economic meaning.
3. One implementation per calculation. A new version replaces the old one in the same phase.
4. Free infrastructure and free data (`NO_PAID_MARKET_DATA_SUBSCRIPTIONS`) until the owner decides otherwise.
5. Research, paper and execution stay separate. Real execution is outside this plan.

## 3. P0: correctness and release blockers

| ID | Defect or gap | Acceptance | Status |
| :--- | :--- | :--- | :--- |
| P0-1 | **Portfolio risk approved what it could not measure.** An exposure no stress scenario covered counted as zero loss, two exposures in one instrument kept only the last, and a missing beta, duration, factor or group passed its limit | Each case blocks with a named reason; explicit zero still passes | DONE (PR #393) |
| P0-2a | **Event backtester was optimistic.** Three orders could take 30 % of an event under a 10 % cap, a buy limit at 100 filled at 110 after impact, and another instrument's quote could trigger a stop | Regression tests for each | DONE (PR #393) |
| P0-2b | Same engine: silent defaults (10 % participation, zero cost and latency), random order IDs, unquantized prices, impact computed per order, so splitting an order lowers it | Assumptions required; identical input gives identical hashes; split and single orders cost the same | DONE (PR #395) |
| P0-3 | Risk inputs with hidden defaults: 5 % VaR tail, numeric `RiskPolicy` defaults, `float` in the `/risk/portfolio` request. Portfolio construction hashes values before rounding to column scale and inserts without column lists | Policy states every value; stored value equals hashed value | DONE (PR #395) |
| P0-4 | Paper path does not consult the kill switch, and drawdown is only seen at the next fill | Active switch refuses new risk; limits evaluated on each proven bar | DONE (PR #395) |
| P0-5 | `investment_engine_v2` computes a 0 to 100 company quality score from weights with no recorded basis | Score removed; its four measured ratios stay | DONE (PR #395); analyses stored before keep their own score and hash |
| P0-6 | Hosted release cannot start from `main`; portfolio writes are refused there | V1 release checklist in `docs/DEPLOYMENT_RUNBOOK.md` passes, including restore drill and smoke test | OPEN, owner steps |

### Found while fixing P0, still open

None of these blocks P1. Each is fixed when its module is next changed, or before the use named here.

| Finding | Fix before |
| :--- | :--- |
| Paper rules the owner has not set: the 5-minute freshness limit for broker and input evidence, and whether new risk may resume after a gap in the bars of a held position (today it never does in that ledger) | Paper observation (P3) |
| The risk policy names data-provider and model-version kill switches that do not exist. An exchange or asset-class switch stops every order, because an order does not name either | Paper observation (P3) |
| Order risk values an order as quantity times price and leaves out fees. It refuses an instrument with a contract multiplier or a contract size other than 1 (`contract_multiplier_not_supported`) | Orders on futures or other contracts |
| Paper orders decided before this fix may have been approved while a switch was active: compare `risk_decisions` and `oms_events` times with `kill_switch_events` | Any use of old paper results |
| Investment analyses: no maximum age in the policy, no stored schema version for policies and candidates, threshold currency not stated. The first and last need a new policy and thesis schema, and the owner's value for the age | Company pages on real filings (P1-2) |
| The builder page tests single rule strategies and can save the result. A recorded backtest still cannot be started from the interface. The old forms worked only in the test fixture and sent no fee or spread, so they were removed (UX-D). `POST /research/backtests` now refuses a missing cost or walk-forward gap; `CostModel` and `WalkForwardProtocol` in `research.py` keep their zero defaults for direct callers. | Starting research from the interface |
| Home, Operations, Risk, Construction and System status now read the paper emergency stop from `kill_switch_events`. No command or page switches it: only Python code that calls `PostgresKillSwitchRegistry` can. A command changes a safety control, so it needs owner approval | Paper observation (P3) |
| About 210 positional INSERTs remain in 28 test files | When the table gains a column |

## 4. Phases

Size is counted in pull requests, because that is what the history measures: 50 commits reached `main` between
2026-12-10 and 2026-12-21, about four a day with parallel sessions. The ranges assume two to four merged PRs a
day and exclude every wait for the owner, a provider or an observation window. They are ranges, not dates.

| Phase | Outcome | Size | Working time | Depends on |
| :--- | :--- | :--- | :--- | :--- |
| P0 | Numbers and limits can be trusted; hosted equals `main` | 6 to 9 PRs | 2 to 5 days | Owner steps for P0-6 |
| P1 | **First terminal worth opening every day** | 14 to 20 PRs | 4 to 10 days | P0-6, D1 to D3 |
| P2 | **Advanced investing and trading terminal** | 22 to 32 PRs | 6 to 16 days | P1, D5, D6 |
| P3 | Research that can admit or reject a strategy | 15 to 24 PRs | 4 to 12 days, then observation | P0-2b, D4 |
| P4 | Scale and automation | Sized after P3 measurements | Not estimated | P3 results, a budget |

Added up, P1 is reachable 6 to 15 working days after the owner decisions, and P2 12 to 31. The largest risk to
both is not engineering: it is whether an equity price source has acceptable terms.

### P1: daily terminal

| ID | Slice | Acceptance |
| :--- | :--- | :--- |
| P1-1 | Screener V1, its navigation entry and a saved watch list | DONE. Watch list survives a new browser (`personal_watchlist_v1`, migration `0071`). Stars of an earlier browser can be saved with one click |
| P1-2 | SEC filings for a bounded company list | DONE locally (`sec_fundamentals_refresh_v1`, `scripts/sec_fundamentals.py`): 20 companies, 555 filings since 2020; a replay from the archived responses gives the same rows. The hosted database waits for D3: these filings take about 65 MB of its 0.5 GB |
| P1-2b | More line items from real filings | DONE (`us-gaap-concept-map-v2`): of the 20 companies, a gross margin is now missing for 5 instead of 12, interest coverage for 4 instead of 17, free cash flow for 2 instead of 5. Figures calculated from other reported lines are marked. ROIC stays missing for 19: most filers do not state short-term borrowings, and a missing line is not read as zero |
| P1-3 | End-of-day equity and ETF prices | Reader, store and purge DONE offline (`massive_eod_v1`, `scripts/share_prices.py`, sessions in `nyse_calendar_v1`): terms recorded; licensed purge tested; splits handled; a missing session is shown, never filled; the security behind a symbol is checked against its SEC number. First real answers read on 2026-12-24: 20 companies and one fund, 501 sessions each, none missing, one split and all dividends. The terminal reads the store itself (`TRADE_PLATFORM_SHARE_PRICE_STORE`), so a purge in one place removes every price and no table is needed. Own terminal DONE (`scripts/my_terminal.py`, `own_terminal_v1`): one command starts database, API and site, reads filings and prices by itself, continues an interrupted fetch, follows added shares and funds, and saves the database before each start. The company page charts the recorded days of a share or fund, with splits converted (`share_price_chart_v1`); Home and the watch list show the newest close and moves of every recorded share (`share_price_board_v1`). Open: the same store for the hosted terminal (D3) |
| P1-4 | Portfolio income and corporate actions: dividend, interest, fee, split | DONE. Hand-computed ledgers reconcile to the last decimal (`tests/test_personal_portfolio_income_v1.py`, migration `0072`). Tax withheld is not modelled: a dividend is the amount credited |
| P1-5 | Portfolio returns: money-weighted first, time-weighted once dated valuations exist | Money-weighted DONE (`personal_portfolio_return_v1`): matches an independent calculation, refuses when no solution is proven to be the only one. Time-weighted DONE offline with P2-1 |
| P1-6 | Multi-currency portfolios | DONE. Each portfolio keeps one currency, so cost and profit are never converted; the page All portfolios adds up their values (`personal_portfolio_combined_v1`, migration `0073`). Each rate is typed with a source and date; a missing rate or price blocks the total. Profit in the common currency is not shown: it needs the rate of every deposit day |
| P1-7 | Technical indicators on the chart: SMA, EMA, RSI, MACD, ATR, Bollinger, session VWAP | DONE. Computed on the server; warm-up shown as unavailable; parity with an independent exact calculation |
| P1-8 | Trade planner: position size, stop, target, reward to risk, cost | DONE. Pure calculation, no order object, every input supplied by the user |
| P1-9 | In-app alerts and a daily summary: price, data age, failed jobs. The daily summary with stops, incidents, jobs, data checks, alerts and data age is built. Price alerts on the recorded closes of shares and funds are built (`personal_price_alerts_v1`, migration `0080`): only the level is stored, every check reads the closes again. Open: alerts on crypto wait for D3 | Each alert names its evidence; no duplicates after restart |
| P1-10 | Fewer pages and instrument search. Search and the new areas are in UX-A; merging pages continues in UX-B to UX-E | Any instrument in two actions; pages without real data leave the main navigation |

#### Redesign of the user interface (owner-directed 2026-12-22)

Runs inside P1. It replaces the earlier UX-1 to UX-4 split. Each row is one PR that leaves every page usable.

| ID | Slice | Contains | Status |
| :--- | :--- | :--- | :--- |
| UX-A | Foundation and structure | Tokens for both themes, type, shared components, sidebar with nine areas, tabs, palette with instrument search, Home, Learn, Settings, Sign in, System status | DONE (PR #397) |
| UX-B | Research pages | Screener, instruments, fundamentals, news, theses, portfolio reviews (own page) and review queue. The chart page came with UX-C | DONE (PR #399) |
| UX-C | Portfolio pages | Portfolios with prices entered in place, own watch list page, trade planner (PR #396); the chart page with one control row and one list of series | DONE (PR #401) |
| UX-D | Strategy pages, four parts | Part 1: strategies with their recorded rules, scorecards, signals, regimes, campaigns, backtests, paper, risk, construction (PR #402). Part 2: strategy lab with one study in four parts (overview, variants, settings, cost limit), PR #404. Part 3: candidate review in five parts (next steps, compare, candidates, paper, commands), with a real command form in place of raw JSON (PR #405). Part 4: the trade list, one trade and the results over time, with charts drawn one way (PR #407) | DONE |
| UX-E | Data and system pages | Sources, recordings, quality, coverage, features; one status page, operations and audit log. The old style layer is deleted: one stylesheet remains | DONE (PR #409) |

Rules for every slice: a reader without finance training can tell what the page answers; internal codes and
hashes stay available but are not the first thing shown; meaning never depends on colour alone; a value the
platform does not have is shown as missing. Accepted when the browser suites pass and a sweep of the changed
pages finds no WCAG A or AA violation in either theme and no sideways page scroll at 390, 768 and 1280 pixels.

**Gate P1:** for ten consecutive trading days the owner can review holdings, screen companies, read a company
page and check a chart on real data, with no manual database step, and a restore drill passes.

### P2: advanced investing and trading

Started before the P1 gate, because it needs neither an owner decision nor a price source: a valuation calculator
(`valuation_calculator_v1`, page Valuation). It covers DCF, up to five scenarios and the growth a price assumes. Every
assumption is typed by the owner. A company page hands over the free cash flow and the diluted share count of its latest
annual report (`us-gaap-concept-map-v3`). Comparables wait for prices (D2).

Valuation with owner-declared assumptions (DCF, reverse DCF, scenarios, comparables); opportunity cards with
storage, page and outcome tracking (done for typed ideas); prop firm center on the existing rulebook, with challenge odds (done);
portfolio risk on real holdings (correlation, factor exposure); macro dashboard from vintage data; economic and
earnings calendars where a free source exists; Form 4 and 13F evidence.

Done: rebalancing and contribution planning (`personal_portfolio_rebalance_v1`, page Rebalance). The owner types every
target; the plan uses the recorded holdings and typed prices, is not stored and is not an order. The owner also types
the trading cost in percent and marks the instruments that trade in whole units only; fixed fees and taxes are not included.

Done: a stress test of one portfolio (`personal_portfolio_stress_v1`, page Stress test). The owner types the price change
of every holding; the page shows the loss or gain, what each holding adds to it and the rise that would bring it back.
Changes taken from price history, correlation and factor exposure wait for prices (D2).

Done: trade journal and statistics (`personal_trade_journal_v1`, migration `0074`, page Trade journal). The owner types
trades made elsewhere. A correction is a new version, and a plan changed or a trade entered afterwards is marked.
Figures are per currency; the win rate comes with its 95 % range, because few trades prove little. One entry and one
exit price per trade; no link to the instrument master or a broker file yet. A calculated plan of the trade planner
opens the journal form filled in; the owner corrects it to the real fill and saves.

Done: saved screens (`personal_saved_screens_v1`, migration `0075`, Screener). The owner names a set of screener
conditions and opens it again with the latest figures. Only the conditions are kept, never the results.

Done: chart replay (page Charts). It hides the candles after a chosen one and reveals them one by one, by hand or at a
chosen speed; indicators and volume stop at the same candle. It only shows recorded candles and records no practice trade.

Done: price lines and trend lines on the chart. They belong to one price series, appear on each of its timeframes and
are kept in this browser only. They are drawn, never used in a calculation; a replay hides a trend line until its later end.

Done: charts side by side (page Side by side, next to Charts). Up to four charts for several candle lengths or
instruments; the address keeps the choice. A drawn line appears on every chart of its series.

Done: liquidation price (`liquidation_price_v1`, page Liquidation price next to the trade planner). The owner types the
position, the margin and the venue's rates; the page shows the price at which the venue would close it, and whether a stop
comes first. One position at a time; no venue's margin table is stored, and funding is not included.

Done: challenge odds (`challenge_odds_v1`, page Challenge odds next to the trade planner). The owner types the rules of a
challenge and the own results; the page shows how often the target comes before a loss limit, calculated exactly and not
simulated. It covers fixed and trailing loss limits and a daily limit on closed trades. No firm's rules are stored;
that waits for D6.

Done: idea log (`personal_idea_log_v1`, migration `0076`, page Ideas next to Theses). The owner types what they expect,
the evidence, the counterargument, what would prove it wrong and a last day; the outcome is added later. The page shows
how often the owner was right with its 95 % range, the average change, the result against a typed comparison, and ideas
never traded. Ideas without an outcome after their last day are counted, and later changes are marked. The research
modules `opportunity_card_v1` and `opportunity_review_v1` stay separate; outcomes taken from price history wait for D2.
The journal and this log share one version store (`personal_revision_log_v1`).

**Gate P2:** every opportunity shows its evidence, risks, invalidation and expiry, and past ones can be
audited, including those that failed. A prop firm profile cites its source document and date.

What remains of P2, each row one or more PRs:

| ID | Objective | Exists / missing | Needs | Accepted when | Risk | Size |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| P2-1 | Portfolio value and returns on real prices | Ledger, both returns, value at every close and of each holding at the last one, deepest fall, funds over the same days (`personal_portfolio_history_v1`, "How it went" on the portfolio page). The overview, the total of all portfolios, rebalancing and the stress test use the newest recorded close too, unless the owner typed a price for the same or a later day. DONE; checked on real prices on 2026-12-24 against a separate calculation / prices on the owner's computer, renewed daily | P1-3 (D2) | Matches a hand-computed ledger with a split and a deposit on the same day: met. A missing price leaves the day empty; a split that only one side knows is refused by name. Recorded prices are read and never copied into the append-only ledger, because the licence asks for their deletion | Medium | 1 PR done |
| P2-2 | Correlation, factor exposure and contribution to risk | Contribution to risk, worst day and the closest pair (`risk_contribution_v1`, `personal_portfolio_risk_v1`, "What drives the ups and downs" on the portfolio page). DONE; checked on real prices on 2026-12-24 / factor source | P2-1; a factor source (none chosen) | Contributions add up to the total: met. No figure without a price of every holding on the last day; days with a gap are left out and counted | High: numbers steer money | 1 PR done, 1 to 2 for factors |
| P2-3 | Investment opportunities ranked by evidence | Idea log, screener, valuation. **First part DONE 2026-12-25** (`investment_opportunities_v1`, page Screener > Opportunities): every company under the same seven questions, compared with the middle company; what speaks for and against it with dates, what would weaken that, and the day the card expires. The order is the number for minus the number against and needs five answers. Tried on real reports and prices of 21 companies: 19 got a place. It was never tested against later returns / value range on the card, comparison inside an industry, the owner's open ideas on the card | P1-3; hosted filings (D3) | Each card shows evidence with date, counterargument, what would refute it, expiry; the ranking rule is written on the page | High | 3 to 4 |
| P2-4 | Themes: which companies a trend reaches, and who already priced it in | Theses / exposure from filings text, supply links | P1-2; more filings | Every link cites the sentence and filing it comes from; none is inferred silently | Medium | 3 to 4 |
| P2-5 | Investment backtests: rules on fundamentals and prices | PIT filings. Engine DONE offline: shares on the sessions of their exchange with splits, dividends and the end of a listing (`session_bars_v1`), rules on annual reports and prices with a luck test (`investment_backtest_v1`). First real trial 2026-12-27, rejected (A-9) / page, delisted companies | P1-3; a source of delisted companies (none chosen) | A result without delisted companies is labelled as too good; filing dates, never period ends, decide what was known | High | 3 to 4 |
| P2-6 | Portfolio decisions: what to add, reduce or leave | Rebalancing with typed targets / proposals within limits | P2-2, D5 | skfolio behind an adapter; proposal, its reason and "do nothing" side by side; estimates shown with their error | High | 2 to 3 |
| P2-7 | Macro dashboard and calendars | PIT macro store / sources, page | Terms of BLS, BEA, ECB | First releases kept apart from revised values | Low | 2 to 3 |
| P2-8 | Prop firm rules with versions, sources and simulation | Rulebook and evaluator offline, challenge odds. Simulation DONE offline (`prop_firm_simulation_v1`): a strategy from every possible first day, looked at when candles close and at their worst point. Page "Evaluation rules" DONE for saved tests on one market or on several (`prop_firm_test_v1`). Storage of rules with every version DONE (`prop_firm_rulebook_log_v1`, migration `0079`); the published rules of FTMO fill in the page, best-day rule included (2026-12-24) / news and weekend windows | The size and program of the account (D6) | Two versions of a rule stay distinguishable; a profile cites document and date | Medium | 2 to 3 |

### P3: quantitative research

Objective: find out which rules survive costs, luck and unseen time, and say so when none does.

| ID | Slice | State | Needs | Accepted when | Risk | Size |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| P3-1 | Strategies as data: 17 signals, conditions, exits, sizing, parameter ranges (`rule_strategy_v1`), exact engine and compiled kernel | DONE | None | Kernel and exact engine agree on random strategies; changing later bars never changes earlier trades | High | Done |
| P3-2 | Discovery campaigns: `alpha_discovery_v1`, `search_statistics_v1`, `scripts/alpha_discovery.py` | DONE; used on real prices in P3-4 | None | Measured false-alarm rate at or below the declared one (0 of 60 markets without an edge at a declared 10 %); a stopped campaign ends with the same report | High | Done |
| P3-3 | Strategy builder page | DONE | None | A beginner sees costs, the check part and buy-and-hold next to every result | Medium | Done |
| P3-4 | First campaign on real BTC/ETH/SOL prices | Prices and funding read (`binance_vision_um_history_v1`, `scripts/binance_history.py`): BTC and ETH from 2020-01, SOL from 2020-09, to 2026-07, no hour and no payment price missing; `alpha_discovery.py run --binance-root` uses them. First campaigns, five fixed rules and four rules with 1 % risk DONE: declared, run, everything rejected, see below | None | Declared before the first result; a documented rejection passes | High | 2 to 3 PRs |
| P3-5a | Saved tests (`strategy_log_v1`, migration `0077`): what was tried, why it was rejected, what to ask next; the builder stops at rules that were rejected before; each check states how often its prices were used | DONE | None | A rejected idea is found before it is tried again, also inside a range of values | Medium | Done |
| P3-5b | Search reports in the terminal (`strategy_searches_v1`, migration `0078`): candidates, rejections with reasons, used prices; a report is added as a file and checked for completeness, not for truth | DONE | None | Opening a search needs no script; two searches that did not count each other are named | Medium | Done |
| P3-6 | Funding as a dated series in the engine | Engine DONE (`funding_series_v1`): the exact engine, the search kernel, buy and hold and the campaigns (`--funding FILE`) charge each payment at its own time and price; a missing payment is refused, and where a bar leaves it open whether a position still existed, only a cost counts. The archive of BTC, ETH and SOL payments is read since 2026-12-24; one SOL payment (2022-11-10) names an interval that contradicts its time and is counted / strategies over several markets, funding in the builder page | None | Paid and received funding match the venue's published rate and time | High | 1 |
| P3-7 | Rules over several markets: rotation, relative strength, pairs | DONE. Engine (`multi_market_engine_v1`): one account, listing times, missing bars, long and short, equal parts as the simple alternative. Luck test (`multi_market_luck_v1`): a rotation with exchanged scores and from other rebalance days, a pair on the same moves in another order. Page "Several markets" (`multi_market_builder_v1`): rotation or pair on 2 to 12 recorded markets. A test is saved in the same log as the others (`strategy_log_v1`); their luck is stated for all saved tries together | Several real markets for a result | One account, shared capital, no market used before it was listed | High | 2 |
| P3-8 | Watching a strategy fade: results since its test against the range expected from it | DONE for trades in the journal: "Is it still working?" on a saved test (`strategy_watch_v1`) with a rule that follows from the test alone (`strategy_fade_v1`). Measured false alarms 2.3 to 6.2 %, up to 15.7 % when good and bad times come in long phases; with few trades it rarely notices the loss of a small edge. Forward tracking BUILT (`forward_tracking_v1`, page "Forward tracking"): the rejected rule `momentum-28-both`, unchanged, on BTC, ETH and SOL with virtual money; see below / results from 2027-01-30 on | Trades written down; paper observation for the rest | An alarm rule fixed beforehand, with its measured false-alarm rate | Medium | 1 to 2 |
| P3-9 | Order-flow and order-book signals | Refused by name today | Recorded trades and depth, a deployed recorder (D3) | Never derived from candles | Medium | 3 to 5 |

**First campaigns, declared 2026-12-24 before any result (P3-4).** One each for BTC, ETH and SOL perpetuals on 4-hour bars,
with every published funding payment. 324 hypotheses with up to 2,000 variants each. Search until 2024-08-22 (SOL
2024-11-07); from there to 2026-07-31 only survivors are looked at, once. Costs per side: maker fee 0.02 % and 0.02 %
slippage, the latter an assumption for orders that fill late or not at all; a result must also stay positive at twice that,
0.08 %, which is the taker fee with 0.03 % on top. Gates: 10 % chance of a false find over all three markets together
(3.3 % each, halved for a first campaign), 50 trades, overfitting at most 30 %, 60 % of the neighbouring settings better than the market.
Seed 1, 999 draws. Identities: BTC `6dbe9822e30e711f37d12a15cc3d0a32c70488edfcb6121177545f8381f1c32d`, ETH
`b2cd7318a829e64b261a87cd89dfd84b2a499aff4d36cddaccd81b35eaafc977`, SOL
`b9dbe950effe6b3a52882ef5c3f418a807c7077979cdb3e789541cda03386c7a`. Any rejection is a result and is written here.

**Result, 2026-12-24: all 972 hypotheses rejected, no candidate.** The declaration above was pushed as commit `31d0b7d` before the run.

"Chance of luck" in this and the next tables is the p-value of the test: how often the best of the search looks at least this good
without any edge. It is not the probability that the rule is luck.

| Market | Variants tried | Best chance of being luck (needed: 1.65 %) | Outcome | Report |
| :--- | :--- | :--- | :--- | :--- |
| BTC | 407,856 | 19.7 % | 324 not better than luck | `5df5d0ba28a22562` |
| ETH | 407,856 | 20.5 % | 324 not better than luck | `68088719c5787109` |
| SOL | 407,856 | 0.8 % | 323 not better than luck; one falling-trend rule passed that test and failed the overfitting gate (41 % against 30 %) | `bcacaa00e68a2e0b` |

Many of them show large profits on paper in the search years; that is what the best of 400,000 attempts looks like without an edge. The last
two years were not opened by it. A wide search needs a very strong effect to pass, so this does not show that no
edge exists. The gates stay as they are.

**Second attempt, declared 2026-12-24 before any result (P3-4): five fixed rules, three markets together**
(`fixed_rule_trial_v1`, `alpha_discovery.py trial`). Daily bars with published funding, one setting for each rule, nothing is
searched: 28-day momentum (long; long and short), price above its 70-day average (long), breakout of 20 days with exit at 10 (long),
breakout of 55 days with exit at 20 (long and short). They are simple readings of Liu and Tsyvinski (2021), Detzel and others (2021)
and Zarattini, Pagani and Barbon (2025), not copies. The owner chose to stay with three coins (2026-12-24).
First window 2020-12-01 to 2024-08-22; second window 2024-11-08 to 2026-07-31, opened once and only for rules that pass the first.
Costs as above, 0.04 % a side, and positive at twice that. 50 trades together. The first window was used before, so its level is
1.67 %; the second was declared as never used, 5 % (corrected below). Seed 1, 9,999 draws. Identity `90bc7d53b50cb2ce27e2bd0e9e88399bc96caed43926d773431fd840d252999a`.
Known beforehand: the first window is a gate and not evidence, because the results of the first campaigns on it had been seen.
On 160 invented sets of markets without an edge, 1 passed the first gate and none both. With a weak planted edge 1 of 40 passed both,
so a rejection says little about weak effects.

**Result, 2026-12-24: no candidate.** The declaration was pushed as commit `883b2a4` before the run. Report `b1ddaf1777e448a9`.

| Rule | First window: chance of luck (needed 1.67 %) | Second window: chance of luck (needed 5 %) | Outcome |
| :--- | :--- | :--- | :--- |
| Momentum 28 days, long and short | 1.1 % | 18.1 %; +43 % after costs, holding lost 44 % | Rejected: too weak to tell from luck |
| Momentum 28 days, long | 14.7 % | not looked at | Rejected |
| Above the 70-day average, long | 41.9 % | not looked at | Rejected |
| Breakout 20/10, long | 27.0 % | not looked at | Rejected |
| Breakout 55/20, long and short | 15.5 % | not looked at | Rejected |

In the second window the momentum rule earned in ETH (+137 %) and BTC (+21 %) and lost in SOL (-29 %). The whole account fell by
31.5 % at its deepest, counted from daily closes. Corrected 2026-12-26: this text said "up to 55 %", which is the fall of the SOL third
alone (BTC third 41.7 %, ETH third 37.7 %). In the first window the whole account fell by 68.6 %. A separate calculation gave the same trades and nearly the same numbers (18.1 % against 16.9 %). It is a rejection by the
declared rule. The only honest way on for it is prices that nobody has seen: observing it on paper from now on, unchanged.
**The second window is now used for all three coins**: a new idea tested there gets a stricter level, and no search may use it.
Correction of 2026-12-26: it was not unused. Nine recorded studies on Bybit prices (90 candidates, `DEVELOPMENT_COST_FRAGILITY.md`) had
used 2025-08-20 to 2026-08-18 for ETH and SOL and 2025-11-28 to 2026-08-18 for BTC, 55 % and 39 % of it. The right level was 1.67 %, and
the next use gets 0.83 %. No verdict changes: 18.1 % fails both.
The report was made again after a fix: the buy-and-hold comparison lived on after funding had used up its account. No rule was affected.

**Third attempt, declared 2026-12-24 before any result (P3-4): four rules with a stop and the owner's risk, for FTMO**
(`risk_sized_rules_v1`, `alpha_discovery.py trial --risk-percent 1`). Hourly bars with published funding. BTC, ETH and SOL have a third
of the account each. Every trade has a stop 8 % away and loses 1 % of the account there, before gaps and costs; a day passes after an
exit. Rules: 28-day momentum, breakout 20/10, breakout 55/20, and a setback of three days (5 %) within a ten-week trend, all long and
short. The last one is an idea without a published source. Costs: 0.05 % fee and 0.02 % slippage a side, because a stop is not a maker
order; positive at twice that. FTMO's own commission, spread and swap for crypto are not known. Windows, seed, draws and 50 trades as in
the second attempt. Both windows have been used, so the levels are stricter: 0.83 % and 1.67 %.
Identity `dfca53174ac302cc6b4fb0f232543675c13791f6cf8c72e71ab7e261f26f5144`.
Known beforehand: momentum and the breakouts are the ideas of the second attempt, whose results had been seen. These levels find
only a strong effect; a rejection is likely even if a weak one exists. Next to the verdict, `alpha_discovery.py evaluate` follows the
same rules through the programs of FTMO from every fifth day of the first window, 120 days each. That is a description, not evidence.
The second window is not used for it unless a rule passes.

**Result, 2026-12-24: no candidate.** The declaration was pushed as commit `361cadf` before the run. Report `3ffada6223c95afe`. The
second window stayed closed, so its next use has the level 0.83 % (see the correction above).

| Rule | Chance of luck (needed 0.83 %) | After costs, first window | 2-Step first phase: target / limit broken / open | 1-Step: target / limit broken / open |
| :--- | :--- | :--- | :--- | :--- |
| Momentum 28 days | 3.7 % | +412 % | 29 / 19 / 52 % | 6 / 28 / 65 % |
| Breakout 55/20 | 7.1 % | +255 % | 8 / 3 / 89 % | 4 / 12 / 84 % |
| Breakout 20/10 | 16.3 % | +134 % | 22 / 15 / 64 % | 6 / 25 / 70 % |
| Setback in a trend | 99.6 % | -28 % | 0 / 5 / 95 % | 0 / 35 / 65 % |

The programs were followed from 248 first days, 120 days each, looked at when candles close; only 11 such windows share no prices, so
the shares are rough. **The 2-Step column is the first phase only and no chance to pass**: with both phases one after the other, 120 days
each, the momentum rule passed from 37 of 246 days (15 %). Its 29 % is about 3 of 11 separate windows, a 95 % range of 6 to 61 %.
Corrected on 2026-12-26: a day on which a position was only closed no longer counts as a trading day (breakout 55/20 from 22 to 19
of 248, breakout 20/10 from 58 to 54). The gains are mostly those of SOL in one strong market and are no forecast. What they show about the rules of FTMO:

- **Three coins at 1 % each lose about 3 % when all three stops are hit on one day.** That is the whole daily limit of the 1-Step and of
  the new Swing. Costs then decide: moving the first re-entry by one hour and leaving out funding changed the broken daily limits of
  the momentum rule from 26 to 6 of 248. The 5 % limit of the 2-Step Standard was never broken.
- The best-day rule makes the 1-Step hard for rules that earn on few days: 16 instead of 72 targets for momentum. The limit that follows
  the balance adds to it.
- An evaluation without a time limit leaves slow rules open for months.

The numbers of the momentum rule were calculated again without the engine and the simulation: identical in all five programs.

Validation of every row: unit tests, a check against an independent calculation, a test that later data cannot change
earlier results, and an independent review of the money and time logic before merge.

**Gate P3:** one candidate is admitted or rejected by rules fixed beforehand. A documented rejection passes.

### P4: scale and automation

| ID | Objective | Starts when | Accepted when |
| :--- | :--- | :--- | :--- |
| P4-1 | **Automatic strategy search** (owner-directed 2026-12-24): the own terminal builds new ideas from the parts of the library, searches them, judges them, moves a survivor to virtual tracking and shows a list of the best, without a person starting each step. **First part DONE 2026-12-24** (`auto_search_v1`, `scripts/auto_search.py`, page Strategy lab > Automatic search): it makes, tests, judges and ranks by itself for ten minutes in each half hour while the own terminal runs. It reads only the time that was searched before (2020-12-01 to 2024-08-22), so it adds no use to 2024-11 to 2026-07, which was used before (P3-4). Every setting of every round counts in the chance of luck. On 144 invented sets without an edge it raised a false alarm in 1.4 % at a level of 5 %; with a strong edge it spoke up in 16 of 16. **Second part DONE 2026-12-25** (`auto_follow_v1`): from 2027-01-01 it fixes one strategy each month, the best of its list whose past account never fell by 10 % or more (the owner's limit), and follows it on new days with virtual money. It ends at a fall of 10 %, or is judged once after two years at the level 0.05/(k(k+1)) for the k-th one; at most five at a time. **Third part DONE 2026-12-25:** the search also builds from the funding paid so far (`with_funding_v1`, three parts) and from the hour of the day; a rule that reads funding is followed only as far as funding is published. After 28 rounds on real prices (448 strategies, 43,008 settings) the smallest p-value was 0.60: without any edge, the best of a search this large looks at least this good in 60 of 100 cases. Nothing proven. **That p-value is too small** (measured 2026-12-26): half of the ideas change one of the best so far, which the test does not model. On 221 invented sets without an edge or costs, searches of 368 strategies went to 5 % or less in 8.6 % (95 % range 5.3 to 13.1), and to 20 % or less in 38 %. No script for the older count of 144 sets was found, so it is no calibration. **Corrected 2026-12-26:** it said "everything tried" as soon as its random draws found nothing new, while 16 to 93 combinations were left in tests; it now goes through all of them. The state of the last run is shown, and tries under other terms, which the p-value does not count, are named | P3-4 done. First on the owner's computer, so it does not wait for D3 | A run nobody watched has the same report as one started by hand. Every try is counted, and used time never becomes evidence. The search cannot change its gates, open the holdout or send an order |
| P4-2 | Research assistant that reads the ledger and proposes hypotheses | A model budget | It only writes proposals. Text from documents is data, never an instruction. It cannot open a window, change a gate or start a trade |
| P4-3 | More machines | A declared campaign takes longer than a night on one | Same report from one machine and from many |
| P4-4 | Monitoring, scheduled backups, high availability | Hosted release in daily use | Restore drill and alarm drill pass |

### Open after the audit of 2026-12-26

In this order; a row starts when the rows it needs are done. "Changes the past" says whether a published result could turn out different.

| ID | Gap found | Changes the past | Needs | Accepted when |
| :--- | :--- | :--- | :--- | :--- |
| A-1 | Research results lived only in temporary cloud folders. The own terminal saves the files of its searches and tracking at each start; reports of campaigns run elsewhere are not kept. The owner holds a private archive with checksums of campaigns A to D since 2026-12-26 and of the first investment trial | No | D2 | Reports, trades and ledgers of a campaign can be brought into the own terminal and are restored in a drill. **DONE 2026-12-27 for the mechanism; the owner's archive is not yet brought in** (`research_evidence_v1`, `scripts/research_evidence.py`): a vault of content-addressed objects and checked bundles keeps every checked report (campaigns, trials, automatic search, tracking, investment trial, register exports) and every store (search, ledger, register), each with its provenance (ORIGINAL, REGENERATED, AGGREGATED, SYNTHETIC_TEST) and the evidence known to be elsewhere as PREVIOUSLY_UNAVAILABLE; prices and provider files are never kept. Export and import move one zip; import checks every byte and field and the content of every object, twice changes nothing, and a damaged or hand-made file adds nothing; restore never replaces a file and never leaves its folder. The own terminal fills the vault at each start. Drill in the tests on representative files made by the engines: the working folders and the vault deleted, the exported file alone restores every file and a working ledger and register. Campaigns A to D and the first investment trial stay PREVIOUSLY_UNAVAILABLE until the owner runs `collect` on the private archive |
| A-3 | No common register of used price windows: each ledger file counts for itself, and the automatic search, the studies on Bybit prices and the campaigns do not see each other | The level of the second attempt was wrong (5 % instead of 1.67 %); its verdict stays | - | One register for each market and period; a new use gets its level from it; an unknown past is refused, not taken as unused. **DONE 2026-12-27** (`research_registry_v1`): one SQLite register (`~/.trade_platform/research-registry.sqlite` or `TRADE_PLATFORM_RESEARCH_REGISTRY`) holds every use by experiment identity, economic instrument (Binance and Bybit names of one perpetual are one), half-open UTC period and purpose (acquired, inspected, searched, evaluated, confirmed, tracked), with counted evaluations. Partial overlaps count and are measured; searched time confirms nothing; time before the register began is `UNKNOWN` unless attested; the crypto holdout is `RESERVED` and refused. Campaign ledgers and fixed-rule trials count against it (`--registry`), a validation on unknown or searched time is refused where it is recorded, and a ledger copies its earlier openings in; the automatic search records its search and confirmation (A-11). The forward tracking, the strategies the automatic search follows, the Strategy Lab Bybit studies, the investment trial and every Binance download now record their uses before they read prices (`research_registry_uses_v1`, 2026-12-27): tracking as TRACKED, studies as SEARCHED over their whole bound window, the trial as EVALUATED over its days on every share and the fund (independent, so a rerun on documented days is refused), downloads as ACQUIRED. A judgement of the forward tracking or of a followed strategy shows nothing without its records. The earlier history stays as documented lower bounds (P2-5, P3-4, P4-1, the Bybit studies, Phase 1B). Writers at the same time lose nothing, a killed write leaves nothing, a conflicting record is refused and kept for a person, every register keeps the holdout, imported rows are checked again, and an export restores every use once; a merge keeps the later time from which a register knew every use. With the documented history the first BTCUSDT minutes of 2026-08 are refused for a validation: earlier studies looked at them |
| A-4 | The plan identity of the automatic search holds version words, not the parts themselves: a changed part list keeps its identity | No: the run was repeated from its recorded code | - | A changed part, rule or engine changes the identity in a test. **DONE 2026-12-27** (`auto-search-plan-v2`): the identity holds the hash of every strategy every combination of parts makes (20,526 of 37,800 with funding), and what fixed probes give for drawing, sampling, the exact engine, the kernel and the test; tests change a range, the stops, the pause, the fee charged by the engine or the kernel, the score and the drawing, and each makes another identity; equal terms in another order or `1.0` for `1` make the same. A file of another plan is refused, not resumed. Files of the first plans stay and are listed as `INCOMPLETE_V1` with their tries. Campaigns, trials and the investment trial already held the full rule documents and data hashes; their engines are still named by version words |
| A-11 | **Open defect, not solved by naming it.** The p-value of the automatic search is too small, because the search learns from its own results: 8.6 % false alarms at a level of 5 %. The block test also lets rules with many small gains and rare large losses pass too easily: 7.5 to 10.5 % instead of 5 % on skewed invented returns | No rejection can turn into a find: both errors make passing easier. **Until it is fixed no pass of the automatic search counts as a candidate** | A-4 | The whole learning search is repeated on data without an edge, and at 5 % the upper end of the 95 % range of its false alarms is at most 7 % on at least 1,000 sets; the block test holds the same on skewed returns; the share of planted edges found is given next to it. No gate gets easier **NOT MET. State of 2026-12-28 (second part below); the confirmation is exploratory.** A first measurement of 2026-12-27 met the bound only for short invented searches. A search now ends in one confirmation on a later time it never reads: the best five of its list together, by a studentized max-T bootstrap, at alpha/(k(k+1)) for the k-th use of that time in the register (A-3); an unknown history passes nothing. The protocol (`scripts/auto_search_calibration.json`, hash `23059b34…`) was frozen before its acceptance seeds were drawn. Whole search and confirmation on 1,120 null sets of 7 kinds: 56 passes at 5 %, 5.0 % (95 % range 3.8 to 6.4). The kind with rare crashes alone is 12 of 160 (7.5 %, up to 12.7): not shown. The test alone on 5,000 skewed sets of each kind: at most 5.8 % (upper end 6.5 %), where the old block test gave up to 21.9 %. Planted edges found: trend 60/60, trend with crashes 60/60, weak trend 7/60, autocorrelation 4/60 (none). Measured for 5 candidates, 128 blocks, 4,600 invented hourly bars and no costs only; the mean of the market is taken over the confirmation time, which tilts the test by type of rule. **A pass is never promotable by itself** (`CONFIRMATION_STANDING_V1`). The screen of the list stays uncalibrated (4.6 % in these short searches, 8.6 % in the longer ones of the audit). **Second part, 2026-12-28 (PR #474): not accepted, so A-11 stays open.** Done: the market's mean is now taken from the search time with its own error (`TwoWindowMaxTestV1`, `auto-search-plan-v5`), a candidate needs 50 trades and a position, long or short, in a quarter of the blocks, and the invented markets no longer let a crash slide through a stop inside its bar (`calibration-markets-v2`: with v1 a 2 % stop earned +0.96 bp a bar on a market without an edge). Protocol v3 (`scripts/auto_search_calibration_v3.json`, hash `ea8609c5…`, frozen in `4706e69` before its acceptance seeds were drawn; protocol v2 was withdrawn after the review found that v4 could never judge a short rule, its 20 acceptance sets unread) runs the confirmation at the length (11,328 hourly bars), costs, minimum of trades, candidates, blocks and draws of `scripts/auto_search.py`, after 8 rounds of search. Acceptance, 1,400 sets: together 41 of 1,200 null sets at 5 %, 3.4 % (2.5 to 4.6, bound 7 %, met). Alone (200 each, bound 12 %): rare crashes 5.0 % (2.4 to 9.0), skewed 2.0 (0.5 to 5.0), correlated 0.5 (0.0 to 2.8), heavy t3 1.0 (0.1 to 3.6), steady drift 2.5 (0.8 to 5.7), **volatility shift 9.5 % (5.8 to 14.4), failed**. Planted edges: clear and moderate trend 40/40, weak trend 32/40 (80 %), trend with crashes 40/40, autocorrelation 2/40 (luck). The screen 1.4 % (0.8 to 2.3) in 8-round searches. 23 core-hours, at most 379 MB, about 237 kB a set. All 1,400 rows are kept in `docs/acceptance-evidence/a11-protocol-v3/` (shard 4 added 2026-12-28 from commit `ea8f864`, copied and not rerun) and checked together: 1,400 distinct experiment keys and seeds, each seed the protocol's own, none missing; the figures above are recomputed from them (41 of 1,200; volatility shift 19 of 200). The result stays failed. **Open:** (1) the search time both chooses the candidates and gives the mean, and with a volatility shift a chosen rule passes too often; a fix is a new version with a new protocol and new seeds, never these; (2) 60 rounds as in `scripts/auto_search.py` are not measured; (3) the screen is uncalibrated; (4) the confirmation time of the real search was used before. Until then the confirmation is exploratory everywhere (`CONFIRMATION_STANDING_V1`, `accepted: false`) and no pass counts as a candidate |
| A-7 | Stops and ruin are read from trade prices; exchanges use the mark price. On 2020-03-13 ETH traded at 323 with a mark near 119 | Possibly: falls, ruin and the FTMO shares | - | Ruin follows the mark price; the older results are given again next to it. **PARTLY DONE 2026-12-27; the open parts are at the end of this row and every affected result names them** (`rule-strategy-engine-v2`, `rule-strategy-kernel-v2`, `multi-market-engine-v2`, `binance-vision-um-history-v2`): bars of a perpetual carry the published mark-price candles, and an hour without its mark is refused, never filled with a trade price. Stops and targets trigger and fill on the trade price (the documented default of Bybit V5, `LastPrice`, and of Binance's own connector, `CONTRACT_PRICE`); liquidation is read at the worst mark of the bar against a declared maintenance rate (`MarginTermsV1`, no default; without it the rate is zero and a result holds only for rates below its `lowest_margin_ratio`). Where the stop is on trades and the liquidation on the mark the bar's order is unknown: the liquidation is taken and counted. A liquidated account is lost and nothing trades after it. Funding needs a mark (published, or an invented market declared as such). Long and short liquidations, divergent trade and mark prices, gaps, funding with costs, missing marks and the agreement of the exact engine and the kernel (6 seeds, 9 variants, 3 rates) are tested. **Replay on the owner-approved Binance Vision files** (2020-01 to 2026-07, scratch only, deleted after): the 60 fixed-rule runs of the second and third P3-4 attempts are identical bit for bit under the corrected accounting (no liquidation; lowest margin ratio 0.27, breakout on SOL), so their verdicts stand. The P3-4 library on 4-hour bars (1,185,855 settings on the search windows) changes in 22,733: all were ruined under trade prices and are not under the mark (ETH 21,950 to 210, SOL 5,262 to 4,269, BTC unchanged at 324); 6,486 of them now end with a profit; the best setting of each market is unchanged. The corrected accounting is therefore less harsh on short rules than the old one, never harsher here. Historical maintenance rates are not published, so none is declared: every figure holds while the maintenance rate stays below its own ratio (4,909 settings lie below 1 %). **Open, so Gate 1 is not closed by A-7:** (1) no trial declares a maintenance rate or refuses a result whose `lowest_margin_ratio` lies below the venue's published tier; (2) a triggered stop fills at its level inside a bar, which is optimistic in a fall faster than any fill (seen 2026-12-28 through the invented markets of A-11, where it gave stop rules a false edge); no slippage beyond the declared cost is modelled for fast moves; (3) the mark basis of Binance's liquidation is taken from Bybit's documentation, because Binance's own pages could not be read here |
| A-2 | Reports of trials (`fixed-rule-trial-v1`, `investment-trial-report-v1`) are refused by the page Searches: no page shows them | No | A-1 | Every report opens in the terminal with its curve, trades, costs and reasons. **BUILT 2026-12-28** (`research_results_v1`, pages Results and History test): discovery, fixed-rule, automatic-search, followed, forward, investment, calibration and backtest reports open, are imported as files or zip archives, searched, sorted and compared, with classes, limits and what a report does not hold. Curves and single trades are shown only where the report recorded them; most report kinds record no single trades. **PARTLY ACCEPTED 2026-12-28 on real data:** nine history tests on real prices and the 1,400 calibration rows were imported, opened, compared and reopened after a restart of the API; missing figures are named. Not accepted: the owner's archive (campaigns A to D, first investment trial) is not brought in, so no stored real trial report and its reasons of rejection were opened here (shown on invented ones only) |
| A-5 | The builder, the page for several markets and the evaluation have no recorded crypto prices in the own terminal, and the builder reads the last 5,000 bars only | No | D3 for the hosted part | The momentum rule of P3-4 can be run in the terminal with the figures of its report. **DONE 2026-12-28 for the own terminal; the hosted part waits for D3** (`historical_backtest_v1`, `scripts/historical_backtest.py`, page History test): markets, days, 1h/4h/1d candles, three rule templates and the declared trial rules, stops, size, costs, money, long and short, one or several markets, on stored Binance Vision archives; every run is entered in the register; carry is refused; the builder pages are unchanged. Accepted on the owner-approved files (BTC, ETH from 2020-01, SOL from 2020-09, to 2026-07): nine declared requests gave the same bytes through the terminal and the command; momentum 28 long and short gives the recorded figures (second window +43 %, holding -44 %, ETH +137, BTC +21, SOL -29, deepest fall 31.5 %; first window deepest fall 68.6 %) and the risk-sized rules give +412 % and +255 %. The chance of luck was not recomputed. A replay of used time is no new evidence. Found and fixed during acceptance: the identity did not hold the price files; holding was not liquidated against the declared margin; the curve ended with a lost account; the request had no size limit; warm-up read the whole history unrecorded; one-sided breakout templates were always refused. Holding here is a 1x perpetual that pays funding: in the first window it was lost in every market |
| A-6 | A large campaign cannot be set up, started, watched or stopped in the terminal. The builder allows 40 versions and 250,000 bar steps at once: right for an answer while one waits, not for research | No | A-1, A-3, A-11 | A person starts 100,000 settings from the terminal, sees progress and time left, can pause and stop it, and finds ranked results of every setting; the identity is the same as from the command line **A-6.1 DONE 2026-12-29, A-6 open for recorded prices:** `campaign_definition_v1`, `campaign_runner_v1`, `scripts/research_campaign.py`: one declaration and identity, durable jobs in the discovery-ledger SQLite file (not the PostgreSQL queue), pause, cancel, recovery after a killed process, a stored result for every setting, ranking and exact checks. Measured on invented prices (103,554 settings × 3 datasets of 1h, 4h and 1d bars = 310,662 evaluations, 4 cores): 39 s, 84 core-seconds, 879 MB peak, 21 MB store; 60 of 60 exact checks agree (largest gap 2e-11). **A-6.2 DONE 2026-12-29 on invented prices:** `campaign_api_v1` and the page Strategy lab, Research campaigns, in the owner's own terminal (`dev_app`; not wired into the hosted or paper runtime): choice of markets, candle length and parts, preview of the counts, start, pause, continue, cancel, recovery of a killed run, measured progress, paged results with filters and comparison, exact test of one row with equity, drawdown and trades, and export; the identity is the command line's. Measured on 4 cores, 3 workers, 2,000 bars: 763,420 settings × 2 markets = 1,526,840 evaluations in 30 to 38 s, 596 MB peak, 68 MB store; a page of results 1.3 to 2.9 s; export 1.03 GB in 48 to 57 s. Open: recorded prices (reserved-window rules for stored datasets are not built), no test against luck for a campaign, Windows paths of `system_process_v1` not run on Windows, and A-11. **A-6.3 2027-01-01, exploratory:** recorded Binance futures prices in the same campaigns and page (`campaign_data_v1`): mark and funding, declared costs, uncalibrated luck test, protected time refused before a file is opened, search recorded in the register, CLI and page identity equal. One bounded run (BTC, ETH, SOL; 4h and 1d; 2021-06-01 to 2024-08-22, used time): 5,838 settings, 35,028 evaluations in 20 s on 3 of 4 cores, peak 882 MB, 24 of 24 exact checks agree, 9,638 passed the screen, **0 of 22,356 tested were beyond luck**. No locked check window: no unused history exists. Maintenance margin was not modelled. A-11 open; the owner's own computer has not run it. |
| A-9 | No investment backtest on real shares exists | No | see P2-5 | **DONE 2026-12-27, rejected** (below). Open: a list without hindsight, that is with companies that failed or shrank, and more years |
| A-10 | The seven questions of the opportunity list never had their value for later returns tested, and favour some sectors by construction | No: the page claims no value | A-9 | A declared test with its result, or the page says that none exists |
| A-8 | FTMO: the two phases and the funded account are not joined; commission, spread, swap and leverage of its crypto CFDs are unknown; no gold, silver, currency or index prices | The shares published are descriptions of the past, not chances to pass | A-7, D6; a price source with bid and ask, contract sizes, trading hours and swaps | The chance of the whole way with its uncertainty, on windows that share no prices |

**First investment backtest on real shares, declared 2026-12-26 before its prices were read (P2-5, A-9)**
(`investment_trial_v1`, `scripts/investment_trial.py`, declaration `scripts/investment_trial.json`). One rule, "good and cheap": of the 20
companies in `scripts/sec_companies.json`, hold the five with the best mix of high profit on equity and high profit for the price, from
filings known at that moment; a company stays until it leaves the best eight; decided at the last close of each quarter, bought at the
next open. Two years and eight decisions can tell only a very strong effect from luck, so a rejection is the likely outcome even for a useful rule. Compared on the same days, with the same money and accounting: equal parts of the companies that could be
chosen, equal parts of all, and the fund SPY bought once. Costs are three invented scenarios (0, 0.1 and 0.5 % a side), not the owner's
broker. Cash earns nothing, because no admitted interest rate is on file. Level 5 %, 999 exchanged choices, seed 1. Identity
`e6c8e85427839c74c6905f0c5f3997f1aadf989f2fecef0fbb71d8147c475a46` (since 2026-12-27, when only the first day moved; see below).
Known beforehand: the list was drawn up in 2026 from companies that are large today, so every account of companies is flattered (survivorship);
which way large companies moved in 2025 and 2026 is common knowledge; there is no untouched part. A pass could only mean "worth
new evidence". Six of the 20 (ABBV, ABNB, KO, MA, META, V) lack a needed figure on every date and take no part.

Before any price was read an independent review tried it on invented prices. It found that splits from before the first price were not asked
for: NVIDIA split its shares ten for one in June 2024, so its last report named a tenth of the shares and it looked ten times too cheap. Splits
are now asked for from 2023-09-01 (`--splits-from`), and a yearly number of shares that grows by half or falls by a third without a recorded split stops the
trial. A smaller split that the provider leaves out (5 for 4, or 3 for 2 with a buyback) would still pass. That check also names Netflix's split of November 2025 when it is left out. A separate calculation of all four accounts in all scenarios agrees to 14 digits. On 450
invented sets of prices without any connection to the filings the luck test went to 5 % or less in 5.6 % and 4.2 %.

**Result, 2026-12-27: rejected.** The rule lost to both simple alternatives in every scenario and was not better than random choice.
From 2024-12-31 to 2026-12-23, scenario of 0.1 % a side:

| Account, 10,000 dollars at the start | End | Net | A year | Deepest fall | Sharpe (rate zero) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| The rule, "good and cheap" | 11,857 | 18.6 % | 9.0 % | 23.9 % | 0.50 |
| Equal parts of the 14 companies it could choose from | 13,412 | 34.1 % | 16.0 % | 23.6 % | 0.78 |
| Equal parts of all 20 | 13,919 | 39.2 % | 18.2 % | 21.7 % | 0.97 |
| SPY, bought once | 12,721 | 27.2 % | 12.9 % | 18.8 % | 0.77 |

Chance of luck 63.7 % (636 of 999 accounts with exchanged choices did at least as well; needed: 5 % or less). Without costs 18.9 %, at 0.5 % a side
17.1 %. GOOGL added 11.0 points, AAPL 8.3, CSCO 6.4, MSFT 3.3; UBER took 3.9 and PYPL 6.5. In eight decisions one company was exchanged (UBER for
CSCO, 2026-03-31). It ran from commit `8419814`; a second run gave the same file. An independent review calculated the eight decisions,
all twelve account values and the chance of luck again from the raw answers, without any module of the platform: the same. Report
`0ad2a9ed8a5dffbd2b431f20f28b9ec54e0254b16de32a5b471559a0487b94be`. This says that nothing was shown, not that such rules never work: two years and
eight decisions cannot tell. The 20 companies beating SPY is no find either, because the list was drawn up with hindsight. These two years are now
used for this kind of rule; another rule on them is a second look and has to be counted (A-3).

**The first day was moved after the fetch and before the run**, from 2024-12-24 to 2024-12-26: the free plan gives two years back from
the day of asking and had no price for 2024-12-24. No account uses a day before 2024-12-31. The identity above is the one after that change; before it was
`78a9f805…`. Everything else stayed. Checked before the run: 500 of 500 sessions for each of 21 shares, no day twice, 118 dividends, and as
splits only NVIDIA (2024-06-10) and Netflix (2025-11-17), both ten for one; the yearly numbers of shares of the 14 companies show no other.
**The window moves:** each day the free plan forgets one more day of the past, so the stored answers cannot be fetched again in full. The owner has a private copy.

### The product this leads to

The owner's aim of 2026-12-26: a private system that searches, tests and watches by itself, explains what it finds to a beginner, and never
claims more than its evidence. Everything in this part is a **proposal** unless a row says it exists. Each row starts only after its gate below.

**A search that runs without a person.** The cycle: question, idea, construction, parameters, backtest, independent check, robustness, new days,
paper, watching, bounded improvement. Built: construction, search, rejection log, forward tracking (P4-1). Missing, in this order:

| ID | Part | Accepted when |
| :--- | :--- | :--- |
| R-1 | One searchable memory of every idea, its result and its reason, over all engines (needs A-1, A-3, A-4) | An idea that says the same in other words is found before it is tried: same trades on the same days count as the same idea |
| R-2 | Learning from rejections: the next ideas follow from recorded reasons | On invented data with a planted edge it finds the edge with fewer tries than random search, and its false alarms still hold the level of A-11 |
| R-3 | Follow-up questions in plain words, with the data each needs | Every proposal names its evidence; a proposal starts nothing |
| R-4 | Schedule and budget for time, tries and storage | A run stops at its budget with a complete report |
| R-5 | Incumbent against challenger, fading, change of market phase, version and way back | A challenger replaces nothing without new days that neither has seen; the way back is one step and tested |

Automation may never change a risk limit, a gate, a level or a holdout, and never activates real money. "Nothing found" is a normal result of the cycle
and is shown as such.

**Where new ideas could come from.** EMA, RSI and MACD are the baseline, not the goal: a new source counts only if it adds to a simple baseline
after costs, on time it was not chosen on.

| Source | Data and rights | Feasible at no cost | Research value |
| :--- | :--- | :--- | :--- |
| Funding, basis, open interest, liquidations of crypto futures | Funding on file (Binance Vision). Its other archives need their own terms check | Funding yes; the rest not checked | High: a payment with a known payer |
| Fundamentals, revisions, accruals, insider and fund filings | SEC EDGAR, free reuse | Yes; delisted companies have no chosen source | High for investing; few independent years |
| Relations between markets, breadth, volatility and its term structure, seasonality | Follows from prices on file; volatility indices need a source | Partly | Medium |
| Statistics: cointegration, change points, hidden phases, symbolic regression | Prices on file | Yes | Medium; the search must be counted, symbolic regression above all |
| Macro first releases | BLS, Treasury, Fed, BEA, ECB (P2-7) | Yes, first releases only from now on | Medium; one observation a month |
| Order flow and order book | Needs our own recorder (P3-9) | Only forward, and storage | Unknown; costs decide |
| Options surfaces and exposure of dealers | No free source with sufficient rights found | No | Not judged |
| News, texts, other alternative data | SEC texts free; news archives not | Texts only | Unknown; text is data, never an instruction |
| Machine learning | Whatever the row above provides | Yes, on this machine | Only as a challenger to a simple rule, with every try counted |

**Size of a search.** Five numbers are kept apart and shown apart: ideas that differ, settings, settings that give the same trades, repetitions
over markets, and what was done with each (quick look, full backtest, independent check). Only the last kind is evidence.

| Settings | Four-hour bars, 4 cores | Hourly bars, 4 cores | What it needs |
| ---: | ---: | ---: | :--- |
| 100,000 | 6 seconds | under 1 minute | A page (A-6) |
| 1 million | 1 minute | 4 to 7 minutes | A job that survives a closed browser |
| 10 million | 10 minutes | 41 to 70 minutes | Pause, resume, time left; more markets, because the library has 763,420 settings for one |
| 100 million | 1.7 hours | 7 to 12 hours | Several processes on one queue, parts that can be repeated, a storage budget (5 to 15 GB) |
| 1 billion | 17 hours | 3 to 5 days | A larger library or about 1,310 markets; 54 to 146 GB. Not planned: nothing measured says that it finds more |

Times are calculated from the speeds measured in section 5, not from runs of that size. Measured by A-6.1 (310,662 evaluations, about 7,000 bars each, 4 cores): about 8,000 evaluations a second with the final report and 66 bytes of store each; extrapolated linearly, 1 million take 2 minutes and 66 MB, 10 million 21 minutes and 0.7 GB, 100 million 3.5 hours and 7 GB, 1 billion 34 hours and 66 GB. The runner holds 64 datasets at most, so the library allows 48.9 million evaluations in one campaign; ranking all rows and the summary by family need memory in proportion to the evaluations. Checkpoints, resuming, repeatable parts and refusal of repeated ideas exist
in the command-line engine. Order of work: A-6 on the queue of the database, then more processes on one machine; more machines or a graphics
card only when a declared search is limited by them and a measurement shows the gain. No paid infrastructure is planned.

**Investing.** Built: valuation with typed assumptions, rebalancing with typed targets, stress test, idea log with outcome, seven questions per
company. Proposed, in this order: the monthly plan as a scenario with a typed amount (the owner's example is 200 euros) against the same
amount in a fund; sectors and themes from sentences in filings (P2-4: AI, semiconductors, space, robotics, energy networks, nuclear, defence,
biotechnology, cyber security, quantum computing and others the owner names); portfolio proposals (P2-6); entry, increase, reduce, exit and
taking profit as proposals. Every proposal says what changed, why it matters, the evidence with its date, the horizon, the risks and the possible loss,
the alternatives including doing nothing, what proves it wrong and what would change it. Every one is followed to its end, also those not
taken, against a fund. The owner approves each; nothing is bought by the system.

**Several markets and prop firms.** The whole way of a firm: challenge, verification, surviving when funded, payout; daily and total limits, trailing
limits, consistency, news and nights, spread, commission, swap, leverage. Only from the official rules with their date. A share of overlapping
windows is never called a chance to pass; the number of windows that share no prices stands next to every share, with its range (A-8).

**A terminal for a beginner.** One first page that answers: what happened, what changed in my portfolio, what is worth looking at and why,
what is risky, what must I decide, what is being researched, what failed and why, is anything out of date. Then a search in plain words that only calls checked tools and
links each figure to its source; without a figure it says so (P4-2, needs a model budget). Every result carries one of six labels: historical simulation, exploratory,
independent validation, forward, paper, actual execution. The expert pages stay behind it. Turkish and English, dark and light, phone and
desktop, usable with keyboard and screen reader; more detail only on request.

**Signals.** A signal is a record: instrument, direction, entry, stop, target, size at the owner's risk, expiry, evidence with its label, data age, what
cancels it, and version of the rule. **NO TRADE is a signal and the default.** Today there is no admitted rule, so every answer is NO TRADE. Real execution
is a separate stage with its own approval (gate 7).

**Running it.** The own computer first (local), the hosted terminal second. Local: works without a development session through `scripts/my_terminal.py`, backs
up its database, still needs its first start by the owner. Hosted: `main` cannot start there (the database showed schema `0067`, `terminal_lite_v1` requires `0068`, the head is `0080`; section 0), portfolios are read-only, and backups, monitoring,
job recovery and a view of the cost are open (P0-6, P4-4). Nothing here is deployed or migrated without a separate approval.

**Other projects.** Names, existence and licences read on 2026-12-26 from each repository's licence file; how well they are maintained and whether they fit is
checked in the milestone that would use them. None is added now.

| Decision | Projects | Reason |
| :--- | :--- | :--- |
| Reused already | lightweight-charts (Apache 2.0) | Charts of the terminal |
| Candidate behind an adapter, P2-6 | skfolio (BSD 3), PyPortfolioOpt (MIT), Riskfolio-Lib (BSD-style, to be read) | Portfolio proposals; one of them, not all |
| Check of our numbers | quantstats (Apache 2.0), TA-Lib wrapper (BSD 2), backtesting.py (AGPL 3), backtrader (GPL 3), LEAN (Apache 2.0) | Run apart, never linked into this code; the two GPL kinds only as separate programs |
| Reference for design | NautilusTrader (LGPL 3), Qlib (MIT), hummingbot (Apache 2.0), jesse (MIT), freqtrade (GPL 3), OpenBB (Apache 2.0) | Event engine, experiment records, connectors |
| Reference, no evidence value | TradingAgents (Apache 2.0), ai-hedge-fund (MIT), FinRL (MIT), tensortrade (Apache 2.0) | Decisions by a model are not reproducible evidence |
| Not used now | ccxt (MIT) | Would reach exchanges; the archives suffice, and orders are outside this plan |
| Rejected | vectorbt (Commons Clause restricts use), yfinance (code Apache 2.0, but Yahoo bars automated collection) | Rights |
| Reading lists | awesome, awesome-quant, awesome-open-source-trading, awesome-ai-trading, awesome_systematic_trading, awesome-algorithmic-trading | Starting points for a search, never evidence |

### Where each capability stands

Checked 2026-12-26. Words: NOT_IMPLEMENTED, PARTIALLY_IMPLEMENTED, SYNTHETIC_ONLY (works on invented data only), IMPLEMENTED_UNVERIFIED, VERIFIED_FROM_EXECUTION
(run here on real data), INDEPENDENTLY_REPRODUCED (same numbers from a separate calculation or a repeated run), BLOCKED, READY_FOR_DAILY_USE. Size is counted in pull requests; at two to four a
day (section 4) without any wait. Confidence is a judgement.

| Capability | Status | The owner can use today | Evidence | Missing or blocked by | Accepted when | Size, confidence |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Crypto search and trials | INDEPENDENTLY_REPRODUCED | Results page and archive; commands | Reports A to D repeated bit for bit; trades by a separate calculation | A-3, A-4, A-7, A-11 | Those rows | 6 to 10, medium |
| Automatic search | VERIFIED_FROM_EXECUTION; confirmation exploratory (not accepted 2026-12-28), screen uncalibrated | Page in the own terminal | 28 rounds on real prices; 1,200 invented null sets at the real confirmation length and costs: 3.4 % at 5 %, but 9.5 % where the volatility shifts (A-11) | The open part of A-11 | The kind with a volatility shift at the level, 60 rounds, the screen | 2 to 4, medium |
| Investment backtest | INDEPENDENTLY_REPRODUCED for one declared rule; rejected | Private page with the result | see above | A page in the terminal (A-2); delisted companies | A-9 | 1 to 3, high |
| Company pages, valuation, screener | VERIFIED_FROM_EXECUTION | Own terminal after its first start | Filings of 20 companies, prices of 21 | D2 | Opened on the owner's computer with real data | 0 to 2, high |
| Opportunity list | IMPLEMENTED_UNVERIFIED | Page, as a list of questions | Its value for returns was never tested | A-10 | A declared test | 2 to 3, medium |
| Portfolio | VERIFIED_FROM_EXECUTION | Own terminal | Checked on real prices | D2; proposals (P2-6) | Gate P2 | 4 to 7, medium |
| Prop firm | PARTIALLY_IMPLEMENTED | Evaluation page, odds page | Five programs calculated again separately | A-8, D6 | The whole way with its range | 4 to 7, low |
| Forward tracking | IMPLEMENTED_UNVERIFIED | Runs in the own terminal from 2027-01-01 | Tested on past days | Time; D2 | First judgement after 2029-01-27 | 0, high |
| Paper trading | SYNTHETIC_ONLY | - | Tests | An admitted strategy; open rows of section 3 | Limits fixed beforehand are kept | 4 to 8, low |
| Signals | NOT_IMPLEMENTED | - | - | An admitted strategy | A record with NO TRADE as default | 2 to 3, medium |
| Assistant in plain words | NOT_IMPLEMENTED | - | - | A model budget | No figure without a source in a test set | 4 to 8, low |
| Large searches in the terminal | IMPLEMENTED_UNVERIFIED | Own terminal, page Research campaigns | Invented prices: 763,420 settings × 2 markets in under 40 s; recorded prices: 35,028 evaluations in 20 s (2027-01-01, cloud container) | A run by the owner; A-11 | A-6 | Owner step |
| Hosted terminal | BLOCKED | An older version with demo data | Last deployment 2026-12-15 | D3, P0-6 | Release checklist passes | 2 to 4 and owner steps, medium |
| Real execution | NOT_IMPLEMENTED on purpose | - | - | Gate 7 | Separate approval | Not estimated |

No capability is READY_FOR_DAILY_USE.

### Gates in front of the owner

| Gate | Open when | Rows | Work | Time that no work shortens |
| :--- | :--- | :--- | :--- | :--- |
| 1 Reliable historical research | A result of the past can be found again, and no test passes too easily | A-1, A-3, A-4, A-11, A-7 (A-9 is done) | 8 to 14 PRs, 3 to 8 working days | None |
| 2 First usable investment intelligence | The owner opens the own terminal and gets answers about real companies with their evidence | D2, A-2, A-5, A-10, first page, monthly plan | 7 to 12 PRs, 2 to 6 days | None |
| 3 Search that runs and scales by itself | A person starts 100,000 settings, leaves, and finds an honest report | Gate 1, A-6, R-1 to R-5 | 12 to 20 PRs, 3 to 10 days | None |
| 4 Terminal for every day | 30 days in use without a lost write | Gate 2, D3 and P0-6 for the hosted one, P4-4 | 6 to 10 PRs, 2 to 5 days | 30 days |
| 5 Forward watching and paper | Limits fixed beforehand, results on new days | Tracking from 2027-01-01; paper needs an admitted strategy | 4 to 8 PRs | First decision 2027-01-29; first judgement after 2029-01-27, two years |
| 6 Decisions backed by evidence | One strategy or proposal type beat a simple alternative on new days | Gates 1 and 5 | Small | Months to years; may never happen |
| 7 Real execution | The owner approves it separately | Gate 6 | Not planned | - |

Work days assume the pace of section 4 and no wait for a decision, a provider or a review. Between gate 5 and 6 no amount of code helps.

**Critical path:** A-1 and A-4 → A-3 and A-11 → A-6 → searches on more data → new days → decisions. **To daily use:** D2 (first start by the
owner) → A-2, A-5, first page → D3 only if the hosted terminal is wanted. The two paths do not wait for each other. A-7, A-8, P2-4 and P2-7 are independent of both.

**Delivered 2026-12-27:** A-1, A-4, A-3 and A-11 (PRs #468 to #471). **Delivered 2026-12-28:** A-7 and the registry writers (PR #473), the second part of A-11 (PR #474).

**Gate 1 is not closed (2026-12-28).** What fails, what it affects and what remains:
* **A-11:** the confirmation fails its bound where the volatility shifts (9.5 %, up to 14.4 %), so it is exploratory; every pass of the automatic search (`scripts/auto_search.py`, all its plans) counts as no candidate. Remaining: a version whose mean does not come from the time that chose the candidates, under a new protocol with new seeds; 60 rounds; the screen.
* **A-7:** no trial declares a maintenance rate, so every perpetual result holds only below its own `lowest_margin_ratio`; stops fill at their level inside a bar, optimistic in fast falls; the Binance mark basis is taken from Bybit's pages. Affects P3-4, the fixed-rule trials, the forward tracking and the Strategy Lab studies on perpetuals. Remaining: declared rates from the venue's tiers, a fill model for gaps through a stop, Binance's own documentation.
* **A-1:** the owner's private archive is not in the vault, so earlier per-setting results cannot be found again. Remaining: the owner brings the archive in (`scripts/research_evidence.py import`).

**30-day pilot, built 2026-12-29 (owner-directed).** `prospective_pilot_v1` is a window over the forward tracking declared below; it changes
nothing of it. Warm-up 2027-01-01 to the close of 2027-01-29, then 30 days, 2027-01-30 to 2027-02-28; funding of February is published in March.
The page Forward tracking shows state, virtual purchases and sales with their reason, account, positions, fall against the owner's 10 % and a daily
summary. It observes operation only: no judgement, no promotion, no change of a rule from what it shows. It needs the own terminal running (D2,
without a share-price key); missed days are fetched later. Tested on invented files; no real day of 2027 exists yet. Not part of it: the investment
account (needs the owner's amount and rule) and the prop firm simulation (needs D6).

**Hosted daily job, prepared 2026-12-29, not deployed.** `pilot_hosting_v1` and `deploy/cloudrun/pilot_job.py` run the pilot's daily step on a
computer that keeps nothing: numbered snapshots in a bucket, no price file kept, a read-only view behind the terminal's login, days seen in time
told from days fetched later. Proven on invented files only; the publisher was not reached from Google Cloud. Steps, cost and the approvals
under D3: `deploy/cloudrun/README.md` 13.

**From the pilot to the product** (each row waits for what is in "Needs"; none is started):

| Order | Work | Needs | Gate |
| ---: | :--- | :--- | :--- |
| 1 | Owner starts the own terminal; the pilot runs | D2 | 4 |
| 2 | Virtual investment account on recorded share prices, with a declared rule (P2-6) | Owner amount and rule; D2 | 2 |
| 3 | A-6.2 campaign page and API (done 2026-12-29, invented prices) | A-1, A-3, A-6.1 (done); A-11 open, so results stay exploratory | 3 |
| 4 | A-7 open parts (venue tiers, gap fills) and the open part of A-11 | A new protocol with new seeds for A-11 | 1 |
| 5 | Prop firm simulation as a virtual account (A-8) | D6, A-7 | - |
| 6 | Continuous research (R-1 to R-5) into prospective shadow evaluation | Rows 3 and 4 | 3, 5 |
| 7 | News, fundamentals, macro and alternative data (A-10, P2) | A source with terms for each | 2 |
| 8 | More asset classes (FX, futures) | A free source with terms for each | - |
| 9 | Assistant in plain words (P4-2) | Model budget; checked tools of rows 2 and 7 | 2 |
| 10 | Persistent operation on a host, backups, monitoring (P0-6, P4-4) | D3, or a computer that stays on | 4 |
| 11 | Paper trading of an admitted strategy | A strategy that passed gates 1 and 5 | 5 |
| 12 | Broker integration | Gate 7, separate approval | 7 |

**Next milestone and order:** section 0 (2026-12-30), which replaces the proposal of 2026-12-29 to start with row 2.

At most two feature PRs are open at a time (repository rule); one migration at a time; `api.py`, `operator_dashboard.py` and `styles.css` in
one PR at a time.

## 5. Billions of combinations: what it takes

Measured on 2026-12-23 with complete campaigns on generated prices: 4 CPU cores, 2,415 bars, costs, statistics, walk-forward and
ledger included. 9,924,460 variants over 13 markets took 6.2 minutes (26,509 a second, 561 MB per process, 536 MB of ledger).
All steps from 1,296 variants up are in [`QUANT_LIBRARY_BENCHMARKS.md`](research/QUANT_LIBRARY_BENCHMARKS.md). By arithmetic from the largest step:

| Variants x markets | This machine | 64 cores, perfect scaling |
| ---: | ---: | ---: |
| 10 million | 6 minutes | 24 seconds |
| 100 million | 63 minutes | 4 minutes |
| 1 billion | 10 hours | 39 minutes |

Measured again on 2026-12-26 with real BTC prices, one process: 3,957 to 4,489 variants a second on 9,778 four-hour bars, 599 to 1,014
on 40,468 hourly bars. The speed is the same as above (about 40 million bars a second for each core), but the table holds only for 2,415
bars: one billion would take about 17 hours on four cores with four-hour bars and 4.8 days with hourly bars (estimates). The library has
763,420 admissible settings for one market, so a billion needs about 1,310 markets or a larger library. In the test above the 9,924,460
variants are those settings on 13 invented markets, and no hypothesis reached the check window.

Time grows with the number of bars: one year of one-minute bars is about 200 times this test, which makes one billion variants on
them about three months of work for this machine. The ledger keeps sums, not single results: about 42 MB per market here. The older study evaluator
of the strategy lab is far slower (34.3 configurations a second in one process over 86,400 bars) and stays for recorded studies.

Compute is the smaller problem. Among a billion strategies with no edge, the best is expected to look about six
standard errors good. On one year of data that is an annual Sharpe ratio near 6 from luck alone. More trials on
the same data raise that bar and do not add evidence.

The discovery engine therefore judges the best variant of each hypothesis against what the best of the whole campaign
reaches without an edge, and lowers its level each time the same window is searched again. It evaluates every variant
completely: dropping weak ones halfway is faster but hides how many were tried. Widen the data (markets, periods) before
the search. Buy compute only when a declared campaign is limited by it.

## 6. Keep, simplify, remove

**High value:** real filings and prices, portfolio accuracy, screener, indicators, planner, alerts, one honest
campaign. **Low value now:** order book and tick analytics, options, bonds, institutional flow, social
sentiment, distributed computing, more governance layers.

| Action | Target | Condition |
| :--- | :--- | :--- |
| Removed 2026-12-22 | `regimes`, `market_intelligence`, `feature_platform`, `macro_data`, `paper_broker`, `portfolio_context`, `strategy_scorecard`, `investment_providers`, `databento_*` | Only tests imported them; each has a newer replacement or is a paid source. No table or stored record was touched |
| Remove later | `alpaca_equities_pilot_v1` once P1-3 runs on its chosen source; `backup_recovery` once no local SQLite backup needs it | Its holiday and early-close tests move to P1-3 first |
| Frozen, no new work | `governance_reporting`, `model_evaluation`, `model_historical_analogues`, `model_monitoring_evidence`, `social_narrative_intelligence`, `research_retrieval`, `agent_answer_evaluation`, `scheduled_agent_workflows`, `futures_*`, `derivatives_features` | They own or interpret append-only evidence tables |
| Unfounded weights | Fixed credibility, crowding, pump-risk and regime scales in `news_event_intelligence`, `social_narrative_intelligence`, `regime_engine_v2`. The complexity penalty in `strategy_scorecard_v2` is gone: its three measured inputs are shown instead | Record a basis or withdraw the score, as in P0-5, before the page shows real data |
| Consolidate | v1 and v2 scorecards; SQLite and PostgreSQL versions of the same store | Only when the module is next changed |
| Connect | `prop_firm_rulebook_v1`, `opportunity_card_v1`, `risk_contribution_v1`, `attribution_v1`, `carino_linking_v1`, `pit_macro` (P2); `watchlist_alert_rules_v1`, `openfigi_identity`, `historical_bar_bridge`, `pilot_instruments` (P1); the durable paper chain behind `postgres_runtime` and the campaign modules (P3) | In their slice |
| Archive | `docs/MODULE_*`, `CURRENT_STATUS.md`, older audits | Links and code references checked first |

Migrations, evidence, dataset provenance and recorded acceptance results are never cleanup targets.

## 7. Before any claim of financial value

1. Data: source, rights, knowledge time and gaps recorded; delisted instruments and corporate actions included.
2. Edge: positive after fees, spread, slippage and funding, and better than a simple baseline.
3. Statistics: every trial counted, deflated Sharpe and PBO reported, uncertainty stated.
4. Stability: survives other periods, regimes, nearby parameters and doubled costs.
5. Forward: paper results inside limits fixed before observation started.
6. Decision support: past opportunities scored, with misses, against a benchmark.

Passing all six supports a decision. It does not promise a return.

## 8. Owner decisions

| ID | Decision | Unblocks |
| :--- | :--- | :--- |
| D1 | Decided 2026-12-22: the owner approved a contact address for the required User-Agent. It is kept in the environment variable `SEC_USER_AGENT`, never in the repository | Done with P1-2 |
| D2 | Massive Stocks Basic (free, see below): the owner reported the account and key on 2026-12-24 and the first fetch worked (22 minutes). That store was temporary, and its day of acceptance (2026-12-24) was an assumption of the agent that the owner never confirmed ([PR 447](https://github.com/omerasik/investing_tradin_platform/pull/447)); nothing else records the day. Left: the owner starts `python scripts/my_terminal.py` on the own computer; it asks for the key and the day of acceptance and keeps both there, never in the repository | P1-3, portfolio valuation. For the price ratios: see D8 |
| D3 | Hosted portfolio: whether the dashboard login may write, plus migration and deploy approval. The hosted pilot needs its own approvals, without a write login; the schema `0067` the database showed needs a migration to `0068` (`deploy/cloudrun/README.md` 13) | P0-6, hosted pilot |
| D4 | Source chosen: Binance Vision. On 2026-12-24 the owner approved the Binance conditions asked about (the Dataset Terms, version 1.1 of 2026-12-21, for personal research, and that the Binance Terms of Use allow the use from the country of residence) and chose maker orders. The owner has no Binance account (2026-12-24), so the standard rates count: 0.02 % maker, 0.05 % taker, as two independent sites report them; Binance's own table could not be opened from here. Slippage and unfilled maker orders are visible scenarios, not decisions | P3 |
| D5 | Partly decided 2026-12-24 by the owner: 1 % of the account at risk per trade, 10 % maximum drawdown. Open: the daily limit (it follows the account type of D6) and the size of the account | Risk limits on real holdings, paper money results |
| D6 | Firm chosen 2026-12-24 by the owner: FTMO. Rules read the same day from [its own page](https://ftmo.com/en/trading-objectives/), after the owner allowed the address; see below. Open: which of the programs, and the size of the account | Prop firm center |
| D7 | Decided under the owner's delegation of 2026-12-22: both are removed | Done with P0-5 and section 6 |
| D8 | DECIDED 2026-12-24: prices that must be deleted when their licence ends may be used for the price ratios of the company pages and the screener if they are read when a page is shown and never stored (`READ_WHEN_SHOWN`, `share_price_evidence_v1`). Stored evidence still refuses them. The reading of Massive's terms gets old after 90 days (2027-03-24); then the ratios are refused until the terms were read again. Price to sales and to book take the number of shares from the balance sheet, because the cover page dates it differently and the facts table cannot hold that date. On real data of 21 companies: price to earnings 17, to sales 14, to book 14, EV/EBITDA none: it needs every part of debt by name, and no company reports them all | Comparables, the price part of P2-3 |

**Data sources (decided 2026-12-22 from published terms).** Clauses marked * were read on the provider's own
page; the others come from search summaries of the official page and must be read again before the source is
activated.

| Need | Source | Why |
| :--- | :--- | :--- |
| Filings and fundamentals | SEC EDGAR | Free reuse, no key, at most 10 requests a second |
| US end-of-day prices | Massive Stocks Basic* | Personal storage is granted; 2 years, 5 calls a minute, raw prices, splits and dividends, all seen in real answers. EODHD (paid) only if longer history proves necessary |
| Crypto, daily and one-minute | Binance Vision | Checksums and a licence for personal research. Terms 1.1 (2026-12-21) also allow personal trading with own funds, automated included, and processing by a computing provider on the owner's behalf; trading for others, selling signals and passing the files on stay forbidden |
| Macro | BLS, Treasury, Fed, BEA, ECB directly | FRED/ALFRED terms forbid storing or caching. Older values are marked revised, not point-in-time; first releases are captured from now on |
| Events | BLS and FOMC calendars, SEC 8-K item 2.02 | No free official calendar of future earnings dates was found, so none is shown as confirmed |

Not used: Alpha Vantage free (last 100 bars only*, storage not stated*), Tiingo Starter (no durable storage),
Finnhub (delete at the end of the subscription*), Yahoo (automated collection barred).

The licence and deletion clauses of Massive's Market Data Terms (version of 2026-11-03) were read again on 2026-12-24:
storing for personal, non-business use is granted. Since 2026-12-07 its daily bars carry the time of the evening before.

Massive requires deletion within 30 days after the licence ends*. Stored provider data therefore carries
provider, plan and licence terms, and must be purgeable per provider; hashes and own results that cannot
recreate the data remain. This purge path is part of P1-3 and comes before the first stored bar.

Share prices up to 2026-12-23 were read for this check, including the days from 2026-08-20 on. For shares that period is therefore no
untouched holdout: a final test of a share strategy needs sessions after 2026-12-23. The crypto holdout stays closed.

Forward tracking, declared 2026-12-24 and declared again on 2026-12-27 for the mark-price accounting (A-7), both before its first day (identity
`cedef659b30a447bd3b40700ed83986e10b66c23a740db360c0f51978d047fc2`, replacing `f598f963…`, of which no day was read): prices of BTC, ETH and SOL
from 2027-01-01 are collected, the first decision falls at the close of 2027-01-29, and there is one judgement, after 2027-01-29 to 2029-01-27, at a
level of 5 %. If the rule stays as good as in its second window, that shows it in about 1 of 4 cases. Prices from 2026-08-20 to 2026-12-31 are neither
read nor shown. Days from 2027-01-01 are used up by this tracking and can be no unseen final test of another idea on these three markets. Every
update records the days it reads in the shared register (A-3) before reading them, and the judgement needs those records: without them, or on
days that someone searched, it shows nothing; where others tested the same days, the register's stricter level applies.

**FTMO, read 2026-12-24.** Percentages are parts of the starting capital. Limits count open losses, swaps and commissions; the day starts at 00:00 CE(S)T
and the daily limit is counted from the balance at that moment. Falling *below* a limit breaks it.

| Program | Profit target | Daily loss | Maximum loss | Other |
| :--- | :--- | :--- | :--- | :--- |
| 2-Step Standard | 10 %, then 5 % | 5 % | 10 %, fixed | 4 trading days in each phase |
| 2-Step Swing, bought from 2026-12-17 in selected countries | 10 %, then 6 % | 3 % | 10 %, fixed | 4 trading days; which countries is only shown at checkout. Elsewhere as Standard |
| 1-Step | 10 % | 3 % | 10 %, follows the highest balance at midnight | Best day at most 50 % of the total profit (orders from 2026-10-12) |
| Instant | none | 3 % | 10 %, follows the highest balance of closed trades at once | Best day at most 30 % of the total profit before a payout |

Programs may be traded by own software, up to 200 orders at a time and 2,000 positions a day. In the evaluation, news and weekends are free; on a funded Standard
account they are restricted, on Swing they are not. Not readable from here: leverage, commission and swap of crypto.
With 1 % at risk per trade, a strategy *without any edge* passes the 2-Step in about 36 of 100 cases and the 1-Step in about 41 (independent trades, wins as
large as losses, losses never larger than planned, and a limit that is only touched is not broken; the odds page counts touching as
broken and gives 33 and 39). Passing is therefore no evidence for a strategy; it must be shown on unseen prices first.

Always separate approvals: production migration, deployment, paid services, accepting terms, credentials,
irreversible data operations, opening the holdout, and anything touching real money.

## 9. Definition of done

The product is complete when all gates pass on the hosted system with real data:

| Gate | Measure |
| :--- | :--- |
| Data | Every displayed number links to a source and time; stale data is flagged |
| Investing | Gates P1 and P2 |
| Research | Gate P3, reproduced from its manifest on a clean machine |
| Risk | Every limit has a test that a missing input blocks; kill switch drill passes |
| Speed | 95 % of page loads under 2 seconds when warm, measured on hosted. Locally on demo data (2026-12-23, 32 pages, one load each): main content within 0.3 seconds, no visible layout shift, 165 to 182 KB of script |
| Reliability | 30 days without a lost write; restore drill passed within the last 90 days |
| Repository | CI green, no unowned module, this file current |

Real execution is a separate product stage with its own approval and is not part of this definition.
