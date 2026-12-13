"""Failure-inclusive receipts and prespecified comparative summaries."""

from collections import Counter, defaultdict
from math import ceil
from statistics import median, quantiles

PRIMARY = "joint-online"
REQUIRED = ("b3-one-pass", "b4-lowest-bytes")
OTHER_INDEXED = ("b1-full-context", "b1-full-eligible", "b2-k3", "b3-online",
                 "b4-pair-per-line", "joint-contribution-pairs", "joint-one-pass")
ADAPTIVE = (*REQUIRED, "b3-online", "b4-pair-per-line", "joint-contribution-pairs", "joint-one-pass")
GATES = {"coverage_percent": 95, "required_cost_reduction_percent": 20, "other_cost_reduction_percent": 10,
         "max_latency_regression_percent": 10, "replay_inclusive_must_improve": True,
         "empty_insufficient_cost_must_improve": True, "proper_witness_per_predicted_label": True,
         "invalid_accepted_max": 0, "successful_in_scope_failure_replays_max": 0,
         "exact_stored_decision_parity": True, "deterministic_witness_ids": True, "all_requests_reported": True}


def phase_counters(execution):
    phases = execution.get("phases", [])
    sums = {field: sum(phase.get(field, 0) for phase in phases) for field in (
        "logical_bytes", "read_calls", "seeks", "failed_calls", "guard_bytes", "gap_bytes", "context_bytes",
        "context_records", "parsed_records", "hash_bytes", "incidental_fragment_bytes",
    )}
    if any(
        phase["logical_bytes"] != sum(size for _, size in phase["actual"])
        or phase["read_calls"] != len(phase["actual"])
        or phase["hash_bytes"] > phase["logical_bytes"]
        for phase in phases
    ):
        raise ValueError("Source counters fail exact reconciliation")
    successful = [(offset, size) for phase in phases for offset, size in phase["actual"] if size]
    sums["repeated_identical_reads"] = len(successful) - len({tuple(span) for span in successful})
    sums["hash_read_calls"] = sum(phase["read_calls"] for phase in phases if phase["hash_bytes"])
    sums["dedicated_hash_bytes"] = sum(phase["logical_bytes"] for phase in phases if phase["name"] == "source_hash")
    sums["dedicated_hash_calls"] = sum(phase["read_calls"] for phase in phases if phase["name"] == "source_hash")
    sums.update({field: execution.get(field, 0) for field in (
        "selected_bytes", "selected_records", "incidental_records", "incidental_intersected_records",
        "repeated_bytes", "proof_rows",
        "simulation_rows", "transform_rows", "planning_ns", "planning_rounds", "elapsed_ns",
    )})
    sums["metadata"] = execution.get("metadata", {})
    return sums


def receipt_metrics(result, beta):
    execution = result["execution"]
    generation = phase_counters(execution)
    replay = phase_counters(execution.get("replay", {}))
    original = execution.get("original") or {}
    selected = generation["selected_records"]
    count = original.get("eligible_count")
    certified = result["witness_id"] is not None
    if certified and execution["verification"] != "verified":
        raise ValueError("A returned witness lacks independent replay")
    return {
        "status": "certified" if certified else result["status"], "cause": result.get("causes", []),
        "decision": original.get("label"), "score": original.get("score"), "exact_score_parity": execution["score_parity"],
        "mode": result["semantic"]["result"]["evidence_mode"] if certified else None,
        "witness_id": result["witness_id"], "selected_eligible_records": selected,
        "omitted_eligible_records": None if count is None else count - selected,
        "generation": generation, "replay": replay, "replay_status": execution.get("replay", {}).get("verification"),
        "generation_cost": generation["logical_bytes"] + beta * generation["read_calls"],
        "combined_cost": generation["logical_bytes"] + replay["logical_bytes"]
        + beta * (generation["read_calls"] + replay["read_calls"]),
        "generation_ns": execution.get("generation_duration_ns", generation["elapsed_ns"]),
        "replay_ns": replay["elapsed_ns"], "end_to_end_ns": execution.get("end_to_end_ns", generation["elapsed_ns"]),
        "witness_bytes": execution.get("witness_input_bytes"), "fallback_reason": execution["fallback_reason"],
        "fallback_status": (("verified" if certified else result["status"]) if execution["fallback_reason"] else None),
        "direct_fixed_k": execution.get("direct_fixed_k"),
    }


def distribution(values):
    values = sorted(values)
    if not values:
        return None
    return {"min": values[0], "p50": median(values), "p95": values[ceil(0.95 * len(values)) - 1],
            "max": values[-1],
            "quartiles": quantiles(values, n=4, method="inclusive") if len(values) > 1 else [values[0]] * 3}


