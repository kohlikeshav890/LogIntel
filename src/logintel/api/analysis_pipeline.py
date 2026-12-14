"""Index one uploaded HDFS source and evaluate its observed eligible block events."""

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from itertools import islice
from pathlib import Path
from time import perf_counter

from logintel.api.analysis_schemas import AnalysisDiagnostics
from logintel.api.config import Settings
from logintel.api.errors import ApiError
from logintel.ingestion.parser import PARSER_VERSION, ParseFailure, iter_indexed_records
from logintel.ingestion.session_store import connect_store
from logintel.ingestion.sessions import Coverage, SessionAggregate
from logintel.ingestion.templates import NORMALIZATION_VERSION
from logintel.model_bundle import ModelBundle

INDEX_VERSION = 1
WRITE_BATCH = 512
SCORE_BATCH = 128
_SCHEMA = """
CREATE TABLE source_identity (
    analysis_id TEXT PRIMARY KEY NOT NULL,
    sha256 TEXT NOT NULL CHECK(length(sha256) = 64),
    byte_size INTEGER NOT NULL CHECK(byte_size > 0),
    parser_version TEXT NOT NULL,
    normalization_version TEXT NOT NULL,
    bundle_id TEXT NOT NULL,
    feature_schema_id TEXT NOT NULL,
    threshold REAL NOT NULL CHECK(threshold BETWEEN 0 AND 1)
) STRICT;
CREATE TABLE ingest_policy (
    analysis_id TEXT PRIMARY KEY NOT NULL REFERENCES source_identity(analysis_id),
    max_record_bytes INTEGER NOT NULL CHECK(max_record_bytes BETWEEN 1 AND 1048576)
) STRICT;
CREATE TABLE templates (
    template_id TEXT PRIMARY KEY NOT NULL CHECK(length(template_id) = 64),
    component TEXT NOT NULL,
    normalized_template TEXT NOT NULL
) STRICT, WITHOUT ROWID;
CREATE TABLE events (
    line_number INTEGER PRIMARY KEY CHECK(line_number > 0),
    byte_offset INTEGER NOT NULL UNIQUE CHECK(byte_offset >= 0),
    raw_length INTEGER NOT NULL CHECK(raw_length > 0),
    parse_status TEXT NOT NULL CHECK(parse_status IN ('parsed', 'failed')),
    timestamp TEXT,
    severity TEXT,
    template_id TEXT REFERENCES templates(template_id),
    eligible INTEGER NOT NULL CHECK(eligible IN (0, 1)),
    exclusion_reason TEXT,
    CHECK((eligible = 1) = (exclusion_reason IS NULL)),
    CHECK((parse_status = 'parsed') = (timestamp IS NOT NULL AND severity IS NOT NULL AND template_id IS NOT NULL)),
    CHECK(parse_status != 'failed' OR eligible = 0)
) STRICT;
CREATE INDEX events_template ON events (template_id, line_number);
CREATE TABLE sessions (
    block_id TEXT PRIMARY KEY NOT NULL,
    first_observed_timestamp TEXT NOT NULL,
    last_observed_timestamp TEXT NOT NULL CHECK(last_observed_timestamp >= first_observed_timestamp),
    first_eligible_line INTEGER REFERENCES events(line_number),
    last_eligible_line INTEGER REFERENCES events(line_number),
    first_eligible_timestamp TEXT,
    last_eligible_timestamp TEXT,
    eligible_events INTEGER NOT NULL CHECK(eligible_events >= 0),
    distinct_templates INTEGER NOT NULL CHECK(distinct_templates BETWEEN 0 AND eligible_events),
    severity_counts TEXT NOT NULL,
    unknown_template_events INTEGER NOT NULL CHECK(unknown_template_events BETWEEN 0 AND eligible_events),
    anomaly_score REAL CHECK(anomaly_score BETWEEN 0 AND 1),
    label TEXT CHECK(label IN ('normal', 'anomalous')),
    multi_block_events INTEGER NOT NULL CHECK(multi_block_events >= 0),
    warnings TEXT NOT NULL,
    CHECK((eligible_events > 0) = (anomaly_score IS NOT NULL AND label IS NOT NULL))
) STRICT, WITHOUT ROWID;
CREATE TABLE event_blocks (
    line_number INTEGER NOT NULL REFERENCES events(line_number),
    block_id TEXT NOT NULL REFERENCES sessions(block_id) DEFERRABLE INITIALLY DEFERRED,
    PRIMARY KEY(line_number, block_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX event_blocks_session ON event_blocks(block_id, line_number);
CREATE TABLE session_templates (
    block_id TEXT NOT NULL REFERENCES sessions(block_id),
    template_id TEXT NOT NULL REFERENCES templates(template_id),
    event_count INTEGER NOT NULL CHECK(event_count > 0),
    PRIMARY KEY(block_id, template_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX session_templates_template ON session_templates(template_id, block_id);
"""

