"""Personal log of saved strategy tests: what was tried on which prices, what came out and what the operator decided.
Revision ID: 20261029_0077
Revises: 20261028_0076

Additive: one new append-only table, no existing table, column or row is altered. A decision, a correction and a removal
are each a new row with the next ``revision``; the highest one is the current state and the earlier ones stay readable.
``request`` and ``result`` never change between the versions of a test. A saved test admits no strategy and creates no
signal, approval or order.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261029_0077'
down_revision = '20261028_0076'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE personal_strategy_test_revisions (
        revision_id UUID PRIMARY KEY,
        sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
        test_id UUID NOT NULL,
        revision INTEGER NOT NULL CHECK(revision >= 1),
        status TEXT NOT NULL CHECK(status IN ('OPEN','CLOSED','VOIDED')),
        name TEXT NOT NULL CHECK(btrim(name) <> '' AND char_length(name) <= 80),
        request JSONB NOT NULL CHECK(jsonb_typeof(request) = 'object'),
        result JSONB NOT NULL CHECK(jsonb_typeof(result) = 'object' AND result->>'authority' = 'RESEARCH_ONLY'),
        verdict TEXT CHECK(verdict IN ('REJECTED','KEPT')),
        reason TEXT CHECK(btrim(reason) <> '' AND char_length(reason) <= 1000),
        next_question TEXT CHECK(btrim(next_question) <> '' AND char_length(next_question) <= 1000),
        void_reason TEXT CHECK(btrim(void_reason) <> '' AND char_length(void_reason) <= 200),
        source TEXT NOT NULL CHECK(source = 'USER_PROVIDED_UNVERIFIED'),
        idempotency_key TEXT NOT NULL UNIQUE CHECK(btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 128),
        content_hash CHAR(64) NOT NULL CHECK(content_hash ~ '^[0-9a-f]{64}$'),
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL,
        UNIQUE(test_id, revision),
        CHECK((verdict IS NULL) = (reason IS NULL)),
        CHECK(status = 'VOIDED' OR (status = 'CLOSED') = (verdict IS NOT NULL)),
        CHECK((status = 'VOIDED') = (void_reason IS NOT NULL)))""")
    op.execute(immutable_trigger_sql('personal_strategy_test_revisions'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS personal_strategy_test_revisions')