def collapse_warm(receipts):
    """Use the first warm receipt for deterministic counters and per-session median latency."""
    by_case = defaultdict(list)
    for row in receipts:
        by_case[(row["request"]["method"], row["request"]["block"])].append(row)
    selected = []
    for group in by_case.values():
        group.sort(key=lambda row: row["request"]["repeat"])
        row = group[0]
        comparable_values = ("status", "mode", "witness_id", "generation_cost", "combined_cost")
        signature = tuple(row["metrics"][name] for name in comparable_values)
        stable = all(tuple(item["metrics"][name] for name in comparable_values) == signature for item in group)
        selected.append({**row, "stable": stable, "repetitions": len(group),
                         "audits_valid": all(item["audit"]["status"] != "invalid" for item in group),
                         "parity_all": all(not item["request"]["scorable"] or item["metrics"]["exact_score_parity"] is True
                                           for item in group),
                         "warm_e2e_ns": median(item["metrics"]["end_to_end_ns"] for item in group)})
    return selected


def summarize(rows):
    metrics = [row["metrics"] for row in rows]
    successes = [item for item in metrics if item["status"] == "certified"]
    valid = [row for row in rows if row["request"]["scorable"] and row["request"]["integrity_valid"]]
    valid_successes = sum(row["metrics"]["status"] == "certified" for row in valid)
    return {
        "requests": len(rows), "integrity_valid_scorable": len(valid), "verified": len(successes),
        "verified_valid": valid_successes,
        "coverage_all": len(successes) / len(rows) if rows else None,
        "coverage_valid": valid_successes / len(valid) if valid else None,
        "statuses": dict(Counter(item["status"] for item in metrics)),
        "modes": dict(Counter(item["mode"] for item in successes)),
        "fallback": dict(Counter(item["fallback_status"] for item in metrics if item["fallback_status"])),
        "fallback_reasons": dict(Counter(item["fallback_reason"] for item in metrics if item["fallback_reason"])),
        "direct_fixed_k": dict(Counter(item["direct_fixed_k"] for item in metrics if item["direct_fixed_k"])),
        "generation_cost": sum(item["generation_cost"] for item in metrics),
        "combined_cost": sum(item["combined_cost"] for item in metrics),
        "logical_bytes": sum(item[phase]["logical_bytes"] for item in metrics for phase in ("generation", "replay")),
        "read_calls": sum(item[phase]["read_calls"] for item in metrics for phase in ("generation", "replay")),
        "generation_cost_quantiles": distribution(item["generation_cost"] for item in metrics),
        "combined_cost_quantiles": distribution(item["combined_cost"] for item in metrics),
        "source_byte_quantiles": distribution(item["generation"]["logical_bytes"] + item["replay"]["logical_bytes"]
                                              for item in metrics),
        "source_call_quantiles": distribution(item["generation"]["read_calls"] + item["replay"]["read_calls"]
                                              for item in metrics),
        "per_session_e2e_ns": distribution(row.get("warm_e2e_ns", row["metrics"]["end_to_end_ns"]) for row in rows),
    }


def compare(left, right):
    left_by = {row["request"]["block"]: row for row in left}
    right_by = {row["request"]["block"]: row for row in right}
    common = sorted(left_by.keys() & right_by.keys())
    pairs = [(left_by[block], right_by[block]) for block in common]
    good = [(a, b) for a, b in pairs if a["metrics"]["status"] == b["metrics"]["status"] == "certified"]

    def measure(selected):
        return {field: {"difference": sum(a["metrics"][field] - b["metrics"][field] for a, b in selected),
                        "paired_deltas": distribution(a["metrics"][field] - b["metrics"][field] for a, b in selected)}
                for field in ("generation_cost", "combined_cost")}

    a, b = summarize(left), summarize(right)
    cost_fields = ("generation_cost", "combined_cost")
    reductions = {field: (b[field] - a[field]) / b[field] if b[field] else None for field in cost_fields}
    return {"matched_requests": len(pairs), "unpaired_requests": len(left) + len(right) - 2 * len(pairs),
            "matched_verified_coverage": bool(pairs) and len(pairs) == len(left) == len(right)
            and a["verified_valid"] == b["verified_valid"] and a["coverage_valid"] == b["coverage_valid"],
            "reductions": reductions, "all_pair_differences": measure(pairs), "verified_pair_differences": measure(good),
            "jointly_successful": len(good), "excluded_from_success_pairs": len(pairs) - len(good),
            "absolute_logical_bytes": a["logical_bytes"] - b["logical_bytes"],
            "absolute_read_calls": a["read_calls"] - b["read_calls"],
            "median_latency_delta_ns": None if not pairs else (
                a["per_session_e2e_ns"]["p50"] - b["per_session_e2e_ns"]["p50"]
            )}


