"""Protocol comparators using the production binding, proof and replay."""

import io
from collections import deque
from dataclasses import asdict, dataclass
from hashlib import sha256
from time import perf_counter_ns

from logintel.explainability.bounds import numeric_profile
from logintel.explainability.evidence import Range, Receipt, total_price
from logintel.explainability.limits import MAX_PAYLOAD, MAX_SPAN, EvidenceError, Limits
from logintel.explainability.oracle import audit_box, witness_optima
from logintel.explainability.planner import (
    Planner,
    _acquire,
    _full,
    _full_proof,
    _preflight_replay,
    _sufficient,
    generate,
    seal,
    seal_and_replay,
)
from logintel.explainability.verifier import (
    OPERATION_ERRORS,
    failure,
    open_verified_session,
)
from logintel.ingestion.parser import ParsedLogRecord, parse_line


@dataclass(frozen=True, slots=True)
class Method:
    id: str
    kind: str
    strategy: str = "joint"
    simulate: bool = False
    k: int | None = None
    version: int = 1


METHODS = (
    Method("metadata", "empty"),
    Method("b0-scan", "scan"),
    Method("b1-full-context", "full-context"),
    Method("b1-full-eligible", "full-eligible"),
    Method("b2-k1", "fixed", k=1),
    Method("b2-k3", "fixed", k=3),
    Method("b2-k5", "fixed", k=5),
    Method("b3-online", "adaptive", "contribution"),
    Method("b3-one-pass", "adaptive", "contribution", simulate=True),
    Method("b4-lowest-bytes", "adaptive", "lowest-bytes"),
    Method("b4-pair-per-line", "adaptive", "lowest-bytes-pairs"),
    Method("joint-online", "production"),
    Method("joint-contribution-pairs", "adaptive", "contribution-pairs"),
    Method("joint-one-pass", "adaptive", simulate=True),
)
METHOD_BY_ID = {method.id: method for method in METHODS}
BUDGETS = {"standard": Limits(), "budgeted": Limits.budgeted()}
BETAS = (64, 0, 4096)


def method_inventory() -> list[dict]:
    return [{
        **asdict(method), "planner": asdict(Planner(strategy=method.strategy, simulate=method.simulate,
                                                  fallback=method.kind in ("fixed", "adaptive", "production"))),
    } for method in METHODS]


def optimal_cover(records, *, alpha: int, beta: int, max_span: int):
    """Optimize a fixed set of guarded ranges, including when the span cap binds."""
    records = sorted(records, key=lambda record: record.line)
    costs, back = [(0, 0)], []
    candidates = deque()
    for i, record in enumerate(records):
        if i:
            previous = records[i - 1]
            if previous.line >= record.line or previous.end > record.offset:
                raise ValueError("Duplicate or aliased range")
            if alpha * (record.start - previous.end) > beta:
                candidates.clear()
        if record.end - record.start > max_span:
            candidates.clear()
            size, calls, _ = Range((record,)).price(max_span)
            costs.append((costs[i][0] + alpha * size + beta * calls, costs[i][1] + calls))
            back.append(i)
            continue
        key = (costs[i][0] - alpha * record.start, costs[i][1], i)
        while candidates and candidates[-1] > key:
            candidates.pop()
        candidates.append(key)
        while record.end - records[candidates[0][2]].start > max_span:
            candidates.popleft()
        price, calls, left = candidates[0]
        costs.append((price + alpha * record.end + beta, calls + 1))
        back.append(left)
    cover = []
    right = len(records)
    while right:
        left = back[right - 1]
        cover.append(Range(tuple(records[left:right])))
        right = left
    return tuple(reversed(cover))


class CountedScan(io.RawIOBase):
    """A sequential scanner over the same counted source-file interface as indexed reads."""

    def __init__(self, retrieval, phase, strict):
        self.retrieval = retrieval
        self.phase = phase
        self.offset = 0
        self.digest = sha256() if strict else None

    def readable(self):
        return True

    def readinto(self, buffer):
        length = min(len(buffer), MAX_SPAN, self.retrieval.index.size - self.offset)
        if not length:
            return 0
        self.phase.planned.append((self.offset, length))
        raw = self.retrieval._read(self.phase, self.offset, length, sequential=True)
        if self.digest is not None:
            self.digest.update(raw)
            self.phase.hash_bytes += len(raw)
        buffer[:length] = raw
        self.offset += length
        return length


