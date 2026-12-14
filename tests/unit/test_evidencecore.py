"""EvidenceCore tests with a pinned synthetic bundle and persisted raw uploads."""

import copy
import hashlib
import os
import sqlite3
from fractions import Fraction
from io import BytesIO
from itertools import product
from math import inf, nextafter
from pathlib import Path

import numpy as np
import pytest
from scipy.special import _special_ufuncs, expit, logit
from sklearn.linear_model import _base

from logintel.api.analysis_store import INDEX_NAME, SOURCE_NAME, AnalysisStore
from logintel.api.config import Settings
from logintel.api.service import ModelService
from logintel.explainability import bounds
from logintel.explainability import planner as planning
from logintel.explainability.bounds import (
    CountScorer,
    Proof,
    completion_count,
    count_row,
    outward,
)
from logintel.explainability.evidence import Receipt, Retrieval, reconcile
from logintel.explainability.limits import DIMENSION, MAX_SPAN, EvidenceError, Limits
from logintel.explainability.oracle import audit_box, minimum_witness
from logintel.explainability.planner import Planner, generate
from logintel.explainability.verifier import verify
from logintel.explainability.witness import canonical
from logintel.features.schema import json_identity
from logintel.ingestion.dataset import DatasetError
from logintel.ingestion.parser import parse_line

LOCAL = "trusted-local"
STRICT = "whole-source-hash"
BLOCK = "blk_62"


def raw(message, *, end=b"\n", padding=0):
    return b" " * padding + f"081109 203518 143 INFO dfs.Test: {message}".encode() + end


@pytest.fixture
def workspace(tmp_path, evidencecore_bundle):
    folder, manifest, *_ = evidencecore_bundle
    service = ModelService.load(folder, expected_id=manifest["bundle_id"])
    settings = Settings(data_dir=tmp_path, analysis_storage_dir=tmp_path / "analyses", max_record_bytes=1024**2)
    store = AnalysisStore(settings)
    store.start()

    def upload(*lines):
        return store.run(BytesIO(b"".join(lines)), "synthetic.log", service)

    yield store, service.bundle, upload
    store.close()


def phase(result, name):
    return next(item for item in result["execution"]["phases"] if item["name"] == name)


def edit_index(store, analysis, statement):
    with sqlite3.connect(store.root / analysis / INDEX_NAME) as connection:
        connection.execute(statement)


def resign(result):
    result["witness_id"] = json_identity(result["semantic"])
    return canonical(result)


def assert_success(result, mode, label):
    assert result["witness_id"], result
    assert result["semantic"]["result"]["evidence_mode"] == mode
    assert result["semantic"]["result"]["target"] == label
    assert result["execution"]["replay"]["verification"] == "verified"


def test_exact_corners_and_exhaustive_scores(workspace):
    _, bundle, _ = workspace
    positive = bundle.schema.vocabulary.indices[parse_line(raw(f"anomaly {BLOCK}")).template_id]
    negative = bundle.schema.vocabulary.indices[parse_line(raw(f"normal {BLOCK}")).template_id]

    def vector(values):
        counts = [0] * DIMENSION
        for index, count in zip((positive, negative, DIMENSION - 1), values, strict=True):
            counts[index] = count
        return tuple(counts)

    ceiling = vector((3, 2, 2))
    lower = vector((1, 1, 0))
    scorer = CountScorer(bundle, ceiling, 50)
    assert scorer.weights[positive] > 0 > scorer.weights[negative]
    assert scorer.weights[-1] == 0
    assert count_row([0] * DIMENSION).nnz == 0
    assert count_row(ceiling).dtype == np.float32
    intercept = Fraction.from_float(float(bundle._model.pipeline["classifier"].intercept_[0]))
    real_logits = []
    for values in product(range(1, 4), range(1, 3), range(3)):
        counts = vector(values)
        actual = bundle._model.pipeline["scale"].transform(count_row(counts))
        assert actual.dtype == np.float32
        terms = [Fraction(0)] * DIMENSION
        for column, value in zip(actual.indices, actual.data, strict=True):
            terms[column] = Fraction.from_float(float(value)) * scorer.weights[column]
        assert scorer.contributions(counts) == tuple(terms)
        real_logits.append(intercept + sum(terms))
    assert scorer.real_bounds(lower) == (min(real_logits), max(real_logits))
    proof = scorer.prove(lower, 256)
    assert proof == audit_box(bundle, list(ceiling), list(lower))
    assert proof.completions == scorer.rows == 18
    for bound, exact in zip(scorer.outward_bounds(lower), scorer.real_bounds(lower), strict=True):
        assert abs(Fraction.from_float(float.fromhex(bound)) - exact) <= Fraction(1, 2**45)
    assert outward(Fraction(1, 3), -inf) <= Fraction(1, 3) <= outward(Fraction(1, 3), inf)


