"""Validate bounded structured HDFS sessions and call the frozen inference interface."""

import re
from collections import Counter
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.routing import APIRoute
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    StrictBool,
    StringConstraints,
    field_validator,
)
from starlette.exceptions import HTTPException

from logintel.api.config import BundleID
from logintel.api.errors import ApiError
from logintel.api.investigation_schemas import BlockID, Label, Severity
from logintel.api.routes import get_model_service
from logintel.api.schemas import ErrorResponse, UnitInterval
from logintel.api.service import ModelService
from logintel.features.extraction import MAX_EXACT_COUNT
from logintel.ingestion.parser import PARSER_VERSION, ParsedLogRecord
from logintel.ingestion.sessions import SessionAggregate
from logintel.ingestion.templates import (
    NORMALIZATION_VERSION,
    extract_block_ids,
    normalize_message,
    template_identifier,
)

_MAX_ENTRIES = 5000
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})?"
)
Count = Annotated[int, Field(strict=True, ge=0, le=MAX_EXACT_COUNT)]


def _timestamp(value):
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        raise ValueError("Use an ISO 8601 timestamp with seconds")
    return value


Timestamp = Annotated[datetime, BeforeValidator(_timestamp)]


class StructuredEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timestamp: Timestamp
    level: Severity
    component: Annotated[str, StringConstraints(pattern=r"^[A-Za-z_$][A-Za-z0-9_.$-]*$", max_length=256)]
    message: Annotated[str, StringConstraints(max_length=65_536)]
    evidence_id: Annotated[str, StringConstraints(max_length=256)] | None = None

    @field_validator("message")
    @classmethod
    def check_message(cls, value: str) -> str:
        if any(character in value for character in ("\r", "\n", "\x00")) or len(value.encode("utf-8")) > 65_536:
            raise ValueError("Expected one bounded UTF-8 HDFS message")
        return value


