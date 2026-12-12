"""Typed session investigation and source evidence responses."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    StringConstraints,
)

from logintel.api.analysis_schemas import AnalysisID, AnalysisModel
from logintel.api.config import BundleID
from logintel.api.schemas import UnitInterval
from logintel.ingestion.dataset import BLOCK_ID

BlockID = Annotated[str, StringConstraints(pattern=f"^{BLOCK_ID.pattern}$", max_length=128)]
Cursor = Annotated[str, StringConstraints(max_length=90)]
Label = Literal["normal", "anomalous"]
SessionFilter = Literal["all", "normal", "anomalous", "unscorable"]
SessionSort = Literal["score", "event_count", "observed_timestamp"]
SortDirection = Literal["asc", "desc"]
ParseStatus = Literal["parsed", "failed"]
Exclusion = Literal[
    "no_block", "multiple_blocks", "empty_record", "malformed_header", "invalid_timestamp",
    "decoding_error", "record_too_long",
]
Severity = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_-]*$", max_length=64)]


class PageQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: PositiveInt | None = None
    cursor: Cursor | None = None


class SessionQuery(PageQuery):
    label: SessionFilter = "all"
    session_id: BlockID | None = None
    sort: SessionSort = "score"
    direction: SortDirection = "desc"


class EvidenceQuery(PageQuery):
    session_id: BlockID | None = None
    record_id: Annotated[int, Field(gt=0, le=1_000_000)] | None = None
    template_id: BundleID | None = None
    severity: Severity | None = None
    parse_status: ParseStatus | None = None
    eligible: bool | None = None
    exclusion_reason: Exclusion | None = None


class SessionSummary(BaseModel):
    analysis_id: AnalysisID
    session_id: str
    first_observed_timestamp: datetime
    last_observed_timestamp: datetime
    eligible_event_count: NonNegativeInt
    distinct_template_count: NonNegativeInt
    unknown_template_event_count: NonNegativeInt
    score: UnitInterval | None
    label: Label | None
    status: Literal["scorable", "unscorable"]
    warnings: list[str]


class SessionPage(BaseModel):
    items: list[SessionSummary]
    next_cursor: Cursor | None


class TemplateDescription(BaseModel):
    template_id: BundleID
    component: str
    normalized_template: str
    description_truncated: bool


class SessionTemplate(TemplateDescription):
    event_count: PositiveInt
    known: bool | None


class RecordAssociations(BaseModel):
    associated_block_ids: list[str]
    association_count: NonNegativeInt
    associations_truncated: bool


class MultiBlockEvidence(RecordAssociations):
    line_number: PositiveInt


class SessionDetail(SessionSummary):
    source_sha256: BundleID
    source_bytes: PositiveInt
    parser_version: str
    normalization_version: str
    model: AnalysisModel
    observed_duration_seconds: Annotated[float, Field(ge=0)]
    first_eligible_timestamp: datetime | None
    last_eligible_timestamp: datetime | None
    severity_counts: dict[str, PositiveInt]
    templates: list[SessionTemplate]
    next_template_cursor: Cursor | None
    excluded_evidence_count: NonNegativeInt
    multi_block_evidence: list[MultiBlockEvidence]
    coverage_limitations: list[str]


class EvidenceRecord(RecordAssociations):
    record_id: PositiveInt
    line_number: PositiveInt
    byte_offset: NonNegativeInt
    raw_length: PositiveInt
    parse_status: ParseStatus
    timestamp: datetime | None
    severity: str | None
    template: TemplateDescription | None
    eligible: bool
    exclusion_reason: Exclusion | None
    raw_text_preview: str
    preview_bytes: PositiveInt
    preview_truncated: bool


class EvidenceRetrieval(BaseModel):
    records_read: NonNegativeInt
    logical_bytes_read: NonNegativeInt
    read_calls: NonNegativeInt


class EvidencePage(BaseModel):
    analysis_id: AnalysisID
    source_sha256: BundleID
    items: list[EvidenceRecord]
    next_cursor: Cursor | None
    returned_preview_bytes: NonNegativeInt
    retrieval: EvidenceRetrieval