COMPLETENESS_WARNING = "The file may contain only part of a block's history. Scores classify observed eligible events."
BENCHMARK_WARNING = "The benchmark covers complete observed HDFS sessions. Scores are uncalibrated."


@dataclass(slots=True)
class ObservedBlock:
    first: datetime
    last: datetime
    aggregate: SessionAggregate | None = None
    multi_block_events: int = 0


def _flush(connection: sqlite3.Connection, templates: dict, events: list, associations: list) -> None:
    connection.executemany("INSERT OR IGNORE INTO templates VALUES (?, ?, ?)",
                           ((key, *value) for key, value in templates.items()))
    connection.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", events)
    connection.executemany("INSERT INTO event_blocks VALUES (?, ?)", associations)
    templates.clear()
    events.clear()
    associations.clear()


def _index_source(connection: sqlite3.Connection, source: Path, sha256: str, size: int, settings: Settings):
    coverage = Coverage()
    blocks: dict[str, ObservedBlock] = {}
    templates = {}
    events = []
    associations = []
    association_count = byte_count = 0
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for indexed in iter_indexed_records(stream, max_record_bytes=settings.max_record_bytes, on_bytes=digest.update):
            record = indexed.outcome
            line = record.line_number
            if line > settings.max_physical_lines:
                raise ApiError(413, "too_many_lines", "The log exceeds the physical line limit")
            byte_count += indexed.raw_length
            eligible = coverage.observe(record)
            span = (line, indexed.byte_offset, indexed.raw_length)
            if isinstance(record, ParseFailure):
                events.append((*span, "failed", None, None, None, 0, record.category.value))
            else:
                templates[record.template_id] = (record.component, record.template)
                reason = None if eligible else ("multiple_blocks" if record.block_ids else "no_block")
                events.append((*span, "parsed", record.timestamp.isoformat(), record.level,
                               record.template_id, int(eligible), reason))
                association_count += len(record.block_ids)
                if association_count > settings.max_evidence_associations:
                    raise ApiError(413, "too_many_associations", "The log exceeds the evidence association limit")
                for block_id in record.block_ids:
                    observed = blocks.get(block_id)
                    if observed is None:
                        if len(blocks) >= settings.max_sessions:
                            raise ApiError(413, "too_many_sessions", "The log exceeds the distinct block limit")
                        observed = blocks[block_id] = ObservedBlock(record.timestamp, record.timestamp)
                    observed.first = min(observed.first, record.timestamp)
                    observed.last = max(observed.last, record.timestamp)
                    associations.append((line, block_id))
                    if not eligible:
                        observed.multi_block_events += 1
                    elif observed.aggregate is None:
                        observed.aggregate = SessionAggregate.from_event(record)
                    else:
                        observed.aggregate.add(record)
            if len(events) >= WRITE_BATCH or len(associations) >= WRITE_BATCH:
                _flush(connection, templates, events, associations)
    if byte_count != size or digest.hexdigest() != sha256:
        raise ValueError("The staged source changed during indexing")
    if not coverage.parsed_records:
        raise ApiError(415, "unsupported_log", "The file contains no supported HDFS records")
    _flush(connection, templates, events, associations)
    return coverage, blocks, association_count


def session_warnings(*, multi_block_events: int, eligible_events: int, unknown_events: int) -> list[str]:
    warnings = ["uncertain_completeness"]
    if multi_block_events:
        warnings.append("multi_block_evidence_excluded")
    if not eligible_events:
        warnings.append("no_eligible_events")
    if unknown_events:
        warnings.append("unknown_templates")
    return warnings


