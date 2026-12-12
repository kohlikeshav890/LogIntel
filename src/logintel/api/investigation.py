"""Query persisted sessions and indexed raw evidence without rescoring."""

import json
import re
import sqlite3

from logintel.api.analysis_pipeline import BENCHMARK_WARNING, COMPLETENESS_WARNING
from logintel.api.errors import ApiError
from logintel.api.evidence import (
    SPAN_COLUMNS,
    SPAN_JOINS,
    EvidenceIndex,
    ReadStatistics,
)
from logintel.api.investigation_schemas import (
    EvidencePage,
    EvidenceQuery,
    EvidenceRecord,
    EvidenceRetrieval,
    MultiBlockEvidence,
    SessionDetail,
    SessionPage,
    SessionQuery,
    SessionSummary,
    SessionTemplate,
    TemplateDescription,
)
from logintel.api.service import ModelService
from logintel.features.schema import json_identity

_CURSOR = re.compile(r"([0-9a-f]{64})\.([1-9][0-9]{0,8})")
_SORT = {"score": "anomaly_score", "event_count": "eligible_events", "observed_timestamp": "last_observed_timestamp"}
_DIRECTION = {"asc": "ASC", "desc": "DESC"}
_TEMPLATE_DESCRIPTION = """t.template_id, substr(t.component, 1, 256) AS component,
    substr(t.normalized_template, 1, 512) AS normalized_template,
    (length(t.component) > 256 OR length(t.normalized_template) > 512) AS description_truncated"""


def _cursor(context: dict, position: int) -> str:
    return f"{json_identity({'context': context, 'position': position})}.{position}"


def _position(context: dict, cursor: str | None) -> int:
    if cursor is None:
        return 0
    match = _CURSOR.fullmatch(cursor)
    if match is None or _cursor(context, int(match[2])) != cursor:
        raise ApiError(422, "invalid_cursor", "Use a cursor returned for this analysis, filter, and sort")
    return int(match[2])


def require_session(index: EvidenceIndex, session_id: str) -> sqlite3.Row:
    row = index.connection.execute("SELECT * FROM sessions WHERE block_id = ?", (session_id,)).fetchone()
    if row is None:
        raise ApiError(404, "session_not_found", "Session not found in this analysis")
    return row


def _session_summary(index: EvidenceIndex, row: sqlite3.Row) -> SessionSummary:
    return SessionSummary(
        analysis_id=index.summary.analysis_id, session_id=row["block_id"],
        first_observed_timestamp=row["first_observed_timestamp"], last_observed_timestamp=row["last_observed_timestamp"],
        eligible_event_count=row["eligible_events"], distinct_template_count=row["distinct_templates"],
        unknown_template_event_count=row["unknown_template_events"], score=row["anomaly_score"], label=row["label"],
        status="unscorable" if row["label"] is None else "scorable", warnings=json.loads(row["warnings"]),
    )


def sessions(index: EvidenceIndex, query: SessionQuery, limit: int) -> SessionPage:
    context = {"resource": "sessions", "analysis": index.summary.analysis_id,
               **query.model_dump(exclude={"limit", "cursor"})}
    offset = _position(context, query.cursor)
    terms, parameters = [], []
    if query.label == "unscorable":
        terms.append("label IS NULL")
    elif query.label != "all":
        terms.append("label = ?")
        parameters.append(query.label)
    if query.session_id is not None:
        terms.append("block_id = ?")
        parameters.append(query.session_id)
    where = " AND ".join(terms) or "1"
    column, direction = _SORT[query.sort], _DIRECTION[query.direction]
    rows = index.connection.execute(
        f"""SELECT * FROM sessions WHERE {where}
            ORDER BY {column} {direction} NULLS LAST, block_id ASC LIMIT ? OFFSET ?""",
        (*parameters, limit + 1, offset),
    ).fetchall()
    return SessionPage(
        items=[_session_summary(index, row) for row in rows[:limit]],
        next_cursor=_cursor(context, offset + limit) if len(rows) > limit else None,
    )


def _associations(connection: sqlite3.Connection, line_number: int) -> dict:
    count = connection.execute("SELECT count(*) FROM event_blocks WHERE line_number = ?", (line_number,)).fetchone()[0]
    blocks = [row[0] for row in connection.execute(
        """SELECT block_id FROM event_blocks WHERE line_number = ? AND length(block_id) <= 128
           ORDER BY block_id LIMIT 100""", (line_number,),
    )]
    return {"associated_block_ids": blocks, "association_count": count, "associations_truncated": count > len(blocks)}


def _description(row: sqlite3.Row) -> TemplateDescription:
    return TemplateDescription(template_id=row["template_id"], component=row["component"],
                               normalized_template=row["normalized_template"],
                               description_truncated=bool(row["description_truncated"]))


