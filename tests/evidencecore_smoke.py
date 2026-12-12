"""Reproduce Task 6.2 on a new private catalog using only synthetic HDFS uploads."""

import argparse
import json
import os
import sqlite3
from collections import Counter
from io import BytesIO
from math import inf, nextafter
from pathlib import Path

from scipy.special import expit, logit

from logintel.api.analysis_store import INDEX_NAME, SOURCE_NAME, AnalysisStore
from logintel.api.config import PRIMARY_BUNDLE_ID, Settings
from logintel.api.service import ModelService
from logintel.explainability.evidence import Receipt, reconcile
from logintel.explainability.limits import Limits
from logintel.explainability.oracle import audit_box, minimum_witness
from logintel.explainability.planner import Planner, generate
from logintel.explainability.verifier import verify
from logintel.explainability.witness import canonical
from logintel.features.extraction import FeatureInput, extract_row
from logintel.ingestion.parser import ParsedLogRecord, iter_records, parse_line
from logintel.ingestion.sessions import SessionAggregate


def line(component, message, *, terminator=b"\n", padding=0):
    return b" " * padding + f"081109 203518 143 INFO {component}: {message}".encode() + terminator


def positive(block, *, end=b"\n", path="/one"):
    return line("dfs.FSDataset", f"Deleting block {block} file {path}", terminator=end)


def negative(block, *, end=b"\n"):
    return line("dfs.FSNamesystem", f"BLOCK* NameSystem.delete: {block} is added to invalidSet of 10.0.0.1:123",
                terminator=end)