def group_report(rows, empty_states, near_margin, *, integrity_passed, expected_requests):
    by_method = defaultdict(list)
    for row in rows:
        by_method[row["request"]["method"]].append(row)
    methods = {name: summarize(group) for name, group in by_method.items()}
    primary = by_method[PRIMARY]
    main = methods.get(PRIMARY, summarize([]))
    labels = ("normal", "anomalous")
    strata = {
        "empty_insufficient": lambda row: empty_states.get(row["request"]["block"]) == "insufficient",
        **{label: lambda row, label=label: row["request"].get("prediction") == label for label in labels},
        **{f"near_{label}": lambda row, label=label: row["request"]["block"] in near_margin.get(label, ())
           for label in labels},
    }
    stratified = {stratum: {method: summarize(list(filter(predicate, group))) for method, group in by_method.items()}
                  for stratum, predicate in strata.items()}
    paired_by_class = {label: {method: compare(list(filter(strata[label], primary)), list(filter(strata[label], group)))
                               for method, group in by_method.items() if method != PRIMARY} for label in labels}
    comparisons = {method: compare(primary, group) for method, group in by_method.items() if method != PRIMARY}
    matched_other = [name for name in OTHER_INDEXED
                     if name in comparisons and comparisons[name]["matched_verified_coverage"]]
    strongest = min(matched_other, key=lambda name: (methods[name]["generation_cost"], name), default=None)
    required = [name for name in (*REQUIRED, strongest) if name in comparisons]
    matching_cost = [name for name in required if comparisons[name]["matched_verified_coverage"]]
    fastest_cost_control = min(matching_cost, key=lambda name: (methods[name]["generation_cost"], name), default=None)
    gaps = {name: compare(list(filter(strata["empty_insufficient"], primary)),
                          list(filter(strata["empty_insufficient"], by_method[name]))) for name in required}

    def reduction(name, field, minimum):
        value = comparisons.get(name, {}).get("reductions", {}).get(field)
        return bool(comparisons.get(name, {}).get("matched_verified_coverage") and value is not None
                    and value >= minimum and (minimum or value > 0))

    proper = {label: sum(row["metrics"]["mode"] == "partial" and row["metrics"]["decision"] == label
                         for row in primary) for label in labels}
    gates = {
        "correctness": integrity_passed and len(rows) == expected_requests and all(
            row.get("stable", False) and row.get("audits_valid", False) and row.get("parity_all", False)
            and row.get("repetitions") == 5 for row in rows
        ),
        "coverage": main["coverage_valid"] is not None and main["coverage_valid"] >= 0.95 and all(
            name in methods and methods[name]["coverage_valid"] is not None
            and main["coverage_valid"] >= methods[name]["coverage_valid"] for name in ADAPTIVE
        ),
        "acquisition": all(reduction(name, "generation_cost", 0.20) for name in REQUIRED)
        and reduction(strongest, "generation_cost", 0.10),
        "combined": len(required) == 3 and all(reduction(name, "combined_cost", 0) for name in required),
        "latency": fastest_cost_control is not None and main["per_session_e2e_ns"]["p50"]
        <= 1.10 * methods[fastest_cost_control]["per_session_e2e_ns"]["p50"],
        "empty_insufficient": len(gaps) == 3 and all(
            comparison["matched_verified_coverage"] and all(value is not None and value > 0
                                                            for value in comparison["reductions"].values())
            for comparison in gaps.values()
        ),
        "proper_both_labels": all(proper.values()),
    }
    leave_one_out = {
        capture: {method: compare([row for row in primary if row["request"]["capture"] != capture],
                                  [row for row in by_method[method] if row["request"]["capture"] != capture])
                  for method in required}
        for capture in sorted({row["request"]["capture"] for row in rows})
    }
    return {"methods": methods, "prospective_strata": stratified, "comparisons": comparisons,
            "paired_by_predicted_class": paired_by_class,
            "strongest_other_indexed": strongest, "latency_cost_comparator": fastest_cost_control,
            "nonempty_proper_by_label": proper, "empty_classification": dict(Counter(empty_states.values())),
            "empty_insufficient_comparisons": gaps, "leave_one_capture_out": leave_one_out,
            "gates": gates, "passed": all(gates.values())}


def amortization(captures, rows):
    timings = defaultdict(lambda: defaultdict(list))
    for row in rows:
        request = row["request"]
        timings[request["capture"]][request["method"]].append(row["warm_e2e_ns"])
    return {capture["id"]: {str(count): {
        "ingestion_seconds_per_investigation": capture["ingestion_seconds"] / count,
        "retained_source_and_index_bytes_per_investigation": (capture["bytes"] + capture["index"]["bytes"]) / count,
        "amortized_seconds_per_investigation_by_method": {
            method: capture["ingestion_seconds"] / count + median(values) / 1e9
            for method, values in timings[capture["id"]].items()
        },
    } for count in (1, 10)} for capture in captures}
