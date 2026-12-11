"""Run the authorized frozen comparisons and inspect their held-out artifacts."""

import argparse
import csv
import json
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib.metadata import version
from itertools import pairwise
from pathlib import Path
from time import perf_counter
from zipfile import BadZipFile

import numpy as np
from scipy.sparse import load_npz
from threadpoolctl import threadpool_limits

from logintel.features import matrix
from logintel.features.schema import TARGET_LABELS, json_identity, load_schema
from logintel.features.split_cli import MEMBERSHIP_FILE
from logintel.ingestion.dataset import DATASET_FOLDER, DatasetError, data_root
from logintel.ingestion.session_store import connect_store
from logintel.training.comparison import _distribution, subgroup_metrics
from logintel.training.experiment import (
    EXPERIMENT_ERRORS,
    load_trusted_model,
    require_new_candidate,
)
from logintel.training.final_plan import _implementation, inspect_plan
from logintel.training.metrics import evaluate
from logintel.training.selection import _pinned_json, audited_inventory, file_sha256
from logintel.training.thresholds import decisions

APPROVED_PLAN_ID = "6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a"
CHECKPOINT = "f3f9ddf2e51826422939863a1473eaf5bb94c5f9"
MANIFEST = "final_evaluation.json"
RESULTS = "test_results.json"
SUMMARY = "final_evaluation.md"
CHANGES = ("average_precision", "f1", "precision", "recall", "false_positive_rate")
ERRORS = (*EXPERIMENT_ERRORS, sqlite3.Error, subprocess.CalledProcessError, BadZipFile, OverflowError)


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")


@contextmanager
def staged_directory(destination: Path):
    require_new_candidate(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".final-stage-") as temporary:
        stage = Path(temporary)
        yield stage
        require_new_candidate(destination)
        stage.rename(destination)


def file_inventory(directory: Path) -> dict:
    return {path.relative_to(directory).as_posix(): {"sha256": file_sha256(path), "bytes": path.stat().st_size}
            for path in sorted(directory.rglob("*")) if path.is_file()}


def verify_files(directory: Path, entries: dict, manifest_name: str) -> None:
    actual = {path.relative_to(directory).as_posix() for path in directory.rglob("*") if path.is_file()}
    if actual != {*entries, manifest_name}:
        raise DatasetError("Artifact file inventory differs")
    for name, expected in entries.items():
        path = directory / name
        if (path.resolve() != directory.resolve() / name or path.stat().st_size != expected["bytes"]
                or file_sha256(path) != expected["sha256"]):
            raise DatasetError(f"Artifact checksum or path differs: {name}")


def _checkpoint() -> str:
    repository = Path(__file__).resolve().parents[3]
    git = ["git", "-C", str(repository)]
    if subprocess.run([*git, "merge-base", "--is-ancestor", CHECKPOINT, "HEAD"], check=False).returncode:
        raise DatasetError("The committed Task 3.3A checkpoint is required before test evaluation")
    return subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()


def verify_gate(root: Path, plan_dir: Path, expected_id: str, *, authorized: bool) -> tuple[dict, str]:
    if not authorized or expected_id != APPROVED_PLAN_ID:
        raise DatasetError("Explicit authorization and the approved frozen plan ID are required")
    revision = _checkpoint()
    return inspect_plan(root, plan_dir, expected_id), revision


def frozen_comparisons(group: dict):
    candidates = {item["experiment_id"]: item for item in group["candidates_in_rank_order"]}
    for item in group["test_comparisons"]:
        yield candidates[item["experiment_id"]], item["roles"]


def threshold_for(policy: dict) -> float | None:
    value = policy["threshold"]
    if policy["kind"] == "always_normal" and value is None:
        return None
    if policy["kind"] != "score_gte" or type(value) is not float or not np.isfinite(value):
        raise DatasetError("Invalid frozen decision policy")
    return value


