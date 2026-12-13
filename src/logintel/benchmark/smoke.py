"""Development-only checks using fixtures and the approved previous training trace."""

from collections import Counter
from io import BytesIO
from itertools import product
from time import perf_counter

from logintel.explainability.limits import TRUST_POLICIES
from logintel.explainability.witness import canonical
from logintel.ingestion.parser import ParsedLogRecord, parse_line

from .fixtures import install_fixtures, integrity_suite
from .manifest import external, model_service, store_for
from .methods import METHODS, audit_witness, run_method, run_oracle
from .reporting import receipt_metrics
from .workload import DEMONSTRATIONS, file_entry, rank

TRACE_SHA = "fb4c0d213604cd4abb7cdeb830301e4cff2d772022bb21add26608fbb1684f92"


def development_trace(trace, store, service):
    if file_entry(trace)["sha256"] != TRACE_SHA:
        raise ValueError("Expected the original independently retained approved training trace")
    approved = set(DEMONSTRATIONS["training-trace (Tasks 4.2–5.2, retained 69-line upload)"])
    blocks = set()
    upload = BytesIO()
    with trace.open("rb") as source:
        for number, raw in enumerate(source, 1):
            event = parse_line(raw, number)
            if not isinstance(event, ParsedLogRecord) or len(event.block_ids) != 1:
                raise ValueError("Unexpected development trace record")
            block = event.block_ids[0]
            if block not in approved:
                raise ValueError("Unexpected development trace identity")
            if rank(block)[0] < 128:
                blocks.add(block)
                upload.write(raw)
    upload.seek(0)
    analysis = store.run(upload, "prior-development-training-trace.log", service)
    return {"id": "prior-development-training-trace", "analysis_id": analysis, "blocks": sorted(blocks),
            "input_trace_sha256": TRACE_SHA, "subset_eligible_events": store.summary(analysis).diagnostics.eligible_events}


def smoke(data, destination, trace=None):
    started = perf_counter()
    destination = external(destination)
    destination.mkdir(mode=0o700)
    settings, service = model_service(data)
    store = store_for(destination / "analyses", settings)
    store.start()
    try:
        suite = install_fixtures(store, service)
        fixtures = list(suite["fixtures"])
        if trace is not None:
            fixtures.append(development_trace(trace, store, service))
        integrity = integrity_suite(store, service.bundle, suite, destination)
        rows, oracles = [], []
        for fixture in fixtures:
            analysis = fixture["analysis_id"]
            for block in fixture["blocks"]:
                if any(row["block"] == block and row["fixture"] == fixture["id"] for row in oracles):
                    raise ValueError("Duplicate synthetic session")
                # The evidence-only session exercises explicit unscorable results in every comparator.
                if block != "blk_7110":
                    oracle = run_oracle(store, service.bundle, analysis, block, 64)
                    oracles.append({"fixture": fixture["id"], "block": block, **oracle})
                for spec, trust in product(METHODS, TRUST_POLICIES):
                    result = run_method(store, service.bundle, analysis, block, trust, spec.id, 64, "standard")
                    audit = audit_witness(service.bundle, result)
                    metrics = receipt_metrics(result, 64)
                    if (audit["status"] == "invalid" or metrics["exact_score_parity"] is False
                            or (block == "blk_7110" and metrics["status"] != "unscorable")
                            or (block != "blk_7110" and spec.id != "metadata" and metrics["status"] != "certified")):
                        raise ValueError((fixture["id"], block, spec.id, trust, metrics["status"], metrics["cause"]))
                    rows.append({"fixture": fixture["id"], "block": block, "method": spec.id, "trust": trust,
                                 "audit": audit, "metrics": metrics, "result": result})
        if not all(case["passed"] for case in integrity):
            raise ValueError(f"Integrity probe outcomes differ from their declared trust cases: {integrity}")
        reference = next(item for item in fixtures if item["id"] == "coalesced-other-session")
        long = next(item for item in fixtures if item["id"] == "bounded-long")
        sensitivity = []
        for method, beta in product(("b1-full-eligible", "b3-one-pass", "b4-lowest-bytes", "joint-online"), (0, 4096)):
            result = run_method(store, service.bundle, reference["analysis_id"], reference["blocks"][0],
                                "trusted-local", method, beta, "standard")
            metrics = receipt_metrics(result, beta)
            if audit_witness(service.bundle, result)["status"] != "valid":
                raise ValueError("Sensitivity smoke failed independent verification")
            sensitivity.append({"method": method, "beta": beta, "metrics": metrics})
        budget = run_method(store, service.bundle, long["analysis_id"], long["blocks"][0],
                            "whole-source-hash", "joint-online", 64, "budgeted")
        budget_metrics = receipt_metrics(budget, 64)
        if budget_metrics["status"] != "budget_exhausted" or budget_metrics["generation"]["read_calls"]:
            raise ValueError("Strict over-budget whole-source hash was attempted")
    finally:
        store.close()
    out = destination / "development-smoke.json"
    report = {"format": "evidencecore-development-smoke/1", "elapsed_seconds": perf_counter() - started,
              "fixture_inventory": fixtures, "synthetic_boundary": suite["boundary"], "integrity": integrity,
              "requests": len(rows), "statuses": dict(Counter(row["metrics"]["status"] for row in rows)),
              "audited_certificates": sum(row["audit"]["status"] == "valid" for row in rows),
              "oracle": oracles, "receipts": rows, "sensitivity": sensitivity, "strict_budget_probe": budget_metrics}
    with out.open("xb") as stream:
        stream.write(canonical(report))
    return out, {key: report[key] for key in ("elapsed_seconds", "requests", "statuses", "audited_certificates")}
