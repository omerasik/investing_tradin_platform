"""Personal saved screens: append-only save and remove events of the operator's own screener conditions.
Revision ID: 20261027_0075
Revises: 20261026_0074

Additive: one new table, no existing table, column or row is altered. The last event of a name decides what is saved
under it. A saved screen holds conditions only, never results, and drives no alert, signal or order.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261027_0075'
down_revision = '20261026_0074'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE personal_saved_screen_events (
        event_id UUID PRIMARY KEY,
        sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
        name_key TEXT NOT NULL CHECK(btrim(name_key) <> ''),
        name TEXT NOT NULL CHECK(btrim(name) = name AND char_length(name) BETWEEN 1 AND 60),
        action TEXT NOT NULL CHECK(action IN ('SAVED','REMOVED')),
        screen JSONB CHECK(jsonb_typeof(screen) = 'object'),
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL,
        CHECK((action = 'SAVED') = (screen IS NOT NULL)))""")
    op.execute("CREATE INDEX personal_saved_screen_events_latest ON personal_saved_screen_events(name_key, sequence DESC)")
    op.execute(immutable_trigger_sql('personal_saved_screen_events'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS personal_saved_screen_events')