class StructuredSession(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: BlockID
    complete: StrictBool


class EventSession(StructuredSession):
    schema_version: Literal["1"]
    parser_version: Annotated[str, StringConstraints(max_length=64)] = PARSER_VERSION
    normalization_version: Annotated[str, StringConstraints(max_length=64)] = NORMALIZATION_VERSION
    events: Annotated[list[StructuredEvent], Field(min_length=1, max_length=_MAX_ENTRIES)]


class TemplateFrequency(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_id: BundleID
    count: Count


class SeverityFrequency(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Severity
    count: Count


class AggregateSession(StructuredSession):
    schema_version: Literal["2"]
    parser_version: Annotated[str, StringConstraints(max_length=64)]
    normalization_version: Annotated[str, StringConstraints(max_length=64)]
    first_timestamp: Timestamp
    last_timestamp: Timestamp
    eligible_event_count: Annotated[int, Field(strict=True, gt=0, le=MAX_EXACT_COUNT)]
    template_counts: Annotated[list[TemplateFrequency], Field(min_length=1, max_length=_MAX_ENTRIES)]
    severity_counts: Annotated[list[SeverityFrequency], Field(min_length=1, max_length=_MAX_ENTRIES)]


PredictionRequest = Annotated[EventSession | AggregateSession, Field(discriminator="schema_version")]


class PredictionResponse(BaseModel):
    schema_version: Literal["1", "2"]
    session_id: BlockID
    score: UnitInterval
    threshold: UnitInterval
    label: Label
    model_version: BundleID
    bundle_id: BundleID
    feature_schema_id: BundleID
    feature_schema_version: PositiveInt
    parser_version: str
    normalization_version: str
    decision_rule: Literal["score_gte"]
    score_kind: Literal["anomaly_score"]
    score_orientation: Literal["higher_is_more_anomalous"]
    score_calibrated: Literal[False]
    eligible_event_count: PositiveInt
    unknown_template_event_count: NonNegativeInt
    unknown_template_count: NonNegativeInt
    unknown_template_event_proportion: UnitInterval
    limitations: list[str]


class PredictionBodyRoute(APIRoute):
    """Count actual ASGI bytes before FastAPI buffers the typed JSON body."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def limited(request: Request):
            content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if (content_type != "application/json" or
                    request.headers.get("content-encoding", "identity").lower() != "identity"):
                raise ApiError(415, "unsupported_media", "Use an uncompressed application/json request")
            limit = request.app.state.settings.max_prediction_bytes
            declared = request.headers.get("content-length", "")
            if declared.isascii() and declared.isdecimal():
                digits = declared.lstrip("0") or "0"
                if len(digits) > len(str(limit)) or int(digits) > limit:
                    raise HTTPException(413)
            received = 0

            async def receive():
                nonlocal received
                message = await request.receive()
                if message["type"] == "http.request":
                    received += len(message.get("body", b""))
                    if received > limit:
                        raise HTTPException(413)
                return message

            return await handler(Request(request.scope, receive))

        return limited


router = APIRouter(route_class=PredictionBodyRoute, tags=["prediction"])


def _naive_utc(stamp: datetime) -> datetime:
    try:
        return stamp.astimezone(UTC).replace(tzinfo=None)
    except (OverflowError, ValueError) as error:
        raise ApiError(422, "invalid_timestamps", "Timestamp cannot be represented in UTC") from error


def _from_events(session: EventSession) -> SessionAggregate:
    aggregate = None
    previous = None
    for line, event in enumerate(session.events, 1):
        if event.timestamp.utcoffset() is None:
            raise ApiError(422, "invalid_timestamps", "Schema 1 requires an explicit offset on every event")
        stamp = _naive_utc(event.timestamp)
        if previous is not None and stamp < previous:
            raise ApiError(422, "invalid_timestamps", "Event timestamps must be ordered by instant")
        previous = stamp
        blocks = extract_block_ids(event.message)
        if blocks != (session.session_id,):
            raise ApiError(422, "invalid_membership", "Each event must belong to the supplied block only")
        template = normalize_message(event.message)
        record = ParsedLogRecord(line, stamp, 0, event.level, event.component, event.message, blocks, template,
                                 template_identifier(event.component, template), "")
        if aggregate is None:
            aggregate = SessionAggregate.from_event(record)
        else:
            aggregate.add(record)
    return aggregate


def _from_counts(session: AggregateSession) -> SessionAggregate:
    first, last = session.first_timestamp, session.last_timestamp
    first_aware, last_aware = first.utcoffset() is not None, last.utcoffset() is not None
    if first_aware != last_aware:
        raise ApiError(422, "invalid_timestamps", "Use either two naive or two offset-aware timestamps")
    if first_aware:
        first, last = _naive_utc(first), _naive_utc(last)
    if last < first:
        raise ApiError(422, "invalid_timestamps", "The last timestamp must be at or after the first")
    templates = {item.template_id: item.count for item in session.template_counts}
    severities = {item.severity: item.count for item in session.severity_counts}
    if len(templates) != len(session.template_counts) or len(severities) != len(session.severity_counts):
        raise ApiError(422, "duplicate_counts", "Template IDs and severity entries must be unique")
    total = session.eligible_event_count
    if sum(templates.values()) != total or sum(severities.values()) != total:
        raise ApiError(422, "count_mismatch", "Both frequency totals must equal the eligible event count")
    return SessionAggregate(session.session_id, first, last, 1, total, total,
                            +Counter(templates), +Counter(severities))


@router.post("/predict", responses={code: {"model": ErrorResponse} for code in (400, 413, 415, 422, 503)})
def predict(payload: PredictionRequest, request: Request,
            service: Annotated[ModelService, Depends(get_model_service)]) -> PredictionResponse:
    metadata = service.metadata
    if not payload.complete:
        raise ApiError(422, "incomplete_session", "The caller must assert that the session is complete")
    if (payload.parser_version, payload.normalization_version) != (metadata.parser_version, metadata.normalization_version):
        raise ApiError(422, "incompatible_versions", "Use the parser and normalization versions in model metadata")
    total = len(payload.events) if isinstance(payload, EventSession) else payload.eligible_event_count
    if total > request.app.state.settings.max_prediction_events:
        raise ApiError(413, "too_many_events", "The structured session exceeds the eligible event limit")
    session = _from_events(payload) if isinstance(payload, EventSession) else _from_counts(payload)
    result = service.bundle.predict(session, parser_version=payload.parser_version,
                                    normalization_version=payload.normalization_version)
    unseen = [count for template, count in session.template_counts.items()
              if template not in service.bundle.schema.vocabulary.indices]
    unknown = sum(unseen)
    return PredictionResponse(
        schema_version=payload.schema_version, session_id=result.block_id, score=result.anomaly_score,
        threshold=metadata.threshold, label="anomalous" if result.is_anomaly else "normal",
        model_version=metadata.model_version, bundle_id=result.bundle_id, feature_schema_id=result.feature_schema_id,
        feature_schema_version=metadata.feature_schema_version, parser_version=metadata.parser_version,
        normalization_version=metadata.normalization_version, decision_rule=metadata.decision_rule,
        score_kind=metadata.score_kind, score_orientation=metadata.score_orientation,
        score_calibrated=metadata.score_calibrated, eligible_event_count=session.event_count,
        unknown_template_event_count=unknown, unknown_template_count=len(unseen),
        unknown_template_event_proportion=unknown / session.event_count,
        limitations=["Session completeness is asserted by the caller. Scores are uncalibrated.",
                     "The benchmark covers complete observed HDFS sessions."],
    )
