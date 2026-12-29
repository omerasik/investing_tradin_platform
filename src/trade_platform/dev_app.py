"""Development application factory for local research against PostgreSQL."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI

from .api import build_app
from .audit import SQLiteAuditStore
from .auto_search_v1 import STORE_VARIABLE_V1 as AUTO_SEARCH_VARIABLE
from .campaign_api_v1 import CAMPAIGN_FOLDER_VARIABLE_V1
from .config import PlatformConfig
from .first_party_capture_archive_v1 import default_archive_root
from .forward_tracking_v1 import STORE_VARIABLE_V1 as FORWARD_TRACKING_VARIABLE
from .historical_backtest_v1 import HISTORY_ROOT_VARIABLE_V1
from .operator_dashboard import PostgresOperatorDashboardQueries
from .persistence import PersistenceTarget, PostgresDatabase
from .personal_idea_log_v1 import PostgresPersonalIdeaLogV1
from .personal_portfolio_combined_v1 import PostgresCombinedPortfoliosV1
from .personal_portfolio_store_v1 import PostgresPersonalPortfolioStoreV1
from .personal_price_alerts_v1 import PostgresPriceAlertsV1
from .personal_saved_screens_v1 import PostgresPersonalSavedScreensV1
from .personal_trade_journal_v1 import PostgresPersonalTradeJournalV1
from .personal_watchlist_v1 import PostgresPersonalWatchlistV1
from .prop_firm_rulebook_log_v1 import PostgresRulebookLogV1
from .research_results_v1 import VAULT_VARIABLE_V1
from .research_terminal_commands_v1 import PostgresTerminalCommandLedgerV1
from .security import InMemoryRateLimiter, OperatorAuthenticator
from .share_prices_v1 import STORE_VARIABLE_V1
from .strategy_log_v1 import PostgresStrategyLogV1
from .strategy_searches_v1 import PostgresStrategySearchesV1
from .terminal_paper_prices_v1 import terminal_paper_prices_from_environment_v1


def create_dev_app(database: PostgresDatabase | None = None) -> FastAPI:
    dsn = (
        os.environ.get("POSTGRES_DSN")
        or os.environ.get("POSTGRES_TEST_DSN")
        or "postgresql://postgres:postgres@127.0.0.1:5439/trade_platform"  # pragma: allowlist secret
    )
    token = os.environ.get("TRADE_PLATFORM_OPERATOR_TOKEN", "local-dev-operator-token")
    env_name = os.environ.get("TRADE_PLATFORM_ENVIRONMENT", "local_research")

    db = database or PostgresDatabase(dsn)
    config = PlatformConfig(
        environment=env_name,
        persistence_target=PersistenceTarget.POSTGRES,
        persistence_location=dsn,
    )

    # The dev API runs on the recorder host, so it reads the default capture
    # archive unless pointed elsewhere; the protected runtime stays UNCONFIGURED.
    capture_root = os.environ.get("TRADE_PLATFORM_CAPTURE_ARCHIVE_ROOT")
    # The R1B universe recorder (OR-2) writes beside it, as
    # 'capture_bybit_public.py universe' does by default.
    universe_root = os.environ.get("TRADE_PLATFORM_UNIVERSE_CAPTURE_ARCHIVE_ROOT")
    # Same for the R2B research data plane (charts); the default mirrors
    # research_data_plane_v1.default_research_data_root without importing pyarrow.
    research_root = os.environ.get("TRADE_PLATFORM_RESEARCH_DATA_ROOT")

    # Recorded share prices have no default place: without the variable they are not connected.
    share_prices = os.environ.get(STORE_VARIABLE_V1)
    forward_tracking = os.environ.get(FORWARD_TRACKING_VARIABLE)
    auto_search = os.environ.get(AUTO_SEARCH_VARIABLE)
    evidence_vault = os.environ.get(VAULT_VARIABLE_V1)
    history_root = os.environ.get(HISTORY_ROOT_VARIABLE_V1)
    campaigns = os.environ.get(CAMPAIGN_FOLDER_VARIABLE_V1)

    return build_app(
        config=config,
        audit_store=SQLiteAuditStore(),
        authenticator=OperatorAuthenticator(token),
        rate_limiter=InMemoryRateLimiter(max_requests=10_000),
        operator_dashboard_queries=PostgresOperatorDashboardQueries(
            db, terminal_paper_prices=terminal_paper_prices_from_environment_v1()),
        terminal_commands=PostgresTerminalCommandLedgerV1(db),
        personal_portfolio=PostgresPersonalPortfolioStoreV1(db),
        personal_watchlist=PostgresPersonalWatchlistV1(db),
        personal_price_alerts=PostgresPriceAlertsV1(db),
        personal_portfolio_combined=PostgresCombinedPortfoliosV1(db),
        personal_trade_journal=PostgresPersonalTradeJournalV1(db),
        personal_saved_screens=PostgresPersonalSavedScreensV1(db),
        personal_idea_log=PostgresPersonalIdeaLogV1(db),
        strategy_log=PostgresStrategyLogV1(db),
        strategy_searches=PostgresStrategySearchesV1(db),
        prop_firm_rulebooks=PostgresRulebookLogV1(db),
        capture_archive_root=Path(capture_root) if capture_root else default_archive_root(),
        universe_capture_archive_root=(
            Path(universe_root) if universe_root else default_archive_root().parent / "capture-universe-r1b"
        ),
        share_price_root=Path(share_prices) if share_prices else None,
        forward_tracking_root=Path(forward_tracking) if forward_tracking else None,
        auto_search_root=Path(auto_search) if auto_search else None,
        evidence_vault=Path(evidence_vault) if evidence_vault else None,
        history_root=Path(history_root) if history_root else None,
        campaign_root=Path(campaigns) if campaigns else None,
        research_data_root=(
            Path(research_root) if research_root else Path.home() / ".trade_platform" / "research-data"
        ),
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("API_PORT", "8000"))
    uvicorn.run(create_dev_app(), host="127.0.0.1", port=port)