def test_threshold_equality_predecessor_and_saturation(workspace):
    _, bundle, _ = workspace
    frozen_threshold = float.fromhex("0x1.fee733275b788p-1")
    threshold_logit = float(logit(frozen_threshold))
    assert expit(nextafter(threshold_logit, -inf)) == frozen_threshold
    assert Proof(frozen_threshold, 1.0, 2).agrees(frozen_threshold, True)
    assert not Proof(0.0, frozen_threshold, 2).agrees(frozen_threshold, False)
    assert Proof(0.0, nextafter(frozen_threshold, -inf), 2).agrees(frozen_threshold, False)
    assert Proof(nextafter(frozen_threshold, inf), 1.0, 2).agrees(frozen_threshold, True)
    counts = [0] * DIMENSION
    counts[bundle.schema.vocabulary.indices[parse_line(raw(f"anomaly {BLOCK}")).template_id]] = 5000
    scorer = CountScorer(bundle, tuple(counts), 1)
    assert scorer.score(counts) == 1
    with pytest.raises(EvidenceError, match="row limit"):
        scorer.score(counts)


@pytest.mark.parametrize("value", [-1, 1.5, True, float("nan"), float("inf"), 2**24 + 1])
def test_invalid_counts(value):
    with pytest.raises(ValueError, match="count vector"):
        count_row([value, *([0] * (DIMENSION - 1))])


def test_saturating_domain_and_no_proof_when_budget_is_short(workspace):
    _, bundle, _ = workspace
    zero = (0,) * DIMENSION
    assert completion_count(zero, (2000,) * DIMENSION, 256) == 257
    assert completion_count(zero, zero, 0) == 1
    assert completion_count(zero, (1, *zero[1:]), 2) == 2
    with pytest.raises(ValueError, match="exceed"):
        completion_count((1, *zero[1:]), zero, 256)
    scorer = CountScorer(bundle, (2, *zero[1:]), 2)
    assert scorer.prove(zero, 256) is None
    assert scorer.rows == 0


@pytest.mark.parametrize("which", ["scale", "coef", "logit"])
def test_nonfinite_or_overflow_rejected(workspace, which):
    _, bundle, _ = workspace
    scaler = bundle._model.pipeline["scale"]
    classifier = bundle._model.pipeline["classifier"]
    high = (2, *((0,) * (DIMENSION - 1)))
    if which == "scale":
        scaler.scale_[0] = np.nextafter(0.0, 1.0)
    elif which == "coef":
        classifier.coef_[0, 0] = np.inf
    else:
        classifier.coef_[0, 0] = np.finfo(np.float64).max
    with pytest.raises((EvidenceError, DatasetError), match="transform|coefficients|overflow"):
        CountScorer(bundle, high, 10)


@pytest.fixture
def anomalous(workspace):
    store, bundle, upload = workspace
    lines = [raw(f"anomaly {BLOCK}", end=b"\r\n"), raw(f"ctx café {BLOCK} {BLOCK}", end=b"\r\n"),
             *[raw(f"anomaly {BLOCK}") for _ in range(4)],
             raw(f"shared {BLOCK} blk_63"), raw(f"unknown {BLOCK}", end=b"")]
    return store, bundle, upload(*lines), lines


def test_anomalous_partial_replays_and_identity_is_deterministic(anomalous, monkeypatch):
    store, bundle, analysis, lines = anomalous
    result = generate(store, bundle, analysis, BLOCK, LOCAL)
    assert_success(result, "partial", "anomalous")
    semantic = result["semantic"]
    assert semantic["numeric_profile"]["evaluator"] == bounds.NUMERIC_EVALUATOR
    assert result["execution"]["score_parity"] is True
    assert semantic["ceiling"][-1] == 2
    assert semantic["full"]["eligible_count"] == len(lines) - 1
    assert 0 < len(semantic["records"]) < len(lines) - 1
    assert semantic["binding"]["max_record_bytes"] == 1024**2
    again = generate(store, bundle, analysis, BLOCK, LOCAL)
    assert again["witness_id"] == result["witness_id"]

    def unavailable(*_args, **_kwargs):
        pytest.fail("Replay called the planner")

    monkeypatch.setattr(planning, "choose_candidate", unavailable)
    replay = verify(store, bundle, analysis, BLOCK, LOCAL, canonical(result), expected_id=result["witness_id"])
    assert replay["status"] == "verified"
    assert verify(store, bundle, analysis, BLOCK, LOCAL, canonical(result), expected_id="0" * 64)["status"] == (
        "integrity_failure"
    )
    assert verify(store, bundle, analysis, "blk_63", LOCAL, canonical(result))["status"] == "integrity_failure"


