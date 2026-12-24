"""Price levels the operator wants to be told about: append-only set and remove events.
Revision ID: 20261101_0080
Revises: 20261031_0079

Additive: one new table, no existing table, column or row is altered. A row holds what the operator typed and the day of the
newest close they saw, never a price of the provider. An alert is a reminder: it drives no signal and no order.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261101_0080'
down_revision = '20261031_0079'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE personal_price_alert_events (
        event_id UUID PRIMARY KEY,
        sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
        alert_id UUID NOT NULL,
        action TEXT NOT NULL CHECK(action IN ('SET','REMOVED')),
        instrument_id TEXT NOT NULL REFERENCES professional_instruments(instrument_id),
        direction TEXT CHECK(direction IN ('ABOVE','BELOW')),
        level NUMERIC(20,8) CHECK(level > 0),
        currency TEXT CHECK(btrim(currency) <> ''),
        basis_day DATE,
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL,
        UNIQUE(alert_id, action),
        CONSTRAINT personal_price_alert_set_is_whole CHECK(CASE action
            WHEN 'SET' THEN direction IS NOT NULL AND level IS NOT NULL AND currency IS NOT NULL AND basis_day IS NOT NULL
            ELSE direction IS NULL AND level IS NULL AND currency IS NULL AND basis_day IS NULL END))""")
    op.execute(immutable_trigger_sql('personal_price_alert_events'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS personal_price_alert_events')
