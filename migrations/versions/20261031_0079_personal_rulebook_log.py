"""Rules of trading evaluations as the operator read them, with every version.
Revision ID: 20261031_0079
Revises: 20261030_0078

Additive: one new append-only table, no existing table, column or row is altered. A firm that changes its rules gets a new
row with the next ``revision``; the highest one is the current version and the earlier ones stay readable. Stored rules are
what the operator typed. They approve no firm, no account and no order.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261031_0079'
down_revision = '20261030_0078'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE personal_rulebook_revisions (
        revision_id UUID PRIMARY KEY,
        sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
        rulebook_id UUID NOT NULL,
        revision INTEGER NOT NULL CHECK(revision >= 1),
        status TEXT NOT NULL CHECK(status IN ('OPEN','VOIDED')),
        name TEXT NOT NULL CHECK(btrim(name) <> '' AND char_length(name) <= 80),
        rules_source JSONB NOT NULL CHECK(jsonb_typeof(rules_source) = 'object'),
        rules JSONB NOT NULL CHECK(jsonb_typeof(rules) = 'object'),
        void_reason TEXT CHECK(btrim(void_reason) <> '' AND char_length(void_reason) <= 200),
        source TEXT NOT NULL CHECK(source = 'USER_PROVIDED_UNVERIFIED'),
        idempotency_key TEXT NOT NULL UNIQUE CHECK(btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 128),
        content_hash CHAR(64) NOT NULL CHECK(content_hash ~ '^[0-9a-f]{64}$'),
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL,
        UNIQUE(rulebook_id, revision),
        CHECK((status = 'VOIDED') = (void_reason IS NOT NULL)),
        CONSTRAINT personal_rulebook_source_named CHECK(COALESCE(
            rules_source->>'kind' = 'FICTIONAL_FIXTURE'
            OR (rules_source->>'kind' = 'FIRM_PUBLISHED_DOCUMENT' AND starts_with(rules_source->>'document_url', 'https://')
                AND btrim(rules_source->>'document_version') <> '' AND rules_source->>'retrieved_on' IS NOT NULL), FALSE)))""")
    op.execute(immutable_trigger_sql('personal_rulebook_revisions'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS personal_rulebook_revisions')
