"""Own the analysis catalog and publish isolated, source-bound evidence indexes."""

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from tempfile import gettempdir
from time import perf_counter
from typing import BinaryIO
from uuid import uuid4

from logintel.api.analysis_pipeline import INDEX_VERSION, build_index
from logintel.api.analysis_schemas import (
    ANALYSIS_ID_PATTERN,
    AnalysisDiagnostics,
    AnalysisList,
    AnalysisModel,
    AnalysisSummary,
)
from logintel.api.config import Settings
from logintel.api.errors import ApiError
from logintel.api.service import ModelService
from logintel.ingestion.parser import PARSER_VERSION
from logintel.ingestion.session_store import connect_store
from logintel.ingestion.templates import NORMALIZATION_VERSION

logger = logging.getLogger("uvicorn.error.logintel")
CATALOG_NAME = "catalog.sqlite3"
SOURCE_NAME = "source.log"
INDEX_NAME = "evidence.sqlite3"
STAGED_SOURCE = "source.log.part"
STAGED_INDEX = "evidence.sqlite3.part"
SOURCE_CHUNK = 64 * 1024
CATALOG_VERSION = 1
_BINARY_CONTROLS = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_ARCHIVE_MAGIC = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08", b"\x1f\x8b",
                  b"BZh", b"\xfd7zXZ\x00", b"7z\xbc\xaf\x27\x1c", b"Rar!\x1a\x07", b"\x28\xb5\x2f\xfd")
_CATALOG = """
CREATE TABLE IF NOT EXISTS analyses (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id TEXT NOT NULL UNIQUE CHECK(length(analysis_id) = 32),
    status TEXT NOT NULL CHECK(status IN ('running', 'completed', 'failed')),
    display_filename TEXT NOT NULL,
    source_path TEXT,
    source_sha256 TEXT CHECK(length(source_sha256) = 64),
    source_bytes INTEGER CHECK(source_bytes > 0),
    source_mtime_ns INTEGER,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    parser_version TEXT NOT NULL,
    normalization_version TEXT NOT NULL,
    model TEXT NOT NULL,
    diagnostics TEXT,
    processing_seconds REAL CHECK(processing_seconds >= 0),
    warnings TEXT NOT NULL DEFAULT '[]',
    failure_code TEXT,
    CHECK(status != 'completed' OR
        (source_path IS NOT NULL AND source_sha256 IS NOT NULL AND source_bytes IS NOT NULL
        AND source_mtime_ns IS NOT NULL AND completed_at IS NOT NULL AND diagnostics IS NOT NULL
        AND processing_seconds IS NOT NULL AND failure_code IS NULL)),
    CHECK(status != 'failed' OR (completed_at IS NOT NULL AND failure_code IS NOT NULL))
) STRICT;
"""


def _local_path(parent: Path, name: str) -> Path:
    child = parent / name
    if child.resolve() != child:
        raise ValueError("Analysis storage paths must resolve to their assigned location")
    return child


def _display_name(filename: str) -> str:
    leaf = filename.replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(character for character in leaf if character.isprintable()).strip()[:255] or "upload.log"


def _copy_source(upload: BinaryIO, path: Path, limit: int) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("xb") as target:
        while chunk := upload.read(SOURCE_CHUNK):
            if size + len(chunk) > limit:
                raise ApiError(413, "file_too_large", "The uploaded file exceeds the byte limit")
            if _BINARY_CONTROLS.search(chunk) or (
                size == 0 and (chunk.startswith(_ARCHIVE_MAGIC) or chunk[257:262] == b"ustar")
            ):
                raise ApiError(415, "unsupported_log", "Upload an uncompressed HDFS text log")
            digest.update(chunk)
            target.write(chunk)
            size += len(chunk)
        if size == 0:
            raise ApiError(422, "empty_file", "The uploaded log is empty")
        target.flush()
        os.fsync(target.fileno())
    return digest.hexdigest(), size


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _summary(row: sqlite3.Row) -> AnalysisSummary:
    diagnostics = row["diagnostics"]
    return AnalysisSummary(
        analysis_id=row["analysis_id"], status=row["status"], display_filename=row["display_filename"],
        source_sha256=row["source_sha256"], source_bytes=row["source_bytes"], created_at=row["created_at"],
        completed_at=row["completed_at"], parser_version=row["parser_version"],
        normalization_version=row["normalization_version"], model=AnalysisModel.model_validate_json(row["model"]),
        diagnostics=None if diagnostics is None else AnalysisDiagnostics.model_validate_json(diagnostics),
        processing_seconds=row["processing_seconds"], warnings=json.loads(row["warnings"]),
        failure_code=row["failure_code"],
    )


class AnalysisStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.root = settings.analysis_directory
        self.catalog = _local_path(self.root, CATALOG_NAME)
        self._owner: sqlite3.Connection | None = None

    def start(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        lock = _local_path(self.root, ".owner.sqlite3")
        owner = sqlite3.connect(lock, timeout=0, check_same_thread=False)
        try:
            # The lock lives in its own database so catalog readers and writers can proceed.
            owner.execute("BEGIN EXCLUSIVE")
            with connect_store(self.catalog) as connection:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version not in (0, CATALOG_VERSION):
                    raise ValueError("Unsupported analysis catalog version")
                connection.executescript(_CATALOG)
                connection.execute(f"PRAGMA user_version = {CATALOG_VERSION}")
                interrupted = connection.execute("SELECT analysis_id FROM analyses WHERE status = 'running'").fetchall()
                for row in interrupted:
                    self._clean(row["analysis_id"])
                with connection:
                    connection.execute(
                        "UPDATE analyses SET status = 'failed', completed_at = ?, failure_code = 'interrupted' "
                        "WHERE status = 'running'", (_now(),),
                    )
            self._owner = owner
        except BaseException:
            owner.close()
            raise

    def close(self) -> None:
        if self._owner is not None:
            self._owner.close()
            self._owner = None

    def _directory(self, analysis_id: str) -> Path:
        if not re.fullmatch(ANALYSIS_ID_PATTERN, analysis_id):
            raise ValueError("Invalid analysis identity")
        return _local_path(self.root, analysis_id)

    def _clean(self, analysis_id: str) -> None:
        directory = self._directory(analysis_id)
        if not directory.exists():
            return
        for name in (STAGED_SOURCE, STAGED_INDEX, STAGED_INDEX + "-journal", SOURCE_NAME, INDEX_NAME):
            _local_path(directory, name).unlink(missing_ok=True)
        if not any(directory.iterdir()):
            directory.rmdir()

    def check_disk_space(self) -> None:
        settings = self.settings
        per_job = settings.max_upload_bytes + 2 * settings.max_index_bytes + settings.max_request_bytes
        storage_required = settings.min_storage_free_bytes + per_job * settings.max_concurrent_analyses
        spool_required = settings.min_storage_free_bytes + settings.max_request_bytes * settings.max_concurrent_analyses
        if shutil.disk_usage(self.root).free < storage_required or shutil.disk_usage(gettempdir()).free < spool_required:
            raise ApiError(507, "insufficient_storage", "Insufficient space to accept another analysis")

    def _reserve(self, analysis_id: str, filename: str, model: AnalysisModel) -> None:
        with connect_store(self.catalog) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT count(*) FROM analyses").fetchone()[0] >= self.settings.max_stored_analyses:
                raise ApiError(507, "catalog_limit", "The analysis retention limit has been reached")
            connection.execute(
                """INSERT INTO analyses(analysis_id, status, display_filename, created_at, parser_version,
                       normalization_version, model) VALUES (?, 'running', ?, ?, ?, ?, ?)""",
                (analysis_id, _display_name(filename), _now(), PARSER_VERSION, NORMALIZATION_VERSION,
                 model.model_dump_json()),
            )

    def _failed(self, analysis_id: str, started: float, code: str, *, remove_record: bool, owned: bool) -> None:
        if owned:
            self._clean(analysis_id)
        with connect_store(self.catalog) as connection, connection:
            if remove_record:
                connection.execute("DELETE FROM analyses WHERE analysis_id = ? AND status = 'running'", (analysis_id,))
            else:
                connection.execute(
                    """UPDATE analyses SET status = 'failed', completed_at = ?, processing_seconds = ?, failure_code = ?
                       WHERE analysis_id = ? AND status = 'running'""",
                    (_now(), perf_counter() - started, code, analysis_id),
                )

    def run(self, upload: BinaryIO, filename: str, service: ModelService) -> str:
        analysis_id = uuid4().hex
        started = perf_counter()
        metadata = service.metadata
        model = AnalysisModel(
            bundle_id=metadata.bundle_id, feature_schema_id=metadata.feature_schema_id, threshold=metadata.threshold,
            score_kind=metadata.score_kind, score_calibrated=metadata.score_calibrated,
        )
        self._reserve(analysis_id, filename, model)
        owned = False
        try:
            directory = self._directory(analysis_id)
            directory.mkdir()
            owned = True
            staged_source = directory / STAGED_SOURCE
            staged_index = directory / STAGED_INDEX
            sha256, size = _copy_source(upload, staged_source, self.settings.max_upload_bytes)
            diagnostics, warnings = build_index(
                staged_source, staged_index, analysis_id=analysis_id, sha256=sha256, size=size,
                bundle=service.bundle, schema_id=model.feature_schema_id, settings=self.settings,
            )
            source = staged_source.rename(directory / SOURCE_NAME)
            staged_index.rename(directory / INDEX_NAME)
            with connect_store(self.catalog) as connection, connection:
                cursor = connection.execute(
                    """UPDATE analyses SET status = 'completed', source_path = ?, source_sha256 = ?,
                           source_bytes = ?, source_mtime_ns = ?, completed_at = ?, diagnostics = ?,
                           processing_seconds = ?, warnings = ? WHERE analysis_id = ? AND status = 'running'""",
                    (f"{analysis_id}/{SOURCE_NAME}", sha256, size, source.stat().st_mtime_ns, _now(),
                     diagnostics.model_dump_json(), perf_counter() - started, json.dumps(warnings), analysis_id),
                )
                if cursor.rowcount != 1:
                    raise ValueError("Analysis reservation was lost before publication")
        except ApiError as error:
            self._failed(analysis_id, started, error.code, remove_record=True, owned=owned)
            raise
        except Exception as error:
            self._failed(analysis_id, started, "processing_failed", remove_record=False, owned=owned)
            if isinstance(error, sqlite3.Error) and getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
                logger.error("Analysis %s could not fit in the available SQLite storage", analysis_id, exc_info=error)
                raise ApiError(507, "insufficient_storage", "The evidence index exceeded available storage") from error
            raise
        return analysis_id

    def _lookup(self, analysis_id: str) -> sqlite3.Row:
        with connect_store(self.catalog, read_only=True) as connection:
            row = connection.execute("SELECT * FROM analyses WHERE analysis_id = ?", (analysis_id,)).fetchone()
        if row is None:
            raise ApiError(404, "analysis_not_found", "Analysis not found")
        return row

    def summary(self, analysis_id: str) -> AnalysisSummary:
        return _summary(self._lookup(analysis_id))

    def list(self, limit: int, cursor: int | None) -> AnalysisList:
        with connect_store(self.catalog, read_only=True) as connection:
            if cursor is None:
                rows = connection.execute("SELECT * FROM analyses ORDER BY sequence DESC LIMIT ?", (limit + 1,)).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM analyses WHERE sequence < ? ORDER BY sequence DESC LIMIT ?", (cursor, limit + 1),
                ).fetchall()
        next_cursor = rows[limit - 1]["sequence"] if len(rows) > limit else None
        return AnalysisList(items=[_summary(row) for row in rows[:limit]], next_cursor=next_cursor)

    def _evidence_source(self, analysis_id: str) -> tuple[sqlite3.Row, Path, Path]:
        directory = self._directory(analysis_id)
        row = self._lookup(analysis_id)
        if row["status"] != "completed" or row["source_path"] != f"{analysis_id}/{SOURCE_NAME}":
            raise ValueError("Evidence requires an intact completed analysis")
        return row, _local_path(directory, SOURCE_NAME), _local_path(directory, INDEX_NAME)

    def read_evidence(self, analysis_id: str, line_number: int) -> bytes:
        """Read one indexed record, verifying identity and bounds without rehashing the source."""
        row, source, index = self._evidence_source(analysis_id)
        model = AnalysisModel.model_validate_json(row["model"])
        with connect_store(index, read_only=True) as connection:
            identity = connection.execute("SELECT * FROM source_identity").fetchall()
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            expected = (analysis_id, row["source_sha256"], row["source_bytes"], row["parser_version"],
                        row["normalization_version"], model.bundle_id, model.feature_schema_id, model.threshold)
            if version != INDEX_VERSION or len(identity) != 1 or tuple(identity[0]) != expected:
                raise ValueError("Evidence index identity differs from the analysis")
            span = connection.execute(
                """SELECT current.byte_offset, current.raw_length,
                          previous.byte_offset + previous.raw_length, following.byte_offset
                   FROM events current
                   LEFT JOIN events previous ON previous.line_number = current.line_number - 1
                   LEFT JOIN events following ON following.line_number = current.line_number + 1
                   WHERE current.line_number = ?""", (line_number,),
            ).fetchone()
        if span is None:
            raise ValueError("Physical record is absent from the evidence index")
        offset, length, previous_end, following_offset = span
        size = row["source_bytes"]
        if offset < 0 or length < 1 or offset + length > size:
            raise ValueError("Evidence range is outside the source")
        if offset != (0 if line_number == 1 else previous_end) or offset + length != (
            size if following_offset is None else following_offset
        ):
            raise ValueError("Evidence range does not align with adjacent indexed records")
        with source.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if (before.st_size, before.st_mtime_ns) != (size, row["source_mtime_ns"]):
                raise ValueError("Source size or modification time differs from the analysis")
            if offset:
                stream.seek(offset - 1)
                if stream.read(1) != b"\n":
                    raise ValueError("Evidence range does not start at a physical line boundary")
            raw = stream.read(length)
            after = os.fstat(stream.fileno())
            if (len(raw) != length or raw.find(b"\n", 0, len(raw) - 1) != -1
                    or (offset + length < size and not raw.endswith(b"\n"))
                    or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns)):
                raise ValueError("Evidence range is truncated, changed or crosses a physical line boundary")
        return raw

    def verify_source(self, analysis_id: str) -> None:
        """Explicit whole-source integrity check for inspection or a future retrieval session."""
        row, source, _ = self._evidence_source(analysis_id)
        with source.open("rb") as stream:
            stat = os.fstat(stream.fileno())
            if (stat.st_size, stat.st_mtime_ns) != (row["source_bytes"], row["source_mtime_ns"]):
                raise ValueError("Source size or modification time differs from the analysis")
            if hashlib.file_digest(stream, "sha256").hexdigest() != row["source_sha256"]:
                raise ValueError("Source SHA-256 differs from the analysis")
