"""Frozen execution order and resumable private result receipts."""

import json
import sqlite3
import subprocess
import sys
import zlib
from collections import Counter
from contextlib import closing
from itertools import product
from pathlib import Path
from random import Random

from logintel.explainability.bounds import numeric_profile
from logintel.explainability.limits import TRUST_POLICIES
from logintel.explainability.oracle import _score
from logintel.explainability.witness import canonical
from logintel.features.schema import json_identity

from .fixtures import integrity_suite
from .manifest import (
    PASSES,
    external,
    inspect,
    model_identity,
    model_service,
    runtime_identity,
    store_for,
)
from .methods import BETAS, BUDGETS, METHODS, audit_witness, run_method, run_oracle
from .reporting import (
    amortization,
    collapse_warm,
    distribution,
    group_report,
    receipt_metrics,
    summarize,
)

RECEIPT_FORMAT = "evidencecore-benchmark-receipt/1"
DATABASE = "receipts.sqlite3"
CONDITIONS = tuple(product(BETAS, TRUST_POLICIES, BUDGETS))
_CREATE = """
CREATE TABLE IF NOT EXISTS authority(id TEXT PRIMARY KEY, format TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS results(
    job TEXT PRIMARY KEY, pass TEXT NOT NULL, beta INTEGER NOT NULL, trust TEXT NOT NULL, budget TEXT NOT NULL,
    summary BLOB NOT NULL, evidence BLOB NOT NULL
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS result_condition ON results(pass, beta, trust, budget);
CREATE TABLE IF NOT EXISTS diagnostics(id TEXT PRIMARY KEY, payload BLOB NOT NULL) WITHOUT ROWID;
"""


def ordered_methods(beta, trust, budget, phase, repeat):
    methods = [method.id for method in METHODS]
    Random(f"61|{beta}|{trust}|{budget}|{phase}|{repeat}").shuffle(methods)
    return methods


def requests(workload, method, beta, trust, budget, phase, repeat):
    opened = set()
    for member in workload["population"]["enrolled"]:
        analysis = member.get("analysis_id")
        yield {"method": method, "beta": beta, "trust": trust, "budget": budget, "pass": phase, "repeat": repeat,
               "block": member["block_id"], "analysis": analysis, "capture": member.get("capture", member["group"]),
               "prediction": member.get("prediction"), "original_score": member.get("score"), "scorable": bool(analysis),
               "integrity_valid": True, "first_analysis_open_scheduled": phase == PASSES[0][0] and analysis not in opened}
        opened.add(analysis)


def _pack(value):
    return zlib.compress(canonical(value), level=3)


def _unpack(buffer):
    return json.loads(zlib.decompress(buffer))


def _database(path, expected, *, init=False):
    connection = sqlite3.connect(path if init else path.as_uri() + "?mode=rw", uri=not init)
    try:
        if init:
            connection.executescript("BEGIN IMMEDIATE;\n" + _CREATE)
            if not connection.execute("SELECT 1 FROM authority LIMIT 1").fetchone():
                connection.execute("INSERT INTO authority VALUES (?, ?)", (expected, RECEIPT_FORMAT))
            connection.commit()
        if connection.execute("SELECT id, format FROM authority").fetchall() != [(expected, RECEIPT_FORMAT)]:
            raise ValueError("Receipt database belongs to a different frozen benchmark")
        return connection
    except BaseException:
        connection.close()
        raise


