"""SQLite persistence and reconciliation for HDFS session aggregates."""

import csv
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from typing import TextIO

from logintel.ingestion import dataset
from logintel.ingestion.sessions import SessionBatch
from logintel.ingestion.templates import NORMALIZATION_VERSION, template_identifier

SCHEMA_VERSION = 1
CACHE_KIB = 32 * 1024
PERCENTILES = (25, 75, 90, 95, 99)
DURATION_SECONDS_SQL = "CAST(strftime('%s', last_timestamp) AS INTEGER) - CAST(strftime('%s', first_timestamp) AS INTEGER)"

_SCHEMA = """
CREATE TABLE sessions (
    block_id TEXT NOT NULL PRIMARY KEY,
    first_timestamp TEXT NOT NULL,
    last_timestamp TEXT NOT NULL CHECK(last_timestamp >= first_timestamp),
    first_line INTEGER NOT NULL CHECK(first_line > 0),
    last_line INTEGER NOT NULL CHECK(last_line >= first_line),
    event_count INTEGER NOT NULL CHECK(event_count > 0)
) STRICT, WITHOUT ROWID;
CREATE TABLE event_templates (
    template_id TEXT NOT NULL PRIMARY KEY CHECK(length(template_id) = 64),
    component TEXT NOT NULL,
    normalized_template TEXT NOT NULL,
    normalization_version TEXT NOT NULL
) STRICT, WITHOUT ROWID;
CREATE TRIGGER reject_template_conflict BEFORE UPDATE ON event_templates
WHEN OLD.component != NEW.component OR OLD.normalized_template != NEW.normalized_template
    OR OLD.normalization_version != NEW.normalization_version
BEGIN
    SELECT RAISE(ABORT, 'Conflicting template mapping');
END;
CREATE TABLE session_event_counts (
    block_id TEXT NOT NULL REFERENCES sessions(block_id),
    template_id TEXT NOT NULL REFERENCES event_templates(template_id),
    event_count INTEGER NOT NULL CHECK(event_count > 0),
    PRIMARY KEY(block_id, template_id)
) STRICT, WITHOUT ROWID;
CREATE TABLE session_severity_counts (
    block_id TEXT NOT NULL REFERENCES sessions(block_id),
    level TEXT NOT NULL,
    event_count INTEGER NOT NULL CHECK(event_count > 0),
    PRIMARY KEY(block_id, level)
) STRICT, WITHOUT ROWID;
CREATE TABLE labels (
    block_id TEXT NOT NULL PRIMARY KEY,
    label TEXT NOT NULL CHECK(label IN ('Normal', 'Anomaly'))
) STRICT, WITHOUT ROWID;
CREATE TRIGGER reject_duplicate_label BEFORE INSERT ON labels
WHEN EXISTS (SELECT 1 FROM labels WHERE block_id = NEW.block_id)
BEGIN
    SELECT CASE WHEN (SELECT label FROM labels WHERE block_id = NEW.block_id) != NEW.label
        THEN RAISE(ABORT, 'Conflicting labels for a block ID')
        ELSE RAISE(ABORT, 'Duplicate label block ID') END;
END;
CREATE TABLE metadata (
    key TEXT NOT NULL PRIMARY KEY,
    value TEXT NOT NULL
) STRICT, WITHOUT ROWID;
"""

_UPSERT_SESSIONS = """
INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(block_id) DO UPDATE SET
    first_timestamp = min(sessions.first_timestamp, excluded.first_timestamp),
    last_timestamp = max(sessions.last_timestamp, excluded.last_timestamp),
    first_line = min(sessions.first_line, excluded.first_line),
    last_line = max(sessions.last_line, excluded.last_line),
    event_count = sessions.event_count + excluded.event_count
"""
_UPSERT_TEMPLATES = """
INSERT INTO event_templates VALUES (?, ?, ?, ?)
ON CONFLICT(template_id) DO UPDATE SET component = excluded.component,
    normalized_template = excluded.normalized_template, normalization_version = excluded.normalization_version
WHERE event_templates.component != excluded.component
    OR event_templates.normalized_template != excluded.normalized_template
    OR event_templates.normalization_version != excluded.normalization_version
"""
_UPSERT_EVENT_COUNTS = """
INSERT INTO session_event_counts VALUES (?, ?, ?)
ON CONFLICT(block_id, template_id) DO UPDATE SET event_count = event_count + excluded.event_count
"""
_UPSERT_SEVERITY_COUNTS = """
INSERT INTO session_severity_counts VALUES (?, ?, ?)
ON CONFLICT(block_id, level) DO UPDATE SET event_count = event_count + excluded.event_count
"""


