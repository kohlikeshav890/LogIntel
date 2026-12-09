"""Build or verify a disk-backed session store from the verified HDFS v1 dataset."""

import argparse
import csv
import hashlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path
from typing import BinaryIO

from logintel.ingestion import dataset, session_store
from logintel.ingestion.parser import (
    DEFAULT_MAX_RECORD_BYTES,
    PARSER_VERSION,
    ParsedLogRecord,
    iter_records,
)
from logintel.ingestion.sessions import Coverage, SessionBatch
from logintel.ingestion.templates import NORMALIZATION_VERSION

REPORT_VERSION = 1
DEFAULT_BATCH_SIZE = 50_000
PROGRESS_INTERVAL = 1_000_000


@dataclass(frozen=True, slots=True)
class VerifiedFile:
    path: Path
    size_bytes: int
    sha256: str

    @contextmanager
    def open(self, *, hash_before_reading: bool) -> Iterator[BinaryIO]:
        with self.path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if before.st_size != self.size_bytes:
                raise dataset.DatasetError(f"Source size differs from the verified manifest: {self.path}")
            if hash_before_reading:
                self.check_sha256(hashlib.file_digest(stream, "sha256").hexdigest())
                stream.seek(0)
            yield stream
            after = os.fstat(stream.fileno())
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise dataset.DatasetError(f"Source changed while reading: {self.path}")

    def check_sha256(self, digest: str) -> None:
        if digest != self.sha256:
            raise dataset.DatasetError(f"Source SHA-256 differs from the verified manifest: {self.path}")

    def provenance(self) -> dict:
        return {"path": str(self.path), "size_bytes": self.size_bytes, "sha256": self.sha256}


def resolve_inputs(root: Path) -> tuple[dict, VerifiedFile, VerifiedFile]:
    path = root / dataset.DATASET_FOLDER / dataset.MANIFEST
    content = path.read_bytes()
    try:
        manifest = json.loads(content)
        if manifest["schema_version"] != 1 or manifest["verification_status"] != "passed":
            raise dataset.DatasetError(f"Expected a verified version 1 manifest: {path}")
        files = []
        for name in dataset.REQUIRED:
            entry = manifest["files"][name]
            relative = Path(entry["path"])
            if relative.anchor or ".." in relative.parts:
                raise ValueError(f"Unsafe relative path for {name}")
            source_path = dataset.contained_path(path.parent, relative).resolve(strict=True)
            if source_path.stat().st_size != entry["size_bytes"]:
                raise dataset.DatasetError(f"Source size differs from the verified manifest: {source_path}")
            files.append(VerifiedFile(source_path, entry["size_bytes"], entry["sha256"]))
        log, labels = files
        return {
            "dataset": manifest["dataset"], "manifest_path": str(path.resolve()),
            "manifest_sha256": hashlib.sha256(content).hexdigest(), "raw_log": log.provenance(),
            "labels": labels.provenance(), "expected_physical_lines": manifest["statistics"]["raw_log_lines"],
        }, log, labels
    except (KeyError, TypeError, ValueError) as error:
        raise dataset.DatasetError(f"Invalid dataset manifest {path}: {error}") from error


def peak_process_memory() -> dict | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    try:
        current_process = ctypes.WinDLL("kernel32").GetCurrentProcess
        current_process.argtypes = []
        current_process.restype = wintypes.HANDLE
        get_memory = ctypes.WinDLL("psapi").GetProcessMemoryInfo
        get_memory.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD]
        get_memory.restype = wintypes.BOOL
        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        if get_memory(current_process(), ctypes.byref(counters), counters.cb):
            return {"method": "Windows GetProcessMemoryInfo PeakWorkingSetSize",
                    "peak_working_set_bytes": counters.PeakWorkingSetSize}
    except (AttributeError, OSError):
        pass
    return None


def _scan_into_store(
    connection: sqlite3.Connection, log: VerifiedFile, batch_size: int, max_lines: int | None,
) -> dict:
    coverage = Coverage()
    batch = SessionBatch()
    batch_count = 0
    checksum = hashlib.sha256()
    with log.open(hash_before_reading=max_lines is not None) as stream:
        records = iter_records(stream, on_bytes=checksum.update)
        for record in islice(records, max_lines):
            if coverage.observe(record):
                assert isinstance(record, ParsedLogRecord)
                batch.add(record)
            if coverage.scanned_lines % batch_size == 0:
                session_store.write_batch(connection, batch)
                batch = SessionBatch()
                batch_count += 1
            if coverage.scanned_lines % PROGRESS_INTERVAL == 0:
                dataset.report(f"Processed {coverage.scanned_lines:,} physical lines")

        if coverage.scanned_lines % batch_size:
            session_store.write_batch(connection, batch)
            batch_count += 1
        complete = not stream.peek(1)
        scanned_bytes = stream.tell()
    scanned_sha256 = checksum.hexdigest()
    if complete:
        log.check_sha256(scanned_sha256)
    return {"complete": complete, "batches": batch_count, "scanned_bytes": scanned_bytes,
            "scanned_bytes_sha256": scanned_sha256, "coverage": asdict(coverage)}


