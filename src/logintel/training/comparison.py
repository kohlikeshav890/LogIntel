"""Rebuild Task 3.2 comparisons from verified, row-aligned validation scores."""

import json
import math
import tempfile
from collections.abc import Iterable
from pathlib import Path

import numpy as np

from logintel.features.splitting import PROTOCOL_VERSIONS
from logintel.ingestion.dataset import DatasetError
from logintel.training.data import TrainingData
from logintel.training.experiment import (
    EXPERIMENT_ERRORS,
    MODEL_IDS,
    REPORT_NAME,
    ROWS_NAME,
    SCORES_NAME,
    TARGETS_NAME,
    TREE_MODEL_IDS,
    candidate_directory,
    candidate_provenance,
    inspect_candidate,
    require_new_candidate,
    verify_candidate_binding,
)
from logintel.training.metrics import decision_metrics, evaluate
from logintel.training.thresholds import checked_scores, select_threshold

JSON_NAME = "task_3_2_comparison.json"
MARKDOWN_NAME = "task_3_2_comparison.md"
MEASURES = ("average_precision", "roc_auc", "f1", "precision", "recall", "false_positive_rate",
            "specificity", "balanced_accuracy", "accuracy")


def subgroup_metrics(targets: np.ndarray, scores: np.ndarray, flags: np.ndarray, threshold: float | None) -> dict:
    if (targets.ndim != 1 or flags.shape != targets.shape or flags.dtype != np.uint8 or np.any(flags > 1)):
        raise DatasetError("Validation pattern flags must be row-aligned binary uint8")
    scores = checked_scores(scores, targets.size)
    result = {}
    for name, flag in (("seen", 1), ("unseen", 0)):
        selected = flags == flag
        result[name] = evaluate(targets[selected], scores[selected], threshold) if selected.any() else {
            **dict.fromkeys((*MEASURES, "prevalence")),
            **dict.fromkeys(("rows", "normals", "anomalies", "tp", "tn", "fp", "fn"), 0),
        }
    return result


def _assert_metrics(recorded: dict, recalculated: dict, label: str) -> None:
    for name, actual in recalculated.items():
        previous = recorded[name]
        equal = (isinstance(previous, (int, float)) and math.isclose(previous, actual, rel_tol=1e-12, abs_tol=1e-14)
                 if isinstance(actual, float) else previous == actual)
        if not equal:
            raise DatasetError(f"{label} differs from saved scores for metric {name}")


def _distribution(targets: np.ndarray, scores: np.ndarray) -> dict:
    result = {}
    for name, label in (("normal", 0), ("anomaly", 1)):
        values = scores[targets == label]
        result[name] = {"rows": int(values.size), "min": float(values.min()), "median": float(np.median(values)),
                        "max": float(values.max())} if values.size else {"rows": 0, "min": None, "median": None, "max": None}
    normal_max, anomaly_min = result["normal"]["max"], result["anomaly"]["min"]
    result["separation_margin"] = anomaly_min - normal_max if normal_max is not None and anomaly_min is not None else None
    return result


def _validated_result(directory: Path, data: TrainingData, model: str, row_bytes: bytes) -> dict:
    report = inspect_candidate(directory)
    verify_candidate_binding(report, data.schema, candidate_provenance(data), model)
    if report["verification"]["exact_reload_score_and_decision_parity"] is not True:
        raise DatasetError(f"Candidate has no verified reload result: {directory}")
    y = data.validation.y
    saved_y = np.load(directory / TARGETS_NAME, allow_pickle=False)
    if saved_y.dtype != y.dtype or not np.array_equal(saved_y, y) or (directory / ROWS_NAME).read_bytes() != row_bytes:
        raise DatasetError(f"Saved validation row IDs or targets differ from verified features: {directory}")
    train = report["train"]
    if train["rows"] != data.train.y.size or train["anomalies"] != int(np.count_nonzero(data.train.y)):
        raise DatasetError(f"Training coverage differs from verified features: {directory}")
    scores = checked_scores(np.load(directory / SCORES_NAME, allow_pickle=False), y.size)
    threshold = report["decision_threshold"]
    expected = None if model == "dummy_normal" else select_threshold(y, scores)
    expected_partition = None if model == "dummy_normal" else "validation"
    if threshold != expected or report["threshold_selected_on"] != expected_partition:
        raise DatasetError(f"Stored decision does not follow the validation threshold policy: {directory}")
    metrics = evaluate(y, scores, threshold)
    _assert_metrics(report["validation"], metrics, "Validation")
    diagnostics = report["diagnostics"]
    if "default_threshold" in diagnostics:
        _assert_metrics(diagnostics["validation_default"], decision_metrics(y, scores, diagnostics["default_threshold"]),
                        "Default validation decision")
    result = {key: report[key] for key in ("experiment_id", "configuration_id", "execution_id", "configuration",
                                          "provenance", "train", "fit_usage", "execution", "runtime", "diagnostics")}
    result.update(status="completed", path=str(directory), threshold=threshold, validation=metrics,
                  subgroup=subgroup_metrics(y, scores, data.validation_pattern_seen, threshold),
                  model_bytes=next(entry["size_bytes"] for name, entry in report["files"].items() if name.startswith("model.")),
                  artifact_bytes=sum(entry["size_bytes"] for entry in report["files"].values()) +
                  (directory / REPORT_NAME).stat().st_size)
    if data.schema.protocol == "chronological" and data.schema.configuration == "A" and model == "logistic_balanced":
        result["validation_score_distribution"] = _distribution(y, scores)
    return result


