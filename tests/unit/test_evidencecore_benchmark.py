"""Workload freeze and comparative harness regressions using private tiny fixtures."""

from collections import Counter
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from random import Random

import pytest

from logintel.api.analysis_store import AnalysisStore
from logintel.api.config import Settings
from logintel.api.service import ModelService
from logintel.benchmark.__main__ import main
from logintel.benchmark.manifest import FORMAT, PASSES, inspect, publish
from logintel.benchmark.methods import (
    METHODS,
    audit_witness,
    method_inventory,
    optimal_cover,
    run_method,
    run_oracle,
)
from logintel.benchmark.reporting import (
    ADAPTIVE,
    compare,
    group_report,
    receipt_metrics,
)
from logintel.benchmark.schedule import (
    CONDITIONS,
    _database,
    _run_shard,
    build_report,
    ordered_methods,
)
from logintel.benchmark.workload import (
    check_aggregate,
    file_entry,
    rank,
    select_population,
    stream_source,
    subgroups,
)
from logintel.explainability.evidence import Posting, total_price
from logintel.explainability.oracle import _cheapest_cover
from logintel.explainability.witness import canonical
from logintel.features.schema import json_identity
from logintel.ingestion.session_store import (
    connect_store,
    initialize_store,
)
from logintel.ingestion.sessions import SessionBatch

TARGET = "blk_920"
LOCAL = "trusted-local"
STRICT = "whole-source-hash"


def raw(message, end=b"\n"):
    return f"081109 203518 143 INFO dfs.Test: {message}".encode() + end


@pytest.fixture
def uploaded(tmp_path, evidencecore_bundle):
    directory, manifest, *_ = evidencecore_bundle
    service = ModelService.load(directory, expected_id=manifest["bundle_id"])
    store = AnalysisStore(Settings(data_dir=tmp_path, analysis_storage_dir=tmp_path / "benchmark"))
    eligible = [raw(f"anomaly {TARGET}", b"\r\n")] + [raw(f"anomaly {TARGET}")] * 3
    context = raw(f"shared {TARGET} blk_921")
    source = eligible[0] + context + b"".join(eligible[1:]) + raw("café", b"")
    store.start()
    try:
        yield store, service.bundle, store.run(BytesIO(source), "development.log", service), source, eligible, context
    finally:
        store.close()


def test_population_is_ranked_and_stringent_about_known_reserved_identities():
    labels = [(f"blk_{i}", "Normal" if i % 2 else "Anomaly") for i in range(200)]
    direct = sorted((rank(block), block) for block, label in labels if rank(block)[0] >= 128 and label == "Normal")
    excluded = direct[0][1]
    chosen = select_population(labels, {"demo": (excluded,)}, per_class=17)
    assert chosen == select_population(reversed(labels), {"demo": (excluded,)}, per_class=17)
    assert chosen["excluded"][0]["partition"] == "reserved"
    enrolled = chosen["enrolled"]
    assert enrolled[0]["block_id"] == direct[1][1]
    assert all(int(row["digest"][:2], 16) >= 128 and row["block_id"] != excluded for row in enrolled)
    assert Counter(row["group"] for row in enrolled) == {"normal-01": 16, "normal-02": 1,
                                                         "anomaly-01": 16, "anomaly-02": 1}
    children = subgroups(enrolled[:16])
    assert all(children) and [item for child in children for item in child] == enrolled[:16]
    assert sum(sum(counts.values()) for pool, counts in chosen["pool_counts"].items() if pool != "eligible_reserved") == 200


def test_source_reconstruction_reads_raw_bytes_and_reconciles_original_positions(tmp_path):
    source = tmp_path / "source.log"
    data = [raw(f"café {TARGET} {TARGET}", b"\r\n"), raw(f"excluded {TARGET} blk_933"),
            f"bad {TARGET}\n".encode(), raw("other blk_933"), raw(f"final {TARGET}", b"")]
    source.write_bytes(b"".join(data))
    details, lines, retained = stream_source(source, tmp_path, [{"block_id": TARGET, "group": "normal-01"}], 65_536)
    assert (tmp_path / "normal-01.part").read_bytes() == data[0] + data[-1]
    assert details == {"sha256": sha256(source.read_bytes()).hexdigest(), "bytes": source.stat().st_size,
                       "physical_lines": 5, "excluded_records": {"candidate_multiple_blocks": 1,
                                                                 "candidate_malformed_header": 1,
                                                                 "no_enrolled_token": 1}}
    assert [line.number for line in lines["normal-01"]] == [1, 5]
    aggregate = retained[TARGET]
    db = tmp_path / "approved.sqlite3"
    with connect_store(db) as connection:
        initialize_store(connection)
        connection.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)", (
            TARGET, aggregate.first_timestamp.isoformat(), aggregate.last_timestamp.isoformat(), 1, 5, 2,
        ))
        batch = SessionBatch()
        from logintel.ingestion.parser import parse_line

        batch.add(parse_line(data[0], 1))
        batch.add(parse_line(data[-1], 5))
        for identifier, (component, template) in batch.templates.items():
            connection.execute("INSERT INTO event_templates VALUES (?,?,?,?)", (
                identifier, component, template, "hdfs-regex-v1",
            ))
        for identifier, count in aggregate.template_counts.items():
            connection.execute("INSERT INTO session_event_counts VALUES (?,?,?)", (TARGET, identifier, count))
        connection.execute("INSERT INTO session_severity_counts VALUES (?, 'INFO', 2)", (TARGET,))
        check_aggregate(connection, aggregate)
        with pytest.raises(ValueError, match="Original aggregate mismatch"):
            aggregate.last_line = 4
            check_aggregate(connection, aggregate)


