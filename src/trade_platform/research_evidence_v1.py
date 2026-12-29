"""Research evidence that survives the end of a session, a restart, a lost folder and a move to another machine (A-1).

``RESEARCH_ONLY``. Evidence is never executable authority. Searches, campaigns, trials and the tracking keep their results in
files of their own (SQLite stores and checked JSON reports). Those folders are temporary on a cloud machine and can be lost on
any machine. This module keeps them in an *evidence vault* that the owner controls, and brings them back.

What a vault holds
------------------
* ``objects/<sha256>``: every file once, named by the hash of its bytes, never changed after it was written. A database is
  copied with SQLite's backup (a plain copy of a database that is being written can be torn) and checked before it is kept.
* ``bundles/<hash>.json``: a *bundle* names the files of one collection with their hash, size, kind, the experiment they belong
  to and their provenance, and the files that were looked for and not found. Its own hash covers all of it.

Every file is checked before it is kept: a report must carry its schema and the hash of its content, and that hash must be
right; a database must pass ``quick_check`` and hold the tables of its kind. A file of no known kind is not kept; it is named.

Provenance
----------
``ORIGINAL``: the file as the engine wrote it. ``REGENERATED``: made again from kept inputs by the same code, never presented as
the first. ``AGGREGATED``: a summary of results whose details are not kept. ``SYNTHETIC_TEST``: made on invented prices.
``PREVIOUSLY_UNAVAILABLE``: evidence that is known to have existed and is not here; it is listed, never recreated.

What is never kept
------------------
Prices and other provider files (``*.csv``, ``*.zip``, ``*.parquet``, folders named ``prices``): their licences allow personal
research, not passing them on, and they can be fetched again under their own terms. A bundle names them as left out.
Full trade histories of rejected settings are not kept anywhere: a search keeps for every strategy it tried its outcome, score
and number of settings, and trades and curves only for the strategies of its list (:data:`RETENTION_V1`).

Moving and restoring
--------------------
:func:`export_bundle_v1` writes a bundle and its objects as one zip file; :func:`import_bundle_v1` checks every byte of such a
file before anything enters a vault, and importing it twice changes nothing. A different file under a name the vault already
holds is refused. :func:`restore_bundle_v1` writes the files back into working folders: a file that is already there with the
same content is left alone, one with other content is never replaced, and a file whose object is missing or damaged is
named and not written. Every write goes to a temporary name first and is moved into place whole.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from contextlib import closing, suppress
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, Final

from .strategy_lab_study_v1 import identity_hash_v1

EVIDENCE_VERSION_V1: Final = "research-evidence-v1"
BUNDLE_SCHEMA_V1: Final = "research-evidence-bundle-v1"
PROVENANCES_V1: Final[Mapping[str, str]] = {
    "ORIGINAL": "The file as the engine wrote it.",
    "REGENERATED": "Made again from kept inputs by the same code; not the first result.",
    "AGGREGATED": "A summary of results whose details are not kept.",
    "SYNTHETIC_TEST": "Made on invented prices.",
    "PREVIOUSLY_UNAVAILABLE": "Known to have existed and not here; listed, never recreated.",
}
#: Reports by schema, and how their ``content_hash`` is made.
REPORTS_V1: Final[Mapping[str, str]] = {
    "alpha-discovery-v1": "sorted-json", "fixed-rule-trial-v1": "sorted-json", "auto-search-v1": "sorted-json",
    "forward-tracking-v1": "sorted-json", "prospective-pilot-v1": "sorted-json", "pilot-observations-v1": "sorted-json", "auto-follow-v1": "sorted-json", "investment-trial-report-v1": "identity",
    "research-registry-export-v1": "compact-json",
    "historical-backtest-v1": "sorted-json",
    "research-campaign-report-v1": "sorted-json",
    #: Lines of JSON, one result each on invented markets (A-11). The lines carry no hash; the object's own hash covers them.
    "auto-search-calibration-result-v1": "json-lines",
}
_LINES_KIND: Final = "auto-search-calibration-result-v1"
#: Databases by the tables they must hold.
DATABASES_V1: Final[Mapping[str, frozenset[str]]] = {
    "auto-search-store-v1": frozenset({"plan", "tried", "round", "state"}),
    "discovery-ledger-v1": frozenset({"campaign", "chunk", "opening"}),
    "research-registry-v1": frozenset({"meta", "alias", "use", "count", "attestation", "reservation", "conflict"}),
    "auto-follow-store-v1": frozenset({"followed"}),
}
#: Files that are provider data, never evidence.
PROVIDER_SUFFIXES_V1: Final = frozenset({".csv", ".zip", ".parquet", ".gz", ".feather"})
RETENTION_V1: Final[Mapping[str, str]] = {
    "objects": "kept for ever; an object is never changed or deleted by this module",
    "bundles": "a bundle may go only when a newer one holds every object it names (spare_bundles_v1)",
    "rejected_settings": "outcome, score and number of settings for every strategy tried; no trades, no curves",
    "listed_strategies": "the exact trades, curve and figures of the strategies on the list of the best",
    "campaign_chunks": "the chunk results that a campaign needs to resume, inside its ledger",
    "prices": "never; fetched again under the provider's terms",
}
#: Evidence that the roadmap records as existing elsewhere and that this repository and its machines do not hold.
KNOWN_UNAVAILABLE_V1: Final[tuple[Mapping[str, str], ...]] = (
    {"name": "Reports of campaigns A to D (P3-4)", "note": "Run in temporary cloud folders. The owner's private archive holds them with checksums; "
                                                           "bring it in with scripts/research_evidence.py collect."},
    {"name": "Report of the first investment trial (P2-5)", "experiment": "e6c8e85427839c74c6905f0c5f3997f1aadf989f2fecef0fbb71d8147c475a46",  # pragma: allowlist secret
     "note": "Run once and rejected; the owner's private archive holds it."},
    {"name": "Store of the automatic search under plan identity v1 (P4-1)", "note": "Only its counts are documented: 28 rounds, 448 strategies, 43,008 settings."},
    {"name": "Nine Bybit development studies, 90 candidates", "note": "On the research host, which cannot be reached from here."},
)
_LARGEST_REPORT: Final = 64_000_000
_LARGEST_OBJECT: Final = 4_000_000_000
_ITEM_PROVENANCES: Final = frozenset({"ORIGINAL", "REGENERATED", "AGGREGATED", "SYNTHETIC_TEST"})
_NAME_PART: Final = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,199}")
_DIGEST: Final = re.compile(r"[0-9a-f]{64}")


class EvidenceError(ValueError):
    """``code`` is one word."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _compact(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _write_whole(target: Path, data: bytes) -> None:
    """Write to a temporary name next to the target, then move it into place: a reader sees all of it or nothing."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, between = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(between, 0o600)
        os.replace(between, target)
    except BaseException:
        with suppress(OSError):
            os.unlink(between)
        raise
    _sync_folder(target.parent)


def _sync_folder(folder: Path) -> None:
    """Make the new name itself last (POSIX); where a folder cannot be opened this way there is nothing to do."""
    with suppress(OSError, AttributeError):
        handle = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)


def _write_new(target: Path, data: bytes) -> bool:
    """Write a file that does not exist yet, whole; ``False`` and nothing written if a file (or anything) is already there."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, between = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(between, 0o600)
        try:
            os.link(between, target)  # unlike a rename, a link never replaces what is there, even if it appeared a moment ago
        except FileExistsError:
            return False
    finally:
        with suppress(OSError):
            os.unlink(between)
    _sync_folder(target.parent)
    return True


