"""Personal portfolio: dividend, interest, account fee and split entries.
Revision ID: 20261024_0072
Revises: 20261023_0071

No row is changed. Two nullable columns are added for the split ratio, and the two CHECKs that list the entry types are
replaced by wider ones that accept every existing row. The downgrade restores the narrower CHECKs and therefore fails,
changing nothing, once an entry of a new type exists.
"""
from alembic import op

revision = '20261024_0072'
down_revision = '20261023_0071'
branch_labels = None
depends_on = None

_TABLE = 'personal_portfolio_transactions'
_TRADE = "instrument_id IS NOT NULL AND quantity IS NOT NULL AND price IS NOT NULL AND amount IS NULL"
_CASH = "quantity IS NULL AND price IS NULL AND amount IS NOT NULL AND fee = 0"


def _replace_checks(types: str, shape: str) -> None:
    op.execute(f"""ALTER TABLE {_TABLE}
        DROP CONSTRAINT {_TABLE}_transaction_type_check,
        DROP CONSTRAINT {_TABLE}_check,
        ADD CONSTRAINT {_TABLE}_transaction_type_check CHECK(transaction_type IN ({types})),
        ADD CONSTRAINT {_TABLE}_check CHECK({shape})""")


def upgrade() -> None:
    op.execute(f"""ALTER TABLE {_TABLE}
        ADD COLUMN split_new INTEGER CHECK(split_new BETWEEN 1 AND 100000),
        ADD COLUMN split_old INTEGER CHECK(split_old BETWEEN 1 AND 100000)""")
    no_split = "split_new IS NULL AND split_old IS NULL"
    _replace_checks(
        "'DEPOSIT','WITHDRAWAL','BUY','SELL','DIVIDEND','INTEREST','FEE','SPLIT'",
        f"""(transaction_type IN ('BUY','SELL') AND {_TRADE} AND {no_split})
            OR (transaction_type IN ('DEPOSIT','WITHDRAWAL','INTEREST','FEE') AND instrument_id IS NULL AND {_CASH} AND {no_split})
            OR (transaction_type = 'DIVIDEND' AND instrument_id IS NOT NULL AND {_CASH} AND {no_split})
            OR (transaction_type = 'SPLIT' AND instrument_id IS NOT NULL AND quantity IS NULL AND price IS NULL
                AND amount IS NULL AND fee = 0 AND split_new IS NOT NULL AND split_old IS NOT NULL
                AND split_new <> split_old)""")


def downgrade() -> None:
    _replace_checks(
        "'DEPOSIT','WITHDRAWAL','BUY','SELL'",
        f"""(transaction_type IN ('BUY','SELL') AND {_TRADE})
            OR (transaction_type IN ('DEPOSIT','WITHDRAWAL') AND instrument_id IS NULL AND {_CASH})""")
    op.execute(f"ALTER TABLE {_TABLE} DROP COLUMN split_new, DROP COLUMN split_old")