def test_nonempty_normal_partial_and_selected_equality(workspace):
    store, bundle, upload = workspace
    analysis = upload(*[raw(f"anomaly {BLOCK}")] * 4, *[raw(f"normal {BLOCK}")] * 3)
    result = generate(store, bundle, analysis, BLOCK, LOCAL)
    assert_success(result, "partial", "normal")
    assert 0 < len(result["semantic"]["records"]) < 7
    assert result["execution"]["score_parity"] is True
    assert verify(store, bundle, analysis, BLOCK, LOCAL, canonical(result))["status"] == "verified"
    equality = upload(*[raw(f"anomaly {BLOCK}")] * 4)
    result = generate(store, bundle, equality, BLOCK, LOCAL)
    assert_success(result, "full", "anomalous")
    assert result["semantic"]["full"]["score"] == bundle.threshold.hex()


def test_profile_binds_the_actual_sigmoid_artifact_and_rejects_changed_digest(anomalous, monkeypatch):
    store, bundle, analysis, _ = anomalous
    with bounds.numeric_profile(bundle) as original:
        assert original["evaluator"] == "canonical-single-csr/2"
    with bounds.numeric_profile(bundle) as again:
        assert again == original
    assert _base.expit is _special_ufuncs.expit
    provider = _special_ufuncs.__name__
    build = bounds._build_identity()
    assert build["implementation"][provider] == hashlib.sha256(
        Path(_special_ufuncs.__file__).read_bytes()
    ).hexdigest()
    assert "sklearn.linear_model._logistic" in build["implementation"]
    result = generate(store, bundle, analysis, BLOCK, LOCAL)
    changed = {**build, "implementation": {**build["implementation"], provider: "0" * 64}}
    monkeypatch.setattr(bounds, "_build_identity", lambda: changed)
    with bounds.numeric_profile(bundle) as profile:
        assert profile["runtime_id"] != original["runtime_id"]
    assert verify(store, bundle, analysis, BLOCK, LOCAL, canonical(result))["status"] == "unsupported_input"


def test_profile_fails_closed_with_missing_provider_artifact(anomalous, monkeypatch, tmp_path):
    store, bundle, analysis, _ = anomalous
    with monkeypatch.context() as patch:
        patch.setattr(_special_ufuncs, "__file__", str(tmp_path / "missing-sigmoid"))
        # Use a fresh build identity as at the start of a process.
        patch.setattr(bounds, "_build_identity", bounds._build_identity.__wrapped__)
        result = generate(store, bundle, analysis, BLOCK, LOCAL)
    assert result["status"] == "unsupported_input"
    assert result["witness_id"] is None


def test_profile_rejects_unexpected_active_sigmoid(anomalous, monkeypatch):
    store, bundle, analysis, _ = anomalous
    monkeypatch.setattr(_base, "expit", np.exp)
    result = generate(store, bundle, analysis, BLOCK, LOCAL)
    assert result["status"] == "unsupported_input"
    assert result["witness_id"] is None


def test_attributed_witness_final_envelope_replays(anomalous):
    store, bundle, analysis, _ = anomalous
    ordinary = generate(store, bundle, analysis, BLOCK, LOCAL)
    attributed = generate(store, bundle, analysis, BLOCK, LOCAL, include_contributions=True)
    assert_success(attributed, "partial", "anomalous")
    assert attributed["witness_id"] == ordinary["witness_id"]
    expected = attributed["witness_id"]
    assert verify(store, bundle, analysis, BLOCK, LOCAL, canonical(attributed), expected_id=expected)["status"] == "verified"
    attributed["execution"]["attribution"]["deployed_logit"] = 0.125
    assert verify(store, bundle, analysis, BLOCK, LOCAL, canonical(attributed), expected_id=expected)["status"] == (
        "integrity_failure"
    )


