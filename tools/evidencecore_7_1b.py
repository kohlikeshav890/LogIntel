"""Prospective staged execution for the unchanged EvidenceCore freeze."""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from uuid import uuid4

from logintel.benchmark import schedule
from logintel.benchmark.manifest import PASSES, external, read_json, store_for
from logintel.benchmark.workload import file_entry
from logintel.explainability.witness import canonical
from logintel.features.schema import json_identity
from tools.evidencecore_7_1b_report import write_report

SCOPE_FORMAT = "evidencecore-execution-scope/1"
MANIFEST_ID = "3400b8cfe6da063e1ac2fe94416271d95fab5a6d034a20a3f62015dfdbbee489"
RESULTS_NAME = schedule.DATABASE


def runner_identity():
    return {name: file_entry(Path(__file__).with_name(name)) for name in (
        "evidencecore_7_1b.py", "evidencecore_7_1b_report.py",
    )}


def create_once(path, payload):
    staged = path.with_name(f".{path.name}-{uuid4().hex}.part")
    reservation = path.with_name(f".{path.name}.publish")
    reservation.open("xb").close()
    try:
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
        with staged.open("xb") as stream:
            stream.write(canonical(payload))
            stream.flush()
            os.fsync(stream.fileno())
        staged.rename(path)
    finally:
        staged.unlink(missing_ok=True)
        reservation.unlink()


def forecast(development_path, calibration_path, fixture_requests):
    development, calibration = read_json(development_path), read_json(calibration_path)
    rows = development["receipts"]
    if len(rows) != 952 or calibration["source_receipt"] != str(development_path):
        raise ValueError("The timing forecast requires the completed 952-request development receipt")
    phase_seconds = {field: sum(row["metrics"][field] for row in rows) / 1e9 for field in (
        "generation_ns", "replay_ns", "end_to_end_ns",
    )}
    by_method = defaultdict(list)
    for row in rows:
        by_method[f"{row['method']}/{row['trust']}"].append(row["metrics"]["end_to_end_ns"] / 1e6)
    methods = {key: {"n": len(values), "mean_ms": mean(values), "p50_ms": median(values),
                     "p95_ms": sorted(values)[ceil(len(values) * 0.95) - 1]} for key, values in by_method.items()}
    audit_seconds = mean(duration for _, duration in calibration["audit_samples_rows_ns"]) / 1e9
    commit_seconds = mean(calibration["commit_ns"]) / 1e9
    pack_seconds = mean(calibration["pack_ns"]) / 1e9
    accepted_rate = development["audited_certificates"] / len(rows)
    phase_per_request = phase_seconds["end_to_end_ns"] / len(rows)
    verified_setup = calibration["verified_environment_seconds"]
    oracle_rows_per_probe = sum(item.get("scored_rows", 0) for item in development["oracle"])
    audit_scored = sum(count for count, _ in calibration["audit_samples_rows_ns"])
    audit_row_seconds_upper = audit_seconds * len(calibration["audit_samples_rows_ns"]) / audit_scored
    total_per_request = phase_per_request + accepted_rate * audit_seconds + commit_seconds + pack_seconds
    storage_per_request = len(schedule._pack(rows[0]["request"])) if "request" in rows[0] else 450
    storage_per_request += calibration["sqlite_bytes_per_row_sample"]
    estimates = {}
    for name, requests, first_workers, oracle_sizes in (
        ("P1-first-wave", 6272, 28, 1),
        ("P1", 50176, 224, 1),
        ("full", 301056, 1344, 3),
    ):
        estimates[name] = {
            "requests": requests, "engine_and_replay_seconds": phase_per_request * requests,
            "independent_certificate_audit_seconds": accepted_rate * audit_seconds * requests,
            "serialization_and_commits_seconds": requests * (commit_seconds + pack_seconds),
            "fresh_worker_count": first_workers,
            "worker_readiness_seconds_lower_estimate": first_workers * verified_setup,
            "external_startup_allowance_seconds": first_workers * 1.0,
            "synthetic_rechecks_seconds": fixture_requests * total_per_request,
            "oracle_seconds_coarse": 65 * oracle_sizes * oracle_rows_per_probe / len(development["oracle"])
            * audit_row_seconds_upper,
            "reporting_allowance_seconds": 60 if name != "full" else 180,
            "estimated_sqlite_bytes": round(requests * storage_per_request),
        }
        estimates[name]["estimated_wall_seconds"] = sum(
            value for field, value in estimates[name].items() if field.endswith("_seconds")
            or field == "worker_readiness_seconds_lower_estimate" or field == "oracle_seconds_coarse"
        )
    return {"development_receipt": file_entry(development_path), "calibration": file_entry(calibration_path),
            "observed_development_seconds": development["elapsed_seconds"], "observed_phases_seconds": phase_seconds,
            "method_latency": methods, "accepted_rate_in_smoke": accepted_rate,
            "calibrated_mean_audit_ms": audit_seconds * 1000, "calibrated_mean_pack_ms": pack_seconds * 1000,
            "calibrated_mean_commit_ms": commit_seconds * 1000, "estimates": estimates,
            "interpretation": "Linear projections from development cases. Reserved parse and proof workloads may differ."}