def test_comparable_methods_replay_and_reconcile_same_contract(uploaded):
    store, bundle, analysis, whole, eligible, context = uploaded
    results = {spec.id: run_method(store, bundle, analysis, TARGET, STRICT, spec.id, 64, "standard") for spec in METHODS}
    assert results["metadata"]["status"] == "insufficient_evidence"
    assert results["metadata"]["execution"]["score_parity"] is True
    for name, result in results.items():
        counts = receipt_metrics(result, 64)
        assert counts["generation"]["hash_bytes"] == len(whole)
        assert counts["combined_cost"] == sum(
            counts[phase]["logical_bytes"] + 64 * counts[phase]["read_calls"] for phase in ("generation", "replay")
        )
        if name != "metadata":
            assert audit_witness(bundle, result)["status"] == "valid", name
            assert counts["replay"]["hash_bytes"] == len(whole)
            assert counts["score"] == bundle.threshold.hex()
    scan = receipt_metrics(results["b0-scan"], 64)["generation"]
    assert (scan["logical_bytes"], scan["read_calls"], scan["seeks"], scan["parsed_records"]) == (len(whole), 1, 0, 6)
    full = receipt_metrics(results["b1-full-context"], 64)["generation"]
    assert (full["selected_bytes"], full["context_bytes"], full["context_records"]) == (
        sum(map(len, eligible)), len(context), 1,
    )
    assert results["b1-full-context"]["witness_id"] == results["b1-full-eligible"]["witness_id"]
    assert results["b2-k3"]["execution"]["direct_fixed_k"] == "mixed_label_box"
    assert results["b2-k3"]["execution"]["fallback_reason"] == "mixed_label_box"
    assert results["b2-k5"]["execution"]["direct_fixed_k"] == "verified"
    assert results["b2-k5"]["execution"]["fallback_reason"] is None
    oracle = run_oracle(store, bundle, analysis, TARGET, 64)
    assert oracle["unrestricted"] == oracle["online_cap"]
    assert oracle["unrestricted"]["line_ids"] == (1, 3, 4, 5)
    assert oracle["unrestricted"]["cost"] == sum(map(len, eligible)) + len(context) + 64


def test_capped_cover_matches_independent_oracle_and_handles_long_records():
    random = Random(61)
    for beta in (0, 64, 4096):
        for _ in range(30):
            current = 0
            postings = []
            for n in range(8):
                current += random.randrange(100)
                length = random.randint(25, 120)
                postings.append(Posting(n + 1, current, length, "", "", "", 0))
                current += length
            plan = optimal_cover(postings, alpha=1, beta=beta, max_span=100)
            size, calls, count = total_price(plan, 100)
            assert count == len(postings)
            assert size + beta * calls == _cheapest_cover(postings, 1, beta, 100)


