"""Freeze and inspect the final evaluation plan from audited validation artifacts."""

import argparse
import json
import subprocess
import sys
import tempfile
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from logintel.features.matrix import binary_identity
from logintel.features.schema import CONFIGURATIONS, TARGET_LABELS, json_identity
from logintel.features.splitting import PROTOCOL_VERSIONS
from logintel.ingestion.dataset import DatasetError, data_root
from logintel.training.comparison import MEASURES, _assert_metrics
from logintel.training.experiment import (
    EXPERIMENT_ERRORS,
    load_trusted_model,
    require_new_candidate,
)
from logintel.training.metrics import evaluate
from logintel.training.selection import (
    AUDITED_INVENTORIES,
    AUDITED_REVISION,
    approved_models,
    audited_inventory,
    file_sha256,
    load_validation_matrix,
    read_candidate,
    read_membership,
    read_validation,
)
from logintel.training.thresholds import decisions

PLAN_VERSION = 1
PLAN_JSON = "evaluation_plan.json"
PLAN_MARKDOWN = "evaluation_plan.md"
NEAR_AP = 8 * sys.float_info.epsilon
REFERENCES = ("dummy_normal", "statistical_rarity", "logistic_unweighted")
LIMITATIONS = (
    "The protocols share the HDFS v1 population. Within-protocol separation does not establish global holdout independence.",
    "High behavioural-pattern recurrence limits novelty claims. The perfect chronological validation result is benchmark-specific.",
    "The publisher documents handcrafted label-generation rules at a high level. The published detail is insufficient to rule out circularity.",
    "Scores are uncalibrated. This evaluation concerns complete observed sessions. Early warning requires prefix-based evaluation.",
    "Earlier full-store recertification processed test-derived diagnostics. This plan uses approved artifacts and validation only for numerical checks and selection.",
)
SERVING_GATES = (
    "Bind public inference to the ordered feature schema and shared session transformer. Enforce count and range semantics before estimator scoring.",
    "Canonicalize mixed-offset structured timestamps before ordering. Retain multi-block evidence and its effect on session bounds.",
)


def exact_average_precision(targets: np.ndarray, scores: np.ndarray) -> Fraction:
    """Sum exact precision times recall increments at distinct score boundaries."""
    positives = int(np.count_nonzero(targets))
    if not 0 < positives < targets.size:
        raise DatasetError("Final candidate ranking requires both validation classes")
    order = np.argsort(scores, kind="stable")[::-1]
    sorted_scores = scores[order]
    ends = np.r_[np.flatnonzero(sorted_scores[1:] != sorted_scores[:-1]), scores.size - 1]
    cumulative = np.cumsum(targets[order], dtype=np.int64)[ends]
    increments = np.diff(cumulative, prepend=0)
    return sum((Fraction(int(change) * int(tp), positives * (int(end) + 1))
                for change, tp, end in zip(increments, cumulative, ends, strict=True) if change), Fraction(0))


def rank_candidates(records: list[dict], targets: np.ndarray, scores: dict[str, np.ndarray]) -> list[dict]:
    """Rank a single protocol. Recompute exact AP within connected numerical near-tie groups."""
    ap_descending = sorted(records, key=lambda row: row["validation"]["average_precision"], reverse=True)
    ranked = []
    start = 0
    while start < len(ap_descending):
        stop = start + 1
        while stop < len(ap_descending):
            previous = ap_descending[stop - 1]["validation"]["average_precision"]
            current = ap_descending[stop]["validation"]["average_precision"]
            if previous - current > NEAR_AP:
                break
            stop += 1
        group = ap_descending[start:stop]
        if len(group) > 1:
            exact = {row["experiment_id"]: exact_average_precision(targets, scores[row["experiment_id"]])
                     for row in group}
            group.sort(key=lambda row: (-exact[row["experiment_id"]], row["feature_dimension"],
                                        row["model_id"], row["feature_configuration"]))
            group = [{**row, "exact_average_precision": str(exact[row["experiment_id"]])} for row in group]
        ranked.extend(group)
        start = stop
    return ranked


def _frozen_decision(threshold: float | None) -> dict:
    return {"kind": "always_normal" if threshold is None else "score_gte", "threshold": threshold}