def stages(workload):
    ordered = sorted({capture["id"] for capture in workload["captures"]})
    expected = sorted(f"{label}-{number:02}" for label in ("normal", "anomaly") for number in range(1, 9))
    if ordered != expected or len(workload["population"]["enrolled"]) != 256:
        raise ValueError("Unexpected original capture groups")
    for name in ("P1", "P2", "P3"):
        if name == "P3":
            conditions = [list(item) for item in schedule.CONDITIONS if item[0] != 64]
        else:
            budget = "standard" if name == "P1" else "budgeted"
            conditions = [list(item) for item in schedule.CONDITIONS if item[0] == 64 and item[2] == budget]
        for number in range(1, 9):
            yield {"stage": name, "id": f"{name}.{number:02}", "conditions": conditions,
                   "captures": [f"anomaly-{number:02}", f"normal-{number:02}"]}


def wave_shards(wave):
    for phase, repeat in PASSES:
        for beta, trust, budget in wave["conditions"]:
            for method in schedule.ordered_methods(beta, trust, budget, phase, repeat):
                yield method, beta, trust, budget, phase, repeat


def wave_requests(workload, wave, shard):
    captures = set(wave["captures"])
    return (request for request in schedule.requests(workload, *shard) if request["capture"] in captures)


def bind_jobs(workload, wave):
    count = 0
    digest = sha256()
    for shard in wave_shards(wave):
        for request in wave_requests(workload, wave, shard):
            digest.update(bytes.fromhex(json_identity(request)))
            count += 1
    return {**wave, "requests": count, "ordered_job_ids_sha256": digest.hexdigest()}


def plan(manifest, data, results, development, calibration):
    identity, _, _ = schedule.verified_environment(manifest, MANIFEST_ID, data)
    waves = [bind_jobs(identity["workload"], wave) for wave in stages(identity["workload"])]
    scheduled = sum(wave["requests"] for wave in waves)
    if scheduled != identity["schedule"]["planned_requests"]:
        raise ValueError("Staged inventory differs from the frozen schedule")
    fixture_requests = sum(len(item["blocks"]) for item in identity["synthetic"]["fixtures"]) * 28
    body = {
        "format": SCOPE_FORMAT, "original_manifest_id": MANIFEST_ID, "original_manifest_file": file_entry(manifest),
        "runner": runner_identity(), "planned_requests": scheduled,
        "stage_counts": {stage: sum(w["requests"] for w in waves if w["stage"] == stage)
                         for stage in ("P1", "P2", "P3")},
        "wave_order": waves, "passes": [list(item) for item in PASSES],
        "strategy": ("Complete P1 first. Each deterministic wave contains one full capture of each historical class. "
                     "Run every original pass and method on the wave before advancing. Start P2 and P3 only in the "
                     "declared order and with an execution window sufficient for the next stage."),
        "first_open": "Keep a fresh worker per method, condition and capture wave, with the original job IDs.",
        "inferential_boundary": ("A completed wave is a matched interim sample. Evaluate the original workload gates "
                                 "only after completing all P1 waves."),
        "reporting": "Track stage completion solely by committed job IDs. Run frozen synthetic and integrity diagnostics separately.",
        "forecast": forecast(development, calibration, fixture_requests),
    }
    results.mkdir(mode=0o700)
    document = {"scope_id": json_identity(body), "identity": body}
    create_once(results / "execution-scope.json", document)
    return document


def load_scope(manifest, data, results, expected):
    scope_path = results / "execution-scope.json"
    document = read_json(scope_path)
    identity = document["identity"]
    if (set(document) != {"scope_id", "identity"} or document["scope_id"] != expected
            or json_identity(identity) != expected or scope_path.read_bytes() != canonical(document)
            or identity["format"] != SCOPE_FORMAT or identity["original_manifest_id"] != MANIFEST_ID
            or identity["runner"] != runner_identity() or identity["original_manifest_file"] != file_entry(manifest)):
        raise ValueError("Execution scope identity, tools or parent manifest differ")
    return document, schedule.verified_environment(manifest, MANIFEST_ID, data)


def scoped_database(path, expected, *, initialize=False):
    connection = schedule._database(path, MANIFEST_ID, init=initialize)
    try:
        with connection:
            if initialize:
                connection.execute("CREATE TABLE IF NOT EXISTS execution_scope (id TEXT PRIMARY KEY)")
                if not connection.execute("SELECT id FROM execution_scope").fetchone():
                    if connection.execute("SELECT 1 FROM results LIMIT 1").fetchone():
                        raise ValueError("Cannot adopt unscoped existing benchmark receipts")
                    connection.execute("INSERT INTO execution_scope VALUES (?)", (expected,))
            if connection.execute("SELECT id FROM execution_scope").fetchall() != [(expected,)]:
                raise ValueError("Receipt database belongs to another execution scope")
        return connection
    except BaseException:
        connection.close()
        raise


