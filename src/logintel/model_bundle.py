"""Load a trusted primary model bundle and score schema-bound HDFS aggregates."""

import json
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib.metadata import version
from numbers import Integral
from pathlib import Path

import joblib
import numpy as np

from logintel.features.extraction import FeatureInput, transform_sessions
from logintel.features.schema import (
    TARGET_LABELS,
    FeatureSchema,
    json_identity,
    load_schema,
)
from logintel.ingestion.dataset import BLOCK_ID, DatasetError
from logintel.ingestion.parser import PARSER_VERSION
from logintel.ingestion.sessions import SessionAggregate
from logintel.ingestion.templates import NORMALIZATION_VERSION
from logintel.training.estimators import LogisticAnomaly
from logintel.training.final_evaluate import threshold_for, verify_files

BUNDLE_MANIFEST = "model_bundle.json"
MODEL_FILE = "model.joblib"
SCHEMA_FILE = "feature_schema.json"
LINEAR_FILE = "linear_parameters.json"
RUNTIME_PACKAGES = ("numpy", "scipy", "scikit-learn", "joblib", "threadpoolctl")


def runtime_versions() -> dict:
    return {"python": sys.version.split()[0], **{name: version(name) for name in RUNTIME_PACKAGES}}


def linear_parameters(model: LogisticAnomaly, schema: FeatureSchema) -> dict:
    scaler = model.pipeline["scale"]
    classifier = model.pipeline["classifier"]
    if (model.feature_dimension != schema.dimension or scaler.n_features_in_ != schema.dimension
            or classifier.n_features_in_ != schema.dimension or scaler.with_mean or not scaler.with_std
            or classifier.classes_.tolist() != [0, 1] or classifier.coef_.shape != (1, schema.dimension)
            or classifier.intercept_.shape != (1,) or scaler.scale_.shape != (schema.dimension,)
            or not np.all(np.isfinite(scaler.scale_) & (scaler.scale_ > 0))
            or not np.isfinite(classifier.coef_).all() or not np.isfinite(classifier.intercept_).all()):
        raise DatasetError("Fitted scaler, class order or coefficients are incompatible with the primary schema")
    return {"schema_id": schema.document()["schema_id"], "positive_class": 1,
            "scaler": {"with_mean": False, "with_std": True, "scale": scaler.scale_.tolist()},
            "coefficients": classifier.coef_[0].tolist(), "intercept": float(classifier.intercept_[0]),
            "input_dtype": "float32", "transformed_dtype": "float32",
            "transform": "Use fitted StandardScaler.transform on the shared ordered CSR row before multiplying coefficients."}


def verify_logit_reconstruction(model: LogisticAnomaly, X) -> float:
    """Compare the fitted decision function to a signed sum over actual transformed values."""
    pipeline = model.pipeline
    classifier = pipeline["classifier"]
    transformed = pipeline["scale"].transform(X)
    if transformed.dtype != np.float32:
        raise DatasetError("Expected float32 output from fitted sparse preprocessing")
    reconstructed = np.asarray(transformed.multiply(classifier.coef_[0]).sum(axis=1)).ravel() + classifier.intercept_[0]
    original = pipeline.decision_function(X)
    if not np.allclose(original, reconstructed, rtol=1e-12, atol=1e-12):
        raise DatasetError("Signed logit contributions differ from the fitted pipeline")
    return float(np.max(np.abs(original - reconstructed), initial=0.0))


@dataclass(frozen=True, slots=True)
class Prediction:
    block_id: str
    anomaly_score: float
    is_anomaly: bool
    bundle_id: str
    feature_schema_id: str


@dataclass(frozen=True, slots=True)
class ModelBundle:
    bundle_id: str
    schema: FeatureSchema
    threshold: float
    _model: LogisticAnomaly
    identity: dict = field(default_factory=dict, repr=False, compare=False, kw_only=True)

    def predict(self, session: SessionAggregate, *, parser_version: str = PARSER_VERSION,
                normalization_version: str = NORMALIZATION_VERSION) -> Prediction:
        return self.predict_batch((session,), parser_version=parser_version,
                                  normalization_version=normalization_version)[0]

    def predict_batch(self, sessions: Iterable[SessionAggregate], *, parser_version: str = PARSER_VERSION,
                      normalization_version: str = NORMALIZATION_VERSION) -> list[Prediction]:
        schema = self.schema.document()
        if parser_version != schema["parser_version"] or normalization_version != schema["normalization_version"]:
            raise ValueError("Session parser or normalization version differs from the bundle")
        sessions = tuple(sessions)
        if not sessions:
            return []
        for session in sessions:
            if (not isinstance(session, SessionAggregate) or not isinstance(session.block_id, str)
                    or not BLOCK_ID.fullmatch(session.block_id)
                    or type(session.first_line) is not int or type(session.last_line) is not int
                    or not 1 <= session.first_line <= session.last_line
                    or not isinstance(session.event_count, Integral)
                    or session.event_count > session.last_line - session.first_line + 1):
                raise ValueError("Malformed HDFS session aggregate or source-line bounds")
        X = transform_sessions((FeatureInput.from_aggregate(session) for session in sessions), self.schema)
        scores = self._model.score_anomaly(X)
        return [Prediction(session.block_id, float(score), bool(score >= self.threshold), self.bundle_id, schema["schema_id"])
                for session, score in zip(sessions, scores, strict=True)]


def load_model_bundle(directory: Path, *, expected_id: str) -> ModelBundle:
    """Load an explicitly trusted local, ID-pinned bundle using only its own files."""
    metadata = json.loads((directory / BUNDLE_MANIFEST).read_bytes())
    identity = metadata["identity"]
    if (identity["schema_version"] != 1 or metadata["bundle_id"] != expected_id
            or json_identity(identity) != expected_id or metadata["verification_status"] != "verified"
            or set(identity["files"]) != {MODEL_FILE, SCHEMA_FILE, LINEAR_FILE}):
        raise DatasetError("Primary bundle identity or verification status differs")
    if identity["runtime"] != runtime_versions():
        raise DatasetError("Bundle requires its recorded Python and numerical dependency versions")
    verify_files(directory, identity["files"], BUNDLE_MANIFEST)
    schema = load_schema(directory / SCHEMA_FILE, protocol="chronological", split_id=identity["provenance"]["split_id"])
    if (schema.configuration != "A" or schema.document()["schema_id"] != identity["provenance"]["feature_schema_id"]
            or identity["class_mapping"] != dict(TARGET_LABELS)):
        raise DatasetError("Bundle feature schema or class mapping differs")
    threshold = threshold_for(identity["decision_policy"])
    if threshold is None or not 0.0 <= threshold <= 1.0:
        raise DatasetError("Primary bundle requires its frozen numerical probability threshold")
    model = joblib.load(directory / MODEL_FILE)
    if not isinstance(model, LogisticAnomaly) or model.parameters() != (
        identity["configuration"]["estimator_parameters"], identity["configuration"]["preprocessing_parameters"]
    ):
        raise DatasetError("Bundled estimator configuration differs")
    if linear_parameters(model, schema) != json.loads((directory / LINEAR_FILE).read_bytes()):
        raise DatasetError("Bundled linear parameters differ from fitted state")
    return ModelBundle(expected_id, schema, threshold, model, identity=identity)