@contextmanager
def connect_store(path: Path, *, read_only: bool = False) -> Iterator[sqlite3.Connection]:
    uri = path.resolve().as_uri() + ("?mode=ro" if read_only else "?mode=rwc")
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA cache_size = {-CACHE_KIB}")
        connection.execute("PRAGMA temp_store = FILE")
        if read_only:
            connection.execute("PRAGMA query_only = ON")
        else:
            connection.execute("PRAGMA journal_mode = DELETE")
            connection.execute("PRAGMA synchronous = FULL")
        yield connection
    finally:
        connection.close()


def initialize_store(connection: sqlite3.Connection) -> None:
    connection.executescript(_SCHEMA)
    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def write_batch(connection: sqlite3.Connection, batch: SessionBatch) -> None:
    """Merge block summaries in one transaction, visiting rows in block-key order."""
    sessions = sorted(batch.sessions.values(), key=lambda session: session.block_id)
    with connection:
        connection.executemany(_UPSERT_TEMPLATES, (
            (template_id, component, template, NORMALIZATION_VERSION)
            for template_id, (component, template) in batch.templates.items()
        ))
        connection.executemany(_UPSERT_SESSIONS, (
            (s.block_id, s.first_timestamp.isoformat(), s.last_timestamp.isoformat(),
             s.first_line, s.last_line, s.event_count)
            for s in sessions
        ))
        connection.executemany(_UPSERT_EVENT_COUNTS, (
            (s.block_id, key, count) for s in sessions for key, count in s.template_counts.items()
        ))
        connection.executemany(_UPSERT_SEVERITY_COUNTS, (
            (s.block_id, key, count) for s in sessions for key, count in s.severity_counts.items()
        ))


def label_rows(stream: TextIO) -> Iterator[tuple[str, str]]:
    """Stream validated ground-truth records using the dataset acquisition policy."""
    reader = csv.reader(stream, strict=True)
    header = next(reader, [])
    if header != dataset.LABEL_HEADER:
        raise dataset.DatasetError(f"Unexpected label CSV header: expected {dataset.LABEL_HEADER}, got {header}")
    for row in reader:
        if len(row) != 2:
            raise dataset.DatasetError(f"Malformed label CSV row at line {reader.line_num}")
        block_id, label = row
        if not dataset.BLOCK_ID.fullmatch(block_id):
            raise dataset.DatasetError(f"Invalid label block ID at line {reader.line_num}")
        if label not in dataset.LABELS:
            raise dataset.DatasetError(f"Invalid label at line {reader.line_num}")
        yield block_id, label


def write_labels(connection: sqlite3.Connection, stream: TextIO, batch_size: int) -> None:
    rows = label_rows(stream)
    while batch := list(islice(rows, batch_size)):
        with connection:
            connection.executemany("INSERT INTO labels VALUES (?, ?)", batch)


def write_metadata(connection: sqlite3.Connection, metadata: dict) -> None:
    with connection:
        connection.executemany("INSERT INTO metadata VALUES (?, ?)", (
            (key, json.dumps(value, sort_keys=True)) for key, value in metadata.items()
        ))


def read_metadata(connection: sqlite3.Connection) -> dict:
    if connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        raise dataset.DatasetError("Unsupported session database schema version")
    return {key: json.loads(value) for key, value in connection.execute("SELECT key, value FROM metadata")}