def _verify_reload(root: Path, candidates: list[dict], contexts: dict, scores: dict) -> None:
    for feature in CONFIGURATIONS:
        chosen = [candidate for candidate in candidates if candidate["feature_configuration"] == feature]
        if not chosen:
            continue
        schema, manifest, validation, targets = contexts[feature]
        X = load_validation_matrix(schema, manifest, validation["matrix"], targets.size)
        for row in chosen:
            directory = root / row["directory"]
            with (threadpool_limits(limits=1, user_api="blas"),
                  threadpool_limits(limits=row["openmp_thread_limit"], user_api="openmp")):
                model = load_trusted_model(directory, schema)
                restored = model.score_anomaly(X)
                threshold = row["decision_policy"]["threshold"]
                if (not np.array_equal(restored, scores[row["experiment_id"]])
                        or binary_identity(model.predict(X, threshold), targets.size) != row["validation_decision_sha256"]):
                    raise DatasetError(f"Frozen candidate reload or decision differs: {directory}")
        del X


def _protocol_plan(root: Path, split: dict, approved_rows: bytes, originals: dict, audited: dict,
                   frozen_protocol: dict | None = None) -> dict:
    protocol = PROTOCOL_VERSIONS[split["protocol"]]
    records = []
    contexts = {}
    scores = {}
    features = {}
    for feature in CONFIGURATIONS:
        schema, manifest, validation, targets = read_validation(root, split, feature, originals, approved_rows)
        contexts[feature] = schema, manifest, validation, targets
        features[feature] = {key: manifest[key] for key in ("artifact_id", "feature_schema_id", "feature_dimension", "schema")}
        features[feature]["partitions"] = {
            part: {role: manifest["partitions"][part][role] for role in ("matrix", "rows", "target", "pattern_seen")}
            for part in ("validation", "test")
        }
        for model_id in approved_models(feature):
            report_hash = audited[(protocol, feature, model_id)]
            directory, report, values = read_candidate(root, model_id, schema, manifest, approved_rows, targets, report_hash)
            threshold = report["decision_threshold"]
            metrics = evaluate(targets, values, threshold)
            _assert_metrics(report["validation"], metrics, "Audited validation")
            policy = _frozen_decision(threshold)
            original_decisions = decisions(values, threshold)
            restored_policy = json.loads(json.dumps(policy, allow_nan=False))
            if not np.array_equal(decisions(values, restored_policy["threshold"]), original_decisions):
                raise DatasetError(f"Decision changed during JSON serialization: {directory}")
            model_file, = (name for name in report["files"] if name.startswith("model."))
            row = {key: report[key] for key in ("configuration_id", "experiment_id", "execution_id",
                                               "configuration", "runtime", "provenance", "threshold_selected_on")}
            row.update(model_id=model_id, feature_configuration=feature, feature_dimension=schema.dimension,
                       directory=directory.relative_to(root).as_posix(), report_sha256=report_hash,
                       model_file=model_file, model_sha256=report["files"][model_file]["sha256"],
                       validation=metrics, decision_policy=policy,
                       validation_decision_sha256=binary_identity(original_decisions, targets.size),
                       openmp_thread_limit=report["execution"].get("openmp_thread_limit", 1))
            records.append(row)
            scores[row["experiment_id"]] = values

    if frozen_protocol is not None:
        indexed_records = {row["experiment_id"]: row for row in records}
        ranked = frozen_protocol["candidates_in_rank_order"]
        recorded = {row["experiment_id"]: {key: value for key, value in row.items() if key != "exact_average_precision"}
                    for row in ranked}
        if len(ranked) != len(records) or recorded != indexed_records:
            raise DatasetError("Frozen candidate inventory differs from verified validation artifacts")
    else:
        ranked = rank_candidates(records, contexts["A"][3], scores)
    indexed = {(row["model_id"], row["feature_configuration"]): row for row in ranked}
    roles = [(ranked[0], "principal_detector"), *((indexed[(name, "A")], name) for name in REFERENCES)]
    frozen = {}
    for candidate, role in roles:
        frozen.setdefault(candidate["experiment_id"], []).append(role)
    result = {"split_id": split["split_id"], "membership_sha256": split["membership_sha256"], "feature_sets": features,
              "candidates_in_rank_order": ranked,
              "test_comparisons": [{"experiment_id": key, "roles": value} for key, value in frozen.items()]}
    if frozen_protocol is not None and result != frozen_protocol:
        raise DatasetError("Frozen evaluation protocol differs from verified artifacts or roles")
    _verify_reload(root, [row for row in ranked if row["experiment_id"] in frozen], contexts, scores)
    return result


