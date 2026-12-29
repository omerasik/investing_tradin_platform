"""The 30-day pilot as a daily job on a computer that keeps nothing. ``RESEARCH_ONLY``, virtual money, no order.

Why
---
``prospective_pilot_v1`` calculates everything again from stored files, so it needs no process that stays alive: one step a
day is enough. A hosted job starts with an empty disk. This module carries the state from one run to the next.

What is kept, and what is not
-----------------------------
One *snapshot* per run: the two reports, the observation times, the register of research and, for every price file that was
read, its path and SHA-256. The price files themselves are **not** kept: the publisher's terms let a computing provider
process them without keeping them (``binance_vision_um_history_v1``, 4.6). Each run fetches them again and compares; a file
that the publisher changed or removed stops the run, so a figure that was shown never changes without a word.

Snapshots are numbered and only ever created, never replaced or deleted. Each names the SHA-256 of the one before.

Restart, retry and two runs at once
-----------------------------------
A run commits by creating the next number, in one request. A run that dies before that leaves nothing, and the next run
does the work again from the same start. Of two runs that started from the same snapshot only one can create the next
number; the other ends as ``SUPERSEDED`` and changes nothing. A failed update is committed too, with its reason, so that
the terminal says ``BLOCKED`` instead of looking merely old.
"""

from __future__ import annotations

import io
import json
import os
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, Final, Protocol

from . import prospective_pilot_v1 as pilot
from .binance_vision_um_history_v1 import (
    BASE_URL_V1,
    BinanceHistoryError,
    FetchV1,
    fetch_v1,
    require_terms_v1,
)
from .forward_tracking_v1 import REPORT_NAME_V1, ForwardTrackingError, declaration_hash_v1
from .research_registry_v1 import (
    RegistryError,
    ResearchRegistryV1,
    export_registry_v1,
    import_registry_v1,
    record_documented_v1,
)

SNAPSHOT_VERSION_V1: Final = "pilot-snapshot-v1"
#: Without a run for this long, what is shown is old: a daily schedule has then missed a whole day.
STALE_AFTER_V1: Final = timedelta(hours=36)
_REGISTRY: Final = "registry.json"
_MANIFEST: Final = "manifest.json"
_MEMBERS: Final = (REPORT_NAME_V1, pilot.PILOT_REPORT_V1, pilot.OBSERVATIONS_V1, _REGISTRY)
_NAME: Final = re.compile(r"snapshot-(\d{6})\.zip")
_MAX_SNAPSHOT: Final = 8_000_000


class PilotHostingError(RuntimeError):
    """``code`` is one word."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _name(sequence: int) -> str:
    return f"snapshot-{sequence:06d}.zip"


# -- where the snapshots are -------------------------------------------------------------------------------------------


class SnapshotStoreV1(Protocol):
    def names(self) -> list[str]: ...

    def read(self, name: str) -> bytes: ...

    def create(self, name: str, data: bytes) -> bool:
        """True: created now. False: the name exists. Nothing is ever replaced."""
        ...


class DirectorySnapshotStoreV1:
    """A folder: the hosted service reads the mounted bucket through it; tests and drills write to it."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def names(self) -> list[str]:
        if not self.directory.is_dir():
            raise PilotHostingError("snapshot_folder_missing")
        return sorted(path.name for path in self.directory.iterdir() if _NAME.fullmatch(path.name))

    def read(self, name: str) -> bytes:
        with (self.directory / name).open("rb") as file:
            return file.read(_MAX_SNAPSHOT + 1)

    def create(self, name: str, data: bytes) -> bool:
        self.directory.mkdir(parents=True, exist_ok=True)
        handle, part = tempfile.mkstemp(dir=self.directory, suffix=".part")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            os.link(part, self.directory / name)  # whole or not at all, and never over another one
        except FileExistsError:
            return False
        finally:
            Path(part).unlink(missing_ok=True)
        return True


