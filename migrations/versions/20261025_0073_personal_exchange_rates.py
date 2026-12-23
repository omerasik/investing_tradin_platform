"""Exchange rates the operator types, used only to add up portfolios kept in different currencies.
Revision ID: 20261025_0073
Revises: 20261024_0072

Additive: one new append-only table, no existing table, column or row is altered. ``rate`` is the price of one unit of
``currency`` in ``quote_currency`` on ``as_of``, and ``source_note`` says where the operator read it. A wrong rate is
corrected by a later row for the same day. No ledger entry, cost basis or stored value is converted with it.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261025_0073'
down_revision = '20261024_0072'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE personal_exchange_rates (
        rate_id UUID PRIMARY KEY,
        sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
        currency CHAR(3) NOT NULL CHECK(currency ~ '^[A-Z]{3}$'),
        quote_currency CHAR(3) NOT NULL CHECK(quote_currency ~ '^[A-Z]{3}$'),
        rate NUMERIC(24,8) NOT NULL CHECK(rate > 0),
        as_of DATE NOT NULL,
        source TEXT NOT NULL CHECK(source = 'USER_PROVIDED_UNVERIFIED'),
        source_note TEXT NOT NULL CHECK(btrim(source_note) <> '' AND char_length(source_note) <= 120),
        idempotency_key TEXT NOT NULL UNIQUE CHECK(btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 128),
        content_hash CHAR(64) NOT NULL CHECK(content_hash ~ '^[0-9a-f]{64}$'),
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL,
        CHECK(currency <> quote_currency))""")
    op.execute("CREATE INDEX personal_exchange_rates_latest"
               " ON personal_exchange_rates(currency, quote_currency, as_of DESC, sequence DESC)")
    op.execute(immutable_trigger_sql('personal_exchange_rates'))


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS personal_exchange_rates')
