"""Shared synthetic fixtures for provider-ingestion tests: fictional provider, fictional symbol, no real data."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

SYMBOL = "ZZTEST"
INGESTED_AT = "2026-12-01T22:00:00+00:00"  # a Tuesday afternoon, after the 2026-12-01 close
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
GRANT_TEXT = (
    "<html><body><h1>Fictional Data Terms</h1><p>Subscribers may store and cache the Data in perpetuity for "
    "internal research.</p><p>No deletion is required when a subscription ends.</p></body></html>"
)
STORAGE_CLAUSE = "may store and cache the Data in perpetuity for internal research"
NO_DELETION_CLAUSE = "No deletion is required when a subscription ends"


def daily_body(days: dict[str, str], symbol: str = SYMBOL) -> bytes:
    series = {d: {"1. open": c, "2. high": c, "3. low": c, "4. close": c, "5. volume": "100"} for d, c in days.items()}
    return json.dumps({"Meta Data": {"2. Symbol": symbol, "3. Last Refreshed": max(days), "5. Time Zone": "US/Eastern"},
                       "Time Series (Daily)": series}).encode()


def splits_body(events: list[tuple[str, str]] | None = None, symbol: str = SYMBOL) -> bytes:
    return json.dumps({"symbol": symbol, "data": [{"effective_date": d, "split_factor": f} for d, f in (events or [("2010-06-01", "2.0000")])]}).encode()


DEFAULT_DAYS = {"2026-11-23": "20", "2026-11-24": "21", "2026-11-25": "22", "2026-11-27": "23", "2026-11-30": "24", "2026-12-01": "25"}


def write_tree(root: Path, *, grant: bool, owner: bool = False, days: dict[str, str] | None = None, provider: str = "fictional-provider",
               evidence_retrieved_at: str = "2026-11-30T09:00:00+00:00", grant_doc: bytes | None = None, extra: dict | None = None) -> Path:
    (root / "daily.json").write_bytes(daily_body(days or DEFAULT_DAYS))
    (root / "splits.json").write_bytes(splits_body())
    doc = (grant_doc if grant_doc is not None else GRANT_TEXT.encode())
    (root / "terms.html").write_bytes(doc)
    sha = hashlib.sha256(doc).hexdigest()
    config: dict = {
        "schema": "provider-ingestion-config-v1", "provider_id": provider, "dataset_name": "daily-bars",
        "authorization_reference": "fixture-authorization://ingestion-tests",
        "instrument": {"instrument_id": "US:XNAS:ZZTEST", "symbol": SYMBOL, "venue": "XNAS", "listing_date": "2000-01-03"},
        "acquisition": {"mode": "fixture", "ingested_at": INGESTED_AT, "daily_file": "daily.json", "splits_file": "splits.json"},
        "calendar": {"holidays": ["2026-11-26"], "early_closes": {"2026-11-27": "13:00"}},
        "capability": {"evidence": {"url": "https://fictional.example/docs", "retrieved_at": evidence_retrieved_at, "sha256": "a" * 64},
                       "quota_per_day": 25, "history_start": "2000-01-03"},
        "database": {"dsn_env": "INGEST_DATABASE_URL"}, "execute": False,
    }
    if grant:
        config["capability"]["provider_grant"] = {
            "document": {"url": "https://fictional.example/terms", "retrieved_at": evidence_retrieved_at, "sha256": sha},
            "document_file": "terms.html", "storage_clause": STORAGE_CLAUSE, "no_deletion_clause": NO_DELETION_CLAUSE}
    if owner:
        config["owner_determination"] = {"reference": "owner-session://fixture", "statement": "Private single-owner research use.",
                                         "determined_at": "2026-11-30T08:00:00+00:00"}
    if extra:
        config.update(extra)
    path = root / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path