@pytest.mark.parametrize("trust", [LOCAL, STRICT])
def test_production_rejects_lost_index_warnings(anomalous, trust):
    store, bundle, analysis, _ = anomalous
    original = generate(store, bundle, analysis, BLOCK, trust)
    assert_success(original, "partial", "anomalous")
    assert set(original["semantic"]["full"]["warnings"]) == {
        "uncertain_completeness", "unknown_templates", "multi_block_evidence_excluded",
    }
    edit_index(store, analysis, "UPDATE sessions SET warnings = '[]' WHERE block_id = 'blk_62'")
    assert generate(store, bundle, analysis, BLOCK, trust)["status"] == "integrity_failure"
    assert verify(store, bundle, analysis, BLOCK, trust, canonical(original))["status"] == "integrity_failure"


def test_index_only_unscorable_and_strict_hash_budget(workspace):
    store, bundle, upload = workspace
    one = raw(f"normal {BLOCK}")
    other = raw("shared blk_63 blk_64")
    analysis = upload(one, other)
    empty = generate(store, bundle, analysis, BLOCK, LOCAL)
    assert_success(empty, "index_only", "normal")
    assert empty["execution"]["selected_records"] == 0
    assert not empty["execution"]["phases"]
    strict = generate(store, bundle, analysis, BLOCK, STRICT)
    assert_success(strict, "index_only", "normal")
    assert phase(strict, "source_hash")["logical_bytes"] == len(one + other)
    assert phase({"execution": strict["execution"]["replay"]}, "source_hash")["logical_bytes"] == len(one + other)
    assert generate(store, bundle, analysis, BLOCK, STRICT, limits=Limits(read_calls=0))["status"] == "budget_exhausted"
    assert generate(store, bundle, analysis, "blk_63", LOCAL)["status"] == "unscorable"


def test_full_retrieval_exact_bytes_gaps_guards_and_long_line(workspace):
    store, bundle, upload = workspace
    lines = [raw("other blk_63"), raw(f"café {BLOCK} {BLOCK}", end=b"\r\n"),
             raw("interleaved"), raw(f"unknown {BLOCK}", end=b""), raw(f"normal {BLOCK}", padding=MAX_SPAN + 5)]
    lines[3], lines[4] = lines[4], lines[3]
    analysis = upload(*lines)
    result = generate(store, bundle, analysis, BLOCK, LOCAL, planner=Planner(max_rounds=0))
    # Empty boxes win before the planner cap. Require full collection as a separate control.
    assert_success(result, "index_only", "normal")
    result = generate(store, bundle, analysis, BLOCK, LOCAL, planner=Planner(strategy="full"))
    assert_success(result, "full", "normal")
    assert result["semantic"]["ceiling"][-1] == 2
    records = result["semantic"]["records"]
    assert [item["line"] for item in records] == [2, 4, 5]
    for item in records:
        original = lines[item["line"] - 1]
        assert item["raw_sha256"] == hashlib.sha256(original).hexdigest()
        assert item["length"] == len(original)
        assert item["offset"] == sum(map(len, lines[:item["line"] - 1]))
    read = phase(result, "fallback")
    assert read["read_calls"] == 4
    assert max(length for _, length in read["actual"]) <= MAX_SPAN
    assert read["logical_bytes"] == sum(item["length"] for item in records) + 3
    assert result["execution"]["repeated_bytes"] == 1

    tight = upload(lines[0], lines[1], lines[2], lines[4])
    result = generate(store, bundle, tight, BLOCK, LOCAL, planner=Planner(strategy="full"))
    read = phase(result, "fallback")
    assert read["read_calls"] == 1
    assert read["logical_bytes"] == len(lines[1] + lines[2] + lines[4]) + 1
    assert read["guard_bytes"] == 2
    assert read["gap_bytes"] == len(lines[2]) - 1
    assert result["execution"]["incidental_records"] == 1
    assert result["execution"]["selected_records"] == 2


