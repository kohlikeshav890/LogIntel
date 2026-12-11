"""Public analysis resources and their persisted summary fields."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, NonNegativeInt, StringConstraints

from logintel.api.config import BundleID
from logintel.api.schemas import UnitInterval

ANALYSIS_ID_PATTERN = r"^[0-9a-f]{32}$"
AnalysisID = Annotated[str, StringConstraints(pattern=ANALYSIS_ID_PATTERN)]
AnalysisStatus = Literal["running", "completed", "failed"]


class AnalysisModel(BaseModel):
    bundle_id: BundleID
    feature_schema_id: BundleID
    threshold: UnitInterval
    score_kind: Literal["anomaly_score"]
    score_calibrated: Literal[False]


class AnalysisDiagnostics(BaseModel):
    physical_lines: NonNegativeInt
    parsed_records: NonNegativeInt
    parse_failures: NonNegativeInt
    failure_categories: dict[str, NonNegativeInt]
    no_block_records: NonNegativeInt
    multi_block_records: NonNegativeInt
    eligible_events: NonNegativeInt
    evidence_associations: NonNegativeInt
    observed_sessions: NonNegativeInt
    scorable_sessions: NonNegativeInt
    unscorable_sessions: NonNegativeInt
    predicted_normal: NonNegativeInt
    predicted_anomalous: NonNegativeInt
    unknown_template_events: NonNegativeInt
    sessions_with_unknown_templates: NonNegativeInt
    anomaly_proportion: UnitInterval | None
    parse_and_aggregate_seconds: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    model_scoring_seconds: Annotated[float, Field(ge=0, allow_inf_nan=False)]


class AnalysisSummary(BaseModel):
    analysis_id: AnalysisID
    status: AnalysisStatus
    display_filename: str
    source_sha256: BundleID | None
    source_bytes: NonNegativeInt | None
    created_at: datetime
    completed_at: datetime | None
    parser_version: str
    normalization_version: str
    model: AnalysisModel
    diagnostics: AnalysisDiagnostics | None
    processing_seconds: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None
    warnings: list[str]
    failure_code: str | None


class AnalysisList(BaseModel):
    items: list[AnalysisSummary]
    next_cursor: int | None


class AnalysisAccepted(BaseModel):
    analysis_id: AnalysisID
    status: Literal["completed"] = "completed"
    status_url: str