def session_detail(index: EvidenceIndex, session_id: str, service: ModelService, *,
                   template_limit: int, template_cursor: str | None) -> SessionDetail:
    row = require_session(index, session_id)
    summary = _session_summary(index, row)
    context = {"resource": "session_templates", "analysis": index.summary.analysis_id, "session": session_id}
    offset = _position(context, template_cursor)
    rows = index.connection.execute(
        f"""SELECT {_TEMPLATE_DESCRIPTION}, counts.event_count
            FROM session_templates counts JOIN templates t ON t.template_id = counts.template_id
            WHERE counts.block_id = ? ORDER BY counts.template_id LIMIT ? OFFSET ?""",
        (session_id, template_limit + 1, offset),
    ).fetchall()
    vocabulary = service.bundle.schema.vocabulary.indices
    matching_schema = index.summary.model.feature_schema_id == service.metadata.feature_schema_id
    templates = [
        SessionTemplate(**_description(template).model_dump(), event_count=template["event_count"],
                        known=template["template_id"] in vocabulary if matching_schema else None)
        for template in rows[:template_limit]
    ]
    multi_lines = index.connection.execute(
        """SELECT links.line_number FROM event_blocks links JOIN events e ON e.line_number = links.line_number
           WHERE links.block_id = ? AND e.exclusion_reason = 'multiple_blocks'
           ORDER BY links.line_number LIMIT 10""", (session_id,),
    ).fetchall()
    multi_block = [MultiBlockEvidence(line_number=line[0], **_associations(index.connection, line[0]))
                   for line in multi_lines]
    limitations = [COMPLETENESS_WARNING, BENCHMARK_WARNING]
    if not matching_schema:
        limitations.append("The original vocabulary is unavailable, so template membership is unknown.")
    return SessionDetail(
        **summary.model_dump(), source_sha256=index.summary.source_sha256, source_bytes=index.size,
        parser_version=index.summary.parser_version, normalization_version=index.summary.normalization_version,
        model=index.summary.model, observed_duration_seconds=(
            summary.last_observed_timestamp - summary.first_observed_timestamp
        ).total_seconds(),
        first_eligible_timestamp=row["first_eligible_timestamp"], last_eligible_timestamp=row["last_eligible_timestamp"],
        severity_counts=json.loads(row["severity_counts"]), templates=templates,
        next_template_cursor=_cursor(context, offset + template_limit) if len(rows) > template_limit else None,
        excluded_evidence_count=row["multi_block_events"], multi_block_evidence=multi_block,
        coverage_limitations=limitations,
    )


def logs(index: EvidenceIndex, query: EvidenceQuery, limit: int, preview_limit: int, byte_budget: int) -> EvidencePage:
    context = {"resource": "logs", "analysis": index.summary.analysis_id,
               **query.model_dump(exclude={"limit", "cursor"})}
    terms = ["e.line_number > ?"]
    parameters = [_position(context, query.cursor)]
    source = "events e"
    if query.session_id is not None:
        require_session(index, query.session_id)
        source = "event_blocks links JOIN events e ON e.line_number = links.line_number"
        terms.append("links.block_id = ?")
        parameters.append(query.session_id)
    if query.record_id is not None:
        terms.append("e.line_number = ?")
        parameters.append(query.record_id)
    for column in ("template_id", "severity", "parse_status", "eligible", "exclusion_reason"):
        value = getattr(query, column)
        if value is not None:
            terms.append(f"e.{column} = ?")
            parameters.append(value)
    rows = index.connection.execute(
        f"""SELECT e.line_number, e.parse_status, e.timestamp, e.severity, e.eligible, e.exclusion_reason,
                   {SPAN_COLUMNS}, {_TEMPLATE_DESCRIPTION}
            FROM {source} LEFT JOIN templates t ON e.template_id = t.template_id {SPAN_JOINS}
            WHERE {' AND '.join(terms)} ORDER BY e.line_number LIMIT ?""", (*parameters, limit + 1),
    ).fetchall()
    items = []
    preview_bytes = 0
    stats = ReadStatistics()
    with index.open_source() as stream:
        for row in rows[:limit]:
            allowance = min(preview_limit, byte_budget - preview_bytes)
            if not allowance:
                break
            raw = index.read_range(stream, row, stats, max_bytes=allowance)
            preview_bytes += len(raw)
            line = row["line_number"]
            items.append(EvidenceRecord(
                record_id=line, line_number=line, byte_offset=row["byte_offset"], raw_length=row["raw_length"],
                parse_status=row["parse_status"], timestamp=row["timestamp"], severity=row["severity"],
                template=_description(row) if row["template_id"] is not None else None,
                eligible=bool(row["eligible"]), exclusion_reason=row["exclusion_reason"],
                raw_text_preview=raw.decode("utf-8", errors="replace"), preview_bytes=len(raw),
                preview_truncated=len(raw) < row["raw_length"], **_associations(index.connection, line),
            ))
    return EvidencePage(
        analysis_id=index.summary.analysis_id, source_sha256=index.summary.source_sha256, items=items,
        next_cursor=_cursor(context, items[-1].line_number) if len(rows) > len(items) else None,
        returned_preview_bytes=preview_bytes,
        retrieval=EvidenceRetrieval(records_read=stats.records_read, logical_bytes_read=stats.logical_bytes_read,
                                    read_calls=stats.read_calls),
    )
