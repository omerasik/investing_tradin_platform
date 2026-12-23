"""Personal trade journal: the operator's own record of trades made elsewhere, one row per version of a trade.
Revision ID: 20261026_0074
Revises: 20261025_0073

Additive: one new append-only table, no existing table, column or row is altered. A correction, a close and a removal
are each a new row with the next ``revision``; the highest one is the current state and the earlier ones stay readable.
Nothing here reaches a broker, and no backtest, paper or live result is read from or written to this table.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261026_0074'
down_revision = '20261025_0073'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE personal_trade_journal_revisions (
        revision_id UUID PRIMARY KEY,
        sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
        trade_id UUID NOT NULL,
        revision INTEGER NOT NULL CHECK(revision >= 1),
        status TEXT NOT NULL CHECK(status IN ('OPEN','CLOSED','VOIDED')),
        instrument_name TEXT NOT NULL CHECK(btrim(instrument_name) <> '' AND char_length(instrument_name) <= 60),
        currency CHAR(3) NOT NULL CHECK(currency ~ '^[A-Z]{3}$'),
        direction TEXT NOT NULL CHECK(direction IN ('LONG','SHORT')),
        quantity NUMERIC(24,8) NOT NULL CHECK(quantity > 0),
        entry_date DATE NOT NULL,
        entry_price NUMERIC(24,8) NOT NULL CHECK(entry_price > 0),
        stop_price NUMERIC(24,8) CHECK(stop_price > 0),
        setup TEXT CHECK(btrim(setup) <> '' AND char_length(setup) <= 60),
        reason TEXT NOT NULL CHECK(btrim(reason) <> '' AND char_length(reason) <= 1000),
        exit_date DATE,
        exit_price NUMERIC(24,8) CHECK(exit_price >= 0),
        fees NUMERIC(24,8) CHECK(fees >= 0),
        followed_plan BOOLEAN,
        lesson TEXT CHECK(btrim(lesson) <> '' AND char_length(lesson) <= 1000),
        void_reason TEXT CHECK(btrim(void_reason) <> '' AND char_length(void_reason) <= 200),
        source TEXT NOT NULL CHECK(source = 'USER_PROVIDED_UNVERIFIED'),
        idempotency_key TEXT NOT NULL UNIQUE CHECK(btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 128),
        content_hash CHAR(64) NOT NULL CHECK(content_hash ~ '^[0-9a-f]{64}$'),
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL,
        UNIQUE(trade_id, revision),
        CHECK(stop_price IS NULL OR (direction = 'LONG' AND stop_price < entry_price)
              OR (direction = 'SHORT' AND stop_price > entry_price)),
        CHECK((exit_date IS NULL) = (exit_price IS NULL) AND (exit_price IS NULL) = (fees IS NULL)),
        CHECK(exit_date IS NULL OR exit_date >= entry_date),
        CHECK(exit_date IS NOT NULL OR (followed_plan IS NULL AND lesson IS NULL)),
        CHECK(status = 'VOIDED' OR (status = 'CLOSED') = (exit_date IS NOT NULL)),
        CHECK((status = 'VOIDED') = (void_reason IS NOT NULL)))""")
    op.execute(immutable_trigger_sql('personal_trade_journal_revisions'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS personal_trade_journal_revisions')
