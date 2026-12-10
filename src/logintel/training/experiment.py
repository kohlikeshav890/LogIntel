"""Run isolated candidates and publish checksummed local experiment records."""

import hashlib
import json
import platform
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import joblib
import numpy as np
import scipy
import sklearn
import threadpoolctl

from logintel import __version__
from logintel.features.schema import FeatureSchema, json_identity, load_schema
from logintel.features.splitting import PROTOCOL_VERSIONS
from logintel.ingestion.dataset import DatasetError
from logintel.ingestion.sessionize import peak_process_memory
from logintel.training.baselines import AlwaysNormal, StatisticalRarity
from logintel.training.data import TrainingData
from logintel.training.estimators import RANDOM_SEED, AnomalyEstimator, LogisticAnomaly
from logintel.training.metrics import METRIC_POLICY, decision_metrics, evaluate
from logintel.training.thresholds import THRESHOLD_POLICY, decisions, select_threshold

EXPERIMENT_VERSION = 1
REPORT_NAME = "experiment.json"
SCHEMA_NAME = "feature_schema.json"
MODEL_NAME = "model.joblib"
SCORES_NAME = "validation_scores.npy"
ROWS_NAME = "validation_rows.txt"
TARGETS_NAME = "validation_targets.npy"
FILES = (SCHEMA_NAME, MODEL_NAME, SCORES_NAME, ROWS_NAME, TARGETS_NAME)
MODEL_IDS = ("dummy_normal", "statistical_rarity", "logistic_unweighted", "logistic_balanced")


def candidate_directory(output: Path, protocol: str, configuration: str, model_id: str) -> Path:
    return output / PROTOCOL_VERSIONS[protocol] / f"feature_set_{configuration.lower()}" / model_id