def _test_rows(root: Path, protocol: str, group: dict, originals: dict, connection: sqlite3.Connection):
    relative = f"{DATASET_FOLDER}/splits/{protocol}"
    directory = root / relative
    split = _pinned_json(directory / "split_manifest.json", originals[f"{relative}/split_manifest.json"])
    membership = directory / MEMBERSHIP_FILE
    if (split["split_id"] != group["split_id"] or split["membership_sha256"] != group["membership_sha256"]
            or file_sha256(membership) != group["membership_sha256"]):
        raise DatasetError(f"Frozen test membership differs for {protocol}")
    with membership.open(encoding="ascii", newline="") as stream:
        blocks = [row["block_id"] for row in csv.DictReader(stream) if row["partition"] == "test"]
    stats = split["statistics"]["partitions"]["test"]
    if len(blocks) != stats["sessions"] or any(a >= b for a, b in pairwise(blocks)):
        raise DatasetError(f"Invalid ordered unique test membership for {protocol}")
    targets = np.empty(len(blocks), dtype=np.uint8)
    for start in range(0, len(blocks), 512):
        chunk = blocks[start:start + 512]
        bindings = ",".join("?" for _ in chunk)
        rows = list(connection.execute(f"SELECT block_id, label FROM labels WHERE block_id IN ({bindings}) ORDER BY block_id",
                                       chunk))
        if [row["block_id"] for row in rows] != chunk:
            raise DatasetError(f"Source labels are missing from {protocol} test membership")
        targets[start:start + len(chunk)] = [TARGET_LABELS[row["label"]] for row in rows]
    positives = int(targets.sum())
    if stats["classes"] != {"Normal": len(blocks) - positives, "Anomaly": positives}:
        raise DatasetError(f"Source test class counts differ for {protocol}")
    flags_seen = split["statistics"]["pattern_overlap"]["test"]["seen_sessions"]
    return ("\n".join(blocks) + "\n").encode("ascii"), targets, flags_seen


def _verified_file(directory: Path, entry: dict) -> Path:
    path = directory / entry["path"]
    if (path.resolve() != directory.resolve() / entry["path"] or not path.resolve().is_relative_to(directory.resolve())
            or path.stat().st_size != entry["size_bytes"] or file_sha256(path) != entry["file_sha256"]):
        raise DatasetError(f"Frozen feature file differs: {path}")
    return path


def _test_matrix(directory: Path, feature: dict, protocol: str, split_id: str,
                 row_bytes: bytes, source_targets: np.ndarray, seen_count: int, shared: tuple | None):
    schema = load_schema(_verified_file(directory, feature["schema"]), protocol=protocol.removesuffix("_v1"), split_id=split_id)
    if schema.document()["schema_id"] != feature["feature_schema_id"] or schema.dimension != feature["feature_dimension"]:
        raise DatasetError("Frozen test schema identity or dimensions differ")
    entries = feature["partitions"]["test"]
    if shared is None:
        if _verified_file(directory, entries["rows"]).read_bytes() != row_bytes:
            raise DatasetError("Test feature rows differ from approved membership")
        targets = np.load(_verified_file(directory, entries["target"]), allow_pickle=False)
        flags = np.load(_verified_file(directory, entries["pattern_seen"]), allow_pickle=False)
        size = source_targets.size
        if (matrix.binary_identity(targets, size) != entries["target"]["content_sha256"]
                or not np.array_equal(targets, source_targets)):
            raise DatasetError("Test targets differ from approved source labels or row order")
        if matrix.binary_identity(flags, size) != entries["pattern_seen"]["content_sha256"] or int(flags.sum()) != seen_count:
            raise DatasetError("Test recurrence flags differ from the audited row-aligned sidecar")
    else:
        targets, flags, shared_entries = shared
        if any(entries[role] != shared_entries[role] for role in ("rows", "target", "pattern_seen")):
            raise DatasetError("Test feature sets disagree on row-aligned sidecars")
    X = load_npz(_verified_file(directory, entries["matrix"]))
    matrix.validate_matrix(X, schema, targets.size)
    if matrix.matrix_identity(X) != entries["matrix"]["content_sha256"]:
        raise DatasetError("Test feature matrix content differs")
    return schema, X, (targets, flags, entries)


def _changes(validation: dict, test: dict) -> dict:
    return {key: test[key] - validation[key] if test[key] is not None and validation[key] is not None else None
            for key in CHANGES}


def _primary_diagnostics(schema, X, targets, scores, predictions, flags) -> dict:
    unknown = X[:, schema.vocabulary.unknown_index]
    events = int(X[:, :schema.vocabulary.unknown_index + 1].sum(dtype=np.float64))
    return {
        "score_distribution": _distribution(targets, scores),
        "errors_by_recurrence": {
            name: {"fp": int(np.count_nonzero((flags == flag) & (targets == 0) & (predictions == 1))),
                   "fn": int(np.count_nonzero((flags == flag) & (targets == 1) & (predictions == 0)))}
            for name, flag in (("seen", 1), ("unseen", 0))
        },
        "unknown_template_coverage": {"sessions": unknown.nnz, "events": int(unknown.sum(dtype=np.float64)),
                                      "total_events": events},
    }


