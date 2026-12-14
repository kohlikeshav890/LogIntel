"""Bind persisted session metadata and validate original selected byte ranges."""

import hashlib
import json
import sqlite3
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from itertools import pairwise
from time import perf_counter_ns
from typing import BinaryIO

from logintel.api.analysis_pipeline import INDEX_VERSION, session_warnings
from logintel.api.evidence import SPAN_COLUMNS, SPAN_JOINS, EvidenceIndex
from logintel.features.extraction import FeatureInput, extract_row
from logintel.features.schema import SHA256
from logintel.ingestion.parser import PARSER_VERSION, ParsedLogRecord, parse_line
from logintel.ingestion.sessions import SessionAggregate
from logintel.ingestion.templates import NORMALIZATION_VERSION
from logintel.model_bundle import LINEAR_FILE, ModelBundle

from .limits import (
    DIMENSION,
    MAX_PAYLOAD,
    MAX_PHYSICAL_LINES,
    MAX_SOURCE_BYTES,
    MAX_SPAN,
    MAX_WITNESS_RECORDS,
    EvidenceError,
    Limits,
)


@dataclass(frozen=True, slots=True)
class Posting:
    line: int
    offset: int
    length: int
    timestamp: str
    severity: str
    template_id: str
    column: int

    @property
    def start(self) -> int:
        return max(0, self.offset - 1)

    @property
    def end(self) -> int:
        return self.offset + self.length


@dataclass(frozen=True, slots=True)
class Range:
    records: tuple[Posting, ...]

    def spans(self, max_span: int) -> Iterator[tuple[int, int]]:
        start, end = self.records[0].start, self.records[-1].end
        for offset in range(start, end, max_span):
            yield offset, min(end - offset, max_span)

    def price(self, max_span: int) -> tuple[int, int, int]:
        size = self.records[-1].end - self.records[0].start
        return size, (size + max_span - 1) // max_span, len(self.records)


def coalesce(records: Iterable[Posting], *, alpha: int = 1, beta: int = 64,
             max_span: int = MAX_SPAN) -> Iterator[Range]:
    """Plan fresh guarded reads for a fixed set, splitting mandatory long lines."""
    batch: list[Posting] = []
    for record in sorted(records, key=lambda item: item.line):
        if batch:
            previous = batch[-1]
            if record.line <= previous.line or record.offset < previous.end:
                raise ValueError("Duplicate or aliased evidence record")
            if alpha * (record.start - previous.end) > beta or record.end - batch[0].start > max_span:
                yield Range(tuple(batch))
                batch.clear()
        batch.append(record)
    if batch:
        yield Range(tuple(batch))


def total_price(ranges: Iterable[Range], max_span: int) -> tuple[int, int, int]:
    totals = [0, 0, 0]
    for entry in ranges:
        for index, value in enumerate(entry.price(max_span)):
            totals[index] += value
    return tuple(totals)


def json_object(value: str) -> dict:
    result = json.loads(value, object_pairs_hook=unique_keys)
    if not isinstance(result, dict):
        raise TypeError("Expected an index JSON object")
    return result


def unique_keys(entries: list[tuple[str, object]]) -> dict:
    output = {}
    for key, value in entries:
        if key in output:
            raise ValueError("Duplicate JSON key")
        output[key] = value
    return output


@dataclass(slots=True)
class Phase:
    name: str
    planned: list[tuple[int, int]] = field(default_factory=list)
    actual: list[tuple[int, int]] = field(default_factory=list)
    logical_bytes: int = 0
    read_calls: int = 0
    elapsed_ns: int = 0
    seeks: int = 0
    failed_calls: int = 0
    guard_bytes: int = 0
    gap_bytes: int = 0
    incidental_fragment_bytes: int = 0
    context_bytes: int = 0
    context_records: int = 0
    parsed_records: int = 0
    hash_bytes: int = 0