def worker(manifest, data, results, expected, wave_id, shard):
    document, (identity, settings, service) = load_scope(manifest, data, results, expected)
    wave = next(item for item in document["identity"]["wave_order"] if item["id"] == wave_id)
    if tuple(shard[-2:]) != PASSES[0] or shard not in wave_shards(wave):
        raise ValueError("Worker shard lies outside the allowed first-open wave")
    with closing(scoped_database(results / RESULTS_NAME, expected)) as connection:
        store = store_for(manifest.parent / "analyses", settings)
        for request in wave_requests(identity["workload"], wave, shard):
            schedule._run_request(connection, store, service.bundle, request)


def log(results, status):
    document = {"at_utc": datetime.now(UTC).isoformat(), **status}
    with (results / "execution-events.jsonl").open("ab") as stream:
        stream.write(canonical(document) + b"\n")
    print(json.dumps(document), flush=True)


def execute(manifest, data, results, expected, through):
    document, (identity, settings, service) = load_scope(manifest, data, results, expected)
    workload = identity["workload"]
    waves = document["identity"]["wave_order"]
    through_index = next(index for index, wave in enumerate(waves) if wave["id"] == through)
    started = perf_counter()
    with closing(sqlite3.connect(results / ".execution.sqlite3", timeout=0)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        with closing(scoped_database(results / RESULTS_NAME, expected, initialize=True)) as connection:
            store = store_for(manifest.parent / "analyses", settings)
            known = {job for job, in connection.execute("SELECT job FROM results")}
            log(results, {"event": "execution_started", "through": through, "previously_committed": len(known)})
            for wave in waves[:through_index + 1]:
                if bind_jobs(workload, {key: wave[key] for key in ("stage", "id", "conditions", "captures")}) != wave:
                    raise ValueError("Frozen wave and request inventory differ")
                wave_start = perf_counter()
                for shard in wave_shards(wave):
                    requests = list(wave_requests(workload, wave, shard))
                    jobs = {json_identity(request) for request in requests}
                    if jobs <= known:
                        continue
                    if shard[-2:] == PASSES[0]:
                        method, beta, trust, budget, _, _ = shard
                        subprocess.run([sys.executable, "-m", "tools.evidencecore_7_1b", "worker",
                                        *base_args(manifest, data, results), "--scope-id", expected,
                                        "--authorize-reserved", "--wave", wave["id"], "--method", method,
                                        "--beta", str(beta), "--trust", trust, "--budget", budget], check=True)
                    else:
                        for request in requests:
                            schedule._run_request(connection, store, service.bundle, request)
                    known.update(jobs)
                log(results, {"event": "wave_complete", "wave": wave["id"], "committed_total": len(known),
                              "elapsed_seconds": perf_counter() - wave_start})
    log(results, {"event": "execution_checkpoint", "through": through, "elapsed_seconds": perf_counter() - started})


def base_args(manifest, data, results):
    return ["--manifest", str(manifest), "--data-root", str(data), "--results", str(results)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "execute", "worker", "report"):
        cli = commands.add_parser(name)
        cli.add_argument("--manifest", type=Path, required=True)
        cli.add_argument("--data-root", type=Path, required=True)
        cli.add_argument("--results", type=Path, required=True)
        if name != "plan":
            cli.add_argument("--scope-id", required=True)
            cli.add_argument("--authorize-reserved", action="store_true", required=True)
        if name == "plan":
            cli.add_argument("--development", type=Path, required=True)
            cli.add_argument("--calibration", type=Path, required=True)
        elif name == "execute":
            cli.add_argument("--through", required=True, choices=[
                f"{stage}.{n:02}" for stage in ("P1", "P2", "P3") for n in range(1, 9)
            ])
        elif name == "worker":
            cli.add_argument("--wave", required=True)
            cli.add_argument("--method", required=True)
            cli.add_argument("--beta", type=int, required=True)
            cli.add_argument("--trust", required=True)
            cli.add_argument("--budget", required=True)
    args = parser.parse_args(argv)
    manifest, data, results = args.manifest.resolve(), args.data_root.resolve(), external(args.results)
    if results.is_relative_to(manifest.parent) or manifest.parent.is_relative_to(results) or results.is_relative_to(data):
        parser.error("The result directory must be separate from the workload and model")
    if args.command == "plan":
        print(json.dumps(plan(manifest, data, results, args.development.resolve(), args.calibration.resolve())["scope_id"]))
    elif args.command == "execute":
        execute(manifest, data, results, args.scope_id, args.through)
    elif args.command == "worker":
        worker(manifest, data, results, args.scope_id, args.wave,
               (args.method, args.beta, args.trust, args.budget, *PASSES[0]))
    else:
        from tools import evidencecore_7_1b as runner

        print(write_report(runner, manifest, data, results, args.scope_id))


if __name__ == "__main__":
    main()