def safe_path_v1(path: str) -> bool:
    """A bundle path: a label and a file name, parts of letters, digits, ``.``, ``_`` and ``-`` only, joined by ``/``. Nothing
    that could mean another folder or drive on any system (no ``..``, no ``\\``, no ``:``, no leading dot)."""
    parts = path.split("/")
    return 2 <= len(parts) <= 16 and all(_NAME_PART.fullmatch(part) and part not in (".", "..") for part in parts)


def _provider_path(path: str) -> bool:
    parts = [part.lower() for part in path.split("/")]
    return "prices" in parts[:-1] or any(parts[-1].endswith(suffix) for suffix in PROVIDER_SUFFIXES_V1)


# -- what a file is ----------------------------------------------------------------------------------------------------


def report_kind_v1(data: bytes) -> tuple[str, dict[str, Any]]:
    """The schema of a checked report and the report, or :class:`EvidenceError` if it is not one or its hash is wrong."""
    if len(data) > _LARGEST_REPORT:
        raise EvidenceError("report_too_large")
    if data.startswith(b"{") and _LINES_KIND.encode() in data.split(b"\n", 1)[0] and b"\n{" in data:
        return _LINES_KIND, _result_lines(data)
    try:
        report = json.loads(data)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise EvidenceError("not_a_report") from None
    if not isinstance(report, dict) or report.get("schema") not in REPORTS_V1 or not isinstance(report.get("content_hash"), str):
        raise EvidenceError("unknown_kind")
    body = {key: value for key, value in report.items() if key != "content_hash"}
    rule = REPORTS_V1[report["schema"]]
    try:
        expected = (identity_hash_v1(body) if rule == "identity" else _compact(body) if rule == "compact-json"
                    else sha256(json.dumps(body, sort_keys=True).encode()).hexdigest())
    except (ValueError, TypeError, RecursionError):  # for example a float where an identity allows none
        raise EvidenceError("report_unreadable") from None
    if expected != report["content_hash"]:
        raise EvidenceError("report_hash_is_wrong")
    return str(report["schema"]), report


