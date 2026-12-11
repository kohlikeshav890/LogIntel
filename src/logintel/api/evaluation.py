"""Project approved benchmark summaries from the verified bundle and report."""

import hashlib
import json
import logging
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, FiniteFloat, NonNegativeInt

from logintel.api.config import MIB, BundleID
from logintel.api.schemas import (
    BinaryClassMapping,
    EvaluationSummary,
    ModelMetadata,
    UnitInterval,
)
from logintel.features.schema import json_identity
from logintel.training.final_evaluate import MANIFEST, RESULTS

logger = logging.getLogger("uvicorn.error.logintel")
_MAX_MANIFEST_BYTES = 256 * 1024


class EvaluationPartition(EvaluationSummary):
    rows: NonNegativeInt
    normals: NonNegativeInt
    anomalies: NonNegativeInt
    prevalence: UnitInterval | None


class DecisionPolicy(BaseModel):
    kind: Literal["score_gte", "always_normal"]
    threshold: FiniteFloat | None


class PatternSubgroups(BaseModel):
    seen: EvaluationPartition
    unseen: EvaluationPartition


class BenchmarkComparison(BaseModel):
    protocol: Literal["chronological_v1", "stratified_v1"]
    model_id: str
    experiment_id: BundleID
    roles: list[str]
    feature_configuration: Literal["A", "B", "C"]
    decision_policy: DecisionPolicy
    validation: EvaluationPartition
    test: EvaluationPartition
    subgroups: PatternSubgroups


class EvaluationReport(BaseModel):
    source: Literal["published_benchmark"] = "published_benchmark"
    evaluation_id: BundleID
    plan_id: BundleID
    protocol: Literal["chronological_v1"]
    bundle_id: BundleID
    experiment_id: BundleID
    feature_schema_id: BundleID
    model_name: str
    model_type: Literal["logistic_regression"]
    feature_configuration: Literal["A"]
    threshold: UnitInterval
    class_mapping: BinaryClassMapping
    decision_rule: Literal["score_gte"]
    score_kind: Literal["anomaly_score"]
    score_orientation: Literal["higher_is_more_anomalous"]
    score_calibrated: Literal[False]
    validation: EvaluationPartition
    test: EvaluationPartition
    limitations: tuple[str, ...]
    comparisons_status: Literal["available", "unavailable", "invalid"]
    comparisons: list[BenchmarkComparison] | None


def _read(path: Path, directory: Path, limit: int) -> bytes:
    if path.resolve() != directory / path.name:
        raise ValueError("Evaluation metadata path differs from the release directory")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Evaluation metadata exceeds the read limit")
    return raw


def _comparisons(directory: Path, metadata: ModelMetadata, identity: dict) -> list[BenchmarkComparison]:
    manifest = json.loads(_read(directory / MANIFEST, directory, _MAX_MANIFEST_BYTES))
    release = {key: manifest[key] for key in ("schema_version", "plan_id", "files")}
    if (release["schema_version"] != 1 or release["plan_id"] != metadata.plan_id
            or manifest["verification_status"] != "verified"
            or json_identity(release) != metadata.final_evaluation_id
            or manifest["evaluation_id"] != metadata.final_evaluation_id):
        raise ValueError("Evaluation release identity differs from the verified bundle")
    entry = release["files"][RESULTS]
    raw = _read(directory / RESULTS, directory, MIB)
    if len(raw) != entry["bytes"] or hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError("Evaluation comparison metadata checksum differs")
    result = json.loads(raw)
    primary_protocol = metadata.evaluation_protocol
    protocols = result["protocols"]
    if (result["plan_id"] != metadata.plan_id or result["primary_protocol"] != primary_protocol
            or result["partition"] != "test" or set(protocols) != {"chronological_v1", "stratified_v1"}
            or any(len(rows) != 4 for rows in protocols.values())):
        raise ValueError("Evaluation comparisons differ from the frozen scope")
    primary, = (row for row in protocols[primary_protocol] if row["experiment_id"] == metadata.experiment_id)
    if any(primary[key] != expected for key, expected in {
        "decision_policy": identity["decision_policy"], "validation": identity["validation"], "test": identity["test"],
        "feature_configuration": metadata.feature_configuration, "model_id": identity["configuration"]["model_id"],
    }.items()):
        raise ValueError("Evaluation comparison differs from the frozen primary metrics")
    return [BenchmarkComparison.model_validate({**row, "protocol": key})
            for key in (primary_protocol, "stratified_v1") for row in protocols[key]]


def build_evaluation(metadata: ModelMetadata, identity: dict, directory: Path | None) -> EvaluationReport:
    comparisons = None
    status = "unavailable"
    if directory is not None:
        try:
            if directory.exists():
                comparisons = _comparisons(directory, metadata, identity)
                status = "available"
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            logger.warning("Optional evaluation comparison metadata failed verification: %s", error)
            status = "invalid"
    return EvaluationReport(
        evaluation_id=metadata.final_evaluation_id, plan_id=metadata.plan_id, protocol=metadata.evaluation_protocol,
        bundle_id=metadata.bundle_id, experiment_id=metadata.experiment_id, feature_schema_id=metadata.feature_schema_id,
        model_name=metadata.model_name, model_type=metadata.model_type, feature_configuration=metadata.feature_configuration,
        threshold=metadata.threshold, class_mapping=metadata.class_mapping, decision_rule=metadata.decision_rule,
        score_kind=metadata.score_kind, score_orientation=metadata.score_orientation,
        score_calibrated=metadata.score_calibrated,
        validation=identity["validation"], test=identity["test"], limitations=metadata.limitations,
        comparisons_status=status, comparisons=comparisons,
    )