def histogram_summary(rows: Iterator[tuple[int, int]], count: int) -> dict:
    """Use exact nearest-rank percentiles and the mean of the two middle ranks for the median."""
    ranks = {f"p{p}": (count * p + 99) // 100 for p in PERCENTILES}
    ranks.update(median_low=(count + 1) // 2, median_high=count // 2 + 1)
    pending = iter(sorted(ranks.items(), key=lambda item: item[1]))
    target = next(pending, None)
    minimum = maximum = None
    values = dict.fromkeys(ranks)
    cumulative = total = 0
    for value, frequency in rows:
        if minimum is None:
            minimum = value
        maximum = value
        cumulative += frequency
        total += value * frequency
        while target is not None and target[1] <= cumulative:
            values[target[0]] = value
            target = next(pending, None)
    if cumulative != count:
        raise dataset.DatasetError("Session histogram does not reconcile")
    low, high = values.pop("median_low"), values.pop("median_high")
    return {"min": minimum, "max": maximum, "mean": total / count if count else None,
            "median": (low + high) / 2 if count else None, "percentiles": values}


def _verify_sessions(connection: sqlite3.Connection, scanned_lines: int) -> None:
    results = connection.execute("PRAGMA integrity_check")
    if results.fetchone()[0] != "ok":
        raise dataset.DatasetError("SQLite integrity_check failed")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise dataset.DatasetError("SQLite foreign_key_check found an orphaned reference")
    invalid = connection.execute("""
        SELECT block_id FROM sessions AS s
        WHERE first_line > last_line OR last_line > ? OR first_timestamp > last_timestamp
            OR strftime('%s', first_timestamp) IS NULL OR strftime('%s', last_timestamp) IS NULL
            OR event_count != (SELECT coalesce(sum(event_count), 0)
                               FROM session_event_counts WHERE block_id = s.block_id)
            OR event_count != (SELECT coalesce(sum(event_count), 0)
                               FROM session_severity_counts WHERE block_id = s.block_id)
        LIMIT 1
    """, (scanned_lines,)).fetchone()
    if invalid is not None:
        raise dataset.DatasetError(f"Per-session bounds or event counts did not reconcile for {invalid[0]}")
    for identifier, component, template, version in connection.execute("SELECT * FROM event_templates"):
        if version != NORMALIZATION_VERSION or identifier != template_identifier(component, template):
            raise dataset.DatasetError(f"Incompatible canonical template mapping for {identifier}")


def audit_store(connection: sqlite3.Connection, coverage: dict) -> dict:
    """Check every session and return exact coverage and distribution statistics."""
    _verify_sessions(connection, coverage["scanned_lines"])
    observed, events, earliest, latest, singles, zero_duration = connection.execute("""
        SELECT count(*), coalesce(sum(event_count), 0), min(first_timestamp), max(last_timestamp),
            count(*) FILTER (WHERE event_count = 1), count(*) FILTER (WHERE first_timestamp = last_timestamp)
        FROM sessions
    """).fetchone()
    templates = connection.execute("SELECT count(*) FROM event_templates").fetchone()[0]
    template_rows, template_events = connection.execute("""
        SELECT count(*), coalesce(sum(event_count), 0) FROM session_event_counts
    """).fetchone()
    severity_rows, severity_events = connection.execute("""
        SELECT count(*), coalesce(sum(event_count), 0) FROM session_severity_counts
    """).fetchone()
    severity = dict(connection.execute("SELECT level, sum(event_count) FROM session_severity_counts GROUP BY level"))
    matched, unmatched, normal, anomalous, matched_events, unmatched_events = connection.execute("""
        SELECT count(l.block_id), count(*) FILTER (WHERE l.block_id IS NULL),
            count(*) FILTER (WHERE l.label = 'Normal'), count(*) FILTER (WHERE l.label = 'Anomaly'),
            coalesce(sum(s.event_count) FILTER (WHERE l.block_id IS NOT NULL), 0),
            coalesce(sum(s.event_count) FILTER (WHERE l.block_id IS NULL), 0)
        FROM sessions AS s LEFT JOIN labels AS l USING (block_id)
    """).fetchone()
    labelled = connection.execute("SELECT count(*) FROM labels").fetchone()[0]
    labels_without_session = connection.execute("""
        SELECT count(*) FROM labels AS l WHERE NOT EXISTS (SELECT 1 FROM sessions WHERE block_id = l.block_id)
    """).fetchone()[0]
    failures = sum(coverage["failure_categories"].values())
    checks = {
        "physical_lines": coverage["scanned_lines"] == coverage["parsed_records"] + failures,
        "block_categories": coverage["parsed_records"] == coverage["included_events"]
        + coverage["excluded_no_block"] + coverage["excluded_multiple_blocks"],
        "included_events": coverage["included_events"] == events,
        "template_events": events == template_events,
        "severity_events": events == severity_events == sum(severity.values()),
        "observed_sessions": observed == matched + unmatched,
        "labelled_blocks": labelled == matched + labels_without_session,
        "matched_class_counts": matched == normal + anomalous,
        "label_event_coverage": events == matched_events + unmatched_events,
    }
    if failed := [name for name, passed in checks.items() if not passed]:
        raise dataset.DatasetError("Sessionization invariant violations: " + ", ".join(failed))

    event_summary = histogram_summary(connection.execute("""
        SELECT event_count, count(*) FROM sessions GROUP BY event_count ORDER BY event_count
    """), observed)
    duration_summary = histogram_summary(connection.execute(f"""
        SELECT {DURATION_SECONDS_SQL} AS duration, count(*)
        FROM sessions GROUP BY duration ORDER BY duration
    """), observed)
    return {
        "observed_sessions": observed, "labelled_blocks": labelled, "matched_sessions": matched,
        "unmatched_sessions": unmatched, "labels_without_session": labels_without_session,
        "matched_normal_sessions": normal, "matched_anomalous_sessions": anomalous,
        "events_in_matched_sessions": matched_events, "events_in_unmatched_sessions": unmatched_events,
        "session_events": events, "template_events": template_events, "severity_events": severity_events,
        "distinct_templates": templates, "block_template_rows": template_rows, "block_severity_rows": severity_rows,
        "severity_totals": severity, "session_event_counts": event_summary, "duration_seconds": duration_summary,
        "single_event_sessions": singles, "zero_duration_sessions": zero_duration,
        "earliest_timestamp": earliest, "latest_timestamp": latest,
        "invariants": {**checks, "per_session": True, "integrity_check": True, "foreign_key_check": True},
    }
