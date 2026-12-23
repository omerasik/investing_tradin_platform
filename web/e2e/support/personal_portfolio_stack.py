"""Local E2E stack for the personal portfolio workspace: seeds two fictional instruments and serves the dev API.

Requires an already-migrated disposable PostgreSQL (POSTGRES_DSN). Fictional symbols only; no provider data.
"""
import os
import tempfile
from pathlib import Path

import research_window
import uvicorn

from trade_platform.dev_app import create_dev_app
from trade_platform.persistence import PostgresDatabase

dsn = os.environ["POSTGRES_DSN"]
db = PostgresDatabase(dsn)
with db.transaction() as c, c.cursor() as cur:
    for iid, sym, itype in (("E2E:ZZSTK", "ZZSTK", "COMMON_STOCK"), ("E2E:ZZETF", "ZZETF", "ETF")):
        cur.execute("INSERT INTO runtime_instruments VALUES (%s,%s,'TEST','EQUITY','USD',0.01,1,NULL) ON CONFLICT DO NOTHING", (iid, sym))
        cur.execute(
            "INSERT INTO professional_instruments (instrument_id,asset_class,instrument_type,exchange_name,venue,"
            "canonical_symbol,listing_date,base_currency,quote_currency,settlement_currency,contract_multiplier,"
            "contract_size,tick_size,lot_size,price_precision,quantity_precision,trading_timezone,"
            "market_session_type,representation_kind,registered_at) VALUES (%s,'EQUITY',%s,'TEST','TEST',%s,'2000-01-01',"
            "'USD','USD','USD',1,1,0.01,1,2,0,'UTC','US_EQUITY','DIRECT','2000-01-01T00:00:00Z') ON CONFLICT DO NOTHING",
            (iid, itype, sym))
with tempfile.TemporaryDirectory() as research:
    research_window.write(Path(research))
    os.environ["TRADE_PLATFORM_RESEARCH_DATA_ROOT"] = research
    uvicorn.run(create_dev_app(database=db), host="127.0.0.1", port=int(os.environ.get("API_PORT", "8792")), log_level="warning")
