"""Export and inspect the trusted, frozen primary LogIntel model bundle."""

import argparse
import shutil
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, perf_counter_ns

import numpy as np
from scipy.sparse import load_npz
from threadpoolctl import threadpool_limits

from logintel.features import matrix
from logintel.features.schema import TARGET_LABELS, json_identity, load_schema
from logintel.ingestion.dataset import DATASET_FOLDER, DatasetError, data_root
from logintel.model_bundle import (
    BUNDLE_MANIFEST,
    LINEAR_FILE,
    MODEL_FILE,
    SCHEMA_FILE,
    linear_parameters,
    load_model_bundle,
    runtime_versions,
    verify_logit_reconstruction,
)
from logintel.training.experiment import load_trusted_model, require_new_candidate
from logintel.training.final_evaluate import (
    ERRORS,
    _verified_file,
    file_inventory,
    frozen_comparisons,
    inspect_evaluation,
    staged_directory,
    verify_gate,
    write_json,
)
from logintel.training.final_plan import _implementation
from logintel.training.selection import file_sha256
from logintel.training.thresholds import decisions


def _verify_partition(bundle, directory: Path, feature: dict, partition: str, arrays: Path) -> tuple[dict, object]:
    entries = feature["partitions"][partition]
    X = load_npz(_verified_file(directory, entries["matrix"]))
    targets_path = _verified_file(directory, entries["target"])
    targets = np.load(targets_path, allow_pickle=False)
    matrix.validate_matrix(X, bundle.schema, targets.size)
    if (matrix.matrix_identity(X) != entries["matrix"]["content_sha256"]
            or matrix.binary_identity(targets, X.shape[0]) != entries["target"]["content_sha256"]):
        raise DatasetError(f"Frozen {partition} matrix or targets differ")
    expected = np.load(arrays / f"{partition}_scores.npy" if partition == "validation" else arrays / "scores.npy",
                       allow_pickle=False)
    scores = bundle._model.score_anomaly(X)
    predicted = decisions(scores, bundle.threshold)
    if not np.array_equal(scores, expected):
        raise DatasetError(f"Bundle {partition} score parity failed")
    if partition == "test" and not np.array_equal(predicted, np.load(arrays / "predictions.npy", allow_pickle=False)):
        raise DatasetError("Bundle held-out decision parity failed")
    indexes = {0, scores.size - 1, int(np.argmin(scores)), int(np.argmax(scores)),
               int(np.argmin(np.abs(scores - bundle.threshold)))}
    for index in sorted(indexes):
        if bundle._model.score_anomaly(X[index:index + 1])[0] != scores[index]:
            raise DatasetError(f"Single-row and batch scoring differ on {partition} row {index}")
    logit_error = verify_logit_reconstruction(bundle._model, X)
    stats = {"rows": scores.size, "score_parity": True, "decision_parity": True, "single_rows_checked": len(indexes),
             "max_logit_reconstruction_error": logit_error, "decision_sha256": matrix.binary_identity(predicted, scores.size)}
    return stats, X[0:1]


def _latency(bundle, row) -> dict:
    warmup, repetitions = 20, 250
    for _ in range(warmup):
        bundle._model.score_anomaly(row)
    microseconds = []
    for _ in range(repetitions):
        start = perf_counter_ns()
        bundle._model.score_anomaly(row)
        microseconds.append((perf_counter_ns() - start) / 1000)
    return {"scope": "One prepared CSR row through model score, including scaler. One BLAS/OpenMP thread.",
            "warmup": warmup, "repetitions": repetitions, "median_us": statistics.median(microseconds),
            "p95_us": float(np.percentile(microseconds, 95))}