def require_new_candidate(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Candidate output exists: {path}. Use --inspect or choose a fresh output root.")


def new_estimator(model_id: str, configuration: str) -> AnomalyEstimator:
    if model_id == "dummy_normal":
        return AlwaysNormal()
    if model_id == "statistical_rarity":
        if configuration != "A":
            raise ValueError("Statistical rarity is defined on Feature Set A")
        return StatisticalRarity()
    if model_id in ("logistic_unweighted", "logistic_balanced"):
        return LogisticAnomaly("balanced" if model_id == "logistic_balanced" else None)
    raise ValueError(f"Unsupported model: {model_id}")


def configuration_document(schema: FeatureSchema, model_id: str, model: AnomalyEstimator) -> dict:
    parameters, preprocessing = model.parameters()
    return {
        "configuration_version": EXPERIMENT_VERSION,
        "evaluation_protocol": PROTOCOL_VERSIONS[schema.protocol],
        "feature_configuration": schema.configuration,
        "model_id": model_id,
        "estimator_parameters": parameters,
        "preprocessing_parameters": preprocessing,
        "random_seed": RANDOM_SEED if isinstance(model, LogisticAnomaly) else None,
        "fit_policy": {"partition": "train", "rows": "normal_only" if isinstance(model, StatisticalRarity)
                       else "no_learned_parameters" if isinstance(model, AlwaysNormal) else "all",
                       "resampling": False},
        "score_kind": model.score_kind,
        "score_orientation": "higher_is_more_anomalous",
        "threshold_policy": {"decision": "always_normal", "threshold": None} if isinstance(model, AlwaysNormal)
        else THRESHOLD_POLICY,
        "metric_policy": METRIC_POLICY,
    }


def _write_json(path: Path, content: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(content, stream, indent=2, allow_nan=False)
        stream.write("\n")


def _file_entry(path: Path) -> dict:
    if path.is_symlink():
        raise DatasetError(f"Candidate file cannot be a link: {path}")
    with path.open("rb") as stream:
        return {"sha256": hashlib.file_digest(stream, "sha256").hexdigest(), "size_bytes": path.stat().st_size}


def inspect_candidate(directory: Path) -> dict:
    """Validate checksums and metadata without deserializing Python objects."""
    report = json.loads((directory / REPORT_NAME).read_text(encoding="utf-8"))
    configuration, provenance = report["configuration"], report["provenance"]
    if (report["experiment_version"] != EXPERIMENT_VERSION or report["verification_status"] != "verified"
            or configuration["configuration_version"] != EXPERIMENT_VERSION
            or report["configuration_id"] != json_identity(configuration)
            or report["experiment_id"] != json_identity({"configuration_id": report["configuration_id"],
                                                         "provenance": provenance})):
        raise DatasetError(f"Incompatible candidate identity or status: {directory}")
    if set(report["files"]) != set(FILES):
        raise DatasetError(f"Missing or unexpected candidate files in {directory}")
    for name in FILES:
        if _file_entry(directory / name) != report["files"][name]:
            raise DatasetError(f"Candidate checksum or size differs: {directory / name}")
    schema = load_schema(directory / SCHEMA_NAME, split_id=provenance["split_id"])
    if (schema.document()["schema_id"] != provenance["feature_schema_id"]
            or PROTOCOL_VERSIONS[schema.protocol] != configuration["evaluation_protocol"]
            or schema.configuration != configuration["feature_configuration"]):
        raise DatasetError(f"Candidate schema is incompatible: {directory}")
    return report


def load_trusted_model(directory: Path, expected_schema: FeatureSchema) -> AnomalyEstimator:
    """Load a trusted, locally generated candidate after checking its expected schema."""
    report = inspect_candidate(directory)
    if report["provenance"]["feature_schema_id"] != expected_schema.document()["schema_id"]:
        raise DatasetError("Candidate model does not use the expected feature schema")
    model = joblib.load(directory / MODEL_NAME)
    if not isinstance(model, AnomalyEstimator) or model.feature_dimension != expected_schema.dimension:
        raise DatasetError("Candidate model is incompatible with its feature schema")
    return model


def _runtime() -> dict:
    return {
        "logintel": __version__, "python": platform.python_version(), "numpy": np.__version__,
        "scipy": scipy.__version__, "scikit_learn": sklearn.__version__, "joblib": joblib.__version__,
        "threadpoolctl": threadpoolctl.__version__, "system": platform.system(), "machine": platform.machine(),
    }


def run_candidate(data: TrainingData, output: Path, model_id: str) -> dict:
    """Fit once on train and choose the candidate's decision rule on validation."""
    schema = data.schema
    destination = candidate_directory(output, schema.protocol, schema.configuration, model_id)
    require_new_candidate(destination)
    started = time.perf_counter()
    timestamp = datetime.now(UTC).isoformat()
    model = new_estimator(model_id, schema.configuration)
    configuration = configuration_document(schema, model_id, model)
    configuration_id = json_identity(configuration)
    document = schema.document()
    provenance = {"split_id": schema.split_id, "membership_sha256": data.membership_sha256,
                  "feature_artifact_id": data.feature_artifact_id, "feature_schema_id": document["schema_id"],
                  "source_identity": data.source_identity}
    experiment_id = json_identity({"configuration_id": configuration_id, "provenance": provenance})

    with threadpoolctl.threadpool_limits(limits=1):
        threadpools = [{key: pool[key] for key in ("user_api", "internal_api", "num_threads", "version")}
                       for pool in threadpoolctl.threadpool_info()]
        start = time.perf_counter()
        model.fit(data.train.X, data.train.y)
        fit_seconds = time.perf_counter() - start
        start = time.perf_counter()
        validation_scores = model.score_anomaly(data.validation.X)
        validation_seconds = time.perf_counter() - start
        threshold = None if isinstance(model, AlwaysNormal) else select_threshold(data.validation.y, validation_scores)
        start = time.perf_counter()
        train_scores = model.score_anomaly(data.train.X)
        train_seconds = time.perf_counter() - start

        training = evaluate(data.train.y, train_scores, threshold)
        validation = evaluate(data.validation.y, validation_scores, threshold)
        del train_scores
        fit_usage = {"normal_rows": 0, "anomaly_rows": 0, "status": "no_learned_parameters"}
        diagnostics = {}
        if isinstance(model, LogisticAnomaly):
            fit_usage = {"normal_rows": training["normals"], "anomaly_rows": training["anomalies"], "status": "converged"}
            diagnostics = {"iterations": model.iterations, "class_weights": model.class_weights,
                           "default_threshold": model.default_threshold,
                           "validation_default": decision_metrics(data.validation.y, validation_scores, model.default_threshold)}
        elif isinstance(model, StatisticalRarity):
            fit_usage = {"normal_rows": model.normal_count, "anomaly_rows": 0, "status": "fitted"}
            unseen_score = -np.log(1.0 / (model.normal_count + 1))
            seen = int(np.count_nonzero(validation_scores < unseen_score))
            diagnostics = {"distinct_normal_patterns": len(model.pattern_counts), "validation_seen_rows": seen,
                           "validation_unseen_rows": validation["rows"] - seen,
                           "validation_seen_fraction": seen / validation["rows"]}

        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".experiment-stage-") as temporary:
            stage = Path(temporary)
            _write_json(stage / SCHEMA_NAME, document)
            joblib.dump(model, stage / MODEL_NAME, compress=3)
            np.save(stage / SCORES_NAME, validation_scores, allow_pickle=False)
            np.save(stage / TARGETS_NAME, data.validation.y, allow_pickle=False)
            (stage / ROWS_NAME).write_text("\n".join(data.validation.row_ids) + "\n", encoding="ascii", newline="\n")
            # This stage contains a model just generated by this process.
            restored = joblib.load(stage / MODEL_NAME)
            saved_scores = np.load(stage / SCORES_NAME, allow_pickle=False)
            reloaded_scores = restored.score_anomaly(data.validation.X)
            if (not np.array_equal(validation_scores, saved_scores) or not np.array_equal(saved_scores, reloaded_scores)
                    or not np.array_equal(decisions(saved_scores, threshold), decisions(reloaded_scores, threshold))):
                raise DatasetError("Candidate reload differs from the original validation scores or decisions")
            files = {name: _file_entry(stage / name) for name in FILES}
            report = {
                "experiment_version": EXPERIMENT_VERSION, "verification_status": "verified",
                "experiment_id": experiment_id, "configuration_id": configuration_id, "execution_id": uuid4().hex,
                "started_at_utc": timestamp, "configuration": configuration, "provenance": provenance,
                "runtime": _runtime(), "files": files, "fit_usage": fit_usage, "diagnostics": diagnostics,
                "decision_threshold": threshold, "threshold_selected_on": None if isinstance(model, AlwaysNormal) else "validation",
                "train": training, "validation": validation,
                "execution": {"fit_seconds": fit_seconds, "train_scoring_seconds": train_seconds,
                              "validation_scoring_seconds": validation_seconds,
                              "validation_rows_per_second": validation["rows"] / validation_seconds,
                              "numerical_thread_limit": 1, "observed_threadpools": threadpools,
                              "process_peak_memory": peak_process_memory(),
                              "elapsed_through_reload_seconds": time.perf_counter() - started},
                "verification": {"validation_rows_sha256": files[ROWS_NAME]["sha256"],
                                 "exact_reload_score_and_decision_parity": True},
            }
            _write_json(stage / REPORT_NAME, report)
            inspect_candidate(stage)
            require_new_candidate(destination)
            stage.rename(destination)
    return {**report, "directory": str(destination),
            "artifact_bytes": sum((destination / name).stat().st_size for name in (*FILES, REPORT_NAME))}