def _result_lines(data: bytes) -> dict[str, Any]:
    """A calibration result file: a header naming its protocol, then one result of this schema per line, none twice."""
    try:
        rows = [json.loads(line) for line in data.decode().splitlines() if line.strip()]
        header, results = rows[0], rows[1:]
        keys = {(row["stage"], row["kind"], row["index"]) for row in results}
        sound = (set(header) == {"schema", "protocol_hash"} and bool(_DIGEST.fullmatch(header["protocol_hash"])) and bool(results)
                 and len(keys) == len(results) and all(row["schema"] == _LINES_KIND for row in results))
    except (ValueError, UnicodeDecodeError, RecursionError, KeyError, TypeError, IndexError):
        sound = False
    if not sound:
        raise EvidenceError("report_unreadable")
    return {"schema": _LINES_KIND, "data": "SYNTHETIC", "protocol_hash": header["protocol_hash"], "rows": results}


def database_kind_v1(path: Path) -> str:
    """The kind of a sound database by its tables, or :class:`EvidenceError`."""
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=60)) as db:
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise EvidenceError("database_damaged")
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    except sqlite3.Error:
        raise EvidenceError("database_damaged") from None
    found = [kind for kind, needed in DATABASES_V1.items() if needed <= tables]
    if len(found) != 1:
        raise EvidenceError("unknown_kind")
    return found[0]


def _experiment(kind: str, report: Mapping[str, Any] | None, path: Path) -> str | None:
    if report is not None:
        for key in ("campaign_hash", "trial_hash", "plan_hash", "trial", "declaration_hash", "experiment", "protocol_hash", "content_hash"):
            if isinstance(report.get(key), str):
                return str(report[key])
    if kind == "auto-search-store-v1":
        with suppress(sqlite3.Error), closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
            row = db.execute("SELECT plan_hash FROM plan").fetchone()
            return None if row is None else str(row[0])
    return None


def _synthetic(report: Mapping[str, Any] | None) -> bool:
    return isinstance(report, Mapping) and (report.get("data") == "SYNTHETIC" or report.get("synthetic") is True
                                            or (isinstance(report.get("declaration"), dict) and report["declaration"].get("synthetic") is True))