def _run_request(connection, store, bundle, request):
    job = json_identity(request)
    if connection.execute("SELECT 1 FROM results WHERE job=?", (job,)).fetchone():
        return
    beta, trust, budget = (request[key] for key in ("beta", "trust", "budget"))
    if request["analysis"] is None:
        result = {"status": "unsupported_input", "causes": ["enrollment_shortfall"], "witness_id": None,
                  "execution": {"phases": [], "score_parity": None, "fallback_reason": None}}
    else:
        result = run_method(store, bundle, request["analysis"], request["block"], trust, request["method"], beta, budget)
    metrics, audit = receipt_metrics(result, beta), audit_witness(bundle, result)
    if metrics["exact_score_parity"] and (metrics["score"], metrics["decision"]) != (
        request["original_score"], request["prediction"],
    ):
        metrics["exact_score_parity"] = False
    summary = {"format": RECEIPT_FORMAT, "job": job, "request": request, "metrics": metrics, "audit": audit}
    with connection:
        connection.execute("INSERT INTO results VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (job, request["pass"], beta, trust, budget, _pack(summary), _pack(result)))


def _run_shard(connection, store, bundle, workload, method, beta, trust, budget, phase, repeat):
    for request in requests(workload, method, beta, trust, budget, phase, repeat):
        _run_request(connection, store, bundle, request)


def verified_environment(path, expected, data):
    document = inspect(path, expected)
    settings, service = model_service(data)
    identity = document["identity"]
    if model_identity(settings, service.bundle) != identity["model"] or runtime_identity(service.bundle) != identity["runtime"]:
        raise ValueError("Frozen bundle or numerical runtime differs")
    return identity, settings, service


def first_worker(path, expected, data, results, method, beta, trust, budget):
    identity, settings, service = verified_environment(path, expected, data)
    with closing(_database(results / DATABASE, expected)) as connection:
        store = store_for(path.parent / "analyses", settings)
        _run_shard(connection, store, service.bundle, identity["workload"], method, beta, trust, budget, *PASSES[0])


def _diagnostic(connection, name, operation):
    existing = connection.execute("SELECT payload FROM diagnostics WHERE id=?", (name,)).fetchone()
    if existing:
        return _unpack(existing[0])
    result = operation()
    with connection:
        connection.execute("INSERT INTO diagnostics VALUES (?, ?)", (name, _pack(result)))
    return result


def _separate_fixtures(identity, root, bundle, connection, scratch):
    suite = identity["synthetic"]
    integrity = _diagnostic(connection, "integrity", lambda: integrity_suite(root, bundle, suite, scratch))
    results = []
    for fixture in suite["fixtures"]:
        for block, method, trust in product(fixture["blocks"], METHODS, TRUST_POLICIES):
            key = f"synthetic/{fixture['id']}/{block}/{method.id}/{trust}"

            def evaluate(analysis=fixture["analysis_id"], block=block, trust=trust, method=method.id):
                result = run_method(root, bundle, analysis, block, trust, method, 64, "standard")
                return {"result": result, "audit": audit_witness(bundle, result)}

            item = _diagnostic(connection, key, evaluate)
            results.append({"method": method.id, "fixture": fixture["id"], "block": block, "trust": trust,
                            "metrics": receipt_metrics(item["result"], 64), "audit": item["audit"]})
    return integrity, results


def _empty_states(connection, bundle, store, workload, warm):
    certified = {row["request"]["block"] for row in warm
                 if row["request"]["method"] == "metadata" and row["metrics"]["status"] == "certified"}
    result = {}
    for member in workload["population"]["enrolled"]:
        block = member["block_id"]
        if block in certified:
            result[block] = "certified"
        elif "analysis_id" in member:

            def refute(analysis=member["analysis_id"], block=block):
                from logintel.explainability.evidence import Receipt
                from logintel.explainability.limits import DEFAULT_LIMITS
                from logintel.explainability.verifier import open_verified_session

                with open_verified_session(store, bundle, analysis, block, "trusted-local",
                                           DEFAULT_LIMITS, Receipt("empty-audit/1")) as (session, _, scorer, _):
                    counts = tuple(count if (weight < 0 if session.anomalous else weight > 0) else 0
                                   for count, weight in zip(session.ceiling, scorer.weights, strict=True))
                    score = _score(bundle, counts)
                    state = "insufficient" if (score >= bundle.threshold) != session.anomalous else "unresolved"
                    return {"state": state, "admitted_row": counts, "exact_score": score.hex()}

            result[block] = _diagnostic(connection, f"empty/{block}", refute)["state"]
    return result


def _oracle_results(connection, store, bundle, workload, beta, warm):
    oracle = {}
    for member in workload["population"]["enrolled"]:
        if "analysis_id" not in member:
            continue
        analysis, block = member["analysis_id"], member["block_id"]
        oracle[block] = _diagnostic(connection, f"oracle/{beta}/{block}",
                                    lambda analysis=analysis, block=block: run_oracle(store, bundle, analysis, block, beta))
    comparisons = {}
    for method in METHODS:
        gaps = {"unrestricted": [], "online_cap": []}
        ratios = {"unrestricted": [], "online_cap": []}
        for row in warm:
            request, metrics = row["request"], row["metrics"]
            optima = oracle.get(request["block"], {})
            if request["method"] != method.id or metrics["status"] != "certified" or optima.get("status") != "optimal":
                continue
            cost = metrics["generation_cost"] - metrics["generation"]["dedicated_hash_bytes"] - beta * metrics["generation"][
                "dedicated_hash_calls"
            ]
            for key, values in gaps.items():
                optimal = optima[key]["cost"]
                values.append(cost - optimal)
                if optimal:
                    ratios[key].append(cost / optimal)
        comparisons[method.id] = {
            key: {"excess_cost": distribution(gaps[key]), "ratio": distribution(ratios[key]),
                  "zero_optimum": len(gaps[key]) - len(ratios[key])} for key in gaps
        }
    return {"instances": oracle, "comparisons": comparisons, "statuses": dict(Counter(v["status"] for v in oracle.values()))}


def build_report(connection, store, bundle, identity, integrity, synthetic):
    workload = identity["workload"]
    reports = {}
    empty_states = None
    valid_integrity = all(item["passed"] for item in integrity)
    valid_synthetic = all(row["audit"]["status"] != "invalid" and row["metrics"]["exact_score_parity"] is not False
                          for row in synthetic)
    count = connection.execute("SELECT count(*) FROM results").fetchone()[0]
    if count != identity["schedule"]["planned_requests"]:
        raise ValueError("Schedule has missing or unexpected receipts")
    for beta, trust, budget in CONDITIONS:
        warm = collapse_warm(_unpack(row[0]) for row in connection.execute(
            "SELECT summary FROM results WHERE pass='warm' AND beta=? AND trust=? AND budget=?", (beta, trust, budget),
        ))
        if empty_states is None:
            empty_states = _empty_states(connection, bundle, store, workload, warm)
        first_open = [_unpack(row[0]) for row in connection.execute(
            "SELECT summary FROM results WHERE pass=? AND beta=? AND trust=? AND budget=?",
            (PASSES[0][0], beta, trust, budget),
        )]
        warm_up = (_unpack(row[0]) for row in connection.execute(
            "SELECT summary FROM results WHERE pass='warm-up' AND beta=? AND trust=? AND budget=?", (beta, trust, budget),
        ))
        identity_by_pair = {(row["request"]["method"], row["request"]["block"]):
                           (row["metrics"]["status"], row["metrics"]["witness_id"]) for row in warm}
        other_pass_ok = all(
            row["audit"]["status"] != "invalid"
            and (not row["request"]["scorable"] or row["metrics"]["exact_score_parity"] is True)
            and (row["metrics"]["status"], row["metrics"]["witness_id"]) == identity_by_pair.get(
                (row["request"]["method"], row["request"]["block"]),
            ) for row in (*first_open, *warm_up)
        )
        report = group_report(warm, empty_states, workload["population"]["near_margin"],
                              integrity_passed=valid_integrity and valid_synthetic and other_pass_ok,
                              expected_requests=len(METHODS) * len(workload["population"]["enrolled"]))
        report["first_open"] = {method.id: summarize([
            row for row in first_open if row["request"]["method"] == method.id
        ]) for method in METHODS}
        report["oracle"] = _oracle_results(connection, store, bundle, workload, beta, warm)
        report["amortization"] = amortization(workload["captures"], warm)
        reports[f"{beta}/{trust}/{budget}"] = report
    return {"format": "evidencecore-benchmark-report/1", "comparative_requests": count, "conditions": reports,
            "synthetic": synthetic, "integrity": integrity, "model": identity.get("model"),
            "runtime": identity.get("runtime"), "schedule": identity["schedule"],
            "analysis_catalog_bytes": identity.get("files", {}).get("analyses/catalog.sqlite3", {}).get("bytes"),
            "capture_storage": [{field: capture[field] for field in ("id", "bytes", "index", "ingestion_seconds")}
                                for capture in workload["captures"]]}


def execute(path: Path, expected: str, data: Path, results: Path, *, authorized: bool):
    if not authorized:
        raise PermissionError("Reserved execution requires --authorize-reserved and the expected manifest ID")
    path, results = path.resolve(), external(results)
    if results.is_relative_to(path.parent) or path.parent.is_relative_to(results) or results.is_relative_to(data.resolve()):
        raise ValueError("Choose a result directory separate from the workload and model artifacts")
    identity, settings, service = verified_environment(path, expected, data)
    results.mkdir(mode=0o700, exist_ok=True)
    with closing(sqlite3.connect(results / ".execution.sqlite3", timeout=0)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        output = results / DATABASE
        with closing(_database(output, expected, init=True)) as connection:
            store = store_for(path.parent / "analyses", settings)
            synthetic = store_for(path.parent / "synthetic", settings)
            for phase, repeat in PASSES:
                for beta, trust, budget in CONDITIONS:
                    for method in ordered_methods(beta, trust, budget, phase, repeat):
                        if phase == PASSES[0][0]:
                            first = requests(identity["workload"], method, beta, trust, budget, phase, repeat)
                            outstanding = any(not connection.execute("SELECT 1 FROM results WHERE job=?",
                                                                    (json_identity(job),)).fetchone() for job in first)
                            if outstanding:
                                subprocess.run([sys.executable, "-m", "logintel.benchmark", "_first-open",
                                                str(path), "--expected-id", expected, "--data-root", str(data),
                                                "--results", str(results), "--authorize-reserved", method, str(beta),
                                                trust, budget], check=True)
                        else:
                            _run_shard(connection, store, service.bundle, identity["workload"], method,
                                       beta, trust, budget, phase, repeat)
            with numeric_profile(service.bundle):
                integrity, fixtures = _separate_fixtures(identity, synthetic, service.bundle, connection, results)
                report = build_report(connection, store, service.bundle, identity, integrity, fixtures)
            staged = results / "report.json.part"
            staged.write_bytes(canonical({"manifest_id": expected, **report}))
            staged.replace(results / "report.json")
    return results / "report.json"