def test_full_fallback_obeys_budgets_and_replay(anomalous):
    store, bundle, analysis, lines = anomalous
    planner = Planner(max_postings=1)
    result = generate(store, bundle, analysis, BLOCK, LOCAL, planner=planner)
    assert_success(result, "full", "anomalous")
    assert result["execution"]["fallback_reason"].startswith("associated_posting_limit:")
    assert result["execution"]["selected_records"] == len(lines) - 1
    for limits in (Limits(selected_records=1), Limits(logical_bytes=5), Limits(read_calls=0), Limits(proof_rows=1)):
        failure = generate(store, bundle, analysis, BLOCK, LOCAL, limits=limits, planner=planner)
        assert failure["status"] == "budget_exhausted"
        assert failure["execution"]["selected_records"] == 0
    failure = generate(store, bundle, analysis, BLOCK, LOCAL, planner=planner, replay_limits=Limits(read_calls=0))
    assert failure["status"] == "budget_exhausted"
    assert failure["execution"]["selected_records"] == 0
    replay = verify(store, bundle, analysis, BLOCK, LOCAL, canonical(result), limits=Limits(proof_rows=1))
    assert replay["status"] == "budget_exhausted"
    assert replay["execution"]["verification"] == "incomplete"
    assert generate(store, bundle, analysis, BLOCK, LOCAL, replay_limits=Limits(proof_rows=1))["status"] == "budget_exhausted"


def test_voluntary_stop_distinguishes_mixed_box_and_numerical_ambiguity(anomalous):
    store, bundle, analysis, _ = anomalous
    planner = Planner(max_rounds=0, fallback=False)
    assert generate(store, bundle, analysis, BLOCK, LOCAL, planner=planner)["status"] == "insufficient_evidence"
    result = generate(store, bundle, analysis, BLOCK, LOCAL, limits=Limits(completions=1), planner=planner)
    assert result["status"] == "numerical_ambiguity"


def test_coalesced_replay_credits_nothing_when_second_digest_fails(workspace):
    store, bundle, upload = workspace
    lines = (raw(f"normal {BLOCK} /a"), raw(f"normal {BLOCK} /b"))
    analysis = upload(*lines)
    result = generate(store, bundle, analysis, BLOCK, LOCAL, planner=Planner(strategy="full"))
    assert_success(result, "full", "normal")
    result["semantic"]["records"][1]["raw_sha256"] = "9" * 64
    replay = verify(store, bundle, analysis, BLOCK, LOCAL, resign(result))
    assert replay["status"] == "integrity_failure"
    assert replay["execution"]["selected_records"] == 0
    assert phase(replay, "replay")["logical_bytes"] == len(b"".join(lines))


@pytest.mark.parametrize("short_read", [True, False])
def test_failed_reads_are_charged(workspace, short_read):
    store, _, upload = workspace
    analysis = upload(raw(f"normal {BLOCK}"))

    class FailedStream(BytesIO):
        def read(self, size=-1):
            if short_read:
                return super().read(size - 1)
            raise OSError("Synthetic read failure")

    with store.open_evidence_index(analysis) as index:
        receipt = Receipt("test")
        retrieval = Retrieval(index, FailedStream(b"abc"), receipt)
        read = receipt.phase("test")
        with pytest.raises(ValueError if short_read else OSError):
            retrieval._read(read, 0, 3)
        assert read.read_calls == read.failed_calls == 1
        assert read.logical_bytes == (2 if short_read else 0)


def test_legacy_accepted_record_mode(anomalous):
    store, bundle, analysis, _ = anomalous
    edit_index(store, analysis, "DROP TABLE ingest_policy")
    result = generate(store, bundle, analysis, BLOCK, LOCAL)
    assert_success(result, "partial", "anomalous")
    assert result["semantic"]["binding"]["size_policy"] == "legacy-accepted"
    assert result["semantic"]["binding"]["max_record_bytes"] is None


@pytest.mark.parametrize("statement", [
    "UPDATE session_templates SET event_count = event_count + 1",
    "UPDATE events SET byte_offset = byte_offset + 1 WHERE line_number = 1",
    "UPDATE events SET raw_length = raw_length - 1 WHERE line_number = 1",
    "INSERT INTO event_blocks VALUES (1, 'blk_63')",
    "UPDATE sessions SET anomaly_score = 0.5 WHERE block_id = 'blk_62'",
    "UPDATE sessions SET severity_counts = '{\"INFO\": 6}' WHERE block_id = 'blk_62'",
])
def test_corrupt_index_aborts_without_fallback(anomalous, statement):
    store, bundle, analysis, _ = anomalous
    edit_index(store, analysis, statement)
    result = generate(store, bundle, analysis, BLOCK, LOCAL)
    assert result["status"] == "integrity_failure", result
    assert not result["execution"]["phases"]