def _synthetic_database(kind: str, path: Path) -> bool:
    """A store of a search on invented prices, or a ledger whose every campaign is on invented prices."""
    query = {"auto-search-store-v1": "SELECT document FROM plan", "discovery-ledger-v1": "SELECT document FROM campaign"}.get(kind)
    if query is None:
        return False
    with suppress(sqlite3.Error, ValueError, RecursionError), closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        documents = [json.loads(row[0]) for row in db.execute(query)]
        return bool(documents) and all(_synthetic(document) for document in documents)
    return False


def _inspect(kind_given: str | None, data: bytes, between: Path, *, database: bool) -> tuple[str, str | None, bool]:
    """Kind, experiment and whether on invented prices, from the bytes themselves."""
    if database:
        copy = between / f"{_digest(data)}.sqlite"
        copy.write_bytes(data)
        try:
            kind = database_kind_v1(copy)
            return kind, _experiment(kind, None, copy), _synthetic_database(kind, copy)
        finally:
            with suppress(OSError):
                copy.unlink()
    kind, report = report_kind_v1(data)
    return kind, _experiment(kind, report, Path()), _synthetic(report)


def _check_bundle(bundle: Any, *, latest: datetime | None = None) -> None:
    """Every field of a bundle as :func:`collect_v1` makes it; anything else is refused, never guessed."""
    try:
        made = datetime.fromisoformat(bundle["made_at"])
        items, unavailable, left_out = bundle["items"], bundle["unavailable"], bundle["left_out"]
        sound = (isinstance(bundle, dict) and bundle.get("schema") == BUNDLE_SCHEMA_V1 and bundle.get("version") == EVIDENCE_VERSION_V1
                 and bundle.get("authority") == "RESEARCH_ONLY" and made.tzinfo is not None and (latest is None or made <= latest)
                 and isinstance(items, list) and isinstance(unavailable, list) and isinstance(left_out, list)
                 and all(isinstance(one, dict) and isinstance(one.get("name"), str) and one.get("provenance") == "PREVIOUSLY_UNAVAILABLE"
                         for one in unavailable)
                 and all(isinstance(one, dict) and isinstance(one.get("path"), str) and isinstance(one.get("reason"), str) for one in left_out))
        paths = set()
        for item in items if sound else ():
            sound = sound and (isinstance(item, dict) and isinstance(item.get("path"), str) and safe_path_v1(item["path"])
                               and not _provider_path(item["path"]) and item["path"] not in paths
                               and isinstance(item.get("sha256"), str) and bool(_DIGEST.fullmatch(item["sha256"]))
                               and type(item.get("bytes")) is int and 0 <= item["bytes"] <= _LARGEST_OBJECT
                               and (item.get("kind") in REPORTS_V1 or item.get("kind") in DATABASES_V1)
                               and item.get("provenance") in _ITEM_PROVENANCES and (item.get("experiment") is None or isinstance(item["experiment"], str))
                               and item["path"].endswith(_suffix(item["kind"])))
            paths.add(item["path"] if isinstance(item, dict) else None)
    except (KeyError, TypeError, ValueError, AttributeError):
        sound = False
    if not sound:
        raise EvidenceError("bundle_invalid")


def _suffix(kind: str) -> str:
    return ".jsonl" if kind == _LINES_KIND else ".json" if kind in REPORTS_V1 else ".sqlite"


# -- collecting ----------------------------------------------------------------------------------------------------------