def test_manifest_publish_integrity_and_authorization(tmp_path, monkeypatch, capsys):
    stage, destination = tmp_path / "staged", tmp_path / "frozen"
    stage.mkdir()
    workload = {"population": {"enrolled": []}}
    workload_file = stage / "workload.json"
    workload_file.write_bytes(canonical(workload))
    identity = {"format": FORMAT, "methods": method_inventory(),
                "workload": workload, "files": {"workload.json": file_entry(workload_file)}}
    expected = json_identity(identity)
    document = {"manifest_id": expected, "identity": identity}
    with pytest.raises(OSError):
        missing_stage = tmp_path / "missing"
        publish(missing_stage, destination, document)
    assert not destination.exists()
    path = publish(stage, destination, document)
    assert inspect(path, expected, check_code=False) == document
    with pytest.raises(FileExistsError):
        publish(stage, destination, document)
    assert path.read_bytes() == canonical(document)
    with pytest.raises(ValueError, match="identity mismatch"):
        inspect(path, "0" * 64, check_code=False)
    (destination / "workload.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="file differs"):
        inspect(path, expected, check_code=False)
    identity["methods"][0]["strategy"] = "full"
    changed = json_identity(identity)
    path.write_bytes(canonical({"manifest_id": changed, "identity": identity}))
    with pytest.raises(ValueError, match="method inventory"):
        inspect(path, changed, check_code=False)
    monkeypatch.setattr("logintel.benchmark.__main__.execute", lambda *a, **kw: pytest.fail("Execution was invoked"))
    results = tmp_path / "results"
    with pytest.raises(SystemExit, match="2"):
        main(["execute", str(path), "--expected-id", expected, "--data-root", str(tmp_path), "--results", str(results)])
    assert "--authorize-reserved" in capsys.readouterr().err
    assert not results.exists()


def test_order_is_seeded_per_condition_and_exhaustive():
    for condition in CONDITIONS:
        order = ordered_methods(*condition, "warm", 1)
        assert set(order) == {item.id for item in METHODS}
        assert order == ordered_methods(*condition, "warm", 1)
        assert order != ordered_methods(*condition, "warm", 2)


def test_synthetic_schedule_is_resumable_and_reports_all_passes(uploaded, tmp_path, monkeypatch):
    store, bundle, analysis, whole, _, _ = uploaded
    expected = "a" * 64
    output = tmp_path / "receipts.sqlite3"
    condition = (64, LOCAL, "standard")
    monkeypatch.setattr("logintel.benchmark.schedule.CONDITIONS", (condition,))
    population = {"enrolled": [{"block_id": TARGET, "analysis_id": analysis, "capture": "fixture",
                                "group": "fixture", "prediction": "anomalous", "score": bundle.threshold.hex()}],
                  "near_margin": {"anomalous": [TARGET]}}
    workload = {"population": population, "captures": [
        {"id": "fixture", "ingestion_seconds": 0.02, "bytes": len(whole), "index": {"bytes": 512}},
    ]}
    count = len(METHODS) * len(PASSES)
    identity = {"workload": workload, "schedule": {"planned_requests": count}}
    with closing(_database(output, expected, init=True)) as connection:
        _run_shard(connection, store, bundle, workload, METHODS[0].id, *condition, *PASSES[0])
    with closing(_database(output, expected, init=True)) as connection:
        for phase, repeat in PASSES:
            for method in ordered_methods(*condition, phase, repeat):
                _run_shard(connection, store, bundle, workload, method, *condition, phase, repeat)
        report = build_report(connection, store, bundle, identity, [{"passed": True}], [])
    assert count == report["comparative_requests"]
    group = report["conditions"]["64/trusted-local/standard"]
    assert group["gates"]["correctness"]
    assert group["empty_classification"] == {"insufficient": 1}
    assert group["oracle"]["instances"][TARGET]["status"] == "optimal"
    assert group["amortization"]["fixture"]["10"]["ingestion_seconds_per_investigation"] == 0.002
    with pytest.raises(ValueError, match="different frozen benchmark"):
        _database(output, "b" * 64)


def _row(method, block, label, cost, *, status="certified"):
    return {"request": {"method": method, "block": block, "capture": block, "prediction": label, "scorable": True,
                        "integrity_valid": True},
            "metrics": {"status": status, "mode": "partial", "decision": label, "fallback_status": None,
                        "fallback_reason": None, "direct_fixed_k": None, "generation_cost": cost,
                        "combined_cost": cost * 2, "end_to_end_ns": 100,
                        "generation": {"logical_bytes": cost, "read_calls": 1},
                        "replay": {"logical_bytes": cost, "read_calls": 1}},
            "stable": True, "audits_valid": True, "parity_all": True, "repetitions": 5}


def test_gates_keep_failures_in_totals_and_pair_by_case():
    blocks = {"A": "anomalous", "N": "normal"}
    controls = [name for name in ADAPTIVE if name != "joint-online"]
    rows = [_row(name, block, label, 100 if name == "joint-online" else 125)
            for name in ("joint-online", *controls) for block, label in blocks.items()]
    expected = len(rows)
    report = group_report(rows, dict.fromkeys(blocks, "insufficient"), {}, integrity_passed=True,
                          expected_requests=expected)
    assert report["passed"]
    assert report["comparisons"]["b3-one-pass"]["reductions"]["generation_cost"] == 0.2
    rows[0] = _row("joint-online", "A", "anomalous", 99, status="budget_exhausted")
    report = group_report(rows, dict.fromkeys(blocks, "insufficient"), {}, integrity_passed=True,
                          expected_requests=expected)
    assert not report["passed"] and not report["gates"]["coverage"] and not report["gates"]["acquisition"]
    paired = compare(rows[:2], rows[2:4])
    assert paired["jointly_successful"] == paired["excluded_from_success_pairs"] == 1
    assert paired["all_pair_differences"]["generation_cost"]["difference"] == -51