def test_same_size_mutations_require_hash_for_normalization_equivalent_edits(workspace):
    store, bundle, upload = workspace
    one = raw(f"anomaly {BLOCK} /a", end=b"\r\n")
    analysis = upload(one)
    path = store.root / analysis / SOURCE_NAME
    original = generate(store, bundle, analysis, BLOCK, LOCAL, planner=Planner(strategy="full"))
    assert_success(original, "full", "normal")
    stat = path.stat()

    def mutate(payload):
        assert len(payload) == len(one)
        path.write_bytes(payload)
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))

    mutate(one.replace(b"/a", b"/b"))
    assert verify(store, bundle, analysis, BLOCK, LOCAL, canonical(original))["status"] == "integrity_failure"
    changed = generate(store, bundle, analysis, BLOCK, LOCAL, planner=Planner(strategy="full"))
    assert_success(changed, "full", "normal")
    assert generate(store, bundle, analysis, BLOCK, STRICT)["status"] == "integrity_failure"
    mutate(one.replace(BLOCK.encode(), b"blk_64"))
    wrong = generate(store, bundle, analysis, BLOCK, LOCAL, planner=Planner(strategy="full"))
    assert wrong["status"] == "integrity_failure"
    assert wrong["execution"]["selected_records"] == 0


@pytest.mark.parametrize(("section", "key", "new"), [
    ("binding", "threshold", 0.5.hex()),
    ("binding", "bundle_id", "0" * 64),
    ("binding", "parameter_sha256", "1" * 64),
    ("bounds", "score", [float(0).hex(), float(1).hex()]),
    ("bounds", "logit", ["-inf", float(1).hex()]),
    ("bounds", "completions_evaluated", True),
    ("result", "evidence_mode", "full"),
    ("numeric_profile", "runtime_id", "2" * 64),
    ("numeric_profile", "evaluator", "canonical-single-csr/1"),
])
def test_rehashed_tampered_semantic_fields_fail(anomalous, section, key, new):
    store, bundle, analysis, _ = anomalous
    result = generate(store, bundle, analysis, BLOCK, LOCAL)
    assert_success(result, "partial", "anomalous")
    result["semantic"][section][key] = new
    failure = verify(store, bundle, analysis, BLOCK, LOCAL, resign(result))
    assert failure["status"] == ("unsupported_input" if section == "numeric_profile" else "integrity_failure")


def test_tampered_digests_counts_duplicate_keys_and_record_aliases(anomalous):
    store, bundle, analysis, _ = anomalous
    result = generate(store, bundle, analysis, BLOCK, LOCAL)
    assert_success(result, "partial", "anomalous")
    duplicate_key = b'{"witness_id":null,' + canonical(result)[1:]
    assert verify(store, bundle, analysis, BLOCK, LOCAL, duplicate_key)["status"] == "integrity_failure"
    mutations = [
        lambda doc: doc["records"][0].update(raw_sha256="f" * 64),
        lambda doc: doc["records"][0].update(length=doc["records"][0]["length"] + 1),
        lambda doc: doc["records"][1].update(line=doc["records"][0]["line"]),
        lambda doc: doc["records"][1].update(offset=doc["records"][0]["offset"]),
        lambda doc: doc["ceiling"].__setitem__(-1, doc["ceiling"][-1] + 1),
    ]
    for mutate in mutations:
        tampered = copy.deepcopy(result)
        mutate(tampered["semantic"])
        assert verify(store, bundle, analysis, BLOCK, LOCAL, resign(tampered))["status"] == "integrity_failure"


def test_small_oracle_agrees_with_joint_on_constructed_layout(workspace):
    store, bundle, upload = workspace
    analysis = upload(raw(f"anomaly {BLOCK}", padding=450), *[raw(f"anomaly {BLOCK}")] * 5)
    joint = generate(store, bundle, analysis, BLOCK, LOCAL)
    control = generate(store, bundle, analysis, BLOCK, LOCAL,
                       planner=Planner(strategy="contribution", simulate=True))
    assert_success(joint, "partial", "anomalous")
    assert_success(control, "partial", "anomalous")
    with store.open_evidence_index(analysis) as index:
        session = reconcile(index, bundle, BLOCK, 6, Receipt("test"))
        optimum, lines = minimum_witness(bundle, session.postings, True)
    assert len(lines) == 4
    assert optimum <= phase(joint, "acquisition")["logical_bytes"] + 64 * phase(joint, "acquisition")["read_calls"]