class GcsSnapshotStoreV1:
    """A Cloud Storage bucket through its JSON API, with the token of the job's own account. It needs to create and read
    objects only; ``ifGenerationMatch=0`` creates an object only if no live one has the name."""

    _TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"  # nosec B105 - an address

    def __init__(self, bucket: str, *, opener: Callable[..., Any] = urllib.request.urlopen) -> None:
        self.bucket, self._open = bucket, opener

    def _request(self, url: str, *, data: bytes | None = None) -> bytes:
        with self._open(urllib.request.Request(self._TOKEN_URL, headers={"Metadata-Flavor": "Google"}), timeout=10) as response:
            token = json.load(response)["access_token"]
        headers = {"Authorization": f"Bearer {token}", **({"Content-Type": "application/zip"} if data is not None else {})}
        with self._open(urllib.request.Request(url, data=data, headers=headers, method="GET" if data is None else "POST"), timeout=60) as response:
            return response.read(_MAX_SNAPSHOT + 1)

    def names(self) -> list[str]:
        found: list[str] = []
        page = ""
        while True:
            answer = json.loads(self._request(f"https://storage.googleapis.com/storage/v1/b/{self.bucket}/o?prefix=snapshot-{page}"))
            found += [item["name"] for item in answer.get("items", []) if _NAME.fullmatch(item["name"])]
            if not answer.get("nextPageToken"):
                return sorted(found)
            page = "&pageToken=" + urllib.parse.quote(answer["nextPageToken"], safe="")

    def read(self, name: str) -> bytes:
        return self._request(f"https://storage.googleapis.com/storage/v1/b/{self.bucket}/o/{urllib.parse.quote(name, safe='')}?alt=media")

    def create(self, name: str, data: bytes) -> bool:
        try:
            self._request(f"https://storage.googleapis.com/upload/storage/v1/b/{self.bucket}/o?uploadType=media&ifGenerationMatch=0"
                          f"&name={urllib.parse.quote(name, safe='')}", data=data)
        except urllib.error.HTTPError as error:
            if error.code == 412:
                return False
            raise
        return True


# -- one snapshot ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SnapshotV1:
    manifest: Mapping[str, Any]
    members: Mapping[str, bytes]
    sha256: str


def _content_hash(manifest: Mapping[str, Any]) -> str:
    return sha256(json.dumps({key: value for key, value in manifest.items() if key != "content_hash"}, sort_keys=True).encode()).hexdigest()


