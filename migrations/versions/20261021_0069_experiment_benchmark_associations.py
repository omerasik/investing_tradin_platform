"""Immutable experiment -> benchmark associations (research only; identity, never returns).
Revision ID: 20261021_0069
Revises: 20261021_0068

Additive: one new table, no existing table, column or row is altered. An association names the sealed benchmark
dataset version, instrument and the declared currency / return convention / frequency / alignment rule; benchmark
returns are never stored, they are derived on read from the sealed members and refused unless every bar time matches.
One row per experiment: a different benchmark for the same experiment is a conflict, never a replacement.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261021_0069'
down_revision = '20261021_0068'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE experiment_benchmark_associations (
        association_id UUID PRIMARY KEY,
        experiment_id UUID NOT NULL UNIQUE REFERENCES research_experiments(experiment_id),
        benchmark_dataset_version_id UUID NOT NULL REFERENCES dataset_versions(dataset_version_id),
        benchmark_instrument_id TEXT NOT NULL CHECK(btrim(benchmark_instrument_id) <> ''),
        benchmark_label TEXT NOT NULL CHECK(btrim(benchmark_label) <> '' AND char_length(benchmark_label) <= 120),
        currency CHAR(3) NOT NULL CHECK(currency ~ '^[A-Z]{3}$'),
        return_convention TEXT NOT NULL CHECK(return_convention = 'SIMPLE_CLOSE_TO_CLOSE'),
        valuation_frequency TEXT NOT NULL CHECK(valuation_frequency = 'DAILY'),
        alignment TEXT NOT NULL CHECK(alignment = 'EXACT_TIMESTAMP_MATCH_NO_FILL'),
        schema_version TEXT NOT NULL CHECK(schema_version = 'experiment-benchmark-association-v1'),
        content_hash CHAR(64) NOT NULL UNIQUE CHECK(content_hash ~ '^[0-9a-f]{64}$'),
        created_at TIMESTAMPTZ NOT NULL)""")
    op.execute(immutable_trigger_sql('experiment_benchmark_associations'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS experiment_benchmark_associations')
