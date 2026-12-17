"""Immutable, content-addressed backtest trade ledgers (research only, no stop/target/R-multiple).
Revision ID: 20261021_0068
Revises: 20261020_0067
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261021_0068'
down_revision = '20261020_0067'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE backtest_trade_ledgers (
        ledger_id UUID PRIMARY KEY,
        experiment_id UUID NOT NULL REFERENCES research_experiments(experiment_id),
        strategy_version_id UUID NOT NULL REFERENCES strategy_versions(strategy_version_id),
        dataset_version_id UUID NOT NULL REFERENCES dataset_versions(dataset_version_id),
        strategy_version TEXT NOT NULL CHECK(btrim(strategy_version) <> ''),
        dataset_version TEXT NOT NULL CHECK(btrim(dataset_version) <> ''),
        instrument_id TEXT NOT NULL CHECK(btrim(instrument_id) <> ''),
        cost_model_version TEXT NOT NULL CHECK(btrim(cost_model_version) <> ''),
        cost_fixed_per_turnover NUMERIC NOT NULL CHECK(cost_fixed_per_turnover >= 0 AND cost_fixed_per_turnover <> 'NaN'),
        cost_percentage_per_turnover NUMERIC NOT NULL CHECK(cost_percentage_per_turnover >= 0 AND cost_percentage_per_turnover <> 'NaN'),
        cost_spread_fraction_per_turnover NUMERIC NOT NULL CHECK(cost_spread_fraction_per_turnover >= 0 AND cost_spread_fraction_per_turnover <> 'NaN'),
        evidence_tier TEXT NOT NULL CHECK(evidence_tier IN ('T0_SYNTHETIC','T1_RETROSPECTIVE')),
        claim_ceiling TEXT NOT NULL CHECK(btrim(claim_ceiling) <> ''),
        schema_version TEXT NOT NULL CHECK(schema_version = 'backtest-trade-ledger-v1'),
        calculation_version TEXT NOT NULL CHECK(btrim(calculation_version) <> ''),
        execution_model_version TEXT NOT NULL CHECK(btrim(execution_model_version) <> ''),
        exposure_unit TEXT NOT NULL CHECK(exposure_unit = 'FRACTION_OF_EQUITY'),
        first_bar_at TIMESTAMPTZ NOT NULL,
        last_bar_at TIMESTAMPTZ NOT NULL,
        bar_count INTEGER NOT NULL CHECK(bar_count >= 2),
        trade_count INTEGER NOT NULL CHECK(trade_count >= 0),
        reconciliation JSONB NOT NULL CHECK(jsonb_typeof(reconciliation)='object' AND reconciliation->>'reconciled' = 'true'),
        content_hash CHAR(64) NOT NULL UNIQUE CHECK(content_hash ~ '^[0-9a-f]{64}$'),
        CHECK(first_bar_at < last_bar_at),
        UNIQUE(experiment_id, calculation_version, execution_model_version))""")
    op.execute("""CREATE TABLE backtest_trades (
        ledger_id UUID NOT NULL REFERENCES backtest_trade_ledgers(ledger_id),
        trade_index INTEGER NOT NULL CHECK(trade_index >= 0),
        direction TEXT NOT NULL CHECK(direction IN ('LONG','SHORT')),
        status TEXT NOT NULL CHECK(status IN ('CLOSED','OPEN_AT_END_OF_DATA')),
        exposure NUMERIC NOT NULL CHECK(exposure <> 0 AND exposure <> 'NaN'),
        entry_bar_index INTEGER NOT NULL CHECK(entry_bar_index >= 0),
        entry_at TIMESTAMPTZ NOT NULL,
        entry_price NUMERIC NOT NULL CHECK(entry_price > 0 AND entry_price <> 'NaN'),
        last_held_bar_index INTEGER NOT NULL CHECK(last_held_bar_index > entry_bar_index),
        last_held_bar_at TIMESTAMPTZ NOT NULL CHECK(last_held_bar_at > entry_at),
        last_held_bar_price NUMERIC NOT NULL CHECK(last_held_bar_price > 0 AND last_held_bar_price <> 'NaN'),
        exit_at TIMESTAMPTZ,
        exit_price NUMERIC CHECK(exit_price > 0 AND exit_price <> 'NaN'),
        holding_periods INTEGER NOT NULL CHECK(holding_periods >= 1),
        holding_seconds BIGINT NOT NULL CHECK(holding_seconds > 0),
        entry_turnover NUMERIC NOT NULL CHECK(entry_turnover > 0 AND entry_turnover <> 'NaN'),
        entry_cost NUMERIC NOT NULL CHECK(entry_cost >= 0 AND entry_cost <> 'NaN'),
        exit_turnover NUMERIC CHECK(exit_turnover >= 0 AND exit_turnover <> 'NaN'),
        exit_cost NUMERIC CHECK(exit_cost >= 0 AND exit_cost <> 'NaN'),
        exit_cost_attribution TEXT NOT NULL CHECK(exit_cost_attribution IN ('SEPARATE_PERIOD','IN_NEXT_ENTRY','NOT_REALIZED')),
        gross_return NUMERIC NOT NULL CHECK(gross_return <> 'NaN'),
        net_return NUMERIC NOT NULL CHECK(net_return <> 'NaN'),
        PRIMARY KEY (ledger_id, trade_index),
        CHECK((status = 'CLOSED' AND exit_at IS NOT NULL AND exit_price IS NOT NULL AND exit_at = last_held_bar_at
               AND exit_turnover IS NOT NULL AND exit_cost IS NOT NULL AND exit_cost_attribution <> 'NOT_REALIZED')
           OR (status = 'OPEN_AT_END_OF_DATA' AND exit_at IS NULL AND exit_price IS NULL AND exit_turnover IS NULL
               AND exit_cost IS NULL AND exit_cost_attribution = 'NOT_REALIZED')),
        CHECK((direction = 'LONG' AND exposure > 0) OR (direction = 'SHORT' AND exposure < 0)))""")
    op.execute(immutable_trigger_sql('backtest_trade_ledgers'))
    op.execute(immutable_trigger_sql('backtest_trades'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS backtest_trades')
    op.execute('DROP TABLE IF EXISTS backtest_trade_ledgers')