def scan_full(session, retrieval, bundle, trust):
    index, receipt = retrieval.index, retrieval.receipt
    size = index.size
    if not receipt.fits(size, (size + MAX_SPAN - 1) // MAX_SPAN, len(session.postings)):
        raise EvidenceError("budget_exhausted", "Sequential source scan exceeds the phase budget")
    cap = index.max_record_bytes or MAX_PAYLOAD
    block = session.aggregate.block_id
    postings = {record.line: record for record in session.postings}
    phase = receipt.phase("scan")
    scan = CountedScan(retrieval, phase, trust == "whole-source-hash")
    offset = number = 0
    staged = []
    started = perf_counter_ns()
    try:
        with io.BufferedReader(scan, buffer_size=MAX_SPAN) as buffered:
            while raw := buffered.readline(cap + 2):
                number += 1
                length = len(raw)
                phase.parsed_records += 1
                parsed = parse_line(raw, number, max_record_bytes=cap)
                if length == cap + 2 and not raw.endswith(b"\n"):
                    tail = raw
                    while tail and not tail.endswith(b"\n"):
                        tail = buffered.readline(MAX_SPAN)
                        length += len(tail)
                posting = postings.get(number)
                if isinstance(parsed, ParsedLogRecord) and parsed.block_ids == (block,):
                    if posting is None or (posting.offset, posting.length) != (offset, length):
                        raise ValueError("Sequential parse found an unindexed or misbound target record")
                    guard = b"\n" if offset else b""
                    parsed, digest = retrieval._validate(posting, guard + raw, offset - len(guard), block, bundle,
                                                         parsed=parsed)
                    staged.append((posting, parsed, digest))
                elif posting is not None:
                    raise ValueError("Sequential parse disagrees with indexed target eligibility")
                offset += length
        if (offset, number, len(staged)) != (size, index.summary.diagnostics.physical_lines, len(postings)):
            raise ValueError("Sequential source coverage differs from the indexed upload")
        if scan.digest is not None and scan.digest.hexdigest() != index.summary.source_sha256:
            raise ValueError("Whole-source SHA-256 differs from the original upload")
        for posting, parsed, digest in staged:
            retrieval.credit(posting, parsed, digest)
        phase.context_records = number - len(staged)
        phase.context_bytes = size - receipt.selected_bytes
    finally:
        phase.elapsed_ns += perf_counter_ns() - started


def _fixed_postings(session, scorer, k):
    direction = 1 if session.anomalous else -1
    return sorted(session.postings, key=lambda record: (
        -direction * scorer.high[record.column] / session.ceiling[record.column], record.offset, record.line,
    ))[:k]


def _full_baseline(method, session, retrieval, scorer, bundle, planner, trust, limits):
    if len(session.postings) != session.full["eligible_count"]:
        raise EvidenceError("budget_exhausted", "Full witness exceeds the selected-record representation limit")
    if scorer.limit - scorer.rows < 1 or retrieval.receipt.limits["completions"] < 1:
        raise EvidenceError("budget_exhausted", "No rows remain for full singleton proof")
    _preflight_replay(session.postings, retrieval, trust, limits, alpha=planner.alpha, beta=planner.beta)
    if method.kind == "scan":
        scan_full(session, retrieval, bundle, trust)
    else:
        with_context = method.kind == "full-context"
        targets = session.postings + session.context if with_context else session.postings
        plan = optimal_cover(targets, alpha=planner.alpha, beta=planner.beta, max_span=planner.max_span)
        retrieval.fetch(plan, session.aggregate.block_id, bundle, phase_name="acquisition", include_context=with_context)
    return _full_proof(session, retrieval, scorer)


def _choose(method, session, retrieval, scorer, bundle, planner, receipt):
    if method.kind == "adaptive":
        if method.strategy == "contribution":
            return _acquire(session, retrieval, scorer, bundle, planner, receipt, fixed_cover=optimal_cover)
        return _acquire(session, retrieval, scorer, bundle, planner, receipt)
    if method.kind == "fixed":
        if len(session.postings) != session.full["eligible_count"]:
            return None, "fixed_k_posting_representation_limit"
        started = perf_counter_ns()
        targets = _fixed_postings(session, scorer, method.k)
        plan = optimal_cover(targets, alpha=planner.alpha, beta=planner.beta, max_span=planner.max_span)
        receipt.planning_ns += perf_counter_ns() - started
        receipt.planning_rounds += 1
        if not receipt.fits(*total_price(plan, planner.max_span)):
            return None, "fixed_k_budget"
        retrieval.fetch(plan, session.aggregate.block_id, bundle, phase_name="acquisition")
    return _sufficient(scorer, retrieval.counts, session, receipt.limits["completions"])


def run_method(store, bundle, analysis, block, trust, method_id, beta, budget, *, override_limits=None):
    method = METHOD_BY_ID[method_id]
    if beta not in BETAS:
        raise ValueError("Unsupported benchmark objective")
    limits = BUDGETS[budget] if override_limits is None else override_limits
    planner = Planner(strategy=method.strategy, beta=beta, simulate=method.simulate,
                      fallback=method.kind in ("fixed", "adaptive", "production"))
    pricing = (planner.alpha, beta)
    if method.kind == "production":
        return generate(store, bundle, analysis, block, trust, limits=limits, planner=planner, replay_pricing=pricing)
    receipt = Receipt(f"{method.id}/{method.version}")
    direct = None
    try:
        with open_verified_session(
            store, bundle, analysis, block, trust, limits, receipt,
            retain_context=method.kind == "full-context", defer_source_hash=method.kind == "scan",
        ) as (session, retrieval, scorer, profile):
            if method.kind in ("scan", "full-context", "full-eligible"):
                proof = _full_baseline(method, session, retrieval, scorer, bundle, planner, trust, limits)
            else:
                proof, reason = _choose(method, session, retrieval, scorer, bundle, planner, receipt)
                if method.kind == "fixed":
                    direct = "proved" if proof else reason
                if proof is None:
                    if method.kind == "empty":
                        status = "insufficient_evidence" if reason == "mixed_label_box" else "numerical_ambiguity"
                        raise EvidenceError(status, reason)
                    receipt.fallback_reason = reason
                    proof = _full(session, retrieval, scorer, bundle, planner, trust, limits,
                                  replay_pricing=pricing, fixed_cover=optimal_cover)
            semantic = seal(session, retrieval, scorer, profile, proof, trust, limits, replay_pricing=pricing)
        result = seal_and_replay(store, bundle, analysis, block, trust, semantic, receipt, planner, limits,
                                 replay_pricing=pricing)
    except OPERATION_ERRORS as error:
        result = failure(error, receipt)
    if method.kind == "fixed":
        result["execution"]["direct_fixed_k"] = (
            ("verified" if result["witness_id"] else f"verification_{result['status']}")
            if direct == "proved" else direct or result["status"]
        )
    return result


def audit_witness(bundle, result):
    if not result["witness_id"]:
        return {"status": "no_certificate", "scored_rows": 0}
    semantic = result["semantic"]
    with numeric_profile(bundle):
        proof = audit_box(bundle, semantic["ceiling"], semantic["verified"])
    expected = semantic["full"]
    valid = (proof.agrees(bundle.threshold, expected["label"] == "anomalous")
             and [proof.minimum.hex(), proof.maximum.hex()] == semantic["bounds"]["score"]
             and proof.completions == semantic["bounds"]["completions_evaluated"])
    return {"status": "valid" if valid else "invalid", "scored_rows": proof.completions}


def run_oracle(store, bundle, analysis, block, beta):
    receipt = Receipt("small-oracle/1")
    with open_verified_session(store, bundle, analysis, block, "trusted-local", Limits(), receipt) as (
        session, _, _, _,
    ):
        if not 1 <= session.full["eligible_count"] <= 12:
            return {"status": "outside_oracle_limit", "eligible_events": session.full["eligible_count"]}
        optima, score_rows = witness_optima(bundle, session.postings, session.anomalous, (None, 256), beta=beta)
        unrestricted, capped = optima[None], optima[256]
        return {"status": "optimal", "eligible_events": len(session.postings),
                "scored_rows": score_rows, "evaluated_subsets": 1 << len(session.postings),
                "unrestricted": {"cost": unrestricted[0], "line_ids": unrestricted[1]},
                "online_cap": {"cost": capped[0], "line_ids": capped[1]}}
