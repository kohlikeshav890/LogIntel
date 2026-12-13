"""Separate deterministic correctness and layout fixtures for the frozen bundle."""

import io
import os
import shutil
import sqlite3
from contextlib import closing
from hashlib import sha256
from math import inf, nextafter
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from scipy.special import expit, logit

from logintel.api.analysis_store import (
    CATALOG_NAME,
    INDEX_NAME,
    SOURCE_NAME,
    AnalysisStore,
)
from logintel.explainability.bounds import CountScorer, numeric_profile
from logintel.explainability.verifier import verify
from logintel.explainability.witness import canonical
from logintel.features.schema import json_identity

from .methods import run_method
from .workload import file_entry

SEED = 61
INTEGRITY = {
    "wrong_schema": "index binding mismatch",
    "wrong_model": "index binding mismatch",
    "stored_score": "exact original score mismatch",
    "counts": "aggregate reconciliation mismatch",
    "eligibility": "inconsistent predictive flag",
    "byte_span": "invalid indexed offset",
    "foreign_analysis": "foreign semantic binding",
    "foreign_session": "foreign semantic binding",
    "duplicate_record": "duplicate witness record ID",
    "aliased_record": "same raw span under another line ID",
    "tile_length": "changed witness byte length",
    "restored_mtime_strict": "pre-generation normalized-away mutation, strict hash must reject",
    "restored_mtime_local": "pre-generation normalized-away mutation outside local trust",
    "changed_after_witness": "post-generation normalized-away mutation detected by selected raw digest",
}


def line(message, *, component="dfs.Test", padding=0, terminator=b"\n"):
    return b" " * padding + f"081109 203518 143 INFO {component}: {message}".encode() + terminator


def positive(block, **kwargs):
    return line(f"Deleting block {block} file /one", component="dfs.FSDataset", **kwargs)


def negative(block, **kwargs):
    return line(f"BLOCK* NameSystem.delete: {block} is added to invalidSet of 10.0.0.1:123",
                component="dfs.FSNamesystem", **kwargs)


def margin_cases(bundle):
    closest = [None, None]
    scorer = CountScorer(bundle, (0,) * bundle.schema.dimension, 15 * 15)
    for up in range(1, 16):
        for down in range(1, 16):
            counts = [0] * bundle.schema.dimension
            counts[2], counts[58] = up, down
            score = scorer.score(counts)
            label = int(score >= bundle.threshold)
            item = (abs(score - bundle.threshold), up, down, score.hex())
            if closest[label] is None or item < closest[label]:
                closest[label] = item
    return closest


def fixture_bytes(bundle):
    a, n, e, u = "blk_7101", "blk_7102", "blk_7103", "blk_7104"
    other, context_only = "blk_7105", "blk_7110"
    unknown = line(f"café {a} {a}", terminator=b"\r\n")
    rows = [positive(a, padding=240), positive(a, terminator=b"\r\n"), negative(a), unknown, line(f"other {a}"),
            positive(n), negative(n), negative(n), line(f"unknown {n}"), negative(e), negative(e),
            line(f"unknown only {u}"), positive(other), negative(other)]
    fillers = [line("other session blk_7112", padding=750)] * len(rows)
    layout = {
        "clustered": rows + fillers,
        "shuffled": Random(SEED).sample(rows + fillers, len(rows) + len(fillers)),
        "interleaved": [row for pair in zip(rows, fillers, strict=True) for row in pair],
    }
    fixtures = {name: (b"".join(records), [a, n, e, u, other]) for name, records in layout.items()}
    fixtures["edge"] = (b"".join(rows) + line(f"shared {a} {context_only}") + b"malformed\r\n"
                        + line("no session") + line("oversized", padding=70_000)
                        + line(f"incomplete observed history {n}", terminator=b""), [a, n, e, u, context_only])
    fixtures["bounded-long"] = (positive(a, padding=140_000) + positive(a) + negative(a), [a])
    fixtures["scattered-v-adjacent"] = (
        positive(a) + line(f"gap for {other}", padding=1500) + positive(a)
        + line(f"gap for {other}", padding=1700) + positive(a, padding=360)
        + line(f"gap for {other}", padding=380) + positive(a, padding=360) + positive(a, padding=360)
        + negative(a), [a, other],
    )
    fixtures["short-planning-overhead"] = (positive(a) * 2 + negative(a) + line(f"rare {a}"), [a])
    fixtures["coalesced-other-session"] = (positive(a) + line(f"{other}") + positive(a) + negative(a), [a, other])
    fixtures["extreme-contributions"] = (positive(a) * 15 + negative(n) * 18, [a, n])
    with numeric_profile(bundle):
        near = margin_cases(bundle)
    fixtures["near-margin"] = (
        b"".join(positive(block) * item[1] + negative(block) * item[2]
                 for block, item in zip((n, a), near, strict=True)), [n, a],
    )
    fixtures["integrity-base"] = (positive(a) + positive(a) + negative(a) + line(f"rare {a}"), [a])
    return fixtures, near


