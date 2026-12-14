"""Report staged EvidenceCore receipts without changing any frozen research gates."""

import csv
import gzip
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from uuid import uuid4

from logintel.benchmark import schedule
from logintel.benchmark.manifest import store_for
from logintel.benchmark.reporting import (
    ADAPTIVE,
    PRIMARY,
    REQUIRED,
    amortization,
    collapse_warm,
    group_report,
)
from logintel.benchmark.workload import file_entry
from logintel.explainability.bounds import numeric_profile
from logintel.explainability.witness import canonical
from logintel.features.schema import json_identity

CSV_FIELDS = ("job", "pass", "repeat", "method", "beta", "trust", "budget", "capture", "analysis", "block")
COUNTERS = ("selected_bytes", "logical_bytes", "read_calls", "hash_bytes", "hash_read_calls", "guard_bytes",
            "gap_bytes", "repeated_bytes", "proof_rows", "simulation_rows", "planning_rounds", "planning_ns")


def status(value):
    return "NOT EVALUATED" if value is None else "PASS" if value else "FAIL"


def census(connection, runner, workload, scope, stage):
    """Match committed IDs to the frozen request grid rather than inferring completion from row counts."""
    receipts_by_job = dict(connection.execute("SELECT job, summary FROM results"))
    unmatched = set(receipts_by_job)
    counts = defaultdict(Counter)
    rows_by_condition = defaultdict(list)
    with gzip.open(stage / "completed-request-ids.csv.gz", "wt", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for wave in scope["wave_order"]:
            counter = counts[wave["id"]]
            for shard in runner.wave_shards(wave):
                for job in runner.wave_requests(workload, wave, shard):
                    request_id = json_identity(job)
                    condition = f"{job['beta']}/{job['trust']}/{job['budget']}"
                    counter[f"planned:{condition}"] += 1
                    row = receipts_by_job.get(request_id)
                    if row is None:
                        continue
                    unmatched.remove(request_id)
                    receipt = schedule._unpack(row)
                    if receipt["job"] != request_id or receipt["request"] != job:
                        raise ValueError("Committed receipt differs from its frozen request identity")
                    counter[f"completed:{condition}"] += 1
                    rows_by_condition[condition].append({**receipt, "wave": wave["id"]})
                    writer.writerow({"job": request_id, **job})
    if unmatched:
        raise ValueError("The database contains unexpected request identities")
    return len(receipts_by_job), counts, rows_by_condition


def extra_method_metrics(warm, all_requests):
    results = {}
    for method in schedule.METHODS:
        rows = [row for row in warm if row["request"]["method"] == method.id]
        audit_rows = [row for row in all_requests if row["request"]["method"] == method.id]
        metrics = [row["metrics"] for row in rows]
        selected = [m["selected_eligible_records"] for m in metrics]
        results[method.id] = {
            "selected_mean": mean(selected) if selected else None,
            "selected_median": median(selected) if selected else None,
            "fallback_rate": sum(m["fallback_status"] is not None for m in metrics) / len(rows) if rows else None,
            "abstention_rate": sum(m["status"] != "certified" for m in metrics) / len(rows) if rows else None,
            "invalid_accepted_certificates_all_passes": sum(row["audit"]["status"] == "invalid" for row in audit_rows),
            "replay_failures": sum(m["replay_status"] in ("failed", "incomplete") for m in metrics),
            "phase_totals": {phase: {field: sum(m[phase].get(field, 0) for m in metrics) for field in COUNTERS}
                             for phase in ("generation", "replay")},
            "metadata_totals": {phase: {field: sum(m[phase]["metadata"].get(field, 0) for m in metrics)
                                        for field in ("statements", "rows_returned", "payload_bytes", "elapsed_ns",
                                                      "catalog_opens", "index_opens")}
                                for phase in ("generation", "replay")},
        }
    return results


def gate_table(report, rows, integrity, full_primary, parity):
    methods = report["methods"]
    controls = report["comparisons"]
    primary = methods.get(PRIMARY, {})
    verified = primary.get("coverage_valid")
    other = report["strongest_other_indexed"]
    proper = report["nonempty_proper_by_label"]
    invalid = sum(row["audit"]["status"] == "invalid" for row in rows)
    correct_integrity = all(case["passed"] and case["replay"] != "verified" for case in integrity)
    repeated = all(row["stable"] and row["repetitions"] == 5 for row in collapse_warm(
        row for row in rows if row["request"]["pass"] == "warm"
    ))

    def acquisition(control, floor):
        comparison = controls.get(control, {})
        reduction = comparison.get("reductions", {}).get("generation_cost")
        if reduction is None or not comparison.get("matched_verified_coverage"):
            return None
        return reduction >= floor

    def primary_status(value):
        return status(value if full_primary else None)

    return {
        "zero_invalid_accepted_witnesses": status(False if invalid else True if full_primary else None),
        "zero_successful_in_scope_integrity_replays": status(correct_integrity if integrity else None),
        "exact_score_and_decision_parity": status(False if not parity else True if full_primary else None),
        "deterministic_semantic_witness_ids": status(False if not repeated else True if full_primary else None),
        "explicit_outcomes_for_all_primary_cases": primary_status(True),
        "coverage_at_least_95_percent": primary_status(verified is not None and verified >= .95),
        "coverage_at_least_strongest_adaptive_control": primary_status(
            verified is not None and all(verified >= methods[name]["coverage_valid"] for name in ADAPTIVE)
        ),
        "twenty_percent_lower_than_b3_one_pass": primary_status(acquisition(REQUIRED[0], .20)),
        "twenty_percent_lower_than_b4": primary_status(acquisition(REQUIRED[1], .20)),
        "ten_percent_lower_than_strongest_other": primary_status(acquisition(other, .10)),
        "replay_inclusive_cost_improves": primary_status(report["gates"]["combined"]),
        "warm_latency_within_ten_percent": primary_status(
            report["gates"]["latency"] if report["latency_cost_comparator"] else None
        ),
        "savings_in_empty_insufficient_stratum": primary_status(report["gates"]["empty_insufficient"]),
        "nonempty_proper_witness_for_both_labels": primary_status(all(proper.values())),
    }


def write_report(runner, manifest, data, results, expected):
    document, (identity, settings, service) = runner.load_scope(manifest, data, results, expected)
    scope = document["identity"]
    workbook = identity["workload"]
    start = perf_counter()
    with closing(sqlite3.connect(results / ".execution.sqlite3", timeout=0)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        with closing(runner.scoped_database(results / runner.RESULTS_NAME, expected)) as connection:
            stage = results / f".summary-{uuid4().hex}.part"
            stage.mkdir(mode=0o700)
            count, counts, rows_by_condition = census(connection, runner, workbook, scope, stage)
            store = store_for(manifest.parent / "analyses", settings)
            synthetic_store = store_for(manifest.parent / "synthetic", settings)
            with numeric_profile(service.bundle):
                integrity, synthetic = schedule._separate_fixtures(
                    identity, synthetic_store, service.bundle, connection, results,
                )
                conditions = {}
                empty_states = None
                ordered_conditions = sorted(
                    rows_by_condition, key=lambda condition: (condition != "64/trusted-local/standard", condition),
                )
                for condition in ordered_conditions:
                    rows = rows_by_condition[condition]
                    complete_waves = {wave for wave, counter in counts.items() if counter[f"completed:{condition}"]
                                      and counter[f"completed:{condition}"] == counter[f"planned:{condition}"]}
                    relevant = [row for row in rows if row["wave"] in complete_waves]
                    if not relevant:
                        continue
                    beta = relevant[0]["request"]["beta"]
                    warm = collapse_warm(row for row in relevant if row["request"]["pass"] == "warm")
                    member_ids = {row["request"]["block"] for row in relevant}
                    captures = {row["request"]["capture"] for row in relevant}
                    case_workload = {**workbook, "captures": [c for c in workbook["captures"] if c["id"] in captures],
                                     "population": {**workbook["population"], "enrolled": [
                                         item for item in workbook["population"]["enrolled"]
                                         if item["block_id"] in member_ids
                                     ]}}
                    if condition == "64/trusted-local/standard":
                        empty_states = schedule._empty_states(connection, service.bundle, store, case_workload, warm)
                    if empty_states is None:
                        raise ValueError("Primary trusted-local empty-witness stratum must be evaluated first")
                    paired_ids = {(row["request"]["method"], row["request"]["block"]):
                                  (row["metrics"]["status"], row["metrics"]["witness_id"]) for row in warm}
                    parity = all(row["metrics"]["exact_score_parity"] is True for row in relevant)
                    stable_identity = all(
                        (row["metrics"]["status"], row["metrics"]["witness_id"]) == paired_ids.get(
                            (row["request"]["method"], row["request"]["block"]),
                        ) for row in relevant
                    )
                    good = parity and stable_identity and all(row["passed"] for row in integrity) and all(
                        row["audit"]["status"] != "invalid" for row in relevant + synthetic
                    )
                    group = group_report(warm, empty_states, workbook["population"]["near_margin"],
                                         integrity_passed=good, expected_requests=len(schedule.METHODS) * len(member_ids))
                    gates = gate_table(group, relevant, integrity, len(member_ids) == 256, parity)
                    if not stable_identity:
                        gates["deterministic_semantic_witness_ids"] = "FAIL"
                    if len(member_ids) != 256:
                        group["interim_calculation"] = group.pop("gates")
                        group["passed"] = None
                    conditions[condition] = {
                        **group, "scope_gates": gates, "sessions": len(member_ids), "receipts": len(relevant),
                        "observed_receipts": len(rows), "complete_waves": sorted(complete_waves),
                        "repeated_identities_match": stable_identity, "extended_metrics": extra_method_metrics(warm, relevant),
                        "amortization": amortization(case_workload["captures"], warm),
                        "oracle": schedule._oracle_results(connection, store, service.bundle, workbook, beta, warm),
                    }
        receipt_file = results / runner.RESULTS_NAME
        result = {"format": "evidencecore-staged-report/1", "scope_id": expected,
                  "original_manifest_id": runner.MANIFEST_ID, "total_original_requests": scope["planned_requests"],
                  "committed_requests": count, "progress": counts, "conditions": conditions,
                  "synthetic": synthetic, "integrity": integrity, "runtime": identity["runtime"],
                  "receipt_db": file_entry(receipt_file), "forecast": scope["forecast"],
                  "report_wall_seconds": perf_counter() - start}
        (stage / "report.json").write_bytes(canonical(result))
        checksums = {file.name: file_entry(file) for file in stage.iterdir()}
        (stage / "checksums.json").write_bytes(canonical(checksums))
        output = results / f"checkpoint-{count}-{uuid4().hex[:8]}"
        stage.rename(output)
        return Path(output) / "report.json"
