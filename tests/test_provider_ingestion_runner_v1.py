"""Provider ingestion runner and rights-basis gates, fixture data only (no network, no database)."""

import hashlib
import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from tests.provider_ingestion_fixtures import (
    GRANT_TEXT,
    NOW,
    STORAGE_CLAUSE,
    SYMBOL,
    daily_body,
    write_tree,
)
from trade_platform.alpha_vantage_ingestion_v1 import AlphaVantageClientV1
from trade_platform.provider_capability_v1 import EvidenceRefV1
from trade_platform.provider_ingestion_runner_v1 import (
    IngestionConfigError,
    IngestionConfigV1,
    run_ingestion_v1,
)
from trade_platform.provider_rights_basis_v1 import ProviderGrantV1, RightsBasisError

KEY = "SYNTHETICKEY0123456789"  # pragma: allowlist secret


def run(path: Path, *, execute: bool = False, environ=None, **kw):
    config = IngestionConfigV1.load(path)
    config = IngestionConfigV1({**config.raw, "execute": execute}, config.base_dir)
    return run_ingestion_v1(config, environ=environ or {}, now=lambda: NOW, **kw)


class RightsBasisTests(unittest.TestCase):
    def grant(self, doc: bytes, clause: str = STORAGE_CLAUSE, **kw):
        return ProviderGrantV1(EvidenceRefV1("https://fictional.example/terms", datetime(2026, 11, 1, tzinfo=UTC), hashlib.sha256(doc).hexdigest()), clause, **kw)

    def test_verified_clause_passes(self) -> None:
        doc = GRANT_TEXT.encode()
        self.grant(doc).verify(doc)

    def test_each_failure_is_a_stable_refusal(self) -> None:
        doc = GRANT_TEXT.encode()
        for grant, document, code in (
            (self.grant(doc), doc + b" ", "grant_document_hash_mismatch"),
            (self.grant(doc, "this clause is nowhere in the document at all"), doc, "grant_storage_clause_not_found_in_document"),
            (self.grant(b"%PDF-1.7 binary"), b"%PDF-1.7 binary", "grant_document_not_machine_checkable_text"),
        ):
            with self.assertRaises(RightsBasisError) as ctx:
                grant.verify(document)
            self.assertEqual(str(ctx.exception), code)
        with self.assertRaises(RightsBasisError):
            self.grant(doc, "too short")


class RunnerRightsGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_owner_determination_never_becomes_a_provider_right(self) -> None:
        path = write_tree(self.root, grant=False, owner=True)
        planned = run(path)
        self.assertEqual(planned["status"], "PLANNED_BLOCKED_RIGHTS")
        rights = planned["rights"]
        self.assertEqual(rights["basis"], "NONE")
        self.assertEqual(rights["storage"], "UNVERIFIED")
        self.assertEqual(rights["persisted_evidence_verdict"], "BLOCKED")
        self.assertIn("RIGHT_STORAGE_UNVERIFIED", rights["reasons"])
        self.assertIn("DELETION_ON_TERMINATION_UNVERIFIED", rights["reasons"])
        self.assertIs(rights["owner_determination"]["is_provider_granted_right"], False)

    def test_blocked_execute_opens_no_database_at_all(self) -> None:
        path = write_tree(self.root, grant=False, owner=True)
        opened: list[str] = []

        def factory(dsn: str):
            opened.append(dsn)
            raise AssertionError("database must not be opened when rights are blocked")

        out = run(path, execute=True, environ={"INGEST_DATABASE_URL": "postgresql://postgres@127.0.0.1:5432/x"}, database_factory=factory)
        self.assertEqual((out["status"], out["persisted"]), ("BLOCKED_RIGHTS", False))
        self.assertEqual(opened, [])

    def test_verified_provider_grant_allows_persisted_evidence_in_a_plan(self) -> None:
        out = run(write_tree(self.root, grant=True))
        self.assertEqual(out["status"], "PLANNED")
        self.assertEqual(out["rights"]["basis"], "PROVIDER_GRANT")
        self.assertEqual(out["rights"]["persisted_evidence_verdict"], "ALLOWED")
        self.assertEqual(out["rights"]["storage"], "ALLOWED")
        self.assertEqual(out["observations"]["early_close_bars"], ["2026-11-27"])
        self.assertEqual(out["observations"]["bars_accepted"], 6)
        self.assertFalse(out["persisted"])

    def test_a_storage_grant_does_not_imply_caching_redistribution_or_commercial_use(self) -> None:
        from trade_platform.provider_ingestion_runner_v1 import capability_from_config_v1

        capability, basis, _ = capability_from_config_v1(IngestionConfigV1.load(write_tree(self.root, grant=True)))
        self.assertEqual(basis.value, "PROVIDER_GRANT")
        rights = capability.rights
        self.assertEqual(rights.storage.value, "ALLOWED")
        for other in (rights.caching, rights.redistribution, rights.commercial_use):
            self.assertEqual(other.value, "UNVERIFIED")

    def test_a_grant_whose_document_does_not_verify_is_refused_not_downgraded(self) -> None:
        path = write_tree(self.root, grant=True)
        (self.root / "terms.html").write_text("<p>The Data may not be stored.</p>", encoding="utf-8")
        out = run(path)
        self.assertEqual(out["status"], "REFUSED")
        self.assertEqual(out["error"]["code"], "RightsBasisError")

    def test_execute_requires_a_local_database(self) -> None:
        path = write_tree(self.root, grant=True)
        for env in ({}, {"INGEST_DATABASE_URL": "postgresql://u:p@db.example.com:5432/prod"}):
            out = run(path, execute=True, environ=env, database_factory=lambda dsn: (_ for _ in ()).throw(AssertionError("opened")))
            self.assertEqual(out["status"], "REFUSED", env)
            self.assertIn("local_disposable_postgres", out["error"]["detail"])

    def test_config_must_never_contain_credential_values(self) -> None:
        path = write_tree(self.root, grant=False)
        raw = json.loads(path.read_text())
        raw["acquisition"]["apikey"] = KEY
        path.write_text(json.dumps(raw))
        with self.assertRaises(IngestionConfigError):
            IngestionConfigV1.load(path)

    def test_config_files_cannot_escape_the_config_directory(self) -> None:
        path = write_tree(self.root, grant=False, extra={"acquisition": {"mode": "fixture", "ingested_at": "2026-12-01T22:00:00+00:00",
                                                                         "daily_file": "../outside.json", "splits_file": "splits.json"}})
        self.assertEqual(run(path)["status"], "REFUSED")


class RunnerTimingGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_future_dated_bar_refuses_the_run(self) -> None:
        days = {"2026-11-30": "24", "2026-12-02": "26"}  # ingested 2026-12-01
        out = run(write_tree(self.root, grant=True, days=days))
        self.assertEqual((out["status"], out["error"]["code"]), ("REFUSED", "FUTURE_OBSERVATION"))

    def test_holiday_bar_refuses_the_run(self) -> None:
        out = run(write_tree(self.root, grant=True, days={"2026-11-25": "22", "2026-11-26": "23"}))
        self.assertEqual(out["error"]["code"], "OBSERVATION_ON_NON_SESSION_DAY")

    def test_evidence_retrieved_after_ingestion_is_refused(self) -> None:
        out = run(write_tree(self.root, grant=True, evidence_retrieved_at="2026-12-01T23:00:00+00:00"))
        self.assertEqual(out["status"], "REFUSED")

    def test_partial_current_session_is_withheld(self) -> None:
        path = write_tree(self.root, grant=True)
        raw = json.loads(path.read_text())
        raw["acquisition"]["ingested_at"] = "2026-12-01T17:00:00+00:00"  # 12:00 EST, session still open
        path.write_text(json.dumps(raw))
        out = run(path)
        self.assertEqual(out["observations"]["bars_withheld_incomplete"], ["2026-12-01"])
        self.assertEqual(out["observations"]["bars_accepted"], 5)


class RunnerLiveCredentialTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def live_config(self, provider: str = "alpha-vantage") -> Path:
        path = write_tree(self.root, grant=False, provider=provider)
        raw = json.loads(path.read_text())
        raw["acquisition"] = {"mode": "live", "api_key_env": "ALPHAVANTAGE_API_KEY"}  # pragma: allowlist secret
        path.write_text(json.dumps(raw))
        return path

    def test_missing_key_is_refused_naming_only_the_variable(self) -> None:
        out = run(self.live_config(), environ={})
        self.assertEqual(out["status"], "REFUSED")
        self.assertIn("ALPHAVANTAGE_API_KEY", out["error"]["detail"])

    def test_throttled_live_run_never_leaks_the_key_into_the_receipt(self) -> None:
        class Resp:
            def __init__(self, body: bytes) -> None:
                self._b = body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n=-1):
                return self._b

        throttle = json.dumps({"Information": f"We have detected your API key as {KEY} and our standard API rate limit is 25 requests per day."}).encode()
        calls: list[str] = []

        def factory(key):
            def opener(request, timeout):
                calls.append(request.full_url)
                return Resp(daily_body({"2026-11-30": "24"}, symbol=SYMBOL) if len(calls) == 1 else throttle)
            return AlphaVantageClientV1(key, opener=opener, sleep=lambda s: None, clock=lambda: datetime(2026, 12, 1, 15, tzinfo=UTC))

        out = run(self.live_config(), environ={"ALPHAVANTAGE_API_KEY": KEY}, client_factory=factory)
        self.assertEqual((out["status"], out["error"]["code"]), ("REFUSED", "PROVIDER_THROTTLED"))
        self.assertNotIn(KEY, json.dumps(out))
        self.assertIn(f"apikey={KEY}", calls[0])  # the request really carried the key

    def test_live_mode_is_only_available_for_the_known_provider(self) -> None:
        out = run(self.live_config("fictional-provider"), environ={"ALPHAVANTAGE_API_KEY": KEY})
        self.assertEqual(out["status"], "REFUSED")
        self.assertNotIn(KEY, json.dumps(out))


if __name__ == "__main__":
    unittest.main()