def collect_v1(vault: Path, folders: Mapping[str, Path], *, now: datetime, unavailable: Sequence[Mapping[str, str]] = (),
               provenance: str = "ORIGINAL") -> dict[str, Any]:
    """Keep the evidence files of these folders in the vault and return the bundle that names them.

    ``unavailable`` names evidence that is known to have existed and is not here (``name``, ``note``); it is listed as
    ``PREVIOUSLY_UNAVAILABLE``. Files of no known kind, damaged files and provider files are named in ``left_out``.
    """
    if provenance not in ("ORIGINAL", "REGENERATED", "AGGREGATED"):
        raise EvidenceError("provenance_unknown")
    items, left_out = list[dict[str, Any]](), list[dict[str, Any]]()
    with tempfile.TemporaryDirectory() as between:
        for label, folder in sorted(folders.items()):
            if folder.is_file():  # one file, such as the register of research
                files, folder = [folder], folder.parent
            elif folder.is_dir():
                files = sorted(folder.rglob("*"))
            else:
                left_out.append({"path": label, "reason": "folder_missing"})
                continue
            provider: dict[str, int] = {}
            for path in files:
                if path.is_symlink():  # a link can lead anywhere, also to the owner's settings: never followed
                    left_out.append({"path": f"{label}/{path.relative_to(folder).as_posix()}", "reason": "link"})
                    continue
                if not path.is_file() or path.name.startswith("."):
                    continue
                parts = path.relative_to(folder).parts
                relative = f"{label}/{path.relative_to(folder).as_posix()}"
                if "prices" in parts[:-1]:  # a folder of provider files is named once, with its count
                    where = f"{label}/{'/'.join(parts[:parts.index('prices') + 1])}/"
                    provider[where] = provider.get(where, 0) + 1
                    continue
                if path.suffix.lower() in PROVIDER_SUFFIXES_V1:
                    left_out.append({"path": relative, "reason": "provider_data"})
                    continue
                if path.suffix not in (".sqlite", ".json", ".jsonl") or path.name.endswith((".part", ".partial")):
                    left_out.append({"path": relative, "reason": "not_evidence"})
                    continue
                if not safe_path_v1(relative):
                    left_out.append({"path": relative, "reason": "name_not_portable"})
                    continue
                try:
                    item = _keep(vault, path, relative, Path(between))
                except EvidenceError as error:
                    left_out.append({"path": relative, "reason": error.code})
                    continue
                if item["provenance"] == "ORIGINAL":
                    item["provenance"] = provenance
                items.append(item)
            left_out += [{"path": where, "reason": "provider_data", "files": count} for where, count in sorted(provider.items())]
    held = {item["experiment"] for item in items if item.get("experiment") and item["provenance"] == "ORIGINAL"}
    missing = [{"name": str(one["name"]), "provenance": "PREVIOUSLY_UNAVAILABLE", "note": str(one.get("note", ""))}
               for one in unavailable if one.get("experiment") not in held or not one.get("experiment")]
    body = {"schema": BUNDLE_SCHEMA_V1, "version": EVIDENCE_VERSION_V1, "made_at": now.astimezone(UTC).isoformat(timespec="seconds"),
            "authority": "RESEARCH_ONLY", "items": items, "unavailable": missing, "left_out": left_out, "retention": dict(RETENTION_V1)}
    bundle = {**body, "bundle_hash": _compact(body)}
    _write_whole(vault / "bundles" / f"{bundle['bundle_hash']}.json", (json.dumps(bundle, sort_keys=True, indent=1) + "\n").encode())
    return bundle


def _keep(vault: Path, path: Path, relative: str, between: Path) -> dict[str, Any]:
    if path.suffix == ".sqlite":
        copy = between / f"{_digest(relative.encode())}.sqlite"
        try:
            with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=60)) as old, closing(sqlite3.connect(copy)) as new:
                old.backup(new)
        except sqlite3.Error:  # also a store whose writer was stopped and left its journal: it is read again at the next start
            raise EvidenceError("database_damaged_or_interrupted") from None
        data = copy.read_bytes()
    else:
        data = path.read_bytes()
    kind, experiment, synthetic = _inspect(None, data, between, database=path.suffix == ".sqlite")
    digest = _digest(data)
    _put_object(vault, digest, data)
    return {"path": relative, "sha256": digest, "bytes": len(data), "kind": kind, "experiment": experiment,
            "provenance": "SYNTHETIC_TEST" if synthetic else "ORIGINAL"}


def _put_object(vault: Path, digest: str, data: bytes) -> None:
    target = vault / "objects" / digest
    if target.exists():
        if _digest(target.read_bytes()) != digest:
            raise EvidenceError("vault_object_damaged")  # never written over: a person has to look
        return
    _write_whole(target, data)


