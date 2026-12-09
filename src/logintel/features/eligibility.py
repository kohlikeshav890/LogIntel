"""Strict training and evaluation eligibility for the HDFS schema-1 benchmark."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from logintel.ingestion.dataset import BLOCK_ID, DatasetError
from logintel.ingestion.sessionize import open_verified_database

POLICY_VERSION = "hdfs-v1-strict-schema-1"
DATASET = {"name": "LogHub HDFS", "version": "v1"}


def _check_timestamps(block_id: str, first: str, last: str) -> None:
    try:
        bounds = tuple(datetime.fromisoformat(value) for value in (first, last))
    except ValueError as error:
        raise DatasetError(f"Invalid session timestamp for {block_id}") from error
    if any(stamp.tzinfo is not None or stamp.isoformat(timespec="seconds") != value
           for stamp, value in zip(bounds, (first, last), strict=True)) or bounds[0] > bounds[1]:
        raise DatasetError(f"Expected ordered timezone-naive ISO second bounds for {block_id}")


def validate_benchmark_coverage(connection: sqlite3.Connection, report: dict) -> None:
    """Apply the schema-1 coverage policy after source and artifact verification."""
    build = report["build"]
    source = build["source"]
    if any(source["dataset"].get(key) != expected for key, expected in DATASET.items()):
        raise DatasetError("Splitting requires a compatible LogHub HDFS v1 session store")
    if build["complete"] is not True or build["status"] != "verified_complete":
        raise DatasetError("Splitting requires a verified complete session store. Choose the full database.")
    coverage = build["coverage"]
    if (coverage["scanned_lines"] != source["expected_physical_lines"]
            or build["scanned_bytes"] != source["raw_log"]["size_bytes"]
            or build["scanned_bytes_sha256"] != source["raw_log"]["sha256"]):
        raise DatasetError("Complete session coverage does not match the verified raw source")
    if (report["physical_line_failures"] != 0 or any(coverage["failure_categories"].values())
            or coverage["excluded_no_block"] != 0 or coverage["excluded_multiple_blocks"] != 0):
        raise DatasetError("Strict schema-1 eligibility requires zero parsing failures and zero block exclusions")
    stats = report["statistics"]
    if stats["unmatched_sessions"] != 0 or stats["labels_without_session"] != 0:
        raise DatasetError("Strict schema-1 eligibility requires a label for every session and a session for every label")
    if stats["observed_sessions"] == 0:
        raise DatasetError("The store has no eligible sessions")
    for block_id, first, last in connection.execute("SELECT block_id, first_timestamp, last_timestamp FROM sessions"):
        if not BLOCK_ID.fullmatch(block_id):
            raise DatasetError(f"Invalid session block ID: {block_id}")
        _check_timestamps(block_id, first, last)


@contextmanager
def open_eligible_store(root: Path, database: Path, report_path: Path) -> Iterator[tuple[sqlite3.Connection, dict]]:
    """Verify the database and today's source bytes before exposing an eligible read snapshot."""
    with open_verified_database(root, database, report_path, verify_sources=True) as (connection, report):
        validate_benchmark_coverage(connection, report)
        yield connection, report