def _score_sessions(connection: sqlite3.Connection, blocks: dict[str, ObservedBlock], bundle: ModelBundle):
    anomalous = scored = unknown_events = unknown_sessions = eligible_events = 0
    scoring_seconds = 0.0
    vocabulary = bundle.schema.vocabulary.indices
    ordered = iter(sorted(blocks))
    while batch := list(islice(ordered, SCORE_BATCH)):
        aggregates = [blocks[key].aggregate for key in batch if blocks[key].aggregate is not None]
        started = perf_counter()
        predictions = {item.block_id: item for item in bundle.predict_batch(aggregates)}
        scoring_seconds += perf_counter() - started
        summaries = []
        template_counts = []
        for key in batch:
            observed = blocks[key]
            aggregate = observed.aggregate
            score = label = None
            first_line = last_line = first_eligible = last_eligible = None
            event_count = distinct = unknown = 0
            severity = {}
            if aggregate is not None:
                prediction = predictions[key]
                score = prediction.anomaly_score
                label = "anomalous" if prediction.is_anomaly else "normal"
                anomalous += prediction.is_anomaly
                scored += 1
                first_line, last_line = aggregate.first_line, aggregate.last_line
                first_eligible, last_eligible = aggregate.first_timestamp.isoformat(), aggregate.last_timestamp.isoformat()
                event_count, distinct = aggregate.event_count, len(aggregate.template_counts)
                eligible_events += event_count
                severity = aggregate.severity_counts
                unknown = sum(count for template, count in aggregate.template_counts.items() if template not in vocabulary)
                if unknown:
                    unknown_sessions += 1
                    unknown_events += unknown
                template_counts.extend((key, template, count) for template, count in aggregate.template_counts.items())
            warnings = session_warnings(multi_block_events=observed.multi_block_events, eligible_events=event_count,
                                        unknown_events=unknown)
            summaries.append((key, observed.first.isoformat(), observed.last.isoformat(),
                              first_line, last_line, first_eligible, last_eligible, event_count, distinct,
                              json.dumps(severity, sort_keys=True), unknown, score, label,
                              observed.multi_block_events, json.dumps(warnings)))
        connection.executemany("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", summaries)
        connection.executemany("INSERT INTO session_templates VALUES (?, ?, ?)", template_counts)
    return scored, anomalous, unknown_events, unknown_sessions, eligible_events, scoring_seconds


def build_index(source: Path, index: Path, *, analysis_id: str, sha256: str, size: int,
                bundle: ModelBundle, schema_id: str, settings: Settings) -> tuple[AnalysisDiagnostics, list[str]]:
    with connect_store(index) as connection:
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
        connection.execute(f"PRAGMA max_page_count = {settings.max_index_bytes // page_size}")
        connection.executescript(_SCHEMA)
        connection.execute(f"PRAGMA user_version = {INDEX_VERSION}")
        with connection:
            connection.execute("INSERT INTO source_identity VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                               (analysis_id, sha256, size, PARSER_VERSION, NORMALIZATION_VERSION,
                                bundle.bundle_id, schema_id, bundle.threshold))
            connection.execute("INSERT INTO ingest_policy VALUES (?, ?)", (analysis_id, settings.max_record_bytes))
            started = perf_counter()
            coverage, blocks, associations = _index_source(connection, source, sha256, size, settings)
            parsing_seconds = perf_counter() - started
            scored, anomalous, unknown, affected, eligible, scoring_seconds = _score_sessions(connection, blocks, bundle)
            if eligible != coverage.included_events:
                raise ValueError("Indexed eligible events and session counts differ")
    warnings = [COMPLETENESS_WARNING, BENCHMARK_WARNING]
    if coverage.scanned_lines != coverage.included_events:
        warnings.append("Excluded records are retained as evidence and omitted from predictive counts.")
    if unknown:
        warnings.append("Eligible unknown templates were counted in the frozen unknown feature.")
    if len(blocks) != scored:
        warnings.append("Some observed blocks had no eligible events and received no classification.")
    return AnalysisDiagnostics(
        physical_lines=coverage.scanned_lines, parsed_records=coverage.parsed_records,
        parse_failures=coverage.scanned_lines - coverage.parsed_records, failure_categories=coverage.failure_categories,
        no_block_records=coverage.excluded_no_block, multi_block_records=coverage.excluded_multiple_blocks,
        eligible_events=eligible, evidence_associations=associations, observed_sessions=len(blocks),
        scorable_sessions=scored, unscorable_sessions=len(blocks) - scored, predicted_normal=scored - anomalous,
        predicted_anomalous=anomalous, unknown_template_events=unknown, sessions_with_unknown_templates=affected,
        anomaly_proportion=anomalous / scored if scored else None, parse_and_aggregate_seconds=parsing_seconds,
        model_scoring_seconds=scoring_seconds,
    ), warnings