def _run_protocol(stage: Path, root: Path, protocol: str, group: dict, originals: dict, connection):
    row_bytes, source_targets, seen_count = _test_rows(root, protocol, group, originals, connection)
    directory = root / DATASET_FOLDER / "features" / protocol
    output = stage / protocol
    output.mkdir()
    (output / "rows.txt").write_bytes(row_bytes)
    approved = list(frozen_comparisons(group))
    shared = None
    results, seconds = {}, {}
    for config in dict.fromkeys(candidate["feature_configuration"] for candidate, _ in approved):
        schema, X, shared = _test_matrix(directory, group["feature_sets"][config], protocol, group["split_id"],
                                         row_bytes, source_targets, seen_count, shared)
        targets, flags, _ = shared
        for candidate, roles in approved:
            if candidate["feature_configuration"] != config:
                continue
            identity = candidate["experiment_id"]
            model_dir = root / candidate["directory"]
            model = load_trusted_model(model_dir, schema)
            if file_sha256(model_dir / candidate["model_file"]) != candidate["model_sha256"]:
                raise DatasetError("The model used for held-out scoring differs from the frozen plan")
            with (threadpool_limits(limits=1, user_api="blas"),
                  threadpool_limits(limits=candidate["openmp_thread_limit"], user_api="openmp")):
                started = perf_counter()
                scores = model.score_anomaly(X)
                seconds[identity] = perf_counter() - started
            threshold = threshold_for(candidate["decision_policy"])
            predicted = decisions(scores, threshold)
            test = evaluate(targets, scores, threshold)
            item = {key: candidate[key] for key in ("model_id", "feature_configuration", "decision_policy", "validation")}
            item.update(experiment_id=identity, roles=roles, test=test, changes=_changes(candidate["validation"], test),
                        subgroups=subgroup_metrics(targets, scores, flags, threshold))
            if protocol == "chronological_v1" and "principal_detector" in roles:
                item["diagnostics"] = _primary_diagnostics(schema, X, targets, scores, predicted, flags)
            artifact = output / identity
            artifact.mkdir()
            np.save(artifact / "scores.npy", scores, allow_pickle=False)
            np.save(artifact / "predictions.npy", predicted, allow_pickle=False)
            results[identity] = item
        del X
    np.save(output / "targets.npy", shared[0], allow_pickle=False)
    np.save(output / "pattern_seen.npy", shared[1], allow_pickle=False)
    return [results[candidate["experiment_id"]] for candidate, _ in approved], seconds


def _markdown(results: dict) -> str:
    def value(number):
        return "Unavailable" if number is None else f"{number:.6f}"

    lines = ["# Final held-out evaluation", "", f"Frozen plan `{results['plan_id']}`.", ""]
    for protocol, rows in results["protocols"].items():
        lines.extend([f"## {protocol}", "", f"No-skill AP is {rows[0]['test']['prevalence']:.6f}.", "",
                      "| Candidate | Set | Threshold | Val AP | Test AP | ROC-AUC | Val F1 | Test F1 | Precision | Recall | FPR | TP / TN / FP / FN |",
                      "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |"])
        for row in rows:
            test, val = row["test"], row["validation"]
            metrics = (val["average_precision"], test["average_precision"], test["roc_auc"], val["f1"], test["f1"],
                       test["precision"], test["recall"], test["false_positive_rate"])
            threshold = row["decision_policy"]["threshold"]
            counts = " / ".join(str(test[key]) for key in ("tp", "tn", "fp", "fn"))
            lines.append(f"| {row['model_id']} | {row['feature_configuration']} | "
                         f"{'Always normal' if threshold is None else repr(threshold)} | "
                         f"{' | '.join(map(value, metrics))} | {counts} |")
        lines.extend(["", "### Seen and unseen pre-vocabulary patterns", "",
                      "| Candidate | Pattern | Sessions | Anomalies | Prevalence | AP | F1 |",
                      "| --- | --- | ---: | ---: | ---: | ---: | ---: |"])
        for row in rows:
            for name, detail in row["subgroups"].items():
                lines.append(f"| {row['model_id']} | {name} | {detail['rows']} | {detail['anomalies']} | "
                             f"{value(detail['prevalence'])} | {value(detail['average_precision'])} | {value(detail['f1'])} |")
        lines.append("")
    lines.extend(["Metrics, descriptive changes and primary diagnostics are in `test_results.json`.", ""])
    return "\n".join(lines)


