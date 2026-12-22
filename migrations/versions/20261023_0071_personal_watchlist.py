"""Personal watch list: append-only add and remove events, one list for the single operator.
Revision ID: 20261023_0071
Revises: 20261022_0070

Additive: one new table, no existing table, column or row is altered. An instrument is on the list when its last
event is ADDED. A star is a personal bookmark: it is not the research watch list of owner decision OR-9 and drives no
alert, signal or order.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261023_0071'
down_revision = '20261022_0070'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE personal_watchlist_events (
        event_id UUID PRIMARY KEY,
        sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
        instrument_id TEXT NOT NULL REFERENCES professional_instruments(instrument_id),
        action TEXT NOT NULL CHECK(action IN ('ADDED','REMOVED')),
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL)""")
    op.execute("CREATE INDEX personal_watchlist_events_latest ON personal_watchlist_events(instrument_id, sequence DESC)")
    op.execute(immutable_trigger_sql('personal_watchlist_events'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS personal_watchlist_events')
