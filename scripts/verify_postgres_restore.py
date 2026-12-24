"""Verify a PostgreSQL backup restored into a separate fresh database."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import psycopg

from trade_platform.persistence import PostgresDatabase
from trade_platform.postgres_paper_oms import PostgresPaperOms
from trade_platform.postgres_recovery import PostgresRecoveryGate

CRITICAL_TABLES = (
    "personal_portfolios",
    "personal_portfolio_transactions",
    "personal_portfolio_transaction_voids",
    "personal_portfolio_valuations",
    "personal_watchlist_events",
    "personal_price_alert_events",
    "personal_trade_journal_revisions",
    "personal_saved_screen_events",
    "personal_idea_revisions",
    "personal_strategy_test_revisions",
    "strategy_search_reports",
    "personal_rulebook_revisions",
    "personal_exchange_rates",
    "experiment_benchmark_associations",
    "backtest_trade_ledgers",
    "backtest_trades",
    "runner_consumed_live_bars",
    "runtime_signal_proposals",
    "runtime_signal_validations",
    "runtime_signal_lifecycle_events",
    "paper_order_intents",
    "oms_events",
    "fills",
    "broker_sync_events",
    "broker_event_cursors",
    "risk_reservations",
    "risk_decisions",
    "operational_alerts",
    "operational_alert_events",
    "paper_execution_quality_evidence",
    "paper_shadow_rehearsal_evidence",
    "operational_job_policy_versions",
    "operational_job_runs",
    "operational_alert_route_policy_versions",
    "operational_alert_delivery_outbox",
    "retention_policy_versions",
    "object_evidence_manifests",
    "retention_evaluations",
    "external_identity_mapping_policies",
    "authorization_decisions",
    "model_evaluation_policy_versions",
    "model_evaluation_reports",
    "model_evaluation_observations",
    "research_retrieval_policy_versions",
    "internal_research_evidence_chunks",
    "research_retrieval_reports",
    "research_retrieval_results",
    "agent_answer_evaluation_policy_versions",
    "agent_answer_evaluation_reports",
    "agent_answer_claim_evaluations",
    "model_monitoring_policy_versions",
    "model_monitoring_reports",
    "model_explanation_sensitivity_scenarios",
    "model_degradation_observations",
    "report_schedule_policy_versions",
    "cost_budget_policy_versions",
    "operational_cost_observations",
    "cost_value_assessments",
    "governance_reports",
    "governance_report_sections",
    "governance_report_cost_observations",
    "agent_workflow_governance_policy_versions",
    "agent_workflow_schedule_policy_versions",
    "scheduled_agent_workflow_assessments",
    "scheduled_agent_workflow_candidates",
    "historical_analogue_policy_versions",
    "model_explanation_targets",
    "historical_analogue_candidates",
    "historical_analogue_reports",
    "historical_analogue_report_members",
    "kill_switch_events",
    "reconciliations",
    "reconciled_account_evidence",
    "reconciled_position_evidence",
    "quant_validation_artifacts",
    "validation_packages",
    "validation_package_artifacts",
    "strategy_definitions",
    "strategy_versions",
    "research_experiments",
    "walk_forward_evidence",
    "golden_execution_artifacts",
    "strategy_promotion_decisions",
    "strategy_activation_events",
    "professional_instruments",
    "professional_symbol_mappings",
    "professional_identifier_mappings",
    "professional_instrument_lifecycle_events",
    "professional_calendar_definitions",
    "professional_calendar_weekly_sessions",
    "professional_calendar_exceptions",
    "futures_contract_series",
    "futures_contract_specifications",
    "futures_margin_requirements",
    "futures_continuous_series_policies",
    "futures_continuous_series_members",
    "crypto_instrument_specifications",
    "crypto_funding_conventions",
    "crypto_venue_trading_rules",
    "historical_source_capabilities",
    "futures_settlement_observations",
    # Module 3I.2 renamed futures_open_interest_observations to this one
    # cross-asset authority; its canonical payload identity in sealed dataset
    # hashes is deliberately unchanged.
    "open_interest_observations",
    "crypto_funding_observations",
    "crypto_reference_price_observations",
    # Module 3B.2 optional typed OHLCV volume/turnover semantics sidecar.
    "historical_ohlcv_volume_semantics",
    "futures_term_structure_methods",
    "futures_term_structure_curves",
    "futures_term_structure_points",
    "historical_data_sources",
    "historical_raw_observations",
    "historical_normalized_observations",
    "historical_dataset_versions",
    "historical_dataset_members",
    "historical_ingestion_checkpoints",
    "data_health_assessments",
    "data_health_findings",
    "pit_fundamental_sources",
    "pit_fundamental_filings",
    "pit_fundamental_facts",
    "pit_macro_sources",
    "pit_macro_observations",
    "feature_definition_versions",
    "feature_materializations",
    "strategy_scorecards",
    "scorecard_metric_observations",
    "scorecard_components",
    "scorecard_data_health_assessments",
    "scorecard_validation_packages",
    "investment_theses",
    "investment_evidence",
    "investment_evidence_data_health_assessments",
    "investment_reviews",
    "investment_policy_versions",
    "investment_rebalance_candidates",
    "regime_model_versions",
    "regime_runs",
    "regime_run_data_health_assessments",
    "regime_observations",
    "regime_run_observations",
    "regime_method_evaluations",
    "regime_run_method_evaluations",
    "regime_risk_adjustment_candidates",
    "portfolio_construction_policy_versions",
    "portfolio_construction_runs",
    "portfolio_construction_run_data_health_assessments",
    "portfolio_sleeve_inputs",
    "portfolio_covariance_estimates",
    "portfolio_target_candidates",
    "portfolio_target_sleeve_weights",
    "portfolio_constraint_evaluations",
    "portfolio_risk_gate_evidence",
    "news_source_policy_versions",
    "news_document_revisions",
    "news_document_entity_links",
    "news_event_extractions",
    "news_event_clusters",
    "news_event_cluster_members",
    "news_event_lineage",
    "news_event_assessments",
    "news_event_assessment_data_health",
    "news_event_research_candidates",
    "sre_service_versions",
    "sre_slo_policy_versions",
    "sre_telemetry_events",
    "sre_dependency_probes",
    "sre_sli_windows",
    "sre_alert_policy_versions",
    "sre_alerts",
    "sre_alert_events",
    "sre_incidents",
    "sre_failure_drill_runs",
    "social_source_policy_versions",
    "social_content_observations",
    "social_narrative_clusters",
    "social_narrative_cluster_members",
    "social_narrative_metric_windows",
    "social_narrative_window_data_health",
)


# Tables that exist only from a given Alembic revision onward. A restore of an older backup legitimately
# lacks them; they must then be absent from BOTH databases. Revision ids are date-prefixed and the
# history is linear (tests assert both), so lexicographic order is chronological.
TABLE_INTRODUCED_AT = {
    "runner_consumed_live_bars": "20261020_0067",
    "backtest_trade_ledgers": "20261021_0068",
    "backtest_trades": "20261021_0068",
    "experiment_benchmark_associations": "20261021_0069",
    "personal_portfolios": "20261022_0070",
    "personal_portfolio_transactions": "20261022_0070",
    "personal_portfolio_transaction_voids": "20261022_0070",
    "personal_portfolio_valuations": "20261022_0070",
    "personal_watchlist_events": "20261023_0071",
    "personal_exchange_rates": "20261025_0073",
    "personal_trade_journal_revisions": "20261026_0074",
    "personal_saved_screen_events": "20261027_0075",
    "personal_idea_revisions": "20261028_0076",
    "personal_strategy_test_revisions": "20261029_0077",
    "strategy_search_reports": "20261030_0078",
    "personal_rulebook_revisions": "20261031_0079",
    "personal_price_alert_events": "20261101_0080",
}

PROFILE_FULL = "full"
PROFILE_EVIDENCE = "evidence"


def known_revisions(versions_dir: Path | None = None) -> frozenset[str]:
    directory = versions_dir or Path(__file__).resolve().parents[1] / "migrations" / "versions"
    return frozenset(
        match.group(1)
        for path in directory.glob("*.py")
        if (match := re.match(r"^(\d{8}_\d{4})_", path.name))
    )


def applicable_tables(revision: str, known: frozenset[str] | None = None) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Split CRITICAL_TABLES into (must exist at this revision, must be absent at this revision)."""
    if revision not in (known if known is not None else known_revisions()):
        raise RuntimeError("restore_unknown_alembic_revision")
    present: list[str] = []
    absent: list[str] = []
    for table in CRITICAL_TABLES:
        introduced = TABLE_INTRODUCED_AT.get(table)
        (absent if introduced is not None and revision < introduced else present).append(table)
    return tuple(present), tuple(absent)