def _verified_protocols(root: Path, frozen: dict | None = None) -> tuple[dict, dict, dict]:
    originals, audited = audited_inventory(root)
    protocols = {}
    chronological_test: set[str] = set()
    source = None
    for protocol in ("chronological", "stratified"):
        split, rows, overlap = read_membership(root, protocol, originals, chronological_test)
        if source is not None and split["source_identity"] != source:
            raise DatasetError("Approved protocols must use the same source identity")
        source = split["source_identity"]
        if protocol == "chronological":
            excluded = split["statistics"]["partitions"]["excluded"]["sessions"]
        name = PROTOCOL_VERSIONS[protocol]
        protocols[name] = _protocol_plan(root, split, rows, originals, audited, None if frozen is None else frozen[name])
    membership_overlap = {"chronological_test_in_stratified_train": overlap["train"],
                          "chronological_test_in_stratified_validation": overlap["validation"],
                          "chronological_excluded": excluded}
    return protocols, source, membership_overlap


def build_plan(root: Path, implementation: dict, runtime: dict) -> dict:
    protocols, source, membership_overlap = _verified_protocols(root)
    plan = {
        "schema_version": PLAN_VERSION, "audited_source_revision": AUDITED_REVISION, "implementation": implementation,
        "runtime": runtime, "source_identity": source, "audited_inventory_sha256": AUDITED_INVENTORIES,
        "primary_protocol": "chronological_v1", "secondary_protocol": "stratified_v1", "protocols": protocols,
        "selection_policy": {"partition": "validation", "independent_per_protocol": True, "metric": "average_precision",
                             "absolute_ap_near_tie": NEAR_AP, "near_tie_grouping": "adjacent sorted AP values",
                             "near_tie_metric": "exact rational recall-step AP grouped by equal scores",
                             "equal_ap_tie_breaks": ["fewer input columns", "earlier model ID", "earlier feature configuration"]},
        "class_mapping": dict(TARGET_LABELS), "score_orientation": "higher_is_more_anomalous",
        "test_policy": {"use_original_fitted_candidates": True, "retain_original_validation_decisions": True,
                        "retuning_or_replacement": False, "partition": "test",
                        "required_metrics": ["rows", "normals", "anomalies", "prevalence", *MEASURES, "tp", "tn", "fp", "fn"],
                        "subgroups": ("Use verified pre-vocabulary training-pattern flags. Report support and unavailable "
                                      "metrics with the same frozen decision.")},
        "membership_overlap": membership_overlap,
        "limitations": LIMITATIONS, "required_serving_gates": SERVING_GATES, "test_scoring_has_occurred": False,
    }
    # JSON round-trip normalizes tuples as lists and guarantees a canonical, portable payload.
    normalized = json.loads(json.dumps(plan, allow_nan=False))
    return {"plan_id": json_identity(normalized), **normalized}


def _summary(plan: dict) -> str:
    lines = ["# Frozen final evaluation plan", "", f"Plan ID `{plan['plan_id']}`", "",
             f"Audited source revision `{plan['audited_source_revision']}`.", "",
             ("Rankings use validation AP separately within each protocol. Original fitted models and inclusive "
              "thresholds are frozen. Test scoring has not occurred."), "",
             "| Protocol | Roles | Candidate | Set | Validation AP | Exact decision |",
             "| --- | --- | --- | --- | ---: | --- |"]
    for protocol, data in plan["protocols"].items():
        candidates = {row["experiment_id"]: row for row in data["candidates_in_rank_order"]}
        for item in data["test_comparisons"]:
            row = candidates[item["experiment_id"]]
            policy = row["decision_policy"]
            decision = "Always normal" if policy["kind"] == "always_normal" else f"`score >= {policy['threshold']!r}`"
            lines.append(f"| {protocol} | {', '.join(item['roles'])} | {row['model_id']} | {row['feature_configuration']} | "
                         f"{row['validation']['average_precision']:.6f} | {decision} |")
    lines.extend(["", ("The JSON binds all 34 candidate configuration, experiment, and execution identities to their "
                  "report and model hashes. It also records the exact ranking order, input identities, and "
                  "validation decision digests."), "",
                  ("Near ties in validation AP use exact rational recall-step AP. Exact ties prefer fewer columns, "
                  "then the earlier model ID, then the earlier feature configuration."), "",
                  ("Final evaluation will report AP, ROC-AUC, confusion counts, derived decision metrics, class "
                  "support, and seen/unseen pattern subgroups under the original frozen decisions."), "",
                  "## Methodological limitations", ""])
    overlap = plan["membership_overlap"]
    lines.append(f"- {overlap['chronological_test_in_stratified_train']:,} chronological test blocks occur in "
                 f"stratified training and {overlap['chronological_test_in_stratified_validation']:,} in stratified validation. "
                 f"The chronological protocol excluded {overlap['chronological_excluded']:,} sessions.")
    lines.extend(f"- {limitation}" for limitation in plan["limitations"])
    lines.extend(["", "## Required serving gates", ""])
    lines.extend(f"- {gate}" for gate in plan["required_serving_gates"])
    return "\n".join(lines) + "\n"