def install_fixtures(store, service):
    fixtures, near = fixture_bytes(service.bundle)
    records = []
    for name, (raw, blocks) in fixtures.items():
        fixture_store = store
        if name == "bounded-long":
            fixture_store = AnalysisStore(store.settings.model_copy(update={"max_record_bytes": 1024**2}))
        analysis = fixture_store.run(io.BytesIO(raw), f"{name}.log", service)
        summary = store.summary(analysis)
        records.append({"id": name, "analysis_id": analysis, "blocks": blocks, "sha256": sha256(raw).hexdigest(),
                        "bytes": len(raw), "index": file_entry(store.root / analysis / INDEX_NAME),
                        "physical_lines": summary.diagnostics.physical_lines,
                        "eligible_events": summary.diagnostics.eligible_events,
                        "ingestion_seconds": summary.processing_seconds})
    threshold = service.bundle.threshold
    before = nextafter(threshold, -inf)
    after = nextafter(threshold, inf)
    predecessor = nextafter(float(logit(threshold)), -inf)
    return {"seed": SEED, "fixtures": records, "integrity": INTEGRITY, "near_margin_grid": near,
            "boundary": {"threshold": threshold.hex(), "probabilities": [v.hex() for v in (before, threshold, after)],
                         "inclusive": [bool(v >= threshold) for v in (before, threshold, after)],
                         "logit_predecessor": predecessor.hex(), "its_probability": float(expit(predecessor)).hex(),
                         "invalid_counts": [-1, 16_777_217], "nonfinite_scores": ["NaN", "Infinity"]}}


def _mutate_source(path: Path):
    snapshot = path.stat()
    raw = path.read_bytes()
    changed = raw.replace(b"/one", b"/two", 1)
    if changed == raw:
        raise ValueError("Mutation fixture lacks its normalized-away path")
    path.write_bytes(changed)
    os.utime(path, ns=(snapshot.st_atime_ns, snapshot.st_mtime_ns))


def integrity_suite(store, bundle, suite, scratch):
    base = next(item for item in suite["fixtures"] if item["id"] == "integrity-base")
    analysis, block = base["analysis_id"], base["blocks"][0]
    edits = {
        "wrong_schema": "UPDATE source_identity SET feature_schema_id = printf('%064d', 0)",
        "wrong_model": "UPDATE source_identity SET bundle_id = printf('%064d', 0)",
        "stored_score": "UPDATE sessions SET anomaly_score = 0.4",
        "counts": "UPDATE session_templates SET event_count = event_count + 1",
        "eligibility": "UPDATE events SET eligible = 0, exclusion_reason = 'multiple_blocks' WHERE line_number = 1",
        "byte_span": "UPDATE events SET byte_offset = byte_offset + 1 WHERE line_number = 1",
    }
    reports = []
    for key, purpose in suite["integrity"].items():
        with TemporaryDirectory(prefix="integrity-", dir=scratch) as work:
            directory = Path(work)
            shutil.copy2(store.root / CATALOG_NAME, directory)
            shutil.copytree(store.root / analysis, directory / analysis, copy_function=shutil.copy2)
            copy = AnalysisStore(store.settings.model_copy(update={"analysis_storage_dir": directory}))
            trust = "whole-source-hash" if key.endswith("_strict") else "trusted-local"
            source = directory / analysis / SOURCE_NAME
            original = run_method(copy, bundle, analysis, block, trust, "b1-full-eligible", 64, "standard")
            if not original["witness_id"]:
                raise ValueError("Clean integrity control failed to produce a certificate")
            if key in edits:
                with closing(sqlite3.connect(directory / analysis / INDEX_NAME)) as connection, connection:
                    connection.execute(edits[key])
            elif key.startswith("restored_mtime") or key == "changed_after_witness":
                _mutate_source(source)
            else:
                semantic = original["semantic"]
                if key == "foreign_analysis":
                    semantic["binding"]["analysis_id"] = "0" * 32
                elif key == "foreign_session":
                    semantic["binding"]["session_id"] = "blk_1"
                elif key == "duplicate_record":
                    semantic["records"][1]["line"] = semantic["records"][0]["line"]
                elif key == "aliased_record":
                    semantic["records"][1]["offset"] = semantic["records"][0]["offset"]
                elif key == "tile_length":
                    semantic["records"][0]["length"] += 1
                original["witness_id"] = json_identity(semantic)
            generation = run_method(copy, bundle, analysis, block, trust, "b1-full-eligible", 64, "standard")
            replay = verify(copy, bundle, analysis, block, trust, canonical(original), expected_id=original["witness_id"])
            outside = key == "restored_mtime_local"
            expected_generation = "certified" if outside or key not in edits and key != "restored_mtime_strict" else (
                "integrity_failure"
            )
            state = "certified" if generation["witness_id"] else generation["status"]
            reports.append({"case": key, "purpose": purpose, "trust": trust, "outside_local_trust": outside,
                            "generation": state, "replay": replay["status"], "replay_causes": replay.get("causes", []),
                            "passed": state == expected_generation and replay["status"] == "integrity_failure"})
    return reports