@dataclass(slots=True)
class Receipt:
    planner: str
    limits: dict[str, int] = field(default_factory=dict)
    phases: dict[str, Phase] = field(default_factory=dict)
    fallback_reason: str | None = None
    selected_bytes: int = 0
    selected_records: int = 0
    proof_rows: int = 0
    sql_selects: int = 0
    metadata_rows_returned: int = 0
    metadata_payload_bytes: int = 0
    metadata_ns: int = 0
    catalog_index_open_ns: int = 0
    catalog_opens: int = 0
    index_opens: int = 0
    planning_ns: int = 0
    planning_rounds: int = 0
    simulation_rows: int = 0
    transform_rows: int = 0
    original: dict | None = None
    score_parity: bool | None = None
    incidental: set[int] = field(default_factory=set)
    incidental_intersected: set[int] = field(default_factory=set)
    planning_actions: list[dict] = field(default_factory=list)
    started: int = field(default_factory=perf_counter_ns)

    def fits(self, size: int, calls: int, records: int) -> bool:
        return (size + sum(phase.logical_bytes for phase in self.phases.values()) <= self.limits["logical_bytes"]
                and calls + sum(phase.read_calls for phase in self.phases.values()) <= self.limits["read_calls"]
                and records + self.selected_records <= self.limits["selected_records"])

    def phase(self, name: str) -> Phase:
        if name not in self.phases:
            self.phases[name] = Phase(name)
        return self.phases[name]

    def rows(self, index: EvidenceIndex, sql: str, params: tuple = ()) -> Iterator[sqlite3.Row]:
        """Measure statement execution and fetched values using compact JSON as a payload proxy."""
        self.sql_selects += 1
        started = perf_counter_ns()
        cursor = index.connection.execute(sql, params)
        self.metadata_ns += perf_counter_ns() - started
        try:
            while True:
                started = perf_counter_ns()
                row = cursor.fetchone()
                if row is not None:
                    self.metadata_rows_returned += 1
                    self.metadata_payload_bytes += len(json.dumps(tuple(row), separators=(",", ":"), ensure_ascii=True))
                self.metadata_ns += perf_counter_ns() - started
                if row is None:
                    break
                yield row
        finally:
            cursor.close()

    def document(self, verification: str) -> dict:
        spans = sorted((offset, offset + size) for phase in self.phases.values() for offset, size in phase.actual)
        end = repeats = 0
        for start, stop in spans:
            repeats += max(0, min(end, stop) - start)
            end = max(end, stop)
        return {
            "planner": self.planner, "limits": self.limits, "fallback_reason": self.fallback_reason,
            "selected_bytes": self.selected_bytes, "selected_records": self.selected_records,
            "incidental_records": len(self.incidental),
            "incidental_intersected_records": len(self.incidental_intersected | self.incidental),
            "phases": [asdict(phase) for phase in self.phases.values()],
            "verification": verification, "proof_rows": self.proof_rows, "repeated_bytes": repeats,
            "planning_ns": self.planning_ns, "planning_rounds": self.planning_rounds,
            "planning_actions": self.planning_actions,
            "simulation_rows": self.simulation_rows, "transform_rows": self.transform_rows,
            "original": self.original, "score_parity": self.score_parity,
            "metadata": {"statements": self.sql_selects, "rows_returned": self.metadata_rows_returned,
                         "payload_bytes": self.metadata_payload_bytes, "elapsed_ns": self.metadata_ns,
                         "catalog_index_open_ns": self.catalog_index_open_ns,
                         "catalog_opens": self.catalog_opens, "index_opens": self.index_opens},
            "elapsed_ns": perf_counter_ns() - self.started,
        }


@dataclass(slots=True)
class Session:
    binding: dict
    full: dict
    ceiling: tuple[int, ...]
    aggregate: SessionAggregate
    postings: list[Posting]
    associated: int
    context: list[Posting] = field(default_factory=list)

    @property
    def anomalous(self) -> bool:
        return self.full["label"] == "anomalous"

    @property
    def threshold(self) -> float:
        return float.fromhex(self.binding["threshold"])