def _write_labels(connection: sqlite3.Connection, labels: VerifiedFile, batch_size: int) -> None:
    with labels.open(hash_before_reading=True) as stream:
        text = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
        try:
            session_store.write_labels(connection, text, batch_size)
        finally:
            text.detach()


def _file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _publish_new(staged: Path, destination: Path) -> None:
    if os.name == "nt":
        staged.rename(destination)
    else:
        os.link(staged, destination)


def _publish(database_stage: Path, report_stage: Path, database: Path, report: Path) -> None:
    # The DB is the last publication step. Neither publication replaces an existing destination.
    report_identity = report_stage.stat()
    _publish_new(report_stage, report)
    try:
        _publish_new(database_stage, database)
    except BaseException:
        with suppress(FileNotFoundError):
            if os.path.samestat(report.stat(), report_identity):
                report.unlink()
        raise


def build_database(
    root: Path, database: Path, report: Path, *, batch_size: int = DEFAULT_BATCH_SIZE,
    max_lines: int | None = None,
) -> dict:
    if batch_size < 1 or (max_lines is not None and max_lines < 1):
        raise ValueError("Batch size and line limit must be positive")
    if database.resolve() == report.resolve():
        raise ValueError("Choose different paths for the database and report")
    for path in (database, report):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Choose a new output path because this path exists: {path}")
    source, log, labels = resolve_inputs(root)
    expected_lines = source["expected_physical_lines"]
    database_relative_path = os.path.relpath(database, start=report.parent)
    database.parent.mkdir(parents=True, exist_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    fraction = 1 if max_lines is None else min(1, max_lines / max(1, expected_lines))
    dataset.check_disk_space(database.parent, int(fraction * log.size_bytes) + labels.size_bytes)

    started = time.perf_counter()
    build_timestamp = datetime.now(UTC).isoformat()
    with (tempfile.TemporaryDirectory(dir=database.parent, prefix=".sessionize-") as database_temp,
          tempfile.TemporaryDirectory(dir=report.parent, prefix=".sessionize-") as report_temp):
        staged = Path(database_temp) / "sessions.sqlite3"
        with session_store.connect_store(staged) as connection:
            session_store.initialize_store(connection)
            dataset.report("Aggregating HDFS blocks")
            scan = _scan_into_store(connection, log, batch_size, max_lines)
            coverage = scan["coverage"]
            if scan["complete"] and coverage["scanned_lines"] != expected_lines:
                raise dataset.DatasetError("Physical-line count differs from the verified dataset manifest")
            dataset.report("Associating verified block labels")
            _write_labels(connection, labels, batch_size)
            dataset.report("Checking SQLite integrity and session invariants")
            audit = session_store.audit_store(connection, coverage)
            metadata = {
                "database_schema_version": session_store.SCHEMA_VERSION,
                "parser_version": PARSER_VERSION, "normalization_version": NORMALIZATION_VERSION,
                "source": source, "build_timestamp_utc": build_timestamp,
                "status": "verified_complete" if scan["complete"] else "verified_partial",
                "configuration": {"batch_size": batch_size, "max_lines": max_lines,
                                  "max_record_bytes": DEFAULT_MAX_RECORD_BYTES, "sqlite_version": sqlite3.sqlite_version},
                **scan,
            }
            session_store.write_metadata(connection, metadata)

        database_sha256 = _file_sha256(staged)
        elapsed = time.perf_counter() - started
        diagnostics = {
            "schema_version": REPORT_VERSION, "build": metadata,
            "physical_line_failures": sum(coverage["failure_categories"].values()),
            "database_relative_path": Path(database_relative_path).as_posix(),
            "database_sha256": database_sha256, "database_size_bytes": staged.stat().st_size,
            "statistics": audit, "elapsed_seconds": elapsed,
            "records_per_second": coverage["scanned_lines"] / elapsed,
            "process_memory": peak_process_memory(),
            "limitations": [
                "First and last line numbers are source bounds for interleaved events.",
                "Observed duration is a source time span and cannot establish operational completion.",
                "Partial builds may contain incomplete block histories and are unsuitable for complete-session training.",
            ],
        }
        staged_report = Path(report_temp) / "report.json"
        with staged_report.open("w", encoding="utf-8") as stream:
            json.dump(diagnostics, stream, indent=2, allow_nan=False)
            stream.write("\n")
        _publish(staged, staged_report, database, report)
    return diagnostics


def source_identity(source: dict) -> dict:
    """Return content identity keyed by logical input role, without machine-specific paths."""
    return {
        "dataset": {key: source["dataset"][key] for key in ("name", "version")},
        "expected_physical_lines": source["expected_physical_lines"],
        **{role: {key: source[role][key] for key in ("size_bytes", "sha256")} for role in ("raw_log", "labels")},
    }


@contextmanager
def open_verified_database(
    root: Path, database: Path, report: Path, *, verify_sources: bool = False,
) -> Iterator[tuple[sqlite3.Connection, dict]]:
    """Hold a verified read-only database snapshot, optionally hashing current source bytes."""
    source, log, labels = resolve_inputs(root)
    diagnostics = json.loads(report.read_text(encoding="utf-8"))
    if diagnostics["schema_version"] != REPORT_VERSION:
        raise dataset.DatasetError("Unsupported sessionization report version")
    if (report.parent / diagnostics["database_relative_path"]).resolve() != database.resolve():
        raise dataset.DatasetError("The report points to a different session database")
    with session_store.connect_store(database, read_only=True) as connection:
        connection.execute("BEGIN")
        build = session_store.read_metadata(connection)
        if _file_sha256(database) != diagnostics["database_sha256"]:
            raise dataset.DatasetError("Session database SHA-256 differs from the report")
        if database.stat().st_size != diagnostics["database_size_bytes"]:
            raise dataset.DatasetError("Session database size differs from the report")
        if build != diagnostics["build"]:
            raise dataset.DatasetError("Session database metadata differs from the report")
        if (build["database_schema_version"] != session_store.SCHEMA_VERSION
                or build["parser_version"] != PARSER_VERSION or build["normalization_version"] != NORMALIZATION_VERSION
                or build["status"] != ("verified_complete" if build["complete"] else "verified_partial")):
            raise dataset.DatasetError("Session database has incompatible provenance or build status")
        if source_identity(source) != source_identity(build["source"]):
            raise dataset.DatasetError("Session database source identity differs from the current manifest")
        if verify_sources:
            for file in (log, labels):
                with file.open(hash_before_reading=True):
                    pass
        if session_store.audit_store(connection, build["coverage"]) != diagnostics["statistics"]:
            raise dataset.DatasetError("Session database statistics differ from the report")
        yield connection, diagnostics


def inspect_database(root: Path, database: Path, report: Path, *, verify_sources: bool = False) -> dict:
    """Verify the store artifact and, when requested, current raw log and label bytes."""
    with open_verified_database(root, database, report, verify_sources=verify_sources) as (_, diagnostics):
        return diagnostics


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="Override the configured external data root")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output", type=Path, help="New SQLite output path")
    destination.add_argument("--inspect", type=Path, metavar="DATABASE", help="Verify and summarize an existing store")
    parser.add_argument("--verify-sources", action="store_true", help="With --inspect, hash current source files")
    parser.add_argument("--report", type=Path, help="Report path (defaults beside the database)")
    parser.add_argument("--max-lines", type=_positive, help="Process at most this many physical log lines")
    parser.add_argument("--batch-size", type=_positive, help=f"Physical lines per batch (default: {DEFAULT_BATCH_SIZE})")
    args = parser.parse_args(argv)
    if args.inspect is not None and (args.max_lines is not None or args.batch_size is not None):
        parser.error("--inspect cannot be combined with --max-lines or --batch-size")
    if args.verify_sources and args.inspect is None:
        parser.error("--verify-sources requires --inspect")
    try:
        root = dataset.data_root(args.data_dir)
        scope = f"first_{args.max_lines}" if args.max_lines is not None else "full"
        database_path = args.inspect or args.output or (
            root / dataset.DATASET_FOLDER / "sessionization" / f"sessions_v{session_store.SCHEMA_VERSION}_{scope}.sqlite3"
        )
        report_path = args.report or database_path.with_name(f"{database_path.stem}_report.json")
        if args.inspect is not None:
            result = inspect_database(root, database_path, report_path, verify_sources=args.verify_sources)
            if args.verify_sources:
                dataset.report("Verified current raw log and label SHA-256 digests")
            print(json.dumps(result, indent=2, allow_nan=False))
        else:
            result = build_database(root, database_path, report_path,
                                    batch_size=args.batch_size or DEFAULT_BATCH_SIZE, max_lines=args.max_lines)
            dataset.report(f"Built {result['statistics']['observed_sessions']:,} observed sessions "
                           f"in {result['elapsed_seconds']:.2f}s ({result['build']['status']})")
            dataset.report(f"Database: {database_path}")
            dataset.report(f"Report: {report_path}")
    except KeyboardInterrupt:
        print("Sessionization interrupted", file=sys.stderr)
        return 130
    except (dataset.DatasetError, OSError, sqlite3.Error, csv.Error, KeyError, TypeError, ValueError) as error:
        print(f"Sessionization error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