def _table_exists(dsn: str, table: str) -> bool:
    with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s) IS NOT NULL", (f"public.{table}",))
        return bool(cursor.fetchone()[0])


def _snapshot(dsn: str, table: str) -> tuple[int, str]:
    with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
        cursor.execute(
            f"SELECT to_jsonb(value)::text FROM {table} AS value "  # nosec B608: fixed allow-list
            "ORDER BY to_jsonb(value)::text"
        )
        rows = [str(row[0]) for row in cursor.fetchall()]
    payload = json.dumps(rows, separators=(",", ":")).encode()
    return len(rows), hashlib.sha256(payload).hexdigest()


def verify_restore(
    source_dsn: str,
    restored_dsn: str,
    *,
    profile: str = PROFILE_FULL,
    expected_revision: str | None = None,
) -> dict[str, Any]:
    """Reconcile a restored database against its source.

    ``full`` additionally requires paper-OMS, risk, kill-switch and promotion state (the CI drill's
    database). ``evidence`` is for a research-evidence database that never held paper-OMS state (the
    hosted read-only terminal): every critical table is still hash-reconciled, but absent OMS rows are
    not an error. Neither profile ever weakens a hash or revision comparison.
    """
    if profile not in (PROFILE_FULL, PROFILE_EVIDENCE):
        raise RuntimeError("restore_unknown_profile")
    results: dict[str, Any] = {"tables": {}, "profile": profile}
    with (
        psycopg.connect(source_dsn) as source,
        psycopg.connect(restored_dsn) as restored,
        source.cursor() as source_cursor,
        restored.cursor() as restored_cursor,
    ):
        source_cursor.execute("SELECT version_num FROM alembic_version")
        restored_cursor.execute("SELECT version_num FROM alembic_version")
        source_revision = str(source_cursor.fetchone()[0])
        restored_revision = str(restored_cursor.fetchone()[0])
        if source_revision != restored_revision:
            raise RuntimeError("restore_alembic_revision_mismatch")
        results["alembic_revision"] = restored_revision
        if expected_revision is not None and restored_revision != expected_revision:
            raise RuntimeError("restore_alembic_revision_not_expected")

    must_exist, must_be_absent = applicable_tables(restored_revision)
    for table in must_be_absent:
        if _table_exists(source_dsn, table) or _table_exists(restored_dsn, table):
            raise RuntimeError(f"restore_table_present_before_its_revision:{table}")
        results["tables"][table] = {"state": "NOT_APPLICABLE_AT_REVISION", "introduced_at": TABLE_INTRODUCED_AT[table]}
    for table in must_exist:
        if not _table_exists(restored_dsn, table):
            raise RuntimeError(f"restore_table_missing:{table}")
        source_snapshot = _snapshot(source_dsn, table)
        restored_snapshot = _snapshot(restored_dsn, table)
        if source_snapshot != restored_snapshot:
            raise RuntimeError(f"restore_table_mismatch:{table}")
        results["tables"][table] = {
            "state": "RECONCILED",
            "rows": restored_snapshot[0],
            "sha256": restored_snapshot[1],
        }

    database = PostgresDatabase(restored_dsn)
    gate = PostgresRecoveryGate(database)
    gate.require_reconciliation("fresh_restore_drill")
    if not gate.blocks():
        raise RuntimeError("restore_gate_not_active")
    results["risk_increase_blocked_before_reconciliation"] = True
    results["paper_submission_blocked_before_reconciliation"] = True

    with database.transaction() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT package_id, content_hash, canonical_manifest, integrity_status "
            "FROM validation_packages"
        )
        for package_id, content_hash, manifest, status in cursor.fetchall():
            if status == "VERIFIED":
                if (
                    manifest is None
                    or hashlib.sha256(str(manifest).encode()).hexdigest() != content_hash
                ):
                    raise RuntimeError(f"restore_validation_manifest_mismatch:{package_id}")
            elif status != "LEGACY_UNVERIFIABLE" or manifest is not None:
                raise RuntimeError(f"restore_validation_integrity_state_invalid:{package_id}")
        if profile == PROFILE_FULL:
            cursor.execute("SELECT intent_id FROM paper_order_intents ORDER BY created_at DESC LIMIT 1")
            intent_row = cursor.fetchone()
            if intent_row is None:
                raise RuntimeError("restore_has_no_oms_state")
            intent_id = intent_row[0]
            cursor.execute("SELECT COUNT(*) FROM broker_event_cursors")
            if int(cursor.fetchone()[0]) < 1:
                raise RuntimeError("restore_has_no_broker_cursor")
            cursor.execute("SELECT COUNT(*) FROM risk_decisions")
            if int(cursor.fetchone()[0]) < 1:
                raise RuntimeError("restore_has_no_risk_state")
            cursor.execute("SELECT COUNT(*) FROM kill_switch_events")
            if int(cursor.fetchone()[0]) < 1:
                raise RuntimeError("restore_has_no_kill_switch_state")
            cursor.execute("SELECT COUNT(*) FROM reconciliations WHERE complete = true")
            if int(cursor.fetchone()[0]) < 1:
                raise RuntimeError("restore_reconciliation_incomplete")
            cursor.execute("SELECT COUNT(*) FROM strategy_promotion_decisions")
            if int(cursor.fetchone()[0]) < 1:
                raise RuntimeError("restore_has_no_promotion_history")

    if profile == PROFILE_FULL:
        order = PostgresPaperOms(database).get(intent_id)
        results["reconstructed_order_status"] = order.status.value
    gate.mark_reconciled("restore_hashes_and_authorities_reconciled")
    if gate.blocks():
        raise RuntimeError("restore_gate_not_released")
    results["reconciliation"] = "MATCHED"
    database.close()
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dsn", required=True)
    parser.add_argument("--restored-dsn", required=True)
    parser.add_argument("--profile", choices=(PROFILE_FULL, PROFILE_EVIDENCE), default=PROFILE_FULL)
    parser.add_argument("--expected-revision", default=None)
    args = parser.parse_args()
    print(json.dumps(
        verify_restore(args.source_dsn, args.restored_dsn, profile=args.profile, expected_revision=args.expected_revision),
        sort_keys=True,
    ))


if __name__ == "__main__":
    main()