def _binding(index: EvidenceIndex, bundle: ModelBundle, block: str) -> dict:
    summary = index.summary
    schema = bundle.schema.document()
    if (summary.parser_version, summary.normalization_version) != (PARSER_VERSION, NORMALIZATION_VERSION):
        raise EvidenceError("unsupported_input", "Unknown parser or normalization semantics")
    if (summary.model.bundle_id != bundle.bundle_id or summary.model.feature_schema_id != schema["schema_id"]
            or summary.model.threshold.hex() != bundle.threshold.hex()
            or summary.parser_version != schema["parser_version"]
            or summary.normalization_version != schema["normalization_version"]):
        raise EvidenceError("integrity_failure", "Stored model, threshold or schema binding differs")
    profile = bundle.identity
    entry = profile.get("files", {}).get(LINEAR_FILE, {}).get("sha256", "")
    if (schema["configuration"] != "A" or bundle.schema.dimension != DIMENSION
            or not SHA256.fullmatch(entry) or profile.get("decision_policy", {}).get("kind") != "score_gte"
            or profile.get("score_kind") != "uncalibrated_classifier_probability"
            or profile.get("configuration", {}).get("model_id") != "logistic_balanced"
            or profile.get("class_mapping") != {"Normal": 0, "Anomaly": 1}):
        raise EvidenceError("unsupported_input", "Requires a verified Set A primary bundle and sidecar")
    return {
        "analysis_id": summary.analysis_id, "session_id": block, "source_sha256": summary.source_sha256,
        "source_bytes": index.size, "index_version": INDEX_VERSION, "parser_version": summary.parser_version,
        "normalization_version": summary.normalization_version,
        "size_policy": "legacy-accepted" if index.max_record_bytes is None else "ingest-cap",
        "max_record_bytes": index.max_record_bytes, "feature_schema_id": schema["schema_id"],
        "feature_schema_version": schema["schema_version"], "bundle_id": bundle.bundle_id,
        "parameter_sha256": entry, "threshold": bundle.threshold.hex(), "rule": "score_gte",
        "score_kind": "uncalibrated", "classes": {"normal": 0, "anomaly": 1},
    }