def check_source(raw, bundle, block, witness):
    trusted = witness["semantic"]
    aggregate = None
    for event in iter_records(BytesIO(raw)):
        if isinstance(event, ParsedLogRecord) and event.block_ids == (block,):
            if aggregate is None:
                aggregate = SessionAggregate.from_event(event)
            else:
                aggregate.add(event)
    extracted = extract_row(FeatureInput.from_aggregate(aggregate), bundle.schema)
    ceiling = [0] * bundle.schema.dimension
    for col, count in zip(extracted.columns, extracted.values, strict=True):
        ceiling[col] = count
    assert trusted["ceiling"] == ceiling
    prediction = bundle.predict(aggregate)
    assert prediction.anomaly_score.hex() == trusted["full"]["score"]
    assert prediction.is_anomaly == (trusted["full"]["label"] == "anomalous")
    proof = audit_box(bundle, ceiling, trusted["verified"])
    assert proof.agrees(bundle.threshold, prediction.is_anomaly)
    assert trusted["bounds"]["score"] == [proof.minimum.hex(), proof.maximum.hex()]
    assert trusted["bounds"]["completions_evaluated"] == proof.completions
    return proof.completions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private_directory", type=Path, help="New directory outside the repository and OneDrive")
    args = parser.parse_args()
    out = args.private_directory.resolve()
    if out.exists():
        parser.error("Choose a new private directory")
    settings = Settings.from_env().model_copy(update={"analysis_storage_dir": out / "analyses"})
    store = AnalysisStore(settings)
    service = ModelService.load(settings.bundle_directory, expected_id=PRIMARY_BUNDLE_ID)
    bundle = service.bundle
    store.start()
    results = {}

    def upload(raw, name):
        return store.run(BytesIO(raw), name, service)

    def run(name, analysis, block, trust="trusted-local", expected=None, raw=None, **kwargs):
        result = generate(store, bundle, analysis, block, trust, **kwargs)
        witness_id = result["witness_id"]
        if witness_id is not None:
            semantic = result["semantic"]
            mode = semantic["result"]["evidence_mode"]
            assert mode == expected, (name, mode, result)
            if mode == "partial":
                assert 0 < len(semantic["records"]) < semantic["full"]["eligible_count"]
                assert semantic["full"]["label"] == name.split("_")[0]
            result["audit_rows"] = check_source(raw, bundle, block, result)
            result["fresh_verify"] = verify(store, bundle, analysis, block, trust, canonical({key: result[key] for key in ("semantic", "witness_id", "execution")}),
                                            expected_id=witness_id)
            assert result["fresh_verify"]["status"] == "verified", result["fresh_verify"]
            path = out / f"{name}.json"
            path.write_bytes(canonical({key: result[key] for key in ("semantic", "witness_id", "execution")}))
        else:
            assert result["status"] == expected, (name, result)
        results[name] = {"analysis_id": analysis, "block": block, "result": result}

    try:
        anomalous, normal, empty, corrupt, comparison = ("blk_620", "blk_621", "blk_622", "blk_623", "blk_624")
        a = (positive(anomalous, end=b"\r\n") + positive(anomalous) + negative(anomalous)
             + line("dfs.Test", f"café {anomalous} {anomalous}")
             + line("dfs.Test", f"other {anomalous}", terminator=b""))
        n = positive(normal) + negative(normal) + negative(normal) + line("dfs.Test", f"unseen {normal}", terminator=b"")
        e = negative(empty) + negative(empty) + line("dfs.Test", f"unseen {empty}")
        c = negative(corrupt) + line("dfs.Test", "other blk_625")
        x = (line("dfs.DataNode$BlockReceiver",
                  f"Changing block file offset of block {comparison} from 0 to 48693248 meta file offset to 380423",
                  padding=486) + positive(comparison) + line("dfs.Test", "gap")
             + positive(comparison) + negative(comparison, end=b""))
        for raw, expected_columns in ((a, {2: 2, 58: 1, 84: 2}), (n, {2: 1, 58: 2, 84: 1}),
                                      (x, {24: 1, 2: 2, 58: 1})):
            vocab = bundle.schema.vocabulary
            physical = list(iter_records(BytesIO(raw)))
            seen = Counter(vocab.indices.get(event.template_id, vocab.unknown_index) for event in physical
                           if isinstance(event, ParsedLogRecord) and event.block_ids)
            assert seen == expected_columns, seen

        aid, nid, eid, cid, xid = (upload(raw, f"{block}.log") for raw, block in
                                  zip((a, n, e, c, x), (anomalous, normal, empty, corrupt, comparison), strict=True))
        run("anomalous_partial", aid, anomalous, expected="partial", raw=a)
        run("normal_partial", nid, normal, expected="partial", raw=n)
        run("index_only", eid, empty, expected="index_only", raw=e)
        run("full_fallback", aid, anomalous, expected="full", raw=a, limits=Limits(completions=1))
        run("budget", aid, anomalous, expected="budget_exhausted", limits=Limits(logical_bytes=0))
        run("strict_hash", eid, empty, "whole-source-hash", expected="index_only", raw=e)
        run("strict_budget", eid, empty, "whole-source-hash", expected="budget_exhausted", limits=Limits(logical_bytes=0))
        run("anomalous_joint_layout", xid, comparison, expected="partial", raw=x)
        run("anomalous_contribution_layout", xid, comparison, expected="partial", raw=x,
            planner=Planner(strategy="contribution", simulate=True))
        report = results["anomalous_joint_layout"]["result"]
        control = results["anomalous_contribution_layout"]["result"]

        def acquisition(result):
            return sum(phase["logical_bytes"] + 64 * phase["read_calls"] for phase in result["execution"]["phases"])

        with store.open_evidence_index(xid) as index:
            context = reconcile(index, bundle, comparison, index.summary.diagnostics.physical_lines, Receipt("oracle"))
        assert acquisition(report) < acquisition(control)
        results["layout"] = {
            "joint_cost": acquisition(report), "contribution_cost": acquisition(control),
            "oracle": minimum_witness(bundle, context.postings, True, completion_cap=256),
        }
        source = out / "analyses" / eid / SOURCE_NAME
        stat = source.stat()
        updated = e.replace(b"10.0.0.1", b"10.0.0.9", 1)
        assert updated != e and len(updated) == len(e)
        assert parse_line(updated.splitlines()[0]).template_id == parse_line(e.splitlines()[0]).template_id
        source.write_bytes(updated)
        os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        run("mutated_local", eid, empty, expected="index_only", raw=updated)
        run("mutated_strict", eid, empty, "whole-source-hash", expected="integrity_failure")
        previous = (out / "strict_hash.json").read_bytes()
        strict_replay = verify(store, bundle, eid, empty, "whole-source-hash", previous,
                               expected_id=results["strict_hash"]["result"]["witness_id"])
        assert strict_replay["status"] == "integrity_failure"
        results["strict_replay_after_edit"] = strict_replay
        index = out / "analyses" / cid / INDEX_NAME
        with sqlite3.connect(index) as connection:
            connection.execute("UPDATE session_templates SET event_count = event_count + 1 WHERE block_id = ?", (corrupt,))
        run("index_count_corruption", cid, corrupt, expected="integrity_failure")
        h = float(logit(bundle.threshold))
        predecessor = nextafter(h, -inf)
        lower = h
        for _ in range(87):
            lower = nextafter(lower, -inf)
        assert float(expit(predecessor)) == bundle.threshold > float(expit(lower))
        results["predecessor"] = {"threshold": bundle.threshold.hex(), "logit": h.hex(),
                                  "predecessor": predecessor.hex(), "score": float(expit(predecessor)).hex(),
                                  "predecessor_87_score": float(expit(lower)).hex()}
        (out / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(out / "results.json")
    finally:
        store.close()


if __name__ == "__main__":
    main()