# -- checking ------------------------------------------------------------------------------------------------------------


def bundles_v1(vault: Path) -> list[dict[str, Any]]:
    """Every bundle of the vault, oldest first; a damaged one is returned with ``damaged`` set, never skipped."""
    found = []
    for path in sorted((vault / "bundles").glob("*.json")):
        try:
            bundle = json.loads(path.read_bytes())
            sound = (isinstance(bundle, dict) and bundle.get("schema") == BUNDLE_SCHEMA_V1 and path.stem == bundle.get("bundle_hash")
                     == _compact({key: value for key, value in bundle.items() if key != "bundle_hash"}))
            if sound:
                _check_bundle(bundle)
        except (OSError, ValueError, RecursionError):
            bundle, sound = {}, False
        found.append(bundle if sound else {"bundle_hash": path.stem, "damaged": True})
    return sorted(found, key=lambda one: (one.get("made_at", ""), one["bundle_hash"]))


def verify_v1(vault: Path, bundle: Mapping[str, Any]) -> dict[str, Any]:
    """Every object of a bundle read again: which are sound, missing or damaged."""
    sound, missing, damaged = [], [], []
    for item in bundle["items"]:
        target = vault / "objects" / item["sha256"]
        if not target.exists():
            missing.append(item["path"])
        elif _digest(target.read_bytes()) != item["sha256"]:
            damaged.append(item["path"])
        else:
            sound.append(item["path"])
    return {"bundle_hash": bundle["bundle_hash"], "sound": len(sound), "missing": missing, "damaged": damaged,
            "unavailable": [one["name"] for one in bundle.get("unavailable", [])], "complete": not missing and not damaged}


# -- moving --------------------------------------------------------------------------------------------------------------