def publish_plan(destination: Path, plan: dict) -> None:
    require_new_candidate(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".evaluation-stage-") as temporary:
        stage = Path(temporary)
        encoded = json.dumps(plan, indent=2, allow_nan=False) + "\n"
        (stage / PLAN_JSON).write_text(encoded, encoding="utf-8", newline="\n")
        (stage / PLAN_MARKDOWN).write_text(_summary(plan), encoding="utf-8", newline="\n")
        if json.loads((stage / PLAN_JSON).read_bytes()) != plan:
            raise DatasetError("Staged evaluation plan changed on serialization")
        require_new_candidate(destination)
        stage.rename(destination)


def inspect_plan(root: Path, directory: Path, expected_id: str | None = None) -> dict:
    plan = json.loads((directory / PLAN_JSON).read_bytes())
    frozen_id = plan["plan_id"]
    if (plan["schema_version"] != PLAN_VERSION or frozen_id != json_identity({k: v for k, v in plan.items() if k != "plan_id"})
            or (expected_id is not None and frozen_id != expected_id)):
        raise DatasetError("Frozen evaluation plan identity differs")
    if (directory / PLAN_MARKDOWN).read_bytes() != _summary(plan).encode("utf-8"):
        raise DatasetError("Frozen evaluation plan summary differs")
    protocols, source, overlap = _verified_protocols(root, plan["protocols"])
    if (protocols != plan["protocols"] or source != plan["source_identity"] or overlap != plan["membership_overlap"]
            or plan["audited_inventory_sha256"] != AUDITED_INVENTORIES
            or plan["audited_source_revision"] != AUDITED_REVISION or plan["test_scoring_has_occurred"] is not False):
        raise DatasetError("Frozen evaluation plan differs from the verified validation decisions and artifacts")
    return plan


def _implementation() -> dict:
    repository = Path(__file__).resolve().parents[3]

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repository), *args], text=True).strip()

    paths = (*(repository / "src" / "logintel").rglob("*.py"), repository / "pyproject.toml")
    sources = {path.relative_to(repository).as_posix(): file_sha256(path) for path in paths}
    return {"git_head": git("rev-parse", "HEAD"),
            "has_uncommitted_changes": bool(git("status", "--porcelain", "--untracked-files=normal")),
            "python_sources_and_dependency_config_sha256": json_identity(sources)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="External audited HDFS data root")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="Fresh external directory for the immutable plan")
    mode.add_argument("--inspect", type=Path, help="Verify an existing plan against audited artifacts")
    parser.add_argument("--expected-id", help="Require the published plan ID when inspecting")
    args = parser.parse_args(argv)
    if args.expected_id and not args.inspect:
        parser.error("--expected-id requires --inspect")
    try:
        root = data_root(args.data_dir)
        if args.inspect:
            plan = inspect_plan(root, args.inspect, args.expected_id)
        else:
            require_new_candidate(args.output)
            runtime = {"python": sys.version.split()[0], **{name: version(name) for name in
                       ("logintel", "numpy", "scipy", "scikit-learn", "joblib", "threadpoolctl", "xgboost")}}
            plan = build_plan(root, _implementation(), runtime)
            publish_plan(args.output, plan)
        print(f"Verified evaluation plan {plan['plan_id']}")
        for protocol, data in plan["protocols"].items():
            principal = data["candidates_in_rank_order"][0]
            print(f"{protocol}: {principal['model_id']} Set {principal['feature_configuration']}, "
                  f"AP={principal['validation']['average_precision']!r}, threshold={principal['decision_policy']['threshold']!r}")
    except (*EXPERIMENT_ERRORS, subprocess.CalledProcessError) as error:
        print(f"Evaluation plan error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