def inspect_evaluation(directory: Path, expected_plan_id: str) -> tuple[dict, dict]:
    manifest = json.loads((directory / MANIFEST).read_bytes())
    identity = {key: manifest[key] for key in ("schema_version", "plan_id", "files")}
    if (manifest["schema_version"] != 1 or manifest["plan_id"] != expected_plan_id
            or manifest["verification_status"] != "verified" or manifest["evaluation_id"] != json_identity(identity)):
        raise DatasetError("Final evaluation identity, plan or verification status differs")
    verify_files(directory, manifest["files"], MANIFEST)
    results = json.loads((directory / RESULTS).read_bytes())
    if results["plan_id"] != expected_plan_id:
        raise DatasetError("Final evaluation results refer to a different plan")
    for protocol, records in results["protocols"].items():
        protocol_dir = directory / protocol
        targets = np.load(protocol_dir / "targets.npy", allow_pickle=False)
        flags = np.load(protocol_dir / "pattern_seen.npy", allow_pickle=False)
        matrix.binary_identity(targets, targets.size)
        matrix.binary_identity(flags, targets.size)
        if len((protocol_dir / "rows.txt").read_bytes().splitlines()) != targets.size:
            raise DatasetError("Saved test row count differs")
        for row in records:
            candidate_dir = protocol_dir / row["experiment_id"]
            scores = np.load(candidate_dir / "scores.npy", allow_pickle=False)
            predictions = np.load(candidate_dir / "predictions.npy", allow_pickle=False)
            matrix.binary_identity(predictions, targets.size)
            threshold = threshold_for(row["decision_policy"])
            if (not np.array_equal(predictions, decisions(scores, threshold))
                    or evaluate(targets, scores, threshold) != row["test"]
                    or subgroup_metrics(targets, scores, flags, threshold) != row["subgroups"]
                    or _changes(row["validation"], row["test"]) != row["changes"]):
                raise DatasetError("Saved test arrays disagree with the reported result")
    return manifest, results


def run_evaluation(root: Path, plan_dir: Path, expected_id: str, destination: Path, *, authorized: bool) -> dict:
    require_new_candidate(destination)
    started_at = datetime.now(UTC).isoformat()
    start = perf_counter()
    plan, revision = verify_gate(root, plan_dir, expected_id, authorized=authorized)
    originals, _ = audited_inventory(root)
    database = root / DATASET_FOLDER / "sessionization/sessions_v1_full.sqlite3"
    if file_sha256(database) != plan["source_identity"]["session_database_sha256"]:
        raise DatasetError("Approved source database checksum differs")
    with staged_directory(destination) as stage:
        results = {"plan_id": plan["plan_id"], "partition": "test", "primary_protocol": plan["primary_protocol"],
                   "membership_overlap": plan["membership_overlap"], "protocols": {}}
        scoring_seconds = {}
        with connect_store(database, read_only=True) as connection:
            for protocol, group in plan["protocols"].items():
                records, timings = _run_protocol(stage, root, protocol, group, originals, connection)
                results["protocols"][protocol] = records
                scoring_seconds.update(timings)
        write_json(stage / RESULTS, results)
        (stage / SUMMARY).write_text(_markdown(results), encoding="utf-8", newline="\n")
        identity = {"schema_version": 1, "plan_id": expected_id, "files": file_inventory(stage)}
        runtime = {"python": sys.version.split()[0], **{name: version(name) for name in plan["runtime"] if name != "python"}}
        manifest = {**identity, "evaluation_id": json_identity(identity), "verification_status": "verified",
                    "committed_checkpoint": CHECKPOINT, "git_head": revision, "implementation": _implementation(),
                    "runtime": runtime,
                    "started_at_utc": started_at, "scoring_seconds": scoring_seconds}
        write_json(stage / MANIFEST, manifest)
        inspect_evaluation(stage, expected_id)
        manifest.update(completed_at_utc=datetime.now(UTC).isoformat(), elapsed_seconds=perf_counter() - start)
        write_json(stage / MANIFEST, manifest)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--plan", type=Path, help="Frozen plan directory or evaluation_plan.json")
    parser.add_argument("--expected-plan-id", required=True)
    parser.add_argument("--authorize-final-test", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--inspect", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.inspect:
            report, _ = inspect_evaluation(args.inspect, args.expected_plan_id)
        else:
            root = data_root(args.data_dir)
            plan_dir = args.plan or root / DATASET_FOLDER / "evaluations/task-3.3a"
            if plan_dir.name == "evaluation_plan.json":
                plan_dir = plan_dir.parent
            report = run_evaluation(root, plan_dir, args.expected_plan_id, args.output, authorized=args.authorize_final_test)
        print(f"Verified final evaluation {report['evaluation_id']}")
    except ERRORS as error:
        print(f"Final evaluation error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