def ablation_deltas(candidates: list[dict]) -> list[dict]:
    """Return within-protocol signed changes on the shared validation population."""
    indexed = {(row["model_id"], row["feature_set"]): row for row in candidates if row["status"] == "completed"}
    comparisons = [(model, baseline, model, changed, "feature_ablation")
                   for model in (*MODEL_IDS[2:], *TREE_MODEL_IDS) for baseline, changed in (("A", "B"), ("B", "C"))]
    comparisons.extend(("logistic_unweighted", feature, "logistic_balanced", feature, "class_weight")
                       for feature in ("A", "B", "C"))
    deltas = []
    for first, baseline, second, changed, kind in comparisons:
        previous, current = indexed.get((first, baseline)), indexed.get((second, changed))
        row = {"kind": kind, "baseline_model": first, "baseline_set": baseline,
               "changed_model": second, "changed_set": changed}
        for metric in ("average_precision", "f1"):
            old = previous["validation"][metric] if previous else None
            new = current["validation"][metric] if current else None
            row[f"delta_{metric}"] = new - old if new is not None and old is not None else None
        deltas.append(row)
    return deltas


def _number(value: float | None, digits: int = 6) -> str:
    return "—" if value is None else f"{value:,.{digits}f}"


def _markdown(summary: dict) -> str:
    lines = ["# Task 3.2 validation comparison", "",
             ("Chronological is the primary protocol. Stratified is a separate secondary benchmark over the same "
             "underlying population. Partitions across protocols may overlap."), "",
             ("Average Precision orders candidates within each protocol. Operating points use the shared "
             "validation threshold policy. No test scores or final detector selection are included."), ""]
    counts = summary["status_counts"]
    lines.extend([f"{counts['completed']} completed, {counts['failed']} failed, {counts['incomplete']} incomplete.", ""])
    execution = summary.get("suite_execution", {})
    if "run_elapsed_seconds" in execution:
        lines.append(f"Suite wall time {_number(execution['run_elapsed_seconds'], 3)} s.")
    memory = execution.get("run_process_peak_memory")
    if memory:
        lines.append(f"Peak process working set {memory['peak_working_set_bytes']:,} bytes.")
    lines.append("")
    for protocol, group in summary["protocols"].items():
        rows = group["candidates"]
        completed = [row for row in rows if row["status"] == "completed"]
        lines.extend([f"## {protocol}", "",
                      ("| Model | Set | Threshold | AP | ROC-AUC | F1 | Precision | Recall | FPR | Specificity | "
                      "Balanced accuracy | Accuracy | TP / TN / FP / FN |"),
                      "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |"])
        for row in completed:
            metrics = row["validation"]
            values = " | ".join(_number(metrics[name]) for name in MEASURES)
            confusion = " / ".join(f"{metrics[key]:,}" for key in ("tp", "tn", "fp", "fn"))
            threshold = "All normal" if row["threshold"] is None else repr(row["threshold"])
            lines.append(f"| {row['model_id']} | {row['feature_set']} | {threshold} | {values} | {confusion} |")

        for row in rows:
            if row["status"] != "completed":
                lines.extend(["", f"- {row['model_id']} Set {row['feature_set']} · {row['status']} · {row['reason']}"])

        lines.extend(["", "### Default operating points", "",
                      "| Model | Set | Threshold | F1 | Precision | Recall | FPR | TP / TN / FP / FN |",
                      "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |"])
        for row in completed:
            diag = row["diagnostics"]
            if "validation_default" in diag:
                default = diag["validation_default"]
                values = " | ".join(_number(default[name]) for name in ("f1", "precision", "recall", "false_positive_rate"))
                counts = " / ".join(f"{default[key]:,}" for key in ("tp", "tn", "fp", "fn"))
                lines.append(f"| {row['model_id']} | {row['feature_set']} | {diag['default_threshold']!r} | {values} | {counts} |")

        lines.extend(["", "### Feature and class-weight changes", "",
                      "| Baseline | Changed | ΔAP | ΔF1 |", "| --- | --- | ---: | ---: |"])
        for change in group["contrasts"]:
            lines.append(f"| {change['baseline_model']} {change['baseline_set']} | "
                         f"{change['changed_model']} {change['changed_set']} | "
                         f"{_number(change['delta_average_precision'])} | {_number(change['delta_f1'])} |")

        lines.extend(["", "### Pattern recurrence subgroups", "",
                      ("Subgroups use the full-validation threshold and pre-vocabulary recurrence flags. "
                      "The JSON includes all defined subgroup metrics."), "",
                      "| Model | Set | Seen rows | Seen anomalies | Seen AP | Seen F1 | Unseen rows | Unseen anomalies | Unseen AP | Unseen F1 |",
                      "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
        for row in completed:
            cells = [f"{part['rows']:,} | {part['anomalies']:,} | {_number(part['average_precision'])} | {_number(part['f1'])}"
                     for part in row["subgroup"].values()]
            lines.append(f"| {row['model_id']} | {row['feature_set']} | {' | '.join(cells)} |")

        lines.extend(["", "### Candidate resource measurements", "",
                      "| Model | Set | Fit s | Train score s | Validation score s | Validation rows/s | Model bytes | Total bytes |",
                      "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
        for row in completed:
            time = row["execution"]
            lines.append(f"| {row['model_id']} | {row['feature_set']} | {time['fit_seconds']:.6f} | "
                         f"{time['train_scoring_seconds']:.6f} | {time['validation_scoring_seconds']:.6f} | "
                         f"{time['validation_rows_per_second']:,.0f} | {row['model_bytes']:,} | {row['artifact_bytes']:,} |")
        for row in completed:
            if "validation_score_distribution" in row:
                stats = row["validation_score_distribution"]
                lines.extend(["", "### Chronological balanced Logistic Regression Set A separation", "",
                              (f"Maximum normal score {_number(stats['normal']['max'], 12)}, minimum anomaly score "
                              f"{_number(stats['anomaly']['min'], 12)}, and separation margin "
                              f"{_number(stats['separation_margin'], 12)}. These validation measurements require "
                              "independent methodological scrutiny.")])
        lines.append("")
    return "\n".join(lines)


def compare_candidates(data_sets: Iterable[TrainingData], baseline_root: Path, output: Path, destination: Path,
                       run_report: Path | None = None) -> dict:
    require_new_candidate(destination)
    run = json.loads(run_report.read_text(encoding="utf-8")) if run_report else {}
    failure_index = {(item["protocol"], item["configuration"], item["model_id"]): item["error"]
                     for item in run.get("failures", [])}
    protocols: dict[str, dict] = {}
    statuses = dict.fromkeys(("completed", "failed", "incomplete"), 0)
    for data in data_sets:
        protocol, feature = data.schema.protocol, data.schema.configuration
        protocol_rows = protocols.setdefault(PROTOCOL_VERSIONS[protocol], {"candidates": []})["candidates"]
        models = (*MODEL_IDS, *TREE_MODEL_IDS) if feature == "A" else (*MODEL_IDS[2:], *TREE_MODEL_IDS)
        row_bytes = ("\n".join(data.validation.row_ids) + "\n").encode("ascii")
        for model in models:
            prior = feature == "A" and model in MODEL_IDS
            row = {"model_id": model, "feature_set": feature, "task": "3.1" if prior else "3.2"}
            directory = candidate_directory(baseline_root if prior else output, protocol, feature, model)
            failure = failure_index.get((protocol, feature, model))
            if directory.exists() or directory.is_symlink():
                try:
                    row.update(_validated_result(directory, data, model, row_bytes))
                except EXPERIMENT_ERRORS as error:
                    row.update(status="failed", reason=str(error), path=str(directory))
            elif failure:
                row.update(status="failed", reason=failure, path=str(directory))
            else:
                row.update(status="incomplete", reason="No candidate directory", path=str(directory))
            statuses[row["status"]] += 1
            protocol_rows.append(row)
        del data
    for group in protocols.values():
        rows = group["candidates"]
        rows.sort(key=lambda row: (-row["validation"]["average_precision"]
                                   if row["status"] == "completed" and row["validation"]["average_precision"] is not None
                                   else math.inf, row["model_id"], row["feature_set"]))
        group["contrasts"] = ablation_deltas(rows)
    summary = {"comparison_version": 1, "evaluated_partition": "validation", "primary_protocol": "chronological_v1",
               "protocols_share_population": True, "status_counts": statuses, "protocols": protocols}
    if run:
        summary["suite_execution"] = {key: run[key] for key in ("run_elapsed_seconds", "run_process_peak_memory")
                                      if key in run}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".comparison-stage-") as temporary:
        stage = Path(temporary)
        (stage / JSON_NAME).write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
        (stage / MARKDOWN_NAME).write_text(_markdown(summary), encoding="utf-8", newline="\n")
        require_new_candidate(destination)
        stage.rename(destination)
    return summary