def export_primary(root: Path, plan_directory: Path, expected_id: str, evaluation: Path,
                   destination: Path, *, authorized: bool) -> dict:
    require_new_candidate(destination)
    started = perf_counter()
    plan, revision = verify_gate(root, plan_directory, expected_id, authorized=authorized)
    report, results = inspect_evaluation(evaluation, expected_id)
    for protocol, protocol_plan in plan["protocols"].items():
        approved = list(frozen_comparisons(protocol_plan))
        records = results["protocols"][protocol]
        if len(records) != len(approved):
            raise DatasetError("The final evaluation candidate inventory differs from the plan")
        for (candidate, roles), row in zip(approved, records, strict=True):
            if row["roles"] != roles or any(candidate[key] != row[key] for key in (
                "experiment_id", "model_id", "feature_configuration", "decision_policy", "validation"
            )):
                raise DatasetError("The final evaluation report differs from the frozen comparisons")
    protocol = plan["primary_protocol"]
    group = plan["protocols"][protocol]
    principal, = (candidate for candidate, roles in frozen_comparisons(group) if "principal_detector" in roles)
    if protocol != "chronological_v1" or (principal["model_id"], principal["feature_configuration"]) != ("logistic_balanced", "A"):
        raise DatasetError("The final plan lacks the approved primary Logistic Regression A candidate")
    feature = group["feature_sets"]["A"]
    source = root / principal["directory"]
    schema = load_schema(source / SCHEMA_FILE, protocol="chronological", split_id=group["split_id"])
    model = load_trusted_model(source, schema)
    if file_sha256(source / MODEL_FILE) != principal["model_sha256"]:
        raise DatasetError("The primary fitted model differs from its frozen checksum")
    test_result, = (row["test"] for row in results["protocols"][protocol] if row["experiment_id"] == principal["experiment_id"])
    test_refs = feature["partitions"]["test"]
    for name, role in (("targets.npy", "target"), ("rows.txt", "rows"), ("pattern_seen.npy", "pattern_seen")):
        if file_sha256(evaluation / protocol / name) != test_refs[role]["file_sha256"]:
            raise DatasetError("Evaluation sidecars differ from the frozen primary test partition")
    with staged_directory(destination) as stage:
        shutil.copyfile(source / MODEL_FILE, stage / MODEL_FILE)
        shutil.copyfile(source / SCHEMA_FILE, stage / SCHEMA_FILE)
        write_json(stage / LINEAR_FILE, linear_parameters(model, schema))
        identity = {key: principal[key] for key in ("provenance", "decision_policy", "configuration", "configuration_id",
                                                   "experiment_id", "execution_id", "model_sha256", "report_sha256", "validation")}
        identity.update(schema_version=1, name="logintel_primary_v1", plan_id=expected_id,
                        evaluation_id=report["evaluation_id"], test=test_result, git_head=revision, implementation=_implementation(),
                        frozen_implementation=plan["implementation"], class_mapping=dict(TARGET_LABELS),
                        score_kind="uncalibrated_classifier_probability", score_orientation=plan["score_orientation"],
                        runtime=runtime_versions(), limitations=plan["limitations"][:4], files=file_inventory(stage))
        metadata = {"bundle_id": json_identity(identity), "identity": identity, "verification_status": "verified"}
        write_json(stage / BUNDLE_MANIFEST, metadata)
        bundle = load_model_bundle(stage, expected_id=metadata["bundle_id"])
        directory = root / DATASET_FOLDER / "features" / protocol
        with threadpool_limits(limits=1):
            val, row = _verify_partition(bundle, directory, feature, "validation", source)
            test, _ = _verify_partition(bundle, directory, feature, "test", evaluation / protocol / principal["experiment_id"])
            latency = _latency(bundle, row)
        if val["decision_sha256"] != principal["validation_decision_sha256"]:
            raise DatasetError("Bundle validation decision digest differs from the frozen plan")
        metadata["verification"] = {"validation": val, "test": test, "model_latency": latency,
                                    "verified_at_utc": datetime.now(UTC).isoformat(), "elapsed_seconds": perf_counter() - started}
        write_json(stage / BUNDLE_MANIFEST, metadata)
    return metadata


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--plan", type=Path, help="Frozen plan directory")
    parser.add_argument("--evaluation", type=Path)
    parser.add_argument("--expected-plan-id")
    parser.add_argument("--expected-bundle-id")
    parser.add_argument("--authorize-final-test", action="store_true", help="Authorize approved test parity verification")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--inspect", type=Path, help="Verify and load a trusted local bundle")
    args = parser.parse_args(argv)
    try:
        if args.inspect:
            if not args.expected_bundle_id:
                parser.error("--inspect requires --expected-bundle-id")
            bundle = load_model_bundle(args.inspect, expected_id=args.expected_bundle_id)
            print(f"Verified primary bundle {bundle.bundle_id}")
        else:
            if not args.expected_plan_id or not args.evaluation:
                parser.error("--output requires --expected-plan-id and --evaluation")
            root = data_root(args.data_dir)
            plan = args.plan or root / DATASET_FOLDER / "evaluations/task-3.3a"
            result = export_primary(root, plan, args.expected_plan_id, args.evaluation, args.output,
                                    authorized=args.authorize_final_test)
            print(f"Verified primary bundle {result['bundle_id']}")
    except ERRORS as error:
        print(f"Bundle verification error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
