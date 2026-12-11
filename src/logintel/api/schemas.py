"""Public HTTP response schemas."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt

from logintel.api.config import BundleID, NonEmptyString

UnitInterval = Annotated[float, Field(ge=0.0, le=1.0)]


class HealthResponse(BaseModel):
    status: Literal["ready"] = "ready"
    app_version: str
    model_ready: Literal[True] = True
    bundle_id: BundleID


class EvaluationSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    rows: PositiveInt
    average_precision: UnitInterval | None
    roc_auc: UnitInterval | None
    precision: UnitInterval
    recall: UnitInterval | None
    f1: UnitInterval
    false_positive_rate: UnitInterval | None
    tp: NonNegativeInt
    tn: NonNegativeInt
    fp: NonNegativeInt
    fn: NonNegativeInt


class BinaryClassMapping(BaseModel):
    model_config = ConfigDict(frozen=True)

    # These names match the labels recorded in the verified feature schema.
    Normal: Literal[0]
    Anomaly: Literal[1]


class ModelMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    model_name: NonEmptyString
    model_type: Literal["logistic_regression"]
    model_version: BundleID
    bundle_id: BundleID
    experiment_id: BundleID
    feature_schema_id: BundleID
    feature_schema_version: PositiveInt
    evaluation_protocol: Literal["chronological_v1"]
    feature_configuration: Literal["A"]
    feature_dimension: PositiveInt
    known_vocabulary_size: PositiveInt
    parser_version: NonEmptyString
    normalization_version: NonEmptyString
    threshold: UnitInterval
    decision_rule: Annotated[Literal["score_gte"], Field(description="Anomalous when score >= threshold.")]
    class_mapping: BinaryClassMapping
    score_kind: Literal["anomaly_score"]
    score_orientation: Literal["higher_is_more_anomalous"]
    score_calibrated: Literal[False]
    plan_id: BundleID
    final_evaluation_id: BundleID
    validation: EvaluationSummary
    test: EvaluationSummary
    limitations: Annotated[tuple[NonEmptyString, ...], Field(min_length=1)]


class FieldError(BaseModel):
    location: tuple[str | int, ...]
    code: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: tuple[FieldError, ...] = ()


class ErrorResponse(BaseModel):
    error: ErrorBody
