"""Personal idea log: investment ideas the operator writes down before knowing how they end, one row per version.
Revision ID: 20261028_0076
Revises: 20261027_0075

Additive: one new append-only table, no existing table, column or row is altered. A correction, an outcome and a removal
are each a new row with the next ``revision``; the highest one is the current state and the earlier ones stay readable.
Prices are typed by the operator. Nothing here is a signal, an approval or an order.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261028_0076'
down_revision = '20261027_0075'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE personal_idea_revisions (
        revision_id UUID PRIMARY KEY,
        sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
        idea_id UUID NOT NULL,
        revision INTEGER NOT NULL CHECK(revision >= 1),
        status TEXT NOT NULL CHECK(status IN ('OPEN','CLOSED','VOIDED')),
        instrument_name TEXT NOT NULL CHECK(btrim(instrument_name) <> '' AND char_length(instrument_name) <= 60),
        currency CHAR(3) NOT NULL CHECK(currency ~ '^[A-Z]{3}$'),
        direction TEXT NOT NULL CHECK(direction IN ('UP','DOWN')),
        start_date DATE NOT NULL,
        start_price NUMERIC(24,8) NOT NULL CHECK(start_price > 0),
        expires_on DATE NOT NULL CHECK(expires_on > start_date),
        thesis TEXT NOT NULL CHECK(btrim(thesis) <> '' AND char_length(thesis) <= 1000),
        evidence TEXT NOT NULL CHECK(btrim(evidence) <> '' AND char_length(evidence) <= 1000),
        risks TEXT NOT NULL CHECK(btrim(risks) <> '' AND char_length(risks) <= 1000),
        invalidation TEXT NOT NULL CHECK(btrim(invalidation) <> '' AND char_length(invalidation) <= 1000),
        benchmark_name TEXT CHECK(btrim(benchmark_name) <> '' AND char_length(benchmark_name) <= 60),
        benchmark_start NUMERIC(24,8) CHECK(benchmark_start > 0),
        end_date DATE CHECK(end_date >= start_date AND end_date <= expires_on),
        end_price NUMERIC(24,8) CHECK(end_price >= 0),
        end_reason TEXT CHECK(end_reason IN ('EXPIRED','INVALIDATED','STOPPED_EARLY')),
        benchmark_end NUMERIC(24,8) CHECK(benchmark_end >= 0),
        acted BOOLEAN,
        lesson TEXT CHECK(btrim(lesson) <> '' AND char_length(lesson) <= 1000),
        void_reason TEXT CHECK(btrim(void_reason) <> '' AND char_length(void_reason) <= 200),
        source TEXT NOT NULL CHECK(source = 'USER_PROVIDED_UNVERIFIED'),
        idempotency_key TEXT NOT NULL UNIQUE CHECK(btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 128),
        content_hash CHAR(64) NOT NULL CHECK(content_hash ~ '^[0-9a-f]{64}$'),
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL,
        UNIQUE(idea_id, revision),
        CHECK((benchmark_name IS NULL) = (benchmark_start IS NULL)),
        CHECK((end_date IS NULL) = (end_price IS NULL) AND (end_price IS NULL) = (end_reason IS NULL)),
        CHECK(benchmark_end IS NULL OR (end_date IS NOT NULL AND benchmark_start IS NOT NULL)),
        CHECK(end_date IS NOT NULL OR (acted IS NULL AND lesson IS NULL)),
        CHECK(status = 'VOIDED' OR (status = 'CLOSED') = (end_date IS NOT NULL)),
        CHECK((status = 'VOIDED') = (void_reason IS NOT NULL)))""")
    op.execute(immutable_trigger_sql('personal_idea_revisions'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS personal_idea_revisions')