def export_bundle_v1(vault: Path, bundle: Mapping[str, Any], target: Path) -> dict[str, Any]:
    """One zip file with the bundle and every object it names, checked first. Refused if any object is missing or damaged."""
    _check_bundle(bundle)
    checked = verify_v1(vault, bundle)
    if not checked["complete"]:
        raise EvidenceError("bundle_incomplete")
    if target.exists() or target.is_symlink():
        raise EvidenceError("target_exists")  # an export never replaces a file, also not an earlier export
    handle, between = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    os.close(handle)
    try:
        with zipfile.ZipFile(between, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("bundle.json", json.dumps(dict(bundle), sort_keys=True, indent=1) + "\n")
            for digest in sorted({item["sha256"] for item in bundle["items"]}):
                archive.write(vault / "objects" / digest, f"objects/{digest}")
        with open(between, "rb") as written:
            os.fsync(written.fileno())
        os.chmod(between, 0o600)
        try:
            os.link(between, target)
        except FileExistsError:
            raise EvidenceError("target_exists") from None
    finally:
        with suppress(OSError):
            os.unlink(between)
    _sync_folder(target.parent)
    return checked


def import_bundle_v1(vault: Path, source: Path) -> dict[str, Any]:
    """Bring an exported bundle into a vault, all of it or nothing: every byte is checked before anything enters."""
    try:
        with zipfile.ZipFile(source) as archive, tempfile.TemporaryDirectory() as between:
            names = set(archive.namelist())
            if "bundle.json" not in names or archive.getinfo("bundle.json").file_size > _LARGEST_REPORT:
                raise EvidenceError("not_a_bundle")
            bundle = json.loads(archive.read("bundle.json"))
            if not isinstance(bundle, dict) or bundle.get("schema") != BUNDLE_SCHEMA_V1:
                raise EvidenceError("not_a_bundle")
            if bundle.get("bundle_hash") != _compact({key: value for key, value in bundle.items() if key != "bundle_hash"}):
                raise EvidenceError("bundle_damaged")
            _check_bundle(bundle, latest=datetime.now(UTC) + timedelta(days=1))  # a hash proves the file was not damaged, not who made it: every field is checked
            objects: dict[str, bytes] = {}
            for item in bundle["items"]:
                name = f"objects/{item['sha256']}"
                if name not in names:
                    raise EvidenceError("bundle_incomplete")
                if archive.getinfo(name).file_size != item["bytes"]:  # before reading: the size is checked, not discovered
                    raise EvidenceError("bundle_damaged")
                data = objects.get(item["sha256"]) or archive.read(name)
                if _digest(data) != item["sha256"] or len(data) != item["bytes"]:
                    raise EvidenceError("bundle_damaged")
                # The content must be what the bundle says: its kind, and invented prices named as such.
                kind, experiment, synthetic = _inspect(None, data, Path(between), database=item["kind"] in DATABASES_V1)
                if kind != item["kind"] or experiment != item.get("experiment") or synthetic != (item["provenance"] == "SYNTHETIC_TEST"):
                    raise EvidenceError("bundle_invalid")
                objects[item["sha256"]] = data
    except (OSError, KeyError, ValueError, TypeError, RecursionError, zipfile.BadZipFile) as error:
        if isinstance(error, EvidenceError):
            raise
        raise EvidenceError("not_a_bundle") from None
    for digest in objects:  # a vault object with other bytes under this name stops the import before anything is added
        target = vault / "objects" / digest
        if target.exists() and _digest(target.read_bytes()) != digest:
            raise EvidenceError("vault_object_damaged")
    added = 0
    for digest, data in objects.items():
        if not (vault / "objects" / digest).exists():
            _write_whole(vault / "objects" / digest, data)
            added += 1
    target = vault / "bundles" / f"{bundle['bundle_hash']}.json"
    new = not target.exists()
    repaired = not new and any(one.get("damaged") and one["bundle_hash"] == bundle["bundle_hash"] for one in bundles_v1(vault))
    if new or repaired:  # a damaged copy of the same bundle is replaced by the checked one; a sound one is never touched
        _write_whole(target, (json.dumps(bundle, sort_keys=True, indent=1) + "\n").encode())
    return {"bundle_hash": bundle["bundle_hash"], "objects_added": added, "bundle_added": new, **({"bundle_repaired": True} if repaired else {})}


def restore_bundle_v1(vault: Path, bundle: Mapping[str, Any], folders: Mapping[str, Path]) -> dict[str, list[str]]:
    """Write the files of a bundle back into their folders. Nothing that is there is ever replaced."""
    done: dict[str, list[str]] = {"written": [], "already_there": [], "kept_other_content": [], "missing": [], "damaged": [], "no_folder": []}
    _check_bundle(bundle)
    for item in bundle["items"]:
        label, _, rest = item["path"].partition("/")
        if label not in folders or not safe_path_v1(item["path"]):
            done["no_folder"].append(item["path"])
            continue
        root = folders[label].resolve()
        target = root.joinpath(*rest.split("/"))
        if not target.parent.resolve().is_relative_to(root) or target.is_symlink():  # never through a link out of the folder
            done["no_folder"].append(item["path"])
            continue
        source = vault / "objects" / item["sha256"]
        if not source.exists():
            done["missing"].append(item["path"])
            continue
        data = source.read_bytes()
        if _digest(data) != item["sha256"]:
            done["damaged"].append(item["path"])
            continue
        if target.exists() or not _write_new(target, data):
            same = target.is_file() and _digest(target.read_bytes()) == item["sha256"]
            done["already_there" if same else "kept_other_content"].append(item["path"])
            continue
        done["written"].append(item["path"])
    return done


def spare_bundles_v1(vault: Path, keep: int) -> list[str]:
    """Bundles that may go: older than the newest ``keep``, and every object they name is named by the newest one."""
    found = [one for one in bundles_v1(vault) if not one.get("damaged")]
    if len(found) <= keep:
        return []
    def held(one: Mapping[str, Any]) -> set[tuple[str, str, str]]:
        return {(item["path"], item["sha256"], item["provenance"]) for item in one["items"]}

    newest = held(found[-1])  # the same file under the same name with the same provenance; a label is evidence too
    return [one["bundle_hash"] for one in found[:-keep] if held(one) <= newest and not one.get("unavailable")]


def summary_v1(vault: Path) -> dict[str, Any]:
    """What the vault holds: bundles, kinds, experiments and bytes, and whether every object is sound."""
    bundles = bundles_v1(vault)
    kinds: dict[str, dict[str, int]] = {}
    experiments: set[str] = set()
    for bundle in bundles:
        for item in bundle.get("items", []):
            row = kinds.setdefault(item["kind"], {"files": 0, "bytes": 0})
            row["files"] += 1
            row["bytes"] += item["bytes"]
            if item.get("experiment"):
                experiments.add(item["experiment"])
    checks = [verify_v1(vault, bundle) for bundle in bundles if not bundle.get("damaged")]
    stored = sum(path.stat().st_size for path in (vault / "objects").glob("*")) if (vault / "objects").exists() else 0
    return {"bundles": len(bundles), "damaged_bundles": [one["bundle_hash"] for one in bundles if one.get("damaged")],
            "incomplete_bundles": [one["bundle_hash"] for one in checks if not one["complete"]], "kinds": kinds,
            "experiments": len(experiments), "stored_bytes": stored,
            "unavailable": sorted({name for bundle in bundles for name in (one["name"] for one in bundle.get("unavailable", []))})}


def items_of_v1(bundles: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The newest record of every path over these bundles."""
    newest: dict[str, dict[str, Any]] = {}
    for bundle in bundles:
        for item in bundle.get("items", []):
            newest[item["path"]] = dict(item)
    return [newest[path] for path in sorted(newest)]


#: What a catalogue line shows of a report, when the report has it. A viewer (A-2) reads these lines, not the engines' files.
CATALOGUE_FIELDS_V1: Final = ("verdict", "decision", "data", "authority", "status", "complete")


def catalogue_v1(vault: Path) -> list[dict[str, Any]]:
    """One line for every experiment file the vault holds at its newest: what it is, where it came from, and what it concluded.

    A file whose object is missing or damaged is listed as such, never left out. The automatic search's lists are marked
    ``statistically_calibrated: false`` unless its report says otherwise: until A-11 is accepted they are screening only."""
    lines = []
    for item in items_of_v1(one for one in bundles_v1(vault) if not one.get("damaged")):
        line = {key: item.get(key) for key in ("path", "kind", "experiment", "provenance", "bytes", "sha256")}
        target = vault / "objects" / item["sha256"]
        data = target.read_bytes() if target.is_file() else None
        if data is None or _digest(data) != item["sha256"]:
            line["state"] = "MISSING" if data is None else "DAMAGED"
        else:
            line["state"] = "SOUND"
            if item["kind"] in REPORTS_V1:
                report = json.loads(data)
                line.update({key: report[key] for key in CATALOGUE_FIELDS_V1 if key in report and not isinstance(report[key], (dict, list))})
                if item["kind"] == "auto-search-v1":
                    screening = report.get("screening") if isinstance(report.get("screening"), dict) else {}
                    line["statistically_calibrated"] = screening.get("calibrated") is True
                    confirmation = report.get("confirmation") if isinstance(report.get("confirmation"), dict) else {}
                    if "verdict" in confirmation:
                        line["confirmation"] = confirmation["verdict"]
        lines.append(line)
    return lines

__all__ = [
    "BUNDLE_SCHEMA_V1",
    "CATALOGUE_FIELDS_V1",
    "DATABASES_V1",
    "EVIDENCE_VERSION_V1",
    "KNOWN_UNAVAILABLE_V1",
    "PROVENANCES_V1",
    "PROVIDER_SUFFIXES_V1",
    "REPORTS_V1",
    "RETENTION_V1",
    "EvidenceError",
    "bundles_v1",
    "catalogue_v1",
    "collect_v1",
    "database_kind_v1",
    "export_bundle_v1",
    "import_bundle_v1",
    "items_of_v1",
    "report_kind_v1",
    "restore_bundle_v1",
    "spare_bundles_v1",
    "summary_v1",
    "verify_v1",
]
