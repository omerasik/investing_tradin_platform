"""Personal portfolio ledger: portfolios, append-only transactions, voids and user-provided valuations.
Revision ID: 20261022_0070
Revises: 20261021_0069

Additive: four new tables, no existing table, column or row is altered. Research tracking only -- there is no order,
broker or account concept. Every table is append-only (immutable trigger): a correction is a void row plus, optionally,
a replacement transaction that names the one it corrects; nothing is edited or deleted. Money and quantities are
NUMERIC(24,8), the ledger's quantisation scale. Prices a user types are stored with the fixed source
USER_PROVIDED_UNVERIFIED and are never presented as verified market evidence.
"""
from alembic import op

from trade_platform.postgres_schema import immutable_trigger_sql

revision = '20261022_0070'
down_revision = '20261021_0069'
branch_labels = None
depends_on = None

_HASH = "CHAR(64) NOT NULL CHECK(content_hash ~ '^[0-9a-f]{64}$')"


def upgrade() -> None:
    op.execute(f"""CREATE TABLE personal_portfolios (
        portfolio_id UUID PRIMARY KEY,
        name TEXT NOT NULL CHECK(btrim(name) <> '' AND char_length(name) <= 120),
        base_currency CHAR(3) NOT NULL CHECK(base_currency ~ '^[A-Z]{{3}}$'),
        idempotency_key TEXT NOT NULL UNIQUE CHECK(btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 128),
        content_hash {_HASH},
        created_by TEXT NOT NULL CHECK(btrim(created_by) <> ''),
        created_at TIMESTAMPTZ NOT NULL)""")
    op.execute(f"""CREATE TABLE personal_portfolio_transactions (
        transaction_id UUID PRIMARY KEY,
        sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
        portfolio_id UUID NOT NULL REFERENCES personal_portfolios(portfolio_id),
        transaction_type TEXT NOT NULL CHECK(transaction_type IN ('DEPOSIT','WITHDRAWAL','BUY','SELL')),
        trade_date DATE NOT NULL,
        instrument_id TEXT REFERENCES professional_instruments(instrument_id),
        quantity NUMERIC(24,8) CHECK(quantity > 0),
        price NUMERIC(24,8) CHECK(price > 0),
        fee NUMERIC(24,8) NOT NULL DEFAULT 0 CHECK(fee >= 0),
        amount NUMERIC(24,8) CHECK(amount > 0),
        currency CHAR(3) NOT NULL CHECK(currency ~ '^[A-Z]{{3}}$'),
        note TEXT CHECK(note IS NULL OR char_length(note) <= 500),
        corrects_transaction_id UUID REFERENCES personal_portfolio_transactions(transaction_id),
        idempotency_key TEXT NOT NULL CHECK(btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 128),
        content_hash {_HASH},
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL,
        UNIQUE(portfolio_id, idempotency_key),
        CHECK((transaction_type IN ('BUY','SELL') AND instrument_id IS NOT NULL AND quantity IS NOT NULL
               AND price IS NOT NULL AND amount IS NULL)
              OR (transaction_type IN ('DEPOSIT','WITHDRAWAL') AND instrument_id IS NULL AND quantity IS NULL
               AND price IS NULL AND amount IS NOT NULL AND fee = 0)))""")
    op.execute("""CREATE TABLE personal_portfolio_transaction_voids (
        void_id UUID PRIMARY KEY,
        portfolio_id UUID NOT NULL REFERENCES personal_portfolios(portfolio_id),
        transaction_id UUID NOT NULL UNIQUE REFERENCES personal_portfolio_transactions(transaction_id),
        reason TEXT NOT NULL CHECK(btrim(reason) <> '' AND char_length(reason) <= 500),
        idempotency_key TEXT NOT NULL CHECK(btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 128),
        voided_by TEXT NOT NULL CHECK(btrim(voided_by) <> ''),
        voided_at TIMESTAMPTZ NOT NULL,
        UNIQUE(portfolio_id, idempotency_key))""")
    op.execute(f"""CREATE TABLE personal_portfolio_valuations (
        valuation_id UUID PRIMARY KEY,
        portfolio_id UUID NOT NULL REFERENCES personal_portfolios(portfolio_id),
        instrument_id TEXT NOT NULL REFERENCES professional_instruments(instrument_id),
        price NUMERIC(24,8) NOT NULL CHECK(price > 0),
        currency CHAR(3) NOT NULL CHECK(currency ~ '^[A-Z]{{3}}$'),
        as_of DATE NOT NULL,
        source TEXT NOT NULL CHECK(source = 'USER_PROVIDED_UNVERIFIED'),
        note TEXT CHECK(note IS NULL OR char_length(note) <= 500),
        idempotency_key TEXT NOT NULL CHECK(btrim(idempotency_key) <> '' AND char_length(idempotency_key) <= 128),
        content_hash {_HASH},
        recorded_by TEXT NOT NULL CHECK(btrim(recorded_by) <> ''),
        recorded_at TIMESTAMPTZ NOT NULL,
        UNIQUE(portfolio_id, idempotency_key))""")
    op.execute("CREATE INDEX personal_portfolio_transactions_by_portfolio ON personal_portfolio_transactions(portfolio_id, trade_date, sequence)")
    op.execute("CREATE INDEX personal_portfolio_valuations_latest ON personal_portfolio_valuations(portfolio_id, instrument_id, as_of DESC, recorded_at DESC)")
    for table in ('personal_portfolios', 'personal_portfolio_transactions',
                  'personal_portfolio_transaction_voids', 'personal_portfolio_valuations'):
        op.execute(immutable_trigger_sql(table))


def downgrade() -> None:
    for table in ('personal_portfolio_valuations', 'personal_portfolio_transaction_voids',
                  'personal_portfolio_transactions', 'personal_portfolios'):
        op.execute(f'DROP TABLE IF EXISTS {table}')
