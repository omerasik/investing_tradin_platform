"""Local-only API exposing system state and audit events, never execution controls."""

import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi import Path as PathParam
from pydantic import BaseModel, Field

from .activation_readiness_v1 import ActivationReadiness, read_window_catalogue_v1
from .agent_research import AgentResearchError, AgentResearchOutput, SQLiteAgentResearchStore
from .audit import AuditEvent, AuditStore, SQLiteAuditStore
from .auto_search_v1 import auto_search_router_v1
from .campaign_api_v1 import campaign_router_v1
from .challenge_odds_api_v1 import challenge_odds_router
from .chart_indicators_v1 import chart_indicator_router_v1
from .config import PlatformConfig
from .daily_summary_v1 import DailySummaryView
from .drawdown_odds_v1 import drawdown_odds_router
from .evidence_catalog_v1 import (
    CaptureAvailabilityView,
    EvidenceCatalogView,
    PartitionStatusCacheV1,
    read_capture_availability_v1,
)
from .forward_tracking_v1 import forward_tracking_router_v1
from .fundamentals import SQLiteFundamentalStore
from .instrument_chart_v1 import (
    CHART_TIMEFRAMES_V1,
    DEFAULT_CHART_CANDLES_V1,
    DEFAULT_CHART_POINTS_V1,
    MAX_CHART_CANDLES_V1,
    MAX_CHART_POINTS_V1,
    ChartCandlesView,
    ChartSeriesNotFound,
    ChartSeriesRefPage,
    ChartSeriesRefView,
    ChartSeriesView,
    ChartTimeframeUnavailable,
    find_research_window_series_v1,
    list_research_window_series_v1,
    read_chart_candles_v1,
    read_chart_series_v1,
)
from .investment_opportunities_v1 import InvestmentOpportunitiesView
from .investments import (
    InvestmentValidationError,
    SQLiteInvestmentStore,
    materialize_fundamental_facts_authorized,
)
from .liquidation_price_api_v1 import liquidation_price_router
from .multi_market_builder_v1 import MultiMarketTesterV1, multi_market_builder_router_v1
from .observability import MetricsRegistry, StructuredEventLogger
from .operational_alerts import (
    AlertError,
    AlertStatus,
    PostgresOperationalAlertStore,
    SQLiteOperationalAlertStore,
)
from .operator_dashboard import (
    DashboardObjectNotFound,
    DashboardQueryError,
    DashboardWorkspaceReferences,
    DataHealthAssessmentPage,
    DataHealthAssessmentView,
    EquityDrawdownView,
    ExperimentDetailView,
    ExperimentDiscoveryPage,
    FeatureDefinitionPage,
    FeatureDefinitionView,
    FeatureMaterializationPage,
    FundamentalsWorkspaceView,
    HistoricalDatasetPage,
    InstrumentDetailView,
    InstrumentDiscoveryPage,
    InvestmentPortfolioDiscoveryPage,
    InvestmentThesisDiscoveryPage,
    NewsEventPage,
    PageInfo,
    PaperOrderDiscoveryPage,
    PaperOrderView,
    PaperReconciliationView,
    PerformanceAnalyticsView,
    PortfolioConstructionDiscoveryPage,
    PortfolioConstructionView,
    PostgresOperatorDashboardQueries,
    RegimeRunDiscoveryPage,
    RegimeRunView,
    RiskDecisionPage,
    ScreenerView,
    SignalPage,
    SreOverviewView,
    StrategyDiscoveryPage,
    StrategyScorecardDiscoveryPage,
    StrategyScorecardView,
    TradeLedgerView,
    classify_research_evidence_from_markers,
)
from .opportunity_review_v1 import OpportunityReviewPage
from .paper_oms import PaperOmsError, SQLitePaperOms
from .performance_analytics_view_v1 import parse_assumptions_v1
from .persistence import PersistenceError, PersistenceTarget
from .personal_idea_log_v1 import PostgresPersonalIdeaLogV1, personal_idea_log_router
from .personal_portfolio_combined_v1 import (
    PostgresCombinedPortfoliosV1,
    personal_portfolio_combined_router,
)
from .personal_portfolio_ledger_v1 import LedgerError
from .personal_portfolio_performance_v1 import personal_portfolio_performance_router
from .personal_portfolio_rebalance_v1 import personal_portfolio_rebalance_router
from .personal_portfolio_store_v1 import (
    PortfolioConflict,
    PortfolioNotFound,
    PostgresPersonalPortfolioStoreV1,
    TransactionInput,
)
from .personal_portfolio_stress_v1 import personal_portfolio_stress_router
from .personal_price_alerts_v1 import (
    PostgresPriceAlertsV1,
    personal_price_alerts_router,
)
from .personal_saved_screens_v1 import PostgresPersonalSavedScreensV1, personal_saved_screens_router
from .personal_trade_journal_v1 import (
    PostgresPersonalTradeJournalV1,
    personal_trade_journal_router,
)
from .personal_watchlist_v1 import PostgresPersonalWatchlistV1, personal_watchlist_router
from .pit_evidence_coverage_v1 import FAMILIES_V1 as PIT_COVERAGE_FAMILIES
from .pit_evidence_coverage_v1 import PitEvidenceCoveragePage
from .portfolio_risk import (
    PortfolioExposure,
    PortfolioRiskPolicy,
    StressScenario,
    evaluate_portfolio,
)
from .postgres_paper_oms import PostgresPaperOms
from .prop_firm_rulebook_log_v1 import PostgresRulebookLogV1, rulebook_log_router_v1
from .prop_firm_test_v1 import prop_firm_test_router_v1
from .research import CostModel, ResearchValidationError, SQLiteExperimentStore, WalkForwardProtocol
from .research_campaign_summary_read_v1 import ResearchCampaignSummaryPage
from .research_candidate_comparison_v1 import MAX_STUDIES_V1 as COMPARISON_MAX_STUDIES_V1
from .research_candidate_comparison_v1 import ComparisonSortV1, SortDimensionV1
from .research_registry_v1 import ResearchRegistryV1
from .research_results_api_v1 import research_results_router_v1
from .research_screener_v1 import (
    MAX_FILTERS as MAX_SCREENER_FILTERS,
)
from .research_screener_v1 import (
    MAX_INSTRUMENT_IDS as MAX_SCREENER_IDS,
)
from .research_screener_v1 import (
    parse_filters_v1,
    parse_sort_v1,
)
from .research_terminal_commands_v1 import (
    INLINE_KINDS,
    OWNER_KINDS,
    CommandView,
    PostgresTerminalCommandLedgerV1,
    TerminalCommandError,
    execute_inline_v1,
    parse_inputs_v1,
    readiness_cycle_v1,
)
from .research_terminal_read_model_v1 import (
    AccountView,
    CandidateLifecycleView,
    CandidatePaperEvidenceView,
    ComparisonView,
    IncubationView,
    LiveSignalView,
    RerunView,
    TerminalOverview,
    ValidationView,
    WalkForwardView,
)
from .return_history import ReturnIngestionCadence, SQLitePortfolioReturnStore
from .risk import SQLiteRiskDecisionStore
from .security import (
    AuthorizationDecisionSink,
    InMemoryRateLimiter,
    OperatorAuthentication,
    OperatorAuthenticator,
    SecurityHeadersMiddleware,
    alert_reviewer_operator,
    audit_writer_operator,
    data_steward_operator,
    protected_operator,
    research_operator,
    risk_reviewer_operator,
)
from .share_price_board_v1 import SharePriceBoardView
from .share_price_chart_v1 import SharePriceChartView
from .share_prices_v1 import SharePriceShelfV1
from .signal_engine import DetailedSignalStatus
from .strategy_builder_v1 import StrategyTesterV1, strategy_builder_router_v1
from .strategy_lab_read_model_v1 import (
    StrategyLabBreakEvenDistributionView,
    StrategyLabHeatmapView,
    StrategyLabParameterRobustnessView,
    StrategyLabStudyDetailView,
    StrategyLabStudyPage,
    StrategyLabTrialDetailView,
    StrategyLabTrialPage,
)
from .strategy_log_v1 import (
    PostgresStrategyLogV1,
    first_saved_version_v1,
    saved_test_v1,
    strategy_log_router_v1,
)
from .strategy_promotion import SQLitePromotionLedger
from .strategy_searches_v1 import PostgresStrategySearchesV1, strategy_searches_router_v1
from .strategy_validation import SQLiteStrategyRegistry, StrategyRunCard, StrategyValidationError
from .strategy_watch_v1 import strategy_watch_router_v1
from .trade_planner_api_v1 import trade_planner_router
from .valuation_calculator_api_v1 import valuation_calculator_router


class AuditEventRequest(BaseModel):
    event_type: str = Field(min_length=1, max_length=120)
    actor: str = Field(min_length=1, max_length=120)
    payload: dict[str, object] = Field(default_factory=dict)


class AuditEventResponse(BaseModel):
    event_id: str
    event_type: str
    occurred_at: str
    actor: str
    payload: dict[str, object]


_DECIMAL_TEXT = r"^-?\d{1,16}(\.\d{1,12})?$"


class PersonalPortfolioCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    base_currency: str = Field(pattern=r"^[A-Z]{3}$")
    idempotency_key: str = Field(min_length=1, max_length=128)


class PersonalTransactionRequest(BaseModel):
    """Money and quantities are decimal *strings*: a JSON float is rejected rather than silently rounded."""

    transaction_type: Literal["DEPOSIT", "WITHDRAWAL", "BUY", "SELL", "DIVIDEND", "INTEREST", "FEE", "SPLIT"]
    trade_date: date
    instrument_id: str | None = Field(default=None, max_length=200)
    quantity: str | None = Field(default=None, pattern=_DECIMAL_TEXT)
    price: str | None = Field(default=None, pattern=_DECIMAL_TEXT)
    fee: str | None = Field(default=None, pattern=_DECIMAL_TEXT)
    amount: str | None = Field(default=None, pattern=_DECIMAL_TEXT)
    split_new: int | None = Field(default=None, strict=True)
    split_old: int | None = Field(default=None, strict=True)
    note: str | None = Field(default=None, max_length=500)
    idempotency_key: str = Field(min_length=1, max_length=128)


class PersonalCorrectionRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    idempotency_key: str = Field(min_length=1, max_length=128)
    replacement: PersonalTransactionRequest | None = None


class PersonalValuationRequest(BaseModel):
    instrument_id: str = Field(min_length=1, max_length=200)
    price: str = Field(pattern=_DECIMAL_TEXT)
    as_of: date
    note: str | None = Field(default=None, max_length=500)
    idempotency_key: str = Field(min_length=1, max_length=128)


def _personal_input(request: PersonalTransactionRequest) -> TransactionInput:
    return TransactionInput(request.transaction_type, request.trade_date, request.instrument_id, request.quantity,
                            request.price, request.fee, request.amount, request.note, request.split_new, request.split_old)


class ExposureRequest(BaseModel):
    instrument_id: str
    notional: str = Field(pattern=_DECIMAL_TEXT)
    asset_class: str
    sector: str


class PortfolioRiskRequest(BaseModel):
    """Decimal strings, as in the personal-portfolio routes: a JSON number is rejected."""

    equity: str = Field(pattern=_DECIMAL_TEXT)
    exposures: list[ExposureRequest]
    shocks: dict[str, Annotated[str, Field(pattern=_DECIMAL_TEXT)]]
    maximum_gross_notional: str = Field(pattern=_DECIMAL_TEXT)
    maximum_single_weight: str = Field(pattern=_DECIMAL_TEXT)
    maximum_scenario_loss: str = Field(pattern=_DECIMAL_TEXT)


class ReturnIngestionCadenceRequest(BaseModel):
    account_id: str = Field(min_length=1, max_length=120)
    provider: str = Field(min_length=1, max_length=120)
    interval_seconds: int = Field(gt=0, le=31_536_000)
    grace_seconds: int = Field(ge=0, le=31_536_000)


class FundamentalMaterializationRequest(BaseModel):
    instrument_id: str = Field(min_length=1, max_length=120)
    as_of: datetime
    fact_names: list[str] = Field(min_length=1, max_length=100)
    idempotency_key: str = Field(min_length=1, max_length=200)


class TerminalCommandRequest(BaseModel):
    """A research terminal command: a closed-set kind, explicit inputs, an idempotency key."""

    kind: str = Field(min_length=1, max_length=40)
    inputs: dict[str, object]
    idempotency_key: str = Field(min_length=1, max_length=200)


class BacktestLaunchRequest(BaseModel):
    strategy_id: UUID
    dataset_version: str = Field(min_length=1, max_length=120)
    parameters: dict[str, object]
    closes: list[str] = Field(min_length=2, max_length=2_000)
    # Required: a cost that was left out is not a cost of zero. A caller who means zero writes it.
    fixed_per_turnover: str
    percentage_per_turnover: str
    spread_fraction_per_turnover: str
    pessimistic_cost_multiplier: str
    # Required: 365 daily bars make a year in a market that never closes, 252 in one with sessions.
    periods_per_year: int = Field(ge=1, le=525_960)
    walk_forward_train_size: int | None = Field(default=None, ge=1, le=1_999)
    walk_forward_validation_size: int | None = Field(default=None, ge=1, le=1_999)
    walk_forward_test_size: int | None = Field(default=None, ge=1, le=1_999)
    walk_forward_step: int | None = Field(default=None, ge=1, le=1_999)
    walk_forward_purge: int | None = Field(default=None, ge=0, le=1_999)
    walk_forward_embargo: int | None = Field(default=None, ge=0, le=1_999)
    idempotency_key: str = Field(min_length=1, max_length=200)