def pack_v1(manifest: Mapping[str, Any], members: Mapping[str, bytes]) -> bytes:
    body = {**manifest, "members": {name: sha256(data).hexdigest() for name, data in members.items()}}
    body["content_hash"] = _content_hash(body)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted({**members, _MANIFEST: json.dumps(body, sort_keys=True).encode()}.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    return out.getvalue()


def unpack_v1(data: bytes) -> SnapshotV1:
    """A snapshot as it was written; a damaged, altered or foreign one is refused."""
    try:
        if len(data) > _MAX_SNAPSHOT:
            raise PilotHostingError("snapshot_too_large")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or _MANIFEST not in names or not set(names) <= {_MANIFEST, *_MEMBERS} \
                    or any(item.file_size > _MAX_SNAPSHOT for item in archive.infolist()):
                raise PilotHostingError("snapshot_damaged")
            manifest = json.loads(archive.read(_MANIFEST))
            members = {name: archive.read(name) for name in names if name != _MANIFEST}
        if (manifest["schema"] != SNAPSHOT_VERSION_V1 or manifest["content_hash"] != _content_hash(manifest)
                or manifest["members"] != {name: sha256(value).hexdigest() for name, value in members.items()}):
            raise PilotHostingError("snapshot_damaged")
    except (zipfile.BadZipFile, ValueError, KeyError, TypeError) as error:
        raise PilotHostingError("snapshot_damaged") from error
    return SnapshotV1(manifest, members, sha256(data).hexdigest())


def _numbered(store: SnapshotStoreV1) -> list[str]:
    names = store.names()
    if names != [_name(number) for number in range(1, len(names) + 1)]:
        raise PilotHostingError("snapshot_missing")
    return names


def _checked(snapshot: SnapshotV1, number: int, before: str | None) -> SnapshotV1:
    manifest = snapshot.manifest
    if manifest["sequence"] != number or manifest["previous_sha256"] != before:
        raise PilotHostingError("snapshot_chain_broken")
    if manifest["tracking_declaration_hash"] != declaration_hash_v1() or manifest["pilot_declaration_hash"] != pilot.pilot_hash_v1():
        raise PilotHostingError("snapshot_of_another_declaration")
    return snapshot


def latest_v1(store: SnapshotStoreV1) -> SnapshotV1 | None:
    """The newest snapshot, checked against the one before. An unreadable newest one is never skipped for an older one."""
    names = _numbered(store)
    if not names:
        return None
    before = None if len(names) == 1 else sha256(store.read(names[-2])).hexdigest()
    return _checked(unpack_v1(store.read(names[-1])), len(names), before)


def verify_chain_v1(store: SnapshotStoreV1) -> int:
    """Every snapshot and every link between them; returns how many there are."""
    before = None
    names = _numbered(store)
    for number, name in enumerate(names, 1):
        before = _checked(unpack_v1(store.read(name)), number, before).sha256
    return len(names)


# -- the daily run -----------------------------------------------------------------------------------------------------


def _restore_prices(root: Path, files: Mapping[str, str], fetch: FetchV1, pause: Callable[[], None]) -> None:
    """Fetch every file that was read before, and take it only if it is the same, byte for byte."""
    if files:
        require_terms_v1(fetch)
    for path, digest in sorted(files.items()):
        content, checksum = fetch(BASE_URL_V1 + path), fetch(f"{BASE_URL_V1}{path}.CHECKSUM")
        if content is None or checksum is None:
            raise PilotHostingError("published_file_is_gone")
        if sha256(content).hexdigest() != digest:
            raise PilotHostingError("published_file_changed")
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.with_name(f"{target.name}.CHECKSUM").write_bytes(checksum)
        target.write_bytes(content)
        pause()


def run_pilot_job_v1(store: SnapshotStoreV1, work: Path, now: datetime, *, fetch: FetchV1 = fetch_v1,
                     pause: Callable[[], None] = lambda: None) -> dict[str, Any]:
    """Restore into the empty folder ``work``, take the daily step, and commit one snapshot.

    ``state`` is ``COMMITTED``, ``BLOCKED`` (committed with the reason) or ``SUPERSEDED`` (another run committed first; this
    one changed nothing). A snapshot that cannot be read or that belongs to another declaration raises, and nothing is written.
    """
    previous = latest_v1(store)
    root, members = work / "tracking", {} if previous is None else dict(previous.members)
    files: dict[str, str] = {} if previous is None else dict(previous.manifest["price_files"])
    root.mkdir(parents=True, exist_ok=True)
    for name, data in members.items():
        if name != _REGISTRY:
            (root / name).write_bytes(data)
    problem, new, restored = None, 0, None
    try:
        registry = ResearchRegistryV1(work / "registry.sqlite", now=now)
        if _REGISTRY in members:
            import_registry_v1(registry, json.loads(members[_REGISTRY]), now=now)
        record_documented_v1(registry, now=now)
        restored = registry
        _restore_prices(root, files, fetch, pause)
        new, _ = pilot.update_pilot_v1(root, lambda _: registry, now, fetch=fetch, pause=pause)
    except (PilotHostingError, BinanceHistoryError, ForwardTrackingError, RegistryError, pilot.AutoSearchError, OSError, ValueError) as error:
        problem = type(error).__name__ if isinstance(error, OSError) else str(error)[:200]
        pilot.mark_blocked_v1(root, now, problem)
    for path in sorted(root.rglob("*.zip")):
        files.setdefault(path.relative_to(root).as_posix(), sha256(path.read_bytes()).hexdigest())
    for name in (REPORT_NAME_V1, pilot.PILOT_REPORT_V1, pilot.OBSERVATIONS_V1):
        if (root / name).exists():
            members[name] = (root / name).read_bytes()
    # A register that could not be restored whole is not written back: the one of the last run stays.
    if restored is not None:
        members[_REGISTRY] = json.dumps(export_registry_v1(restored), sort_keys=True).encode()
    sequence = 1 if previous is None else previous.manifest["sequence"] + 1
    manifest = {"schema": SNAPSHOT_VERSION_V1, "sequence": sequence, "previous_sha256": None if previous is None else previous.sha256,
                "made_at": now.astimezone(UTC).isoformat(timespec="seconds"), "tracking_declaration_hash": declaration_hash_v1(),
                "pilot_declaration_hash": pilot.pilot_hash_v1(), "problem": problem, "new_files": new, "price_files": files}
    created = store.create(_name(sequence), pack_v1(manifest, members))
    state = "SUPERSEDED" if not created else "COMMITTED" if problem is None else "BLOCKED"
    return {"state": state, "sequence": sequence, "problem": problem, "new_files": new, "price_files": len(files)}


# -- what the hosted terminal reads ------------------------------------------------------------------------------------


def publication_v1(store: SnapshotStoreV1, cache: Path, now: datetime) -> tuple[Path | None, dict[str, Any]]:
    """The reports of the newest snapshot as a folder the forward tracking route can read, and how the job is doing."""
    snapshot = latest_v1(store)
    if snapshot is None:
        return None, {"sequence": 0, "last_run_at": None, "problem": None, "stale": True}
    folder = cache / snapshot.sha256
    if not folder.is_dir():
        cache.mkdir(parents=True, exist_ok=True)
        part = Path(tempfile.mkdtemp(dir=cache))
        for name, data in snapshot.members.items():
            if name != _REGISTRY:
                (part / name).write_bytes(data)
        try:
            part.rename(folder)
        except OSError:  # another request made it first
            for file in part.iterdir():
                file.unlink()
            part.rmdir()
    manifest = snapshot.manifest
    return folder, {"sequence": manifest["sequence"], "last_run_at": manifest["made_at"], "problem": manifest["problem"],
                    "stale": now.astimezone(UTC) - datetime.fromisoformat(manifest["made_at"]) > STALE_AFTER_V1}


__all__ = [
    "SNAPSHOT_VERSION_V1", "STALE_AFTER_V1", "DirectorySnapshotStoreV1", "GcsSnapshotStoreV1", "PilotHostingError", "SnapshotStoreV1",
    "SnapshotV1", "latest_v1", "pack_v1", "publication_v1", "run_pilot_job_v1", "unpack_v1", "verify_chain_v1",
]
