"""Reports of automated strategy searches: one unchanged file per search, with its rejections.
Revision ID: 20261030_0078
Revises: 20261029_0077

Additive: one new append-only table, no existing table, column or row is altered. ``report`` is the file as text, because
its hash is that of the text's numbers; ``overview`` is the part of it that a list shows. A search admits no strategy and
creates no signal, approval or order.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261030_0078'
down_revision = '20261029_0077'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE strategy_search_reports (
        campaign_hash CHAR(64) PRIMARY KEY CHECK(campaign_hash ~ '^[0-9a-f]{64}$'),
        sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
        content_hash CHAR(64) NOT NULL UNIQUE CHECK(content_hash ~ '^[0-9a-f]{64}$'),
        report TEXT NOT NULL CHECK(char_length(report) <= 2000000 AND report::jsonb->>'authority' = 'RESEARCH_ONLY'
            AND report::jsonb->>'promotable' = 'false' AND report::jsonb->>'campaign_hash' = campaign_hash
            AND report::jsonb->>'content_hash' = content_hash),
        overview JSONB NOT NULL CHECK(jsonb_typeof(overview) = 'object' AND overview->>'campaign_hash' = campaign_hash),
        source TEXT NOT NULL CHECK(source = 'USER_PROVIDED_UNVERIFIED'),
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL)""")
    op.execute(immutable_trigger_sql('strategy_search_reports'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS strategy_search_reports')