class StrategyCreateRequest(BaseModel):
    strategy_version: str = Field(min_length=1, max_length=120); family: str = Field(min_length=1, max_length=80); hypothesis: str = Field(min_length=1, max_length=2_000)
    required_datasets: list[str] = Field(min_length=1, max_length=100); feature_versions: list[str] = Field(min_length=1, max_length=100)
    universe_rules: str = Field(min_length=1, max_length=2_000); entry_logic: str = Field(min_length=1, max_length=2_000); exit_logic: str = Field(min_length=1, max_length=2_000); sizing_policy: str = Field(min_length=1, max_length=2_000); risk_policy: str = Field(min_length=1, max_length=2_000); cost_model_version: str = Field(min_length=1, max_length=120); capacity_model: str = Field(min_length=1, max_length=2_000)
    expected_regimes: list[str] = Field(min_length=1, max_length=50); parameter_schema: dict[str, str] = Field(min_length=1, max_length=100); failure_conditions: list[str] = Field(min_length=1, max_length=100); limitations: list[str] = Field(min_length=1, max_length=100); idempotency_key: str = Field(min_length=1, max_length=200)


class OperatorEvidenceReference(BaseModel):
    id: str
    kind: str


class OperatorEvidenceState(BaseModel):
    """Stable, read-only dashboard contract; no client derives operational truth."""

    id: str
    status: str
    version: str
    source: str
    as_of: str
    freshness: str
    limitations: list[str]
    evidence_references: list[OperatorEvidenceReference]
    details: dict[str, object]


class CommandCenterResponse(BaseModel):
    id: str
    status: str
    version: str
    source: str
    as_of: str
    freshness: str
    limitations: list[str]
    evidence_references: list[OperatorEvidenceReference]
    platform_mode: str
    live_trading_enabled: bool
    states: list[OperatorEvidenceState]


def _serialize(event: AuditEvent) -> AuditEventResponse:
    return AuditEventResponse(
        event_id=str(event.event_id),
        event_type=event.event_type,
        occurred_at=event.occurred_at.isoformat(),
        actor=event.actor,
        payload=event.payload,
    )


_REDACTED_PAYLOAD_KEY_MARKERS = (
    "token", "password", "secret", "dsn", "credential", "authorization",
    "api_key", "apikey", "access_key", "private_key", "session",
)


def _redact_payload(payload: dict[str, object]) -> dict[str, object]:
    """Typed-safe projection of an audit payload: strip keys that look secret-shaped.

    Only a shallow, defensive redaction -- audit payloads are operator-authored free-form
    metadata, never raw request/response bodies, so this is a safety net, not a parser.
    """
    safe: dict[str, object] = {}
    for key, value in payload.items():
        lowered = key.casefold()
        if any(marker in lowered for marker in _REDACTED_PAYLOAD_KEY_MARKERS):
            safe[key] = "REDACTED"
        elif isinstance(value, dict):
            safe[key] = _redact_payload(value)
        else:
            safe[key] = value
    return safe


AUDIT_IMMUTABILITY_GUARANTEE = (
    "Append-only SQLite table with no update or delete operation exposed by this store or "
    "API. This is a development-grade guarantee, not the PostgreSQL BEFORE UPDATE/DELETE "
    "immutability trigger used elsewhere on this platform (see kill_switch_events, "
    "broker_sync_events, paper_order_intents)."
)


class AuditEventProjection(BaseModel):
    event_id: str
    event_type: str
    actor: str
    occurred_at: str
    payload: dict[str, object]


class AuditEventDiscoveryPage(BaseModel):
    state: str
    items: list[AuditEventProjection]
    page: PageInfo
    audit_authority: str = "SQLITE_APPEND_ONLY_STORE"
    immutability_guarantee: str = AUDIT_IMMUTABILITY_GUARANTEE
    mutation_route_exposed_by_dashboard: bool = False


def _audit_projection(event: AuditEvent) -> AuditEventProjection:
    return AuditEventProjection(
        event_id=str(event.event_id),
        event_type=event.event_type,
        actor=event.actor,
        occurred_at=event.occurred_at.isoformat(),
        payload=_redact_payload(event.payload),
    )


def _research_output_response(item: AgentResearchOutput) -> dict[str, object]:
    return {
        "output_id": str(item.output_id),
        "instrument_id": item.instrument_id,
        "role": item.role.value,
        "created_at": item.created_at.isoformat(),
        "facts": item.facts,
        "inferences": item.inferences,
        "source_references": item.source_references,
        "confidence": item.confidence,
        "missing_data": item.missing_data,
        "contradicts_output_ids": [str(value) for value in item.contradicts_output_ids],
        "prompt_version": item.prompt_version,
        "model_version": item.model_version,
    }