def _timestamp(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is not None or stamp.isoformat() != value:
        raise ValueError("Expected a canonical HDFS wall timestamp")
    return stamp


_POSTINGS = f"""
SELECT links.line_number, {SPAN_COLUMNS}, e.parse_status, e.timestamp, e.severity,
       e.template_id, e.eligible, e.exclusion_reason, t.template_id AS defined_template,
       (SELECT count(*) FROM event_blocks b WHERE b.line_number = links.line_number) AS associations
FROM event_blocks links
LEFT JOIN events e ON e.line_number = links.line_number
LEFT JOIN templates t ON t.template_id = e.template_id
{SPAN_JOINS}
WHERE links.block_id = ? ORDER BY links.line_number
"""


def configure(index: EvidenceIndex, receipt: Receipt, limits: Limits) -> int:
    diagnostics = index.summary.diagnostics
    if diagnostics is None or not 1 <= diagnostics.physical_lines <= index.size:
        raise ValueError("Missing or inconsistent source coverage metadata")
    lines = diagnostics.physical_lines
    if index.size > MAX_SOURCE_BYTES or lines > MAX_PHYSICAL_LINES:
        raise EvidenceError("unsupported_input", "Upload exceeds the supported source or line bounds")
    receipt.limits = limits.for_upload(index.size, lines)
    return lines


def reconcile(index: EvidenceIndex, bundle: ModelBundle, block: str, lines: int, receipt: Receipt,
              *, selected: set[int] | None = None, binding: dict | None = None,
              retain_context: bool = False) -> Session:
    """Use the complete trusted index and independently reconcile the counts and session bounds."""
    binding = _binding(index, bundle, block) if binding is None else binding
    (endpoints,) = receipt.rows(index, "SELECT min(line_number), max(line_number) FROM events")
    if tuple(endpoints) != (1, lines):
        raise ValueError("Coverage does not match the physical line identities")
    row = next(receipt.rows(index, "SELECT * FROM sessions WHERE block_id = ?", (block,)), None)
    if row is None:
        raise EvidenceError("unsupported_input", "Session is absent from the completed analysis")

    aggregate = None
    vocabulary = bundle.schema.vocabulary
    postings = []
    context = []
    first_observed = last_observed = None
    last_line = last_end = associated = multi = 0
    retain_all = selected is None and row["eligible_events"] <= MAX_WITNESS_RECORDS
    for item in receipt.rows(index, _POSTINGS, (block,)):
        line = item["line_number"]
        if item["byte_offset"] is None or not last_line < line <= lines:
            raise ValueError("Missing, duplicate or out-of-range associated record")
        offset, length = index.check_span(item)
        if offset < last_end or ((offset + length == index.size) != (line == lines)):
            raise ValueError("Aliased record or source endpoints do not match physical line IDs")
        last_line, last_end = line, offset + length
        associated += 1
        identifier = item["template_id"]
        if (item["parse_status"] != "parsed" or identifier is None or item["defined_template"] != identifier
                or not SHA256.fullmatch(identifier)):
            raise ValueError("Associated record is absent, unparsed or has an invalid template")
        stamp = _timestamp(item["timestamp"])
        first_observed = stamp if first_observed is None else min(first_observed, stamp)
        last_observed = stamp if last_observed is None else max(last_observed, stamp)
        if item["eligible"] == 0 and item["associations"] > 1 and item["exclusion_reason"] == "multiple_blocks":
            multi += 1
            if retain_context:
                context.append(Posting(line, offset, length, item["timestamp"], item["severity"], identifier, -1))
            continue
        if item["eligible"] != 1 or item["associations"] != 1 or item["exclusion_reason"] is not None:
            raise ValueError("Association is inconsistent with predictive eligibility")
        if length > (index.max_record_bytes or MAX_PAYLOAD) + 2:
            raise ValueError("Indexed eligible length exceeds the supported ingest policy")
        if aggregate is None:
            aggregate = SessionAggregate(block, stamp, stamp, line, line)
        aggregate.last_line = line
        aggregate.first_timestamp = min(aggregate.first_timestamp, stamp)
        aggregate.last_timestamp = max(aggregate.last_timestamp, stamp)
        aggregate.event_count += 1
        aggregate.template_counts[identifier] += 1
        aggregate.severity_counts[item["severity"]] += 1
        if max(len(aggregate.template_counts), len(aggregate.severity_counts)) > MAX_WITNESS_RECORDS:
            raise EvidenceError("budget_exhausted", "Session metadata cardinality limit")
        if retain_all or (selected is not None and line in selected):
            if len(postings) >= MAX_WITNESS_RECORDS:
                raise ValueError("Stored eligible count understates the indexed postings")
            postings.append(Posting(line, offset, length, item["timestamp"], item["severity"], identifier,
                                    vocabulary.indices.get(identifier, vocabulary.unknown_index)))

    if (first_observed, last_observed, multi) != (
        _timestamp(row["first_observed_timestamp"]), _timestamp(row["last_observed_timestamp"]), row["multi_block_events"]
    ):
        raise ValueError("Observed time bounds or excluded block associations differ")
    expected_templates = Counter() if aggregate is None else aggregate.template_counts.copy()
    for identifier, count in receipt.rows(
        index, "SELECT template_id, event_count FROM session_templates WHERE block_id = ? ORDER BY template_id", (block,),
    ):
        if type(count) is not int or count != expected_templates.pop(identifier, None):
            raise ValueError("Indexed template counts differ from eligible postings")
    if expected_templates:
        raise ValueError("Indexed template counts omit eligible postings")
    severity = json_object(row["severity_counts"])
    if any(type(count) is not int or count <= 0 for count in severity.values()):
        raise ValueError("Invalid stored severity counts")
    warnings = json.loads(row["warnings"])
    if (not isinstance(warnings, list) or len(warnings) > 16
            or any(not isinstance(warning, str) or not 1 <= len(warning) <= 128 for warning in warnings)):
        raise ValueError("Invalid stored session warnings")
    metadata = (row["eligible_events"], row["distinct_templates"], row["unknown_template_events"], severity,
                row["first_eligible_line"], row["last_eligible_line"],
                row["first_eligible_timestamp"], row["last_eligible_timestamp"])
    if aggregate is None:
        if metadata != (0, 0, 0, {}, None, None, None, None) or row["label"] is not None or row["anomaly_score"] is not None:
            raise ValueError("Empty session has nonempty predictive metadata")
        if sorted(warnings) != sorted(session_warnings(multi_block_events=multi, eligible_events=0, unknown_events=0)):
            raise ValueError("Stored session warnings differ from indexed postings")
        raise EvidenceError("unscorable", "Session has no eligible events")
    feature = extract_row(FeatureInput.from_aggregate(aggregate), bundle.schema)
    if metadata != (aggregate.event_count, len(aggregate.template_counts), feature.unknown_events,
                    dict(aggregate.severity_counts), aggregate.first_line, aggregate.last_line,
                    aggregate.first_timestamp.isoformat(), aggregate.last_timestamp.isoformat()):
        raise ValueError("Eligible session metadata differs from indexed postings")
    if sorted(warnings) != sorted(session_warnings(multi_block_events=multi, eligible_events=aggregate.event_count,
                                                   unknown_events=feature.unknown_events)):
        raise ValueError("Stored session warnings differ from indexed postings")
    score, label = row["anomaly_score"], row["label"]
    if score is None or not 0.0 <= score <= 1.0 or label not in ("normal", "anomalous"):
        raise ValueError("Missing or invalid stored prediction")
    ceiling = [0] * DIMENSION
    for column, count in zip(feature.columns, feature.values, strict=True):
        ceiling[column] = count
    full = {"score": score.hex(), "label": label, "eligible_count": aggregate.event_count, "warnings": warnings}
    return Session(binding, full, tuple(ceiling), aggregate, postings, associated, context)


@dataclass(slots=True)
class Retrieval:
    index: EvidenceIndex
    stream: BinaryIO
    receipt: Receipt
    max_span: int = MAX_SPAN
    counts: list[int] = field(default_factory=lambda: [0] * DIMENSION)
    credited: dict[int, dict] = field(default_factory=dict)
    aggregate: SessionAggregate | None = None

    def _read(self, phase: Phase, offset: int, length: int, *, sequential: bool = False) -> bytes:
        if not sequential:
            phase.seeks += 1
            self.stream.seek(offset)
        phase.read_calls += 1
        try:
            raw = self.stream.read(length)
        except OSError:
            phase.actual.append((offset, 0))
            phase.failed_calls += 1
            raise
        phase.actual.append((offset, len(raw)))
        phase.logical_bytes += len(raw)
        if len(raw) != length:
            phase.failed_calls += 1
            raise ValueError("Short read from the trusted source")
        return raw

    def verify_source(self) -> None:
        size = self.index.size
        calls = (size + MAX_SPAN - 1) // MAX_SPAN
        if not self.receipt.fits(size, calls, 0):
            raise EvidenceError("budget_exhausted", "Whole-source SHA-256 exceeds the phase budget")
        phase = self.receipt.phase("source_hash")
        started = perf_counter_ns()
        try:
            digest = hashlib.sha256()
            for offset in range(0, size, MAX_SPAN):
                length = min(size - offset, MAX_SPAN)
                phase.planned.append((offset, length))
                digest.update(self._read(phase, offset, length))
                phase.hash_bytes += length
            if digest.hexdigest() != self.index.summary.source_sha256:
                raise ValueError("Whole-source SHA-256 differs from the original upload")
        finally:
            phase.elapsed_ns += perf_counter_ns() - started

    def fetch(self, ranges: Sequence[Range], block: str, bundle: ModelBundle, *, phase_name: str,
              expected_digests: Mapping[int, str] | None = None, include_context: bool = False) -> None:
        size, calls, records = total_price(ranges, self.max_span)
        if include_context:
            records = sum(record.column >= 0 for entry in ranges for record in entry.records)
        if not self.receipt.fits(size, calls, records):
            raise EvidenceError("budget_exhausted", "Guarded evidence ranges exceed the phase budget")
        phase = self.receipt.phase(phase_name)
        started = perf_counter_ns()
        try:
            for entry in ranges:
                self._fetch_range(entry, block, bundle, phase, expected_digests)
        finally:
            phase.elapsed_ns += perf_counter_ns() - started

    def _fetch_range(self, entry: Range, block: str, bundle: ModelBundle, phase: Phase,
                     expected_digests: Mapping[int, str] | None) -> None:
        records = entry.records
        if len({record.line for record in records}) != len(records) or any(
            record.line in self.credited for record in records
        ):
            raise ValueError("Duplicate evidence ID")
        spans = list(entry.spans(self.max_span))
        if len(records) > 1 and len(spans) != 1:
            raise ValueError("Coalesced reads exceed the supported range buffer")
        phase.planned.extend(spans)
        # Coalesced ranges fit one buffer. Only a lone long record can use multiple bounded chunks.
        raw = b"".join(self._read(phase, offset, length) for offset, length in spans)
        start = spans[0][0]
        if records[0].offset and records[0].line - 1 not in self.credited:
            self.receipt.incidental_intersected.add(records[0].line - 1)
        for left, right in pairwise(records):
            if left.end < right.offset:
                for line, length in self.receipt.rows(
                    self.index,
                    "SELECT line_number, raw_length FROM events WHERE line_number > ? AND line_number < ? "
                    "AND byte_offset >= ? AND byte_offset + raw_length <= ?",
                    (left.line, right.line, left.end, right.offset),
                ):
                    self.receipt.incidental.add(line)
                    phase.incidental_fragment_bytes -= length
        guards = sum(record.offset > 0 and (i == 0 or records[i - 1].end != record.offset)
                     for i, record in enumerate(records))
        outside = len(raw) - sum(record.length for record in records)
        phase.guard_bytes += guards
        phase.gap_bytes += outside - guards
        phase.incidental_fragment_bytes += outside
        valid = []
        for record in records:
            phase.parsed_records += 1
            valid.append(self._validate(record, raw, start, block, bundle))
        if expected_digests is not None and any(
            expected_digests[record.line] != digest for record, (_, digest) in zip(records, valid, strict=True)
        ):
            raise ValueError("Selected raw record digest differs from the witness")
        for record, (parsed, digest) in zip(records, valid, strict=True):
            if record.column < 0:
                phase.context_bytes += record.length
                phase.context_records += 1
            else:
                self.credit(record, parsed, digest)

    def credit(self, record: Posting, parsed: ParsedLogRecord, digest: str) -> None:
        self.credited[record.line] = {"line": record.line, "offset": record.offset, "length": record.length,
                                      "raw_sha256": digest, "template_id": record.template_id, "column": record.column}
        self.counts[record.column] += 1
        self.receipt.selected_bytes += record.length
        self.receipt.selected_records += 1
        if self.aggregate is None:
            self.aggregate = SessionAggregate.from_event(parsed)
        else:
            self.aggregate.add(parsed)

    def _validate(self, record: Posting, raw: bytes, start: int, block: str,
                  bundle: ModelBundle, *, parsed: ParsedLogRecord | None = None) -> tuple[ParsedLogRecord, str]:
        relative = record.offset - start
        data = raw[relative:relative + record.length]
        if record.offset:
            self.index.check_guard(raw[relative - 1:relative])
        self.index.check_delimiters(data, record.length, record.end)
        payload_limit = self.index.max_record_bytes
        if payload_limit is None:
            payload = data[:-1].removesuffix(b"\r") if data.endswith(b"\n") else data
            payload_limit = min(MAX_PAYLOAD, len(payload))
        if parsed is None:
            parsed = parse_line(data, record.line, max_record_bytes=max(1, payload_limit))
        if (not isinstance(parsed, ParsedLogRecord)
                or parsed.timestamp.isoformat() != record.timestamp or parsed.level != record.severity
                or parsed.template_id != record.template_id):
            raise ValueError("Selected bytes do not reproduce the trusted indexed event")
        description = next(self.receipt.rows(
            self.index, "SELECT component, normalized_template FROM templates WHERE template_id = ?", (record.template_id,),
        ), None)
        if description is None or tuple(description) != (parsed.component, parsed.template):
            raise ValueError("Parsed component or normalized template differs from the index")
        if record.column < 0:
            associated = {row[0] for row in self.receipt.rows(
                self.index, "SELECT block_id FROM event_blocks WHERE line_number = ?", (record.line,),
            )}
            if block not in associated or len(associated) < 2 or associated != set(parsed.block_ids):
                raise ValueError("Excluded context does not reproduce the indexed associations")
            return parsed, hashlib.sha256(data).hexdigest()
        vocabulary = bundle.schema.vocabulary
        if (parsed.block_ids != (block,)
                or vocabulary.indices.get(parsed.template_id, vocabulary.unknown_index) != record.column):
            raise ValueError("Selected bytes differ from the indexed eligible event or feature column")
        return parsed, hashlib.sha256(data).hexdigest()