def build_app(
    config: PlatformConfig | None = None,
    audit_store: AuditStore | None = None,
    authenticator: OperatorAuthentication | None = None,
    rate_limiter: InMemoryRateLimiter | None = None,
    metrics: MetricsRegistry | None = None,
    return_history: SQLitePortfolioReturnStore | None = None,
    investment_store: SQLiteInvestmentStore | None = None,
    fundamental_store: SQLiteFundamentalStore | None = None,
    alert_store: SQLiteOperationalAlertStore | PostgresOperationalAlertStore | None = None,
    agent_research_store: SQLiteAgentResearchStore | None = None,
    paper_oms: SQLitePaperOms | PostgresPaperOms | None = None,
    risk_decisions: SQLiteRiskDecisionStore | None = None,
    strategy_registry: SQLiteStrategyRegistry | None = None,
    experiment_store: SQLiteExperimentStore | None = None,
    promotion_ledger: SQLitePromotionLedger | None = None,
    operator_dashboard_queries: PostgresOperatorDashboardQueries | None = None,
    authorization_decision_sink: AuthorizationDecisionSink | None = None,
    capture_archive_root: Path | None = None,
    universe_capture_archive_root: Path | None = None,
    research_data_root: Path | None = None,
    share_price_root: Path | None = None,
    forward_tracking_root: Path | None = None,
    pilot_snapshot_root: Path | None = None,
    auto_search_root: Path | None = None,
    terminal_commands: PostgresTerminalCommandLedgerV1 | None = None,
    personal_portfolio: PostgresPersonalPortfolioStoreV1 | None = None,
    personal_watchlist: PostgresPersonalWatchlistV1 | None = None,
    personal_price_alerts: PostgresPriceAlertsV1 | None = None,
    personal_portfolio_combined: PostgresCombinedPortfoliosV1 | None = None,
    personal_trade_journal: PostgresPersonalTradeJournalV1 | None = None,
    personal_saved_screens: PostgresPersonalSavedScreensV1 | None = None,
    personal_idea_log: PostgresPersonalIdeaLogV1 | None = None,
    strategy_log: PostgresStrategyLogV1 | None = None,
    strategy_searches: PostgresStrategySearchesV1 | None = None,
    prop_firm_rulebooks: PostgresRulebookLogV1 | None = None,
    evidence_vault: Path | None = None,
    history_root: Path | None = None,
    research_registry: ResearchRegistryV1 | None = None,
    campaign_root: Path | None = None,
) -> FastAPI:
    platform_config = config or PlatformConfig()
    store = audit_store or SQLiteAuditStore()
    protected_deployment = platform_config.environment in {"paper", "production"}
    app = FastAPI(
        title="Trade Investing Panel",
        version="0.1.0",
        docs_url=None if protected_deployment else "/docs",
        redoc_url=None if protected_deployment else "/redoc",
        openapi_url=None if protected_deployment else "/openapi.json",
    )
    app.add_middleware(
        SecurityHeadersMiddleware,
        production=platform_config.environment == "production",
    )
    selected_authenticator = authenticator or OperatorAuthenticator.from_environment()
    if (
        selected_authenticator.requires_durable_authorization_audit
        and not getattr(authorization_decision_sink, "durable", False)
    ):
        raise ValueError("external_session_requires_durable_authorization_audit")
    app.state.authenticator = selected_authenticator
    app.state.authorization_decision_sink = authorization_decision_sink
    app.state.rate_limiter = rate_limiter or InMemoryRateLimiter()
    app.state.metrics = metrics or MetricsRegistry()
    app.state.event_logger = StructuredEventLogger()
    app.state.return_history = return_history
    app.state.investment_store = investment_store
    app.state.fundamental_store = fundamental_store
    app.state.alert_store = alert_store
    app.state.agent_research_store = agent_research_store
    app.state.paper_oms = paper_oms
    app.state.risk_decisions = risk_decisions
    app.state.strategy_registry = strategy_registry
    app.state.experiment_store = experiment_store
    app.state.promotion_ledger = promotion_ledger
    app.state.operator_dashboard_queries = operator_dashboard_queries
    app.state.capture_archive_root = capture_archive_root
    app.state.universe_capture_archive_root = universe_capture_archive_root
    app.state.partition_status_cache = PartitionStatusCacheV1()
    app.state.research_data_root = research_data_root
    app.state.share_prices = SharePriceShelfV1(share_price_root)
    app.state.forward_tracking_root = forward_tracking_root
    app.state.pilot_snapshot_root = pilot_snapshot_root
    app.state.auto_search_root = auto_search_root
    app.state.evidence_vault = evidence_vault
    app.state.history_root = history_root
    app.state.research_registry = research_registry
    app.state.campaign_root = campaign_root
    app.state.terminal_commands = terminal_commands
    app.state.personal_portfolio = personal_portfolio
    app.state.personal_watchlist = personal_watchlist
    app.state.personal_price_alerts = personal_price_alerts
    if personal_price_alerts is not None:
        personal_price_alerts.use_share_prices(app.state.share_prices)
    app.state.personal_portfolio_combined = personal_portfolio_combined
    for portfolios in (personal_portfolio, personal_portfolio_combined):
        if portfolios is not None:
            portfolios.use_share_prices(app.state.share_prices)
    if operator_dashboard_queries is not None:
        operator_dashboard_queries.use_share_prices(app.state.share_prices)
    app.state.personal_trade_journal = personal_trade_journal
    app.state.personal_saved_screens = personal_saved_screens
    app.state.personal_idea_log = personal_idea_log
    app.state.strategy_log = strategy_log
    app.state.strategy_searches = strategy_searches
    app.state.prop_firm_rulebooks = prop_firm_rulebooks
    app.include_router(trade_planner_router)
    app.include_router(challenge_odds_router)
    app.include_router(drawdown_odds_router)
    app.include_router(liquidation_price_router)
    app.include_router(valuation_calculator_router)
    app.include_router(personal_watchlist_router)
    app.include_router(personal_price_alerts_router)
    app.include_router(personal_portfolio_combined_router)
    app.include_router(personal_trade_journal_router)
    app.include_router(personal_saved_screens_router)
    app.include_router(personal_idea_log_router)
    app.include_router(personal_portfolio_rebalance_router)
    app.include_router(personal_portfolio_stress_router)
    app.include_router(personal_portfolio_performance_router)

    @app.get("/health/live")
    def liveness() -> dict[str, str]:
        """Cheap process health only -- never touches the database. Must stay bounded."""
        app.state.metrics.increment("health.liveness.requests")
        return {"status": "ok"}

    def emergency_stop_state(now: str) -> OperatorEvidenceState:
        """An active stop is BLOCKED. A log that cannot be read is an error, never "not active"."""
        queries = app.state.operator_dashboard_queries
        if queries is None:
            return OperatorEvidenceState(
                id="kill-switch", status="UNAVAILABLE", version="kill-switch-v1",
                source="not_configured", as_of=now, freshness="NO_CONFIGURED_SOURCE",
                limitations=["No kill-switch authority is wired into this API process."],
                evidence_references=[], details={},
            )
        try:
            stop = queries.emergency_stop()
        except DashboardQueryError:
            return OperatorEvidenceState(
                id="kill-switch", status="ERROR", version="kill-switch-v1", source="kill_switch_events", as_of=now,
                freshness="QUERY_FAILED", limitations=["The log could not be read, so it is not known whether a stop is active."],
                evidence_references=[], details={},
            )
        return OperatorEvidenceState(
            id="kill-switch", status="BLOCKED" if stop.active else "AVAILABLE", version="kill-switch-v1",
            source="kill_switch_events", as_of=now, freshness="QUERY_AT_REQUEST",
            limitations=["Read-only. This API cannot switch the stop."],
            evidence_references=[], details=stop.model_dump(mode="json"),
        )

    @app.get("/operator-dashboard/command-center", response_model=CommandCenterResponse)
    def command_center(_: None = Depends(protected_operator)) -> CommandCenterResponse:
        """Read-only operating evidence.  Absence is preserved as unavailable evidence."""
        now = datetime.now(timezone.utc).isoformat()
        active_alerts = [] if app.state.alert_store is None else app.state.alert_store.active()
        critical_alerts = [item for item in active_alerts if item.severity.value == "CRITICAL"]
        persistence_status = (
            "POSTGRES_CONFIGURED"
            if platform_config.persistence_target is PersistenceTarget.POSTGRES
            else "SQLITE_NON_PRODUCTION"
        )
        states = [
            OperatorEvidenceState(
                id="database-authority", status=persistence_status, version="platform-config-v1",
                source="platform_config", as_of=now, freshness="CONFIGURATION_AT_REQUEST",
                limitations=["Configuration is not a database connectivity probe."],
                evidence_references=[], details={"persistence_target": platform_config.persistence_target.value},
            ),
            OperatorEvidenceState(
                id="live-trading", status="DISABLED", version="platform-config-v1",
                source="platform_config", as_of=now, freshness="CONFIGURATION_AT_REQUEST",
                limitations=["This build prohibits live execution."], evidence_references=[],
                details={"live_trading_enabled": False, "paper_trading_enabled": platform_config.paper_trading_enabled},
            ),
            OperatorEvidenceState(
                id="critical-alerts", status="AVAILABLE" if app.state.alert_store is not None else "UNAVAILABLE",
                version="operational-alerts-v1", source="operational_alert_store", as_of=now,
                freshness="QUERY_AT_REQUEST" if app.state.alert_store is not None else "NO_CONFIGURED_SOURCE",
                limitations=[] if app.state.alert_store is not None else ["Operational alert store is not configured."],
                evidence_references=[OperatorEvidenceReference(id=str(item.alert_id), kind="operational_alert") for item in critical_alerts],
                details={"active_critical_alert_count": len(critical_alerts)},
            ),
            OperatorEvidenceState(
                id="recovery-reconciliation", status="UNAVAILABLE", version="recovery-v1",
                source="not_configured", as_of=now, freshness="NO_CONFIGURED_SOURCE",
                limitations=["No recovery or reconciliation authority is wired into this API process."],
                evidence_references=[], details={},
            ),
            emergency_stop_state(now),
            OperatorEvidenceState(
                id="backup-restore", status="UNAVAILABLE", version="backup-restore-v1",
                source="not_configured", as_of=now, freshness="NO_CONFIGURED_SOURCE",
                limitations=["No backup or restore-drill authority is wired into this API process."],
                evidence_references=[], details={},
            ),
            OperatorEvidenceState(
                id="ci-build", status="UNAVAILABLE", version="ci-evidence-v1",
                source="not_configured", as_of=now, freshness="NO_CONFIGURED_SOURCE",
                limitations=["This runtime has no configured immutable CI evidence source."],
                evidence_references=[], details={},
            ),
        ]
        if app.state.operator_dashboard_queries is not None:
            try:
                for summary in app.state.operator_dashboard_queries.command_summaries():
                    states.append(OperatorEvidenceState(
                        id=summary.id, status=summary.status, version="postgres-authority-v1",
                        source="postgresql", as_of=now if summary.as_of is None else summary.as_of.isoformat(),
                        freshness="LATEST_PERSISTED_RECORD", limitations=[],
                        evidence_references=[] if summary.evidence_id is None else [
                            OperatorEvidenceReference(id=summary.evidence_id, kind=summary.id)
                        ], details={"detail": summary.detail},
                    ))
            except DashboardQueryError:
                states.append(OperatorEvidenceState(
                    id="postgres-authorities", status="ERROR", version="postgres-authority-v1",
                    source="postgresql", as_of=now, freshness="QUERY_FAILED",
                    limitations=["Authoritative dashboard evidence could not be read."],
                    evidence_references=[], details={},
                ))
        return CommandCenterResponse(
            id="command-center", status="AVAILABLE", version="operator-dashboard-v1",
            source="trade_platform.api", as_of=now, freshness="QUERY_AT_REQUEST",
            limitations=["Evidence reflects only authorities injected into this API process."],
            evidence_references=[], platform_mode=platform_config.environment,
            live_trading_enabled=False, states=states,
        )

    def dashboard_queries() -> PostgresOperatorDashboardQueries:
        service = app.state.operator_dashboard_queries
        if service is None:
            raise HTTPException(status_code=503, detail="PostgreSQL dashboard authority unavailable.")
        return service

    def read_dashboard(call: Callable[[], object]) -> object:
        try:
            return call()
        except DashboardObjectNotFound as error:
            raise HTTPException(status_code=404, detail="Dashboard evidence not found.") from error
        except DashboardQueryError as error:
            raise HTTPException(status_code=503, detail="Dashboard evidence unavailable.") from error

    @app.get("/operator-dashboard/daily-summary", response_model=DailySummaryView)
    def dashboard_daily_summary(
        day: date | None = Query(default=None), _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        now = datetime.now(timezone.utc)
        if day is not None and day > now.date():
            raise HTTPException(status_code=422, detail="The day has not come yet.")
        return read_dashboard(lambda: queries.daily_summary(now=now, day=day))

    @app.get("/operator-dashboard/workspace-references", response_model=DashboardWorkspaceReferences)
    def dashboard_workspace_references(
        _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Read only deterministic defaults; no arbitrary database search."""
        return read_dashboard(queries.workspace_references)

    @app.get("/operator-dashboard/instruments", response_model=InstrumentDiscoveryPage)
    def dashboard_instruments(
        query: str | None = Query(default=None, min_length=1, max_length=160),
        asset_class: str | None = Query(default=None, min_length=1, max_length=40),
        lifecycle_status: str | None = Query(default=None, min_length=1, max_length=40),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.instruments(
            query=query, asset_class=asset_class, lifecycle_status=lifecycle_status, limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/screener", response_model=ScreenerView)
    def dashboard_screener(
        query: str | None = Query(default=None, min_length=1, max_length=160),
        asset_class: Literal["EQUITY", "ETF"] | None = Query(default=None),
        filter: list[str] = Query(default=[], max_length=MAX_SCREENER_FILTERS, description="metric:operator:value"),
        sort: str | None = Query(default=None, max_length=80, description="symbol|metric[:asc|desc]"),
        instrument_id: list[str] = Query(default=[], max_length=MAX_SCREENER_IDS, description="Explicit instrument set (comparison or watch list)."),
        as_of: datetime | None = Query(default=None, description="Timezone-aware instant applied to both clocks."),
        limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Read-only equity/ETF screener over the fundamentals workspace's own ratios; no score, no signal."""
        if as_of is not None and (as_of.tzinfo is None or as_of.utcoffset() is None):
            raise HTTPException(status_code=422, detail="as_of_must_be_timezone_aware")
        try:
            parsed_filters = parse_filters_v1(filter)
            parsed_sort = parse_sort_v1(sort)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        instant = as_of if as_of is not None else datetime.now(timezone.utc)
        return read_dashboard(lambda: queries.screener(
            as_of=instant, query=query, asset_class=asset_class, filters=parsed_filters, sort=parsed_sort,
            instrument_ids=tuple(instrument_id), limit=limit, offset=offset))

    @app.get("/operator-dashboard/share-price-board", response_model=SharePriceBoardView)
    def dashboard_share_price_board(
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """The newest recorded close of every share and fund, read from the licensed store and never stored."""
        return read_dashboard(lambda: queries.share_price_board(as_of=datetime.now(timezone.utc)))

    @app.get("/operator-dashboard/investment-opportunities", response_model=InvestmentOpportunitiesView)
    def dashboard_investment_opportunities(
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Every company on file under the same seven questions, in the order of a rule the answer spells out. Not a signal."""
        return read_dashboard(lambda: queries.investment_opportunities(as_of=datetime.now(timezone.utc)))

    @app.get("/operator-dashboard/share-price-chart", response_model=SharePriceChartView)
    def dashboard_share_price_chart(
        instrument_id: str = Query(min_length=1, max_length=240),
        as_of: datetime | None = Query(default=None, description="Timezone-aware instant; default now."),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Recorded daily prices of one share or fund, split-adjusted, read from the licensed store and never stored."""
        if as_of is not None and (as_of.tzinfo is None or as_of.utcoffset() is None):
            raise HTTPException(status_code=422, detail="as_of_must_be_timezone_aware")
        instant = as_of if as_of is not None else datetime.now(timezone.utc)
        return read_dashboard(lambda: queries.share_price_chart(instrument_id=instrument_id, as_of=instant))

    @app.get("/operator-dashboard/fundamentals/{instrument_id:path}", response_model=FundamentalsWorkspaceView)
    def dashboard_fundamentals(
        instrument_id: str,
        as_of: datetime | None = Query(default=None, description="Timezone-aware instant applied to both clocks; default now."),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Read-only company fundamentals (statement history, ratios, provenance) from admitted PIT filings.

        Ratios and line items are the ratio engine's own; valuation stays UNAVAILABLE without verified market evidence.
        """
        if as_of is not None and (as_of.tzinfo is None or as_of.utcoffset() is None):
            raise HTTPException(status_code=422, detail="as_of_must_be_timezone_aware")
        instant = as_of if as_of is not None else datetime.now(timezone.utc)
        return read_dashboard(lambda: queries.fundamentals_workspace(instrument_id=instrument_id, as_of=instant))

    @app.get("/operator-dashboard/instruments/{instrument_id:path}", response_model=InstrumentDetailView)
    def dashboard_instrument(
        instrument_id: str, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.instrument(instrument_id))

    @app.get("/operator-dashboard/historical-datasets", response_model=HistoricalDatasetPage)
    def dashboard_historical_datasets(
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.historical_datasets(limit=limit, offset=offset))

    @app.get("/operator-dashboard/evidence-catalog", response_model=EvidenceCatalogView)
    def dashboard_evidence_catalog(
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Sources, tier ceilings and catalogued datasets. Never a tier verdict."""
        return read_dashboard(queries.evidence_catalog)

    def research_windows_or_none() -> list[dict[str, Any]] | None:
        """The research window catalogue, or ``None`` when it is not configured or unreadable."""
        try:
            return read_window_catalogue_v1(app.state.research_data_root)
        except (OSError, ValueError, KeyError):
            return None

    @app.get("/operator-dashboard/strategy-lab/studies", response_model=StrategyLabStudyPage)
    def dashboard_strategy_lab_studies(
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        strategy_family: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$"),
        instrument: str | None = Query(default=None, min_length=1, max_length=32, pattern=r"^[A-Z0-9]+$"),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """R4.5: registered studies with progress; every one NON_AUTHORITATIVE and not promotable.

        The instrument is resolved through the research window catalogue only; filtering
        by instrument without a readable catalogue fails closed (503), never by label.
        """
        windows = research_windows_or_none()
        if instrument is not None and windows is None:
            raise HTTPException(status_code=503, detail="Research window catalogue unavailable.")
        return read_dashboard(lambda: queries.strategy_lab_studies(
            limit=limit, offset=offset, strategy_family=strategy_family, instrument=instrument, windows=windows))

    @app.get("/operator-dashboard/strategy-lab/studies/{study_id}", response_model=StrategyLabStudyDetailView)
    def dashboard_strategy_lab_study(
        study_id: UUID, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """R4.5: study identity, manifests, frozen sets, Decimal reruns, recorded states and economics."""
        windows = research_windows_or_none()
        return read_dashboard(lambda: queries.strategy_lab_study(study_id, windows=windows))

    @app.get("/operator-dashboard/strategy-lab/studies/{study_id}/trials", response_model=StrategyLabTrialPage)
    def dashboard_strategy_lab_trials(
        study_id: UUID,
        limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0, le=100_000),
        sort: str = Query(default="ordinal", min_length=1, max_length=64, pattern=r"^(ordinal|[a-z][a-z0-9_]{0,63})$"),
        direction: Literal["asc", "desc"] = Query(default="asc"),
        outcome: Literal["ALL", "EVALUATED", "INADMISSIBLE_PARAMETERS", "PENDING"] = Query(default="ALL"),
        frozen_only: bool = Query(default=False),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Stage B.1.2a: trials sorted, filtered and paged server-side; metrics verbatim, search tier, gross."""
        return read_dashboard(lambda: queries.strategy_lab_trials(
            study_id, limit=limit, offset=offset, sort=sort, direction=direction, outcome=outcome,
            frozen_only=frozen_only))

    @app.get("/operator-dashboard/strategy-lab/studies/{study_id}/trials/{trial_id}",
             response_model=StrategyLabTrialDetailView)
    def dashboard_strategy_lab_trial(
        study_id: UUID, trial_id: UUID, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Stage B.1.2a: one trial's stored search metrics and every recorded Decimal rerun lag."""
        return read_dashboard(lambda: queries.strategy_lab_trial(study_id, trial_id))

    @app.get("/operator-dashboard/strategy-lab/studies/{study_id}/heatmap", response_model=StrategyLabHeatmapView)
    def dashboard_strategy_lab_heatmap(
        study_id: UUID,
        x: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]{0,63}$"),
        y: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]{0,63}$"),
        metric: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]{0,63}$"),
        fixed: list[str] = Query(default=[], max_length=16),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Stage B.1.2b: a stored metric over two recorded parameters; the rest fixed as ``fixed=name:value``.

        Never picks a best trial and never aggregates: an unfixed parameter is
        ``SELECTION_REQUIRED``, a cell with several matching trials is ``AMBIGUOUS``.
        """
        chosen: dict[str, str] = {}
        for item in fixed:
            match = re.fullmatch(r"([a-z][a-z0-9_]{0,63}):([A-Za-z0-9_.\-]{1,64})", item)
            if match is None or match.group(1) in chosen:
                raise HTTPException(status_code=422, detail="Fixed parameters must be unique name:value pairs.")
            chosen[match.group(1)] = match.group(2)
        return read_dashboard(lambda: queries.strategy_lab_heatmap(study_id, x=x, y=y, metric=metric, fixed=chosen))

    @app.get("/operator-dashboard/strategy-lab/studies/{study_id}/break-even-distribution",
             response_model=StrategyLabBreakEvenDistributionView)
    def dashboard_strategy_lab_break_even_distribution(
        study_id: UUID, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Stage B.1.2b: every evaluated trial's recorded break-even cost, counted by sign and bin (gross)."""
        return read_dashboard(lambda: queries.strategy_lab_break_even_distribution(study_id))

    @app.get("/operator-dashboard/strategy-lab/studies/{study_id}/robustness",
             response_model=StrategyLabParameterRobustnessView)
    def dashboard_strategy_lab_robustness(
        study_id: UUID,
        metric: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]{0,63}$"),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Parameter-neighbourhood description of recorded gross results: no verdict, holdout not read."""
        return read_dashboard(lambda: queries.strategy_lab_parameter_robustness(study_id, metric=metric))

    @app.get("/operator-dashboard/opportunity-review", response_model=OpportunityReviewPage)
    def dashboard_opportunity_review(
        limit: int = Query(default=50, ge=1, le=100),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Bounded review queue of missing evidence per instrument/candidate; no rank, score, size or side."""
        return read_dashboard(lambda: queries.opportunity_review(limit=limit))

    @app.get("/operator-dashboard/research-terminal/overview", response_model=TerminalOverview)
    def dashboard_terminal_overview(
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """UI-2 command center: counts, cycle state, open owner gates and the authority legend."""
        return read_dashboard(queries.terminal_overview)

    @app.get("/operator-dashboard/research-terminal/reruns", response_model=list[RerunView])
    def dashboard_terminal_reruns(
        limit: int = Query(default=50, ge=1, le=200),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """UI-2: Decimal authority reruns (selection authority only; economics gross and conditional)."""
        return read_dashboard(lambda: queries.terminal_reruns(limit=limit))

    @app.get("/operator-dashboard/research-terminal/walk-forward", response_model=list[WalkForwardView])
    def dashboard_terminal_walk_forward(
        limit: int = Query(default=50, ge=1, le=200), study_id: UUID | None = Query(default=None),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """C.1.1 walk-forward reports: WALK_FORWARD_DEVELOPMENT / SEARCH_NON_AUTHORITATIVE / GROSS_NON_PROMOTABLE."""
        return read_dashboard(lambda: queries.terminal_walk_forward(limit=limit, study_id=study_id))

    @app.get("/operator-dashboard/research-terminal/walk-forward/{report_hash}", response_model=WalkForwardView)
    def dashboard_terminal_walk_forward_report(
        report_hash: str = PathParam(pattern=r"^[0-9a-f]{64}$"),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """One recorded walk-forward report by content hash (development evidence, never validation)."""
        return read_dashboard(lambda: queries.terminal_walk_forward_report(report_hash))

    @app.get("/operator-dashboard/research-terminal/candidates", response_model=list[CandidateLifecycleView])
    def dashboard_terminal_candidates(
        limit: int = Query(default=50, ge=1, le=100),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Per-candidate lifecycle readiness, blockers and exit criteria (AUTHORIZED vs DRAFT); never a decision."""
        return read_dashboard(lambda: queries.terminal_candidates(limit=limit))

    @app.get("/operator-dashboard/research-terminal/candidates/{study_id}/{trial_id}",
             response_model=CandidateLifecycleView)
    def dashboard_terminal_candidate(
        study_id: UUID, trial_id: UUID,
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """One candidate: study -> rerun -> walk-forward -> readiness -> incubation identities and blockers."""
        return read_dashboard(lambda: queries.terminal_candidate(study_id, trial_id))

    @app.get("/operator-dashboard/research-terminal/candidates/{study_id}/{trial_id}/paper-evidence",
             response_model=CandidatePaperEvidenceView)
    def dashboard_terminal_candidate_paper_evidence(
        study_id: UUID, trial_id: UUID,
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """One candidate's fill parity, forward funding, paper economics and paper risk, from stored rows only.

        NOT_LOADED / NON_COSTABLE are stated, never defaulted; economics are a return per unit of
        notional (never money) and risk assesses only a recorded target under a bound account.
        """
        return read_dashboard(lambda: queries.terminal_candidate_paper_evidence(study_id, trial_id))

    @app.get("/operator-dashboard/research-terminal/compare", response_model=ComparisonView)
    def dashboard_terminal_compare(
        study_id: list[UUID] = Query(),
        sort_dimension: Literal["SEARCH", "DECIMAL_BASELINE"] | None = Query(default=None),
        sort_metric: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]{0,63}$"),
        sort_direction: Literal["ASC", "DESC"] | None = Query(default=None),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Frozen candidates of the selected studies side by side, from recorded evidence only.

        No composite score and no default order: a sort is one operator-chosen recorded
        metric in an explicit direction, all three parameters or none. Each study's
        latest recorded frozen set is resolved and re-derived server-side.
        """
        if not 1 <= len(study_id) <= COMPARISON_MAX_STUDIES_V1 or len(set(study_id)) != len(study_id):
            raise HTTPException(status_code=422, detail="Select 1-20 distinct studies.")
        chosen = (sort_dimension, sort_metric, sort_direction)
        if any(value is not None for value in chosen) and any(value is None for value in chosen):
            raise HTTPException(status_code=422, detail="A sort needs a dimension, a metric and a direction.")
        sort = None if sort_dimension is None or sort_metric is None or sort_direction is None else ComparisonSortV1(
            SortDimensionV1(sort_dimension), sort_metric, sort_direction)
        return read_dashboard(lambda: queries.terminal_comparison(study_ids=list(study_id), sort=sort))

    @app.get("/operator-dashboard/research-terminal/validation", response_model=ValidationView)
    def dashboard_terminal_validation(
        limit: int = Query(default=200, ge=1, le=500),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """UI-2: holdout state of the current cycle and the recorded candidate states."""
        return read_dashboard(lambda: queries.terminal_validation(limit=limit))

    @app.get("/operator-dashboard/research-terminal/signals", response_model=list[LiveSignalView])
    def dashboard_terminal_signals(
        limit: int = Query(default=100, ge=1, le=500),
        symbol: str | None = Query(default=None, min_length=1, max_length=32, pattern=r"^[A-Z0-9]+$"),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """UI-2: recent live signals; every one a NOT_VALIDATED proposal."""
        from .bybit_forward_settled_funding_v1 import CANONICAL_SYMBOLS_V1

        if symbol is not None and symbol not in CANONICAL_SYMBOLS_V1:
            raise HTTPException(status_code=422, detail="Unsupported terminal signal symbol.")
        return read_dashboard(lambda: queries.terminal_signals(limit=limit, symbol=symbol))

    @app.get("/operator-dashboard/research-terminal/accounts", response_model=list[AccountView])
    def dashboard_terminal_accounts(
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """UI-2: account contexts and their latest policy status (OR-11)."""
        return read_dashboard(queries.terminal_accounts)

    @app.get("/operator-dashboard/research-terminal/incubation", response_model=IncubationView)
    def dashboard_terminal_incubation(
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """UI-2: the paper incubation report (unit exposure, gross, never cost-complete)."""
        return read_dashboard(queries.terminal_incubation)

    @app.get("/operator-dashboard/research-terminal/activation", response_model=ActivationReadiness)
    def dashboard_terminal_activation(
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Activation readiness: READY/BLOCKED for each next action, with exact owner gates and identities."""
        try:
            windows = read_window_catalogue_v1(app.state.research_data_root)
        except (OSError, ValueError, KeyError) as error:
            raise HTTPException(status_code=503, detail="Research window catalogue unavailable.") from error
        return read_dashboard(lambda: queries.terminal_activation(windows=windows))

    @app.get("/operator-dashboard/research-terminal/paper-account")
    def dashboard_terminal_paper_account(
        account_id: str = Query(min_length=3, max_length=64, pattern=r"^[a-z][a-z0-9_-]{2,63}$"),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """R10.2 paper account ledger plus its authoritative policy resolution and the paper risk verdict of
        each candidate's latest recorded target (a simulation; never execution authority)."""
        return read_dashboard(lambda: queries.terminal_paper_account(account_id))

    @app.get("/operator-dashboard/research-terminal/commands", response_model=list[CommandView])
    def dashboard_terminal_commands(
        limit: int = Query(default=50, ge=1, le=200),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Recent terminal commands and their latest outcome (REQUESTED / BLOCKED / ... / SUCCEEDED)."""
        return read_dashboard(lambda: queries.terminal_commands(limit=limit))

    def submit_terminal_command(request: TerminalCommandRequest, subject: str, *, owner: bool) -> CommandView:
        ledger = app.state.terminal_commands
        queries = app.state.operator_dashboard_queries
        if ledger is None or queries is None:
            raise HTTPException(status_code=503, detail="Terminal command authority unavailable.")
        if (request.kind in OWNER_KINDS) != owner:
            raise HTTPException(status_code=403, detail="This command kind needs the other command endpoint.")
        try:
            inputs = parse_inputs_v1(request.kind, request.inputs)
            readiness = queries.terminal_activation(windows=read_window_catalogue_v1(app.state.research_data_root),
                                                    cycle_id=readiness_cycle_v1(request.kind, inputs))
            view = ledger.request(request.kind, inputs, idempotency_key=request.idempotency_key,
                                  requested_by=subject, readiness=readiness)
            if view.state == "REQUESTED" and request.kind in INLINE_KINDS:
                try:
                    result = execute_inline_v1(ledger.database, view)
                except (TerminalCommandError, ValueError) as error:
                    ledger.record(view.command_id, "FAILED", {"error": type(error).__name__, "detail": str(error)},
                                  actor="api")
                else:
                    ledger.record(view.command_id, "SUCCEEDED", result, actor="api")
                view = ledger.get(view.command_id)
        except TerminalCommandError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except DashboardQueryError as error:
            raise HTTPException(status_code=503, detail="Activation readiness unavailable.") from error
        if view.state == "BLOCKED":
            raise HTTPException(status_code=409, detail={"command_id": str(view.command_id), **view.detail})
        return view

    @app.post("/operator-dashboard/research-terminal/commands", response_model=CommandView, status_code=202)
    def create_terminal_command(request: TerminalCommandRequest, subject: str = Depends(research_operator)) -> object:
        """Queue a research command (search, freeze, Decimal rerun, holdout validation, runners). Gate-checked."""
        return submit_terminal_command(request, subject, owner=False)

    @app.post("/operator-dashboard/research-terminal/owner-commands", response_model=CommandView, status_code=202)
    def create_terminal_owner_command(
        request: TerminalCommandRequest, subject: str = Depends(risk_reviewer_operator),
    ) -> object:
        """Record an owner decision (watch list, account, account policy, preregistration, holdout opening)."""
        return submit_terminal_command(request, subject, owner=True)

    @app.get("/operator-dashboard/capture-availability", response_model=CaptureAvailabilityView)
    def dashboard_capture_availability(_: None = Depends(protected_operator)) -> object:
        """Proven first-party capture coverage under the configured roots (UNCONFIGURED if none)."""
        try:
            return read_capture_availability_v1(
                app.state.capture_archive_root,
                universe_root=app.state.universe_capture_archive_root,
                status_cache=app.state.partition_status_cache,
            )
        except Exception as error:
            raise HTTPException(status_code=503, detail="Capture availability unavailable.") from error

    @app.get("/operator-dashboard/chart-series", response_model=ChartSeriesRefPage)
    def dashboard_chart_series(
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Catalogued chartable bar frames with their claim ceiling (T2 research windows first)."""
        page = read_dashboard(queries.chart_series)
        if not isinstance(page, ChartSeriesRefPage):
            raise HTTPException(status_code=503, detail="Dashboard evidence unavailable.")
        try:
            windows = list_research_window_series_v1(app.state.research_data_root)
        except Exception as error:
            raise HTTPException(status_code=503, detail="Research window catalog unavailable.") from error
        items = [*windows, *page.items]
        return ChartSeriesRefPage(state="AVAILABLE" if items else "UNAVAILABLE", items=items)

    def chart_series_ref(manifest_hash: str, queries: PostgresOperatorDashboardQueries) -> ChartSeriesRefView:
        window = find_research_window_series_v1(app.state.research_data_root, manifest_hash)
        if window is not None:
            return window
        try:
            return queries.chart_series_ref(manifest_hash)
        except DashboardObjectNotFound as error:
            raise HTTPException(status_code=404, detail="Chart series not found.") from error
        except DashboardQueryError as error:
            raise HTTPException(status_code=503, detail="Dashboard evidence unavailable.") from error

    @app.get("/operator-dashboard/chart-series/{manifest_hash}/candles", response_model=ChartCandlesView)
    def dashboard_chart_series_candles(
        manifest_hash: str,
        timeframe: str = Query(min_length=2, max_length=3),
        end: datetime | None = Query(default=None),
        limit: int = Query(default=DEFAULT_CHART_CANDLES_V1, ge=1, le=MAX_CHART_CANDLES_V1),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """UTC-aligned candles of one catalogued 1-minute frame; partial candles and gaps declared."""
        if timeframe not in CHART_TIMEFRAMES_V1:
            raise HTTPException(status_code=422, detail="Unsupported chart timeframe.")
        if end is not None and end.tzinfo is None:
            raise HTTPException(status_code=422, detail="Chart end must carry a UTC offset.")
        series = chart_series_ref(manifest_hash, queries)
        if app.state.research_data_root is None:
            raise HTTPException(status_code=503, detail="Research data plane is not configured.")
        try:
            return read_chart_candles_v1(
                series, research_root=app.state.research_data_root, timeframe=timeframe, end=end, limit=limit,
            )
        except ChartTimeframeUnavailable as error:
            raise HTTPException(status_code=404, detail="Chart timeframe unavailable for this series.") from error
        except Exception as error:
            raise HTTPException(status_code=503, detail="Chart candles unavailable.") from error

    app.include_router(chart_indicator_router_v1(
        operator=protected_operator, queries=dashboard_queries, series_ref=chart_series_ref,
        research_root=lambda: app.state.research_data_root,
    ))
    strategy_tester = StrategyTesterV1(series_ref=chart_series_ref, research_root=lambda: app.state.research_data_root)
    app.include_router(strategy_builder_router_v1(operator=protected_operator, queries=dashboard_queries, tester=strategy_tester))
    markets_tester = MultiMarketTesterV1(
        series_ref=chart_series_ref, research_root=lambda: app.state.research_data_root, places=strategy_tester.places)
    app.include_router(multi_market_builder_router_v1(operator=protected_operator, queries=dashboard_queries, tester=markets_tester))
    app.include_router(strategy_log_router_v1(
        operator=protected_operator, writer=data_steward_operator, queries=dashboard_queries, tester=strategy_tester,
        markets_tester=markets_tester))
    app.include_router(prop_firm_test_router_v1(
        operator=protected_operator, queries=dashboard_queries, series_ref=chart_series_ref,
        research_root=lambda: app.state.research_data_root, places=strategy_tester.places, saved=saved_test_v1))
    app.include_router(strategy_watch_router_v1(
        operator=protected_operator, queries=dashboard_queries, series_ref=chart_series_ref,
        research_root=lambda: app.state.research_data_root, places=strategy_tester.places, saved=first_saved_version_v1))
    app.include_router(rulebook_log_router_v1(operator=protected_operator, writer=data_steward_operator))
    app.include_router(forward_tracking_router_v1(operator=protected_operator))
    app.include_router(auto_search_router_v1(operator=protected_operator))
    app.include_router(strategy_searches_router_v1(operator=protected_operator, writer=data_steward_operator))
    app.include_router(research_results_router_v1(operator=protected_operator, writer=data_steward_operator))
    app.include_router(campaign_router_v1(operator=protected_operator, writer=data_steward_operator))

    @app.get("/operator-dashboard/chart-series/{manifest_hash}", response_model=ChartSeriesView)
    def dashboard_chart_series_bars(
        manifest_hash: str,
        instrument: str | None = Query(default=None, min_length=1, max_length=160),
        max_points: int = Query(default=DEFAULT_CHART_POINTS_V1, ge=1, le=MAX_CHART_POINTS_V1),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Exact bucketed bars of one catalogued frame; 503 when no research data root is configured."""
        series = chart_series_ref(manifest_hash, queries)
        if app.state.research_data_root is None:
            raise HTTPException(status_code=503, detail="Research data plane is not configured.")
        try:
            return read_chart_series_v1(
                series, research_root=app.state.research_data_root,
                instrument=instrument, max_points=max_points,
            )
        except ChartSeriesNotFound as error:
            raise HTTPException(status_code=404, detail="Chart series not found.") from error
        except Exception as error:
            raise HTTPException(status_code=503, detail="Chart series unavailable.") from error

    @app.get("/operator-dashboard/data-health/assessments", response_model=DataHealthAssessmentPage)
    def dashboard_data_health_assessments(
        scope_type: str | None = Query(default=None, min_length=1, max_length=40),
        scope_value: str | None = Query(default=None, min_length=1, max_length=160),
        blocking: bool | None = Query(default=None),
        max_action: str | None = Query(default=None, min_length=1, max_length=40),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.data_health_assessments(
            scope_type=scope_type, scope_value=scope_value, blocking=blocking,
            max_action=max_action, limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/data-health/assessments/{assessment_id}", response_model=DataHealthAssessmentView)
    def dashboard_data_health_assessment(
        assessment_id: UUID, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.data_health_assessment(assessment_id))

    @app.get("/operator-dashboard/strategies", response_model=StrategyDiscoveryPage)
    def dashboard_strategies(
        family: str | None = Query(default=None, min_length=1, max_length=80),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.strategies(family=family, limit=limit, offset=offset))

    @app.get("/operator-dashboard/experiments", response_model=ExperimentDiscoveryPage)
    def dashboard_experiments(
        strategy_id: UUID | None = None, limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0, le=10_000), _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.experiments(strategy_id=strategy_id, limit=limit, offset=offset))

    @app.get("/operator-dashboard/experiments/{experiment_id}", response_model=ExperimentDetailView)
    def dashboard_experiment_detail(
        experiment_id: UUID, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """One experiment from PostgreSQL: identity and persisted report values; 404 when unknown."""
        return read_dashboard(lambda: queries.experiment_detail(experiment_id=experiment_id))

    @app.get("/operator-dashboard/experiments/{experiment_id}/trade-ledger", response_model=TradeLedgerView)
    def dashboard_experiment_trade_ledger(
        experiment_id: UUID, limit: int = Query(default=200, ge=1, le=500),
        offset: int = Query(default=0, ge=0, le=100_000),
        direction: Literal["LONG", "SHORT"] | None = Query(default=None),
        status: Literal["CLOSED", "OPEN_AT_END_OF_DATA"] | None = Query(default=None),
        q: str | None = Query(default=None, pattern=r"^[0-9]{1,9}$"),
        trade_index: int | None = Query(default=None, ge=0, le=1_000_000),
        order: Literal["asc", "desc"] = Query(default="asc"),
        _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Read-only trade ledger of one experiment: server-side filter, stable order and paging."""
        return read_dashboard(lambda: queries.trade_ledger(
            experiment_id=experiment_id, limit=limit, offset=offset, direction=direction, status=status,
            query=q, trade_index=trade_index, order=order))

    @app.get("/operator-dashboard/experiments/{experiment_id}/equity-drawdown", response_model=EquityDrawdownView)
    def dashboard_experiment_equity_drawdown(
        experiment_id: UUID, limit: int = Query(default=500, ge=1, le=1000),
        offset: int = Query(default=0, ge=0, le=100_000), _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Read-only, paged, reconciled equity and drawdown evidence; UNAVAILABLE with a reason otherwise."""
        return read_dashboard(lambda: queries.equity_drawdown(experiment_id=experiment_id, limit=limit, offset=offset))

    @app.get("/operator-dashboard/experiments/{experiment_id}/performance", response_model=PerformanceAnalyticsView)
    def dashboard_experiment_performance(
        experiment_id: UUID, window_length: int | None = Query(default=None, ge=2, le=1000),
        periods_per_year: int | None = Query(default=None, ge=1, le=1000),
        risk_free_per_period: str | None = Query(default=None, min_length=1, max_length=40, pattern=r"^[0-9]+(\.[0-9]{1,18})?$"),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Read-only performance analytics (drawdown, rolling, calendar); each section states its evidence state.

        Window, periods per year and the per-period risk-free rate are explicit caller assumptions with no default.
        """
        try:
            parse_assumptions_v1(window_length, periods_per_year, risk_free_per_period)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return read_dashboard(lambda: queries.performance(
            experiment_id=experiment_id, window_length=window_length, periods_per_year=periods_per_year,
            risk_free_per_period=risk_free_per_period))

    @app.get("/operator-dashboard/investment-theses", response_model=InvestmentThesisDiscoveryPage)
    def dashboard_investment_theses(
        instrument: str | None = Query(default=None, min_length=1, max_length=160),
        status: str | None = Query(default=None, min_length=1, max_length=64),
        review_state: str | None = Query(default=None, min_length=1, max_length=64),
        synthetic_demo: bool | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Bounded investment-thesis discovery; no ad-hoc search, no calculation."""
        return read_dashboard(lambda: queries.investment_theses(
            instrument=instrument, status=status, review_state=review_state, synthetic_demo=synthetic_demo,
            limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/investment-portfolios", response_model=InvestmentPortfolioDiscoveryPage)
    def dashboard_investment_portfolios(
        status: str | None = Query(default=None, min_length=1, max_length=64),
        account_id: str | None = Query(default=None, min_length=1, max_length=64),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Bounded investment-portfolio discovery; no ad-hoc search, no calculation."""
        return read_dashboard(lambda: queries.investment_portfolios(
            status=status, account_id=account_id, limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/paper-orders", response_model=PaperOrderDiscoveryPage)
    def dashboard_paper_orders(
        account_id: str | None = Query(default=None, min_length=1, max_length=120),
        instrument: str | None = Query(default=None, min_length=1, max_length=120),
        side: str | None = Query(default=None, pattern="^(BUY|SELL)$"),
        lifecycle_status: str | None = Query(default=None, min_length=1, max_length=40),
        fill_state: str | None = Query(default=None, pattern="^(UNFILLED|PARTIAL_OR_FINAL_FILL)$"),
        reconciliation_state: str | None = Query(default=None, pattern="^(HEALTHY|RECONCILIATION_REQUIRED|UNAVAILABLE)$"),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.paper_orders(
            account_id=account_id, instrument=instrument, side=side, lifecycle_status=lifecycle_status,
            fill_state=fill_state, reconciliation_state=reconciliation_state, limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/paper-orders/{intent_id}", response_model=PaperOrderView)
    def dashboard_paper_order(
        intent_id: UUID, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.paper_order(intent_id))

    @app.get("/operator-dashboard/paper-accounts/{account_id}/reconciliation", response_model=PaperReconciliationView)
    def dashboard_paper_reconciliation(
        account_id: str, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.paper_reconciliation(account_id))

    @app.get("/operator-dashboard/feature-definitions", response_model=FeatureDefinitionPage)
    def feature_definitions(
        family: str | None = Query(default=None, min_length=1, max_length=40),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.feature_definitions(family=family, limit=limit, offset=offset))

    @app.get("/operator-dashboard/feature-definitions/{feature_id}", response_model=FeatureDefinitionView)
    def feature_definition(
        feature_id: UUID, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.feature_definition(feature_id))

    @app.get("/operator-dashboard/feature-materializations", response_model=FeatureMaterializationPage)
    def feature_materializations(
        feature_id: UUID, instrument: str = Query(min_length=1, max_length=160),
        dataset_version: str = Query(min_length=1, max_length=160), decision_time: datetime = Query(),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        if decision_time.tzinfo is None or decision_time.utcoffset() is None:
            raise HTTPException(status_code=422, detail="Decision time must be timezone-aware.")
        return read_dashboard(lambda: queries.feature_materializations(
            feature_id=feature_id, instrument=instrument, dataset_version=dataset_version,
            decision_time=decision_time, limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/signals", response_model=SignalPage)
    def signals(
        as_of: datetime = Query(),
        status: str | None = Query(default=None, min_length=1, max_length=32),
        instrument: str | None = Query(default=None, min_length=1, max_length=160),
        strategy_version: str | None = Query(default=None, min_length=1, max_length=160),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        if as_of.tzinfo is None or as_of.utcoffset() is None:
            raise HTTPException(status_code=422, detail="Signal as-of time must be timezone-aware.")
        if status is not None and status not in {item.value for item in DetailedSignalStatus}:
            raise HTTPException(status_code=422, detail="Invalid signal status.")
        return read_dashboard(lambda: queries.signals(
            as_of=as_of, status=status, instrument=instrument,
            strategy_version=strategy_version, limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/risk-decisions", response_model=RiskDecisionPage)
    def operator_risk_decisions(
        approved: bool | None = Query(default=None),
        account_id: str | None = Query(default=None, min_length=1, max_length=64),
        policy_version_id: UUID | None = None,
        business_date: date | None = Query(default=None),
        has_reservation: bool | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Read immutable risk-policy, decision and reservation evidence only."""
        return read_dashboard(lambda: queries.risk_decisions(
            approved=approved, account_id=account_id, policy_version_id=policy_version_id,
            business_date=business_date, has_reservation=has_reservation, limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/strategy-scorecards", response_model=StrategyScorecardDiscoveryPage)
    def dashboard_strategy_scorecards(
        strategy_id: UUID | None = None,
        status: str | None = Query(default=None, pattern="^(BLOCKED|REVIEW_REQUIRED)$"),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.strategy_scorecards(
            strategy_id=strategy_id, status=status, limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/strategy-scorecards/{scorecard_id}", response_model=StrategyScorecardView)
    def strategy_scorecard(
        scorecard_id: UUID, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.strategy_scorecard(scorecard_id))

    @app.get("/operator-dashboard/regime-runs", response_model=RegimeRunDiscoveryPage)
    def regime_runs(
        instrument: str | None = Query(default=None, min_length=1, max_length=160),
        status: str | None = Query(default=None, pattern="^(BLOCKED|REVIEW_REQUIRED)$"),
        model_version_id: UUID | None = None,
        dataset_version: str | None = Query(default=None, min_length=1, max_length=160),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Bounded regime-run discovery; no ad-hoc search, no calculation."""
        return read_dashboard(lambda: queries.regime_runs(
            instrument=instrument, status=status, model_version_id=model_version_id,
            dataset_version=dataset_version, limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/regime-runs/{run_id}", response_model=RegimeRunView)
    def regime_run(
        run_id: UUID, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.regime_run(run_id))

    @app.get("/operator-dashboard/portfolio-construction-runs", response_model=PortfolioConstructionDiscoveryPage)
    def portfolio_construction_runs(
        status: str | None = Query(default=None, pattern="^(BLOCKED|REVIEW_REQUIRED)$"),
        policy_version_id: UUID | None = None, regime_run_id: UUID | None = None,
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Bounded portfolio-construction-run discovery; no ad-hoc search, no calculation."""
        return read_dashboard(lambda: queries.portfolio_construction_runs(
            status=status, policy_version_id=policy_version_id, regime_run_id=regime_run_id,
            limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/portfolio-construction-runs/{run_id}", response_model=PortfolioConstructionView)
    def portfolio_construction(
        run_id: UUID, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.portfolio_construction(run_id))

    @app.get("/operator-dashboard/news-events", response_model=NewsEventPage)
    def news_events(
        instrument: str | None = Query(default=None, min_length=1, max_length=160),
        entity: str | None = Query(default=None, min_length=1, max_length=160),
        category: str | None = Query(default=None, min_length=1, max_length=80),
        start: datetime | None = Query(default=None), end: datetime | None = Query(default=None),
        correction_state: str | None = Query(default=None, pattern="^(INITIAL|CORRECTION|RETRACTION|FOLLOW_UP)$"),
        limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        for instant in (start, end):
            if instant is not None and (instant.tzinfo is None or instant.utcoffset() is None):
                raise HTTPException(status_code=422, detail="News timestamps must be timezone-aware.")
        if start is not None and end is not None and (end < start or end - start > timedelta(days=366)):
            raise HTTPException(status_code=422, detail="News time range must be ordered and at most 366 days.")
        return read_dashboard(lambda: queries.news_events(
            instrument=instrument, entity=entity, category=category, start=start, end=end,
            correction_state=correction_state, limit=limit, offset=offset,
        ))

    @app.get("/operator-dashboard/sre-overview", response_model=SreOverviewView)
    def sre_overview(
        service_version_id: UUID | None = None, _: None = Depends(protected_operator),
        queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        return read_dashboard(lambda: queries.sre_overview(service_version_id))

    @app.get("/alerts")
    def active_alerts(_: None = Depends(protected_operator)) -> list[dict[str, object]]:
        if app.state.alert_store is None: raise HTTPException(status_code=503, detail="Operational alerts unavailable.")
        return [{"alert_id": str(item.alert_id), "source": item.source, "code": item.code, "severity": item.severity.value, "resource": item.resource, "details": item.details, "status": item.status.value, "created_at": item.created_at.isoformat(), "updated_at": item.updated_at.isoformat()} for item in app.state.alert_store.active()]

    @app.get("/research-agents/workflows/{workflow_id}")
    def research_agent_workflow(workflow_id: UUID, _: None = Depends(protected_operator)) -> dict[str, object]:
        if app.state.agent_research_store is None: raise HTTPException(status_code=503, detail="Agent research evidence unavailable.")
        outputs = app.state.agent_research_store.outputs_for_workflow(workflow_id)
        return {"workflow_id": str(workflow_id), "outputs": [_research_output_response(item) for item in outputs], "reviews": [{"review_id": str(item.review_id), "synthesis_output_id": str(item.synthesis_output_id), "reviewer": item.reviewer, "approved": item.approved, "rationale": item.rationale, "reviewed_at": item.reviewed_at.isoformat()} for item in app.state.agent_research_store.reviews_for_workflow(workflow_id)], "safety_assessments": [{"assessment_id": str(item.assessment_id), "output_id": str(item.output_id), "evaluator": item.evaluator, "policy_version": item.policy_version, "approved": item.approved, "reasons": item.reasons, "assessed_at": item.assessed_at.isoformat()} for item in app.state.agent_research_store.safety_assessments_for_workflow(workflow_id)]}

    @app.get("/research-agents/workflows/{workflow_id}/operator-ready")
    def operator_ready_research_agent_workflow(workflow_id: UUID, _: None = Depends(protected_operator)) -> dict[str, object]:
        if app.state.agent_research_store is None: raise HTTPException(status_code=503, detail="Agent research evidence unavailable.")
        try:
            outputs = app.state.agent_research_store.operator_ready_outputs(workflow_id)
        except AgentResearchError as error:
            raise HTTPException(status_code=409, detail="Research workflow is not operator-ready.") from error
        return {"workflow_id": str(workflow_id), "outputs": [_research_output_response(item) for item in outputs]}

    @app.get("/research-agents/workflows/{workflow_id}/query")
    def query_research_agent_workflow(workflow_id: UUID, q: str = Query(min_length=1, max_length=240), subject: str = Depends(protected_operator)) -> dict[str, object]:
        if app.state.agent_research_store is None: raise HTTPException(status_code=503, detail="Agent research evidence unavailable.")
        try:
            query, results = app.state.agent_research_store.query_workflow(workflow_id, q, actor=subject, requested_at=datetime.now(timezone.utc))
        except ValueError as error:
            raise HTTPException(status_code=422, detail="Unsupported research query.") from error
        return {"query_id": str(query.query_id), "intent": query.intent, "results": results}

    @app.get("/paper-oms/orders/{intent_id}")
    def paper_order_evidence(intent_id: UUID, _: None = Depends(protected_operator)) -> dict[str, object]:
        """Read immutable paper-order lifecycle evidence; never mutate an order."""
        if app.state.paper_oms is None:
            raise HTTPException(status_code=503, detail="Paper OMS evidence unavailable.")
        try:
            order = app.state.paper_oms.get(intent_id)
            events = app.state.paper_oms.events(intent_id)
            fills = app.state.paper_oms.fills(intent_id)
        except PaperOmsError as error:
            raise HTTPException(status_code=404, detail="Paper order evidence not found.") from error
        return {
            "paper_only": True,
            "intent_id": str(order.intent.intent_id),
            "signal_id": str(order.intent.signal_id),
            "instrument_id": order.intent.instrument_id,
            "account_id": order.intent.account_id,
            "side": order.intent.side.value,
            "quantity": str(order.intent.quantity),
            "limit_price": str(order.intent.limit_price),
            "created_at": order.intent.created_at.isoformat(),
            "status": order.status.value,
            "filled_quantity": str(order.filled_quantity),
            "average_fill_price": None if order.average_fill_price is None else str(order.average_fill_price),
            "events": [{"sequence": item.sequence, "event_id": str(item.event_id), "event_type": item.event_type, "occurred_at": item.occurred_at.isoformat(), "payload": item.payload} for item in events],
            "fills": [{"fill_id": str(item.fill_id), "external_fill_id": item.external_fill_id, "occurred_at": item.occurred_at.isoformat(), "quantity": str(item.quantity), "price": str(item.price)} for item in fills],
        }

    @app.get("/paper-oms/accounts/{account_id}/reconciliation")
    def paper_account_reconciliation(account_id: str, _: None = Depends(protected_operator)) -> dict[str, object]:
        """Read the latest reconciliation state; this cannot reconcile or change risk."""
        if app.state.paper_oms is None:
            raise HTTPException(status_code=503, detail="Paper OMS evidence unavailable.")
        record = app.state.paper_oms.latest_reconciliation(account_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Paper reconciliation evidence not found.")
        account = app.state.paper_oms.latest_reconciled_account(account_id, datetime.now(timezone.utc))
        return {
            "paper_only": True,
            "account_id": record.account_id,
            "source": record.source,
            "occurred_at": record.occurred_at.isoformat(),
            "complete": record.complete,
            "discrepancies": record.discrepancies,
            "reconciled_account": None if account is None else {
                "evidence_id": str(account.evidence_id),
                "healthy": account.healthy,
                "ingested_at": account.ingested_at.isoformat(),
                "as_of": account.snapshot.as_of.isoformat(),
                "cash_currency": account.snapshot.cash.currency,
                "cash_amount": str(account.snapshot.cash.amount),
                "buying_power": str(account.snapshot.buying_power),
                "positions": {instrument_id: {"quantity": str(item.quantity), "average_cost": str(item.average_cost)} for instrument_id, item in account.snapshot.positions.items()},
            },
        }

    @app.get("/risk/decisions/{intent_id}")
    def risk_decision_evidence(intent_id: UUID, _: None = Depends(protected_operator)) -> dict[str, object]:
        """Read immutable deterministic-risk outcomes; it cannot evaluate or override risk."""
        if app.state.risk_decisions is None:
            raise HTTPException(status_code=503, detail="Risk decision evidence unavailable.")
        decisions = app.state.risk_decisions.decisions_for_intent(intent_id)
        if not decisions:
            raise HTTPException(status_code=404, detail="Risk decision evidence not found.")
        return {"intent_id": str(intent_id), "decisions": [{"decision_id": str(item.decision_id), "decision": item.decision.value, "reasons": item.reasons, "decided_at": item.decided_at.isoformat()} for item in decisions]}

    @app.get("/research/strategies/{strategy_id}")
    def strategy_research_card(strategy_id: UUID, _: None = Depends(protected_operator)) -> dict[str, object]:
        if app.state.strategy_registry is None:
            raise HTTPException(status_code=503, detail="Strategy research evidence unavailable.")
        try:
            card = app.state.strategy_registry.get(strategy_id)
        except StrategyValidationError as error:
            raise HTTPException(status_code=404, detail="Strategy research card not found.") from error
        return {"strategy_id": str(card.strategy_id), "strategy_version": card.strategy_version, "family": card.family, "hypothesis": card.hypothesis, "required_datasets": card.required_datasets, "feature_versions": card.feature_versions, "universe_rules": card.universe_rules, "entry_logic": card.entry_logic, "exit_logic": card.exit_logic, "sizing_policy": card.sizing_policy, "risk_policy": card.risk_policy, "cost_model_version": card.cost_model_version, "capacity_model": card.capacity_model, "expected_regimes": card.expected_regimes, "parameter_schema": card.parameter_schema, "failure_conditions": card.failure_conditions, "limitations": card.limitations, "created_at": card.created_at.isoformat(), "evidence_classification": classify_research_evidence_from_markers(*card.required_datasets)}

    @app.post("/research/strategies", status_code=201)
    def create_strategy_research_card(request: StrategyCreateRequest, subject: str = Depends(research_operator)) -> dict[str, object]:
        if app.state.strategy_registry is None: raise HTTPException(status_code=503, detail="Strategy research evidence unavailable.")
        try:
            card = StrategyRunCard.create(strategy_version=request.strategy_version, family=request.family, hypothesis=request.hypothesis, required_datasets=tuple(request.required_datasets), feature_versions=tuple(request.feature_versions), universe_rules=request.universe_rules, entry_logic=request.entry_logic, exit_logic=request.exit_logic, sizing_policy=request.sizing_policy, risk_policy=request.risk_policy, cost_model_version=request.cost_model_version, capacity_model=request.capacity_model, expected_regimes=tuple(request.expected_regimes), parameter_schema=request.parameter_schema, failure_conditions=tuple(request.failure_conditions), limitations=tuple(request.limitations)); card = app.state.strategy_registry.create(card, idempotency_key=request.idempotency_key, actor=subject)
        except StrategyValidationError as error: raise HTTPException(status_code=422, detail="Invalid strategy research card.") from error
        return {"strategy_id": str(card.strategy_id), "strategy_version": card.strategy_version, "family": card.family, "idempotency_key": request.idempotency_key}

    @app.get("/research/experiments/{experiment_id}")
    def research_experiment(experiment_id: UUID, _: None = Depends(protected_operator)) -> dict[str, object]:
        if app.state.experiment_store is None:
            raise HTTPException(status_code=503, detail="Backtest research evidence unavailable.")
        try:
            experiment = app.state.experiment_store.get(experiment_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Backtest research experiment not found.") from error
        return {"experiment_id": str(experiment.experiment_id), "strategy_version": experiment.strategy_version, "dataset_version": experiment.dataset_version, "feature_versions": experiment.feature_versions, "cost_model_version": experiment.cost_model_version, "parameters": experiment.parameters, "created_at": experiment.created_at.isoformat(), "report": experiment.report, "evidence_classification": classify_research_evidence_from_markers(experiment.dataset_version)}

    @app.get("/research/promotions/{decision_id}")
    def research_promotion(decision_id: UUID, _: None = Depends(protected_operator)) -> dict[str, object]:
        if app.state.promotion_ledger is None:
            raise HTTPException(status_code=503, detail="Strategy promotion evidence unavailable.")
        try:
            decision = app.state.promotion_ledger.get(decision_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Strategy promotion evidence not found.") from error
        return {"decision_id": str(decision.decision_id), "strategy_id": str(decision.strategy_id), "strategy_version": decision.strategy_version, "status": decision.status.value, "reasons": decision.reasons, "held_out_periods": decision.held_out_periods, "held_out_total_return": None if decision.held_out_total_return is None else str(decision.held_out_total_return), "decided_at": decision.decided_at.isoformat()}

    @app.post("/research/backtests", status_code=201)
    def launch_research_backtest(request: BacktestLaunchRequest, subject: str = Depends(research_operator)) -> dict[str, object]:
        if app.state.strategy_registry is None or app.state.experiment_store is None:
            raise HTTPException(status_code=503, detail="Research launch evidence unavailable.")
        protocol_fields = (
            request.walk_forward_train_size, request.walk_forward_validation_size, request.walk_forward_test_size,
            request.walk_forward_step, request.walk_forward_purge, request.walk_forward_embargo,
        )
        stated = [value for value in protocol_fields if value is not None]
        if stated and len(stated) != len(protocol_fields):
            raise HTTPException(status_code=422, detail="Complete walk-forward protocol is required.")
        protocol = WalkForwardProtocol(*stated) if stated else None
        try:
            card = app.state.strategy_registry.get(request.strategy_id)
            from decimal import Decimal
            costs = CostModel(Decimal(request.fixed_per_turnover), Decimal(request.percentage_per_turnover), Decimal(request.spread_fraction_per_turnover))
            pessimistic_cost_multiplier = Decimal(request.pessimistic_cost_multiplier)
            if any(not value.is_finite() or value < 0 for value in (costs.fixed_per_turnover, costs.percentage_per_turnover, costs.spread_fraction_per_turnover)) or not pessimistic_cost_multiplier.is_finite() or pessimistic_cost_multiplier < 1:
                raise ResearchValidationError("invalid_backtest_costs")
            experiment = app.state.experiment_store.launch(strategy_version=card.strategy_version, family=card.family, dataset_version=request.dataset_version, feature_versions=card.feature_versions, cost_model_version=card.cost_model_version, parameters=request.parameters, closes=tuple(Decimal(item) for item in request.closes), costs=costs, periods_per_year=request.periods_per_year, idempotency_key=request.idempotency_key, actor=subject, pessimistic_cost_multiplier=pessimistic_cost_multiplier, walk_forward_protocol=protocol)
        except (StrategyValidationError, ResearchValidationError, ValueError, ArithmeticError) as error:  # ArithmeticError: text that is not a number
            raise HTTPException(status_code=422, detail="Invalid research backtest launch.") from error
        return {"experiment_id": str(experiment.experiment_id), "strategy_id": str(card.strategy_id), "strategy_version": experiment.strategy_version, "report": experiment.report, "idempotency_key": request.idempotency_key}

    @app.post("/alerts/{alert_id}/acknowledge")
    def acknowledge_alert(alert_id: UUID, subject: str = Depends(alert_reviewer_operator)) -> dict[str, object]:
        if app.state.alert_store is None: raise HTTPException(status_code=503, detail="Operational alerts unavailable.")
        try:
            alert = app.state.alert_store.transition(alert_id, AlertStatus.ACKNOWLEDGED, actor=subject)
        except (KeyError, AlertError) as error:
            raise HTTPException(status_code=422, detail="Invalid alert acknowledgement.") from error
        return {"alert_id": str(alert.alert_id), "status": alert.status.value, "updated_at": alert.updated_at.isoformat()}

    @app.get("/health/ready")
    def readiness() -> dict[str, object]:
        """Bounded readiness probe -- never the expensive check liveness must avoid.

        Local/research mode is always ready (no required durable authority). A
        protected deployment (paper/production) is ready only once every authority
        required for its API surface is present *and* a cheap, already-bounded
        PostgreSQL read succeeds. It never blocks indefinitely (the underlying
        connection has a bounded connect timeout) and never claims readiness for an
        authority that is missing or unreachable.
        """
        app.state.metrics.increment("health.readiness.requests")
        if protected_deployment:
            if app.state.paper_oms is None or app.state.operator_dashboard_queries is None:
                raise HTTPException(
                    status_code=503, detail="required_postgres_authority_missing"
                )
            try:
                app.state.operator_dashboard_queries.workspace_references()
            except DashboardQueryError as error:
                raise HTTPException(
                    status_code=503, detail="postgres_authority_unreachable"
                ) from error
        return {
            "status": "ready",
            "environment": platform_config.environment,
            "paper_trading_enabled": platform_config.paper_trading_enabled,
            "live_trading_enabled": False,
        }

    def personal_store() -> PostgresPersonalPortfolioStoreV1:
        service = app.state.personal_portfolio
        if service is None:
            raise HTTPException(status_code=503, detail="Personal portfolio authority unavailable.")
        return service

    def personal_call(call: Callable[[], object]) -> object:
        try:
            return call()
        except PortfolioNotFound as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except PortfolioConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except LedgerError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except PersistenceError as error:
            raise HTTPException(status_code=503, detail="Personal portfolio authority unavailable.") from error

    @app.get("/personal-portfolios")
    def personal_portfolios_list(
        _: str = Depends(data_steward_operator), store: PostgresPersonalPortfolioStoreV1 = Depends(personal_store),
    ) -> object:
        return personal_call(lambda: {"portfolios": store.list_portfolios()})

    @app.get("/personal-portfolios/instruments")
    def personal_portfolio_instruments(
        query: str | None = Query(default=None, max_length=60), limit: int = Query(default=50, ge=1, le=200),
        _: str = Depends(data_steward_operator), store: PostgresPersonalPortfolioStoreV1 = Depends(personal_store),
    ) -> object:
        return personal_call(lambda: {"instruments": store.eligible_instruments(query, limit)})

    @app.post("/personal-portfolios", status_code=201)
    def personal_portfolio_create(
        request: PersonalPortfolioCreateRequest, subject: str = Depends(data_steward_operator),
        store: PostgresPersonalPortfolioStoreV1 = Depends(personal_store),
    ) -> object:
        return personal_call(lambda: store.create_portfolio(
            name=request.name, base_currency=request.base_currency, idempotency_key=request.idempotency_key, actor=subject))

    @app.get("/personal-portfolios/{portfolio_id}")
    def personal_portfolio_view(
        portfolio_id: UUID, _: str = Depends(data_steward_operator),
        store: PostgresPersonalPortfolioStoreV1 = Depends(personal_store),
    ) -> object:
        return personal_call(lambda: store.view(portfolio_id))

    @app.post("/personal-portfolios/{portfolio_id}/transactions", status_code=201)
    def personal_portfolio_record(
        portfolio_id: UUID, request: PersonalTransactionRequest, subject: str = Depends(data_steward_operator),
        store: PostgresPersonalPortfolioStoreV1 = Depends(personal_store),
    ) -> object:
        return personal_call(lambda: store.record_transaction(
            portfolio_id, _personal_input(request), idempotency_key=request.idempotency_key, actor=subject))

    @app.post("/personal-portfolios/{portfolio_id}/transactions/{transaction_id}/void", status_code=201)
    def personal_portfolio_correct(
        portfolio_id: UUID, transaction_id: UUID, request: PersonalCorrectionRequest,
        subject: str = Depends(data_steward_operator), store: PostgresPersonalPortfolioStoreV1 = Depends(personal_store),
    ) -> object:
        replacement = _personal_input(request.replacement) if request.replacement else None
        return personal_call(lambda: store.correct_transaction(
            portfolio_id, transaction_id, reason=request.reason, idempotency_key=request.idempotency_key,
            actor=subject, replacement=replacement))

    @app.post("/personal-portfolios/{portfolio_id}/valuations", status_code=201)
    def personal_portfolio_valuation(
        portfolio_id: UUID, request: PersonalValuationRequest, subject: str = Depends(data_steward_operator),
        store: PostgresPersonalPortfolioStoreV1 = Depends(personal_store),
    ) -> object:
        return personal_call(lambda: store.record_valuation(
            portfolio_id, instrument_id=request.instrument_id, price=request.price, as_of=request.as_of,
            note=request.note, idempotency_key=request.idempotency_key, actor=subject))

    @app.post("/audit/events", response_model=AuditEventResponse, status_code=201)
    def create_audit_event(
        request: AuditEventRequest, subject: str = Depends(audit_writer_operator)
    ) -> AuditEventResponse:
        try:
            event = store.append(request.event_type, subject, request.payload)
            app.state.metrics.increment("audit.events.created")
            app.state.event_logger.emit("audit.event.created", event_id=event.event_id, actor=event.actor)
            return _serialize(event)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.get("/audit/events", response_model=list[AuditEventResponse])
    def list_audit_events(
        limit: int = Query(default=100, ge=1, le=1000), _: None = Depends(protected_operator)
    ) -> list[AuditEventResponse]:
        app.state.metrics.increment("audit.events.listed")
        return [_serialize(event) for event in store.recent(limit)]

    @app.get("/operator-dashboard/audit-events", response_model=AuditEventDiscoveryPage)
    def dashboard_audit_events(
        event_type: str | None = Query(default=None, min_length=1, max_length=120),
        actor: str | None = Query(default=None, min_length=1, max_length=120),
        start: datetime | None = Query(default=None), end: datetime | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0, le=10_000),
        _: None = Depends(protected_operator),
    ) -> AuditEventDiscoveryPage:
        """Bounded, deterministically-ordered read of the append-only audit event store.

        Distinct from ``/alerts``: alerts are operational signal-detection records, audit
        events are actor/action/decision evidence. Neither substitutes for the other.
        """
        for instant in (start, end):
            if instant is not None and (instant.tzinfo is None or instant.utcoffset() is None):
                raise HTTPException(status_code=422, detail="Audit event timestamps must be timezone-aware.")
        if start is not None and end is not None and end < start:
            raise HTTPException(status_code=422, detail="Audit event time range must be ordered.")
        try:
            items, has_more = store.query(
                event_type=event_type, actor=actor, start=start, end=end, limit=limit, offset=offset,
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        app.state.metrics.increment("audit.events.listed")
        return AuditEventDiscoveryPage(
            state="AVAILABLE" if items else "UNAVAILABLE",
            items=[_audit_projection(event) for event in items],
            page=PageInfo(limit=limit, offset=offset, returned=len(items), has_more=has_more),
        )

    @app.get("/operator-dashboard/audit-events/{event_id}", response_model=AuditEventProjection)
    def dashboard_audit_event(event_id: UUID, _: None = Depends(protected_operator)) -> AuditEventProjection:
        event = store.get(event_id)
        if event is None:
            raise HTTPException(status_code=404, detail="Audit event not found.")
        app.state.metrics.increment("audit.events.listed")
        return _audit_projection(event)

    @app.get("/operator-dashboard/pit-evidence-coverage", response_model=PitEvidenceCoveragePage)
    def dashboard_pit_evidence_coverage(
        limit: int = Query(default=50, ge=1, le=100),
        stale_after_hours: int | None = Query(default=None, ge=1, le=87600),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Bounded per-instrument evidence coverage; staleness is UNASSESSED unless the caller supplies a threshold."""
        threshold = None if stale_after_hours is None else {f: timedelta(hours=stale_after_hours) for f in PIT_COVERAGE_FAMILIES}
        return read_dashboard(lambda: queries.pit_evidence_coverage(limit=limit, stale_after=threshold))

    @app.get("/operator-dashboard/research-campaign-summary", response_model=ResearchCampaignSummaryPage)
    def dashboard_research_campaign_summary(
        limit: int = Query(default=20, ge=1, le=50),
        _: None = Depends(protected_operator), queries: PostgresOperatorDashboardQueries = Depends(dashboard_queries),
    ) -> object:
        """Bounded campaign summary of recorded walk-forward reports: counts only, GROSS_NON_PROMOTABLE, no verdict."""
        return read_dashboard(lambda: queries.research_campaign_summary(limit=limit))

    @app.get("/observability/metrics")
    def metrics_snapshot(_: None = Depends(protected_operator)) -> dict[str, int]:
        return app.state.metrics.snapshot()

    @app.get("/investments/theses/{thesis_id}")
    def investment_thesis_history(
        thesis_id: UUID, as_of: datetime | None = None, _: None = Depends(protected_operator)
    ) -> dict[str, object]:
        if app.state.investment_store is None:
            raise HTTPException(status_code=503, detail="Investment evidence unavailable.")
        instant = datetime.now(timezone.utc) if as_of is None else as_of
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise HTTPException(status_code=422, detail="Investment as-of timestamp must be timezone-aware.")
        try:
            thesis = app.state.investment_store.get_thesis(thesis_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Unknown investment thesis.") from error
        try:
            facts = app.state.investment_store.facts_as_of(thesis.instrument_id, instant)
        except InvestmentValidationError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        app.state.metrics.increment("investment.thesis_history.viewed")
        schedule = app.state.investment_store.review_schedule_for_thesis(thesis_id)
        return {
            "as_of": instant.isoformat(),
            "thesis": {"thesis_id": str(thesis.thesis_id), "instrument_id": thesis.instrument_id, "version": thesis.version,
                "statement": thesis.statement, "horizon_days": thesis.horizon_days, "catalysts": thesis.catalysts,
                "risks": thesis.risks, "evidence_ids": thesis.evidence_ids, "status": thesis.status, "created_at": thesis.created_at.isoformat()},
            "facts": [{"fact_id": str(fact.fact_id), "metric": fact.metric, "value": str(fact.value), "unit": fact.unit,
                "observed_at": fact.observed_at.isoformat(), "available_at": fact.available_at.isoformat(),
                "ingested_at": fact.ingested_at.isoformat(), "source_reference": fact.source_reference,
                "source_url": fact.source_url, "revision": fact.revision} for fact in facts],
            "analytics": [{"analysis_id": str(value.analysis_id), "as_of": value.as_of.isoformat(), "unit": value.unit,
                "revenue_growth": str(value.revenue_growth), "net_margin": str(value.net_margin),
                "free_cash_flow_margin": str(value.free_cash_flow_margin), "debt_to_equity": str(value.debt_to_equity),
                "net_debt": str(value.net_debt), "source_fact_ids": [str(fact_id) for fact_id in value.source_fact_ids]}
                for value in app.state.investment_store.fundamental_analytics_for_thesis(thesis_id, instant)],
            "valuations": [{"valuation_id": str(value.valuation_id), "as_of": value.as_of.isoformat(), "currency": value.currency,
                "intrinsic_value_per_share": str(value.intrinsic_value_per_share()), "model_version": value.model_version,
                "source_fact_ids": [str(fact_id) for fact_id in value.source_fact_ids]} for value in app.state.investment_store.valuations_for_thesis(thesis_id)],
            "recommendations": [{"recommendation_id": str(value.recommendation_id), "target_weight": str(value.target_weight),
                "maximum_weight": str(value.maximum_weight), "confidence": str(value.confidence), "as_of": value.as_of.isoformat(),
                "rationale_evidence_ids": value.rationale_evidence_ids} for value in app.state.investment_store.recommendations_for_thesis(thesis_id)],
            "reviews": [{"review_id": str(value.review_id), "outcome": value.outcome, "reviewed_at": value.reviewed_at.isoformat(),
                "rationale": value.rationale, "evidence_ids": value.evidence_ids, "next_review_at": value.next_review_at.isoformat(),
                "drift": {"as_of": value.drift_assessment.as_of.isoformat(), "checked_fact_ids": [str(fact_id) for fact_id in value.drift_assessment.checked_fact_ids],
                    "breached_metrics": value.drift_assessment.breached_metrics, "detected": value.drift_assessment.drift_detected}} for value in app.state.investment_store.reviews_for_thesis(thesis_id)],
            "company_research": [{"record_id": row[0], "as_of": row[3], "bull_case": row[4], "base_case": row[5], "bear_case": row[6],
                "catalysts": json.loads(row[7]), "invalidation_conditions": json.loads(row[8]), "position_sizing_rationale": row[9],
                "replacement_candidates": json.loads(row[10]), "evidence_ids": json.loads(row[11])}
                for row in app.state.investment_store.company_research_for_thesis(thesis_id, instant)],
            "theme_discoveries": [{"discovery_id": str(value.discovery_id), "theme": value.theme, "score": str(value.score), "company_research_id": str(value.company_research_id),
                "matched_phrases": value.matched_phrases, "evidence_ids": value.evidence_ids, "rule_version": value.rule_version, "discovered_at": value.discovered_at.isoformat()}
                for value in app.state.investment_store.theme_discoveries_for_thesis(thesis_id, instant)],
            "review_schedule": None if schedule is None else {"cadence_days": schedule.cadence_days, "next_review_at": schedule.next_review_at.isoformat(), "approved_by": schedule.approved_by,
                "expectations": [{"metric": value.metric, "minimum": None if value.minimum is None else str(value.minimum), "maximum": None if value.maximum is None else str(value.maximum)} for value in schedule.expectations]},
            "scheduled_drift_history": [{"assessment_id": row[0], "assessed_at": row[2], "checked_fact_ids": json.loads(row[3]), "breached_metrics": json.loads(row[4]), "scheduled_for": row[5], "detected": bool(json.loads(row[4]))}
                for row in app.state.investment_store.scheduled_drift_history_for_thesis(thesis_id, instant)],
        }

    @app.get("/investments/portfolios/{portfolio_id}")
    def investment_portfolio_history(portfolio_id: str, as_of: datetime | None = None, _: None = Depends(protected_operator)) -> dict[str, object]:
        if app.state.investment_store is None: raise HTTPException(status_code=503, detail="Investment evidence unavailable.")
        instant = datetime.now(timezone.utc) if as_of is None else as_of
        try:
            policy, themes, macro = app.state.investment_store.investment_portfolio_evidence(portfolio_id, instant)
            assessment = app.state.investment_store.assess_investment_portfolio(portfolio_id, instant)
            holdings, decisions, performance = app.state.investment_store.investment_portfolio_history(portfolio_id, instant)
        except InvestmentValidationError as error: raise HTTPException(status_code=404, detail=str(error)) from error
        return {"portfolio_id": portfolio_id, "as_of": instant.isoformat(), "policy": {"base_currency": policy[1], "maximum_investment_value": policy[2], "maximum_single_weight": policy[3]}, "assessment": {"total_value": str(assessment.total_value), "approved": assessment.approved, "reasons": assessment.reasons}, "holdings": [{"instrument_id": x[0], "market_value": x[1], "observed_at": x[2], "source_reference": x[3]} for x in holdings], "rebalance_decisions": [{"decision_id": x[0], "rationale": x[3], "approved_by": x[6]} for x in decisions], "performance": [{"observed_at": x[1], "net_asset_value": x[2], "cumulative_return": x[3], "source_reference": x[4]} for x in performance], "themes": [{"instrument_id": x[0], "theme": x[1], "exposure": x[2], "source_reference": x[4]} for x in themes], "macro_sensitivities": [{"instrument_id": x[0], "series_id": x[1], "sensitivity": x[2], "source_reference": x[4]} for x in macro]}

    @app.post("/investments/fundamental-materializations", status_code=201)
    def materialize_investment_fundamentals(request: FundamentalMaterializationRequest, subject: str = Depends(data_steward_operator)) -> dict[str, object]:
        if app.state.investment_store is None or app.state.fundamental_store is None:
            raise HTTPException(status_code=503, detail="Investment fundamental evidence unavailable.")
        try:
            facts = materialize_fundamental_facts_authorized(app.state.investment_store, app.state.fundamental_store,
                request.instrument_id, request.as_of, fact_names=tuple(request.fact_names), actor=subject,
                idempotency_key=request.idempotency_key)
        except (InvestmentValidationError, ValueError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except Exception as error:
            app.state.metrics.increment("investment.fundamental_materialization.failed")
            raise HTTPException(status_code=502, detail="Fundamental evidence source unavailable.") from error
        app.state.metrics.increment("investment.fundamental_materialization.succeeded")
        return {"idempotency_key": request.idempotency_key, "actor": subject, "fact_ids": [str(fact.fact_id) for fact in facts], "observation_count": len(facts)}

    @app.get("/investments/fundamental-materializations/{instrument_id}")
    def investment_materialization_history(instrument_id: str, _: None = Depends(protected_operator)) -> list[dict[str, object]]:
        if app.state.investment_store is None:
            raise HTTPException(status_code=503, detail="Investment evidence unavailable.")
        return [{"idempotency_key": key, "actor": actor, "as_of": as_of, "status": status,
                 "fact_ids": [str(fact_id) for fact_id in fact_ids], "error": error, "requested_at": requested.isoformat()}
                for key, actor, as_of, status, fact_ids, error, requested in app.state.investment_store.materialization_commands(instrument_id)]

    @app.get("/data-health/return-providers/{provider}")
    def return_provider_health(provider: str, _: None = Depends(protected_operator)) -> dict[str, object]:
        if app.state.return_history is None:
            raise HTTPException(status_code=503, detail="Return-history evidence unavailable.")
        health = app.state.return_history.provider_health(provider)
        if health is None:
            raise HTTPException(status_code=404, detail="Unknown return provider.")
        checked_at, healthy, reason, failures = health
        app.state.metrics.increment("return_history.provider_health.viewed")
        return {"provider": provider, "checked_at": checked_at.isoformat(), "healthy": healthy, "reason": reason, "consecutive_failures": failures}

    @app.get("/data-health/return-ingestion/accounts/{account_id}")
    def return_ingestion_evidence(account_id: str, _: None = Depends(protected_operator)) -> dict[str, object]:
        if app.state.return_history is None:
            raise HTTPException(status_code=503, detail="Return-history evidence unavailable.")
        app.state.metrics.increment("return_history.ingestion_evidence.viewed")
        return {
            "runs": [{"run_id": str(run_id), "provider": provider, "start_at": start.isoformat(), "end_at": end.isoformat(), "status": status, "observation_count": count, "error": error} for run_id, provider, start, end, status, count, error in app.state.return_history.ingestion_runs(account_id)],
            "commands": [{"idempotency_key": key, "actor": actor, "provider": provider, "start_at": start.isoformat(), "end_at": end.isoformat(), "status": status, "observation_count": count, "error": error, "requested_at": requested.isoformat()} for key, actor, provider, start, end, status, count, error, requested in app.state.return_history.ingestion_commands(account_id)],
        }

    @app.post("/data-health/return-ingestion/cadence", status_code=201)
    def set_return_ingestion_cadence(request: ReturnIngestionCadenceRequest, subject: str = Depends(data_steward_operator)) -> dict[str, object]:
        if app.state.return_history is None:
            raise HTTPException(status_code=503, detail="Return-history evidence unavailable.")
        cadence = ReturnIngestionCadence(request.account_id, request.provider, timedelta(seconds=request.interval_seconds), timedelta(seconds=request.grace_seconds), subject, datetime.now(timezone.utc))
        try:
            app.state.return_history.set_ingestion_cadence(cadence)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        app.state.metrics.increment("return_history.cadence.updated")
        return {"account_id": cadence.account_id, "provider": cadence.provider, "interval_seconds": request.interval_seconds, "grace_seconds": request.grace_seconds, "approved_by": cadence.approved_by, "updated_at": cadence.updated_at.isoformat()}

    @app.get("/data-health/return-ingestion/due")
    def due_return_ingestion(as_of: str | None = None, _: None = Depends(protected_operator)) -> list[dict[str, object]]:
        if app.state.return_history is None:
            raise HTTPException(status_code=503, detail="Return-history evidence unavailable.")
        try:
            now = datetime.now(timezone.utc) if as_of is None else datetime.fromisoformat(as_of)
            due = app.state.return_history.due_ingestion_cadences(now)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        app.state.metrics.increment("return_history.cadence_due.viewed")
        return [{"account_id": cadence.account_id, "provider": cadence.provider, "interval_seconds": int(cadence.interval.total_seconds()), "grace_seconds": int(cadence.grace.total_seconds()), "approved_by": cadence.approved_by, "last_successful_at": None if completed is None else completed.isoformat(), "overdue": overdue} for cadence, completed, overdue in due]

    @app.get("/data-health/return-ingestion/cadences")
    def return_ingestion_cadences(_: None = Depends(protected_operator)) -> list[dict[str, object]]:
        if app.state.return_history is None:
            raise HTTPException(status_code=503, detail="Return-history evidence unavailable.")
        now = datetime.now(timezone.utc)
        due = {(item.account_id, item.provider): (completed, overdue) for item, completed, overdue in app.state.return_history.due_ingestion_cadences(now)}
        return [{"account_id": item.account_id, "provider": item.provider, "interval_seconds": int(item.interval.total_seconds()), "grace_seconds": int(item.grace.total_seconds()), "approved_by": item.approved_by, "updated_at": item.updated_at.isoformat(), "due": (state := due.get((item.account_id, item.provider))) is not None, "overdue": False if state is None else state[1], "last_successful_at": None if state is None or state[0] is None else state[0].isoformat()} for item in app.state.return_history.ingestion_cadences()]

    @app.post("/risk/portfolio")
    def portfolio_risk_report(request: PortfolioRiskRequest, _: None = Depends(risk_reviewer_operator)) -> dict[str, object]:
        from decimal import Decimal
        exposures = [PortfolioExposure(item.instrument_id, Decimal(item.notional), item.asset_class, item.sector) for item in request.exposures]
        scenario = StressScenario("operator_scenario", {key: Decimal(value) for key, value in request.shocks.items()})
        try:
            policy = PortfolioRiskPolicy(Decimal(request.maximum_gross_notional), Decimal(request.maximum_single_weight), Decimal(request.maximum_scenario_loss))
            decision = evaluate_portfolio(exposures, Decimal(request.equity), scenario, policy)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        app.state.metrics.increment("risk.portfolio.evaluated")
        return {"approved": decision.approved, "reasons": decision.reasons, "gross": str(decision.gross), "net": str(decision.net), "stress_loss": str(decision.stress_loss)}

    return app


app = build_app()
