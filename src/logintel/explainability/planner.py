"""Bounded evidence acquisition with deterministic singleton and pair ranking."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from time import perf_counter_ns

from scipy.special import logit

from logintel.api.analysis_store import AnalysisStore
from logintel.features.schema import json_identity
from logintel.model_bundle import ModelBundle

from .bounds import CountScorer, Proof
from .evidence import Posting, Range, Receipt, Retrieval, Session, coalesce, total_price
from .limits import (
    DEFAULT_LIMITS,
    MAX_POSTINGS,
    MAX_ROUNDS,
    MAX_SPAN,
    MAX_WITNESS_BYTES,
    EvidenceError,
    Limits,
)
from .verifier import OPERATION_ERRORS, failure, open_verified_session, verify
from .witness import canonical, semantic_document

_STRATEGIES = ("joint", "contribution", "contribution-pairs", "lowest-bytes", "lowest-bytes-pairs", "full")


@dataclass(frozen=True, slots=True)
class Planner:
    strategy: str = "joint"
    alpha: int = 1
    beta: int = 64
    max_span: int = MAX_SPAN
    max_postings: int = MAX_POSTINGS
    max_rounds: int = MAX_ROUNDS
    simulate: bool = False
    fallback: bool = True

    def __post_init__(self):
        if (self.strategy not in _STRATEGIES or type(self.simulate) is not bool or type(self.fallback) is not bool
                or any(type(value) is not int or not lower <= value <= upper for value, lower, upper in (
                    (self.alpha, 1, 4096), (self.beta, 0, 4096), (self.max_span, 1024, MAX_SPAN),
                    (self.max_postings, 0, MAX_POSTINGS), (self.max_rounds, 0, MAX_ROUNDS),
                ))):
            raise EvidenceError("unsupported_input", "Unsupported planner options")


DEFAULT_PLANNER = Planner()


def _menu(postings: list[Posting], planner: Planner) -> Iterator[Range]:
    for posting in postings:
        yield Range((posting,))
    if planner.strategy in ("joint", "contribution-pairs", "lowest-bytes-pairs"):
        for left, right in pairwise(postings):
            if right.end - left.start <= planner.max_span:
                yield Range((left, right))


def _gains(scorer: CountScorer, counts: list[int], anomalous: bool) -> tuple:
    current = scorer.contributions(counts)
    shifted = [
        scorer.contributions([min(n, c + step) for c, n in zip(counts, scorer.ceiling, strict=True)])
        for step in (1, 2)
    ]
    adverse = scorer.intercept + sum(map(min if anomalous else max, current, scorer.high))
    h = Fraction.from_float(float(logit(scorer.bundle.threshold)))
    cap = h - adverse if anomalous else adverse - h
    direction = 1 if anomalous else -1
    helpful = [direction * (high - low) > 0 for low, high in zip(current, scorer.high, strict=True)]
    gains = [[direction * (after - before) if useful else Fraction(0)
              for before, after, useful in zip(current, change, helpful, strict=True)] for change in shifted]
    return helpful, gains, cap


def choose_candidate(scorer: CountScorer, counts: list[int], pending: Iterable[Posting], anomalous: bool,
                     planner: Planner, receipt: Receipt) -> tuple[Range | None, bool]:
    """Return the winning affordable batch and whether a useful move was over budget."""
    helpful, (one, two), cap = _gains(scorer, counts, anomalous)
    options = [posting for posting in pending if helpful[posting.column]]
    best = best_key = None
    unaffordable = False
    for candidate in _menu(options, planner):
        records = candidate.records
        first, last = records[0], records[-1]
        gain = one[first.column]
        if len(records) == 2:
            gain = two[first.column] if first.column == last.column else gain + one[last.column]
        if gain <= 0:
            continue
        size, calls, count = candidate.price(planner.max_span)
        if not receipt.fits(size, calls, count):
            unaffordable = True
            continue
        cost = planner.alpha * size + planner.beta * calls
        if planner.strategy == "joint":
            capped = min(gain, cap) if cap > 0 else gain
            rank = (-float(capped / cost), cost)
        elif planner.strategy == "lowest-bytes-pairs":
            rank = (Fraction(size, count), Fraction(calls, count), -gain)
        elif planner.strategy == "lowest-bytes":
            rank = (size, calls, -gain)
        else:
            rank = (-gain, cost)
        key = (*rank, count, first.offset, tuple(record.line for record in records))
        if best_key is None or key < best_key:
            best, best_key = candidate, key
    return best, unaffordable


def _preflight_replay(postings: Iterable[Posting], retrieval: Retrieval, trust: str, replay: Limits, *,
                      alpha: int = 1, beta: int = 64) -> None:
    index = retrieval.index
    caps = replay.for_upload(index.size, index.summary.diagnostics.physical_lines)
    plan = coalesce(postings, alpha=alpha, beta=beta)
    size, calls, count = total_price(plan, MAX_SPAN)
    if trust == "whole-source-hash":
        size += index.size
        calls += (index.size + MAX_SPAN - 1) // MAX_SPAN
    if size > caps["logical_bytes"] or calls > caps["read_calls"] or count > caps["selected_records"]:
        raise EvidenceError("budget_exhausted", "Independent replay ranges exceed its phase budget")


def _sufficient(scorer: CountScorer, counts: list[int], session: Session, cap: int, *, reserve: int = 1,
                ) -> tuple[Proof | None, str]:
    if tuple(counts) == session.ceiling:
        reserve = 0
    proof = scorer.prove(counts, cap, reserve=reserve)
    if proof is None:
        return None, "count_box_exceeds_numerical_limits"
    if not proof.agrees(session.threshold, session.anomalous):
        return None, "mixed_label_box"
    return proof, ""


def _acquire(session: Session, retrieval: Retrieval, scorer: CountScorer, bundle: ModelBundle,
             planner: Planner, receipt: Receipt, *, fixed_cover=coalesce) -> tuple[Proof | None, str]:
    cap = receipt.limits["completions"]
    if planner.strategy == "full":
        return None, "full_indexed_method"
    proof, reason = _sufficient(scorer, retrieval.counts, session, cap)
    if proof is not None:
        return proof, ""
    if session.associated > planner.max_postings:
        return None, f"associated_posting_limit:{reason}"
    virtual = retrieval.counts.copy()
    staged = {}
    for _ in range(planner.max_rounds):
        started = perf_counter_ns()
        try:
            candidate, unaffordable = choose_candidate(
                scorer, virtual if planner.simulate else retrieval.counts,
                (record for record in session.postings if record.line not in staged and record.line not in retrieval.credited),
                session.anomalous, planner, receipt,
            )
        finally:
            receipt.planning_ns += perf_counter_ns() - started
            receipt.planning_rounds += 1
        if candidate is None:
            prefix = "candidate_budget" if unaffordable else "no_helpful_candidate"
            return None, f"{prefix}:{reason}"
        size, calls, count = candidate.price(planner.max_span)
        receipt.planning_actions.append({
            "lines": [record.line for record in candidate.records], "simulated": planner.simulate,
            "guarded_bytes": size, "read_calls": calls,
            "cost_per_line": [planner.alpha * size + planner.beta * calls, count],
        })
        if planner.simulate:
            for record in candidate.records:
                staged[record.line] = record
                virtual[record.column] += 1
            simulation_cap = min(cap, (scorer.limit - scorer.rows - 1) // 2)
            rows_before = scorer.rows
            started = perf_counter_ns()
            try:
                proof, reason = _sufficient(scorer, virtual, session, simulation_cap)
            finally:
                receipt.simulation_rows += scorer.rows - rows_before
                receipt.planning_ns += perf_counter_ns() - started
            if proof is None:
                continue
            plan = tuple(fixed_cover(staged.values(), alpha=planner.alpha, beta=planner.beta, max_span=planner.max_span))
            if not receipt.fits(*total_price(plan, planner.max_span)):
                return None, "simulated_set_budget"
        else:
            plan = (candidate,)
        retrieval.fetch(plan, session.aggregate.block_id, bundle, phase_name="acquisition")
        proof, reason = _sufficient(scorer, retrieval.counts, session, cap)
        if proof is not None:
            return proof, ""
    return None, f"planner_round_limit:{reason}"


def _full(session: Session, retrieval: Retrieval, scorer: CountScorer, bundle: ModelBundle, planner: Planner,
          trust: str, replay: Limits, *, replay_pricing=(1, 64), fixed_cover=coalesce) -> Proof:
    if len(session.postings) != session.full["eligible_count"]:
        raise EvidenceError("budget_exhausted", "Full witness exceeds the selected-record representation limit")
    if min(scorer.limit - scorer.rows, retrieval.receipt.limits["completions"]) < 1:
        raise EvidenceError("budget_exhausted", "No reserved work remains for the full singleton")
    plan = tuple(fixed_cover((record for record in session.postings if record.line not in retrieval.credited),
                             alpha=planner.alpha, beta=planner.beta, max_span=planner.max_span))
    _preflight_replay(session.postings, retrieval, trust, replay, alpha=replay_pricing[0], beta=replay_pricing[1])
    retrieval.fetch(plan, session.aggregate.block_id, bundle, phase_name="fallback")
    return _full_proof(session, retrieval, scorer)


def _full_proof(session: Session, retrieval: Retrieval, scorer: CountScorer) -> Proof:
    if retrieval.aggregate != session.aggregate or tuple(retrieval.counts) != session.ceiling:
        raise ValueError("Retrieved full aggregate differs from the original")
    proof = scorer.prove(retrieval.counts, 1)
    if proof is None or proof.minimum.hex() != session.full["score"] or not proof.agrees(session.threshold, session.anomalous):
        raise ValueError("Full singleton differs from the original prediction")
    return proof


def _execution(receipt: Receipt, verification: str, planner: Planner) -> dict:
    return {**receipt.document(verification), "planner_options": {
        "alpha": planner.alpha, "beta": planner.beta, "max_span": planner.max_span,
        "max_postings": planner.max_postings, "max_rounds": planner.max_rounds,
        "simulate": planner.simulate, "fallback": planner.fallback,
    }}


def seal(session, retrieval, scorer, profile, proof, trust, replay_limits, *, replay_pricing=(1, 64)) -> dict:
    if len(retrieval.credited) == session.full["eligible_count"] and retrieval.aggregate != session.aggregate:
        raise ValueError("The complete retrieved aggregate differs from the original")
    if proof.completions == 1 and proof.minimum.hex() != session.full["score"]:
        raise ValueError("Singleton score differs from the original full score")
    _preflight_replay(
        (record for record in session.postings if record.line in retrieval.credited), retrieval, trust, replay_limits,
        alpha=replay_pricing[0], beta=replay_pricing[1],
    )
    records = [retrieval.credited[line] for line in sorted(retrieval.credited)]
    return semantic_document(session, retrieval.counts, records, profile,
                             scorer.outward_bounds(retrieval.counts), proof, trust)


def seal_and_replay(store, bundle, analysis, block, trust, semantic, receipt, planner, replay_limits, *,
                    replay_pricing=(1, 64), attribution=None) -> dict:
    witness_id = json_identity(semantic)
    candidate = {"witness_id": witness_id, "semantic": semantic, "execution": _execution(receipt, "incomplete", planner)}
    if attribution is not None:
        candidate["execution"]["attribution"] = attribution
    payload = canonical(candidate)
    replay_started = perf_counter_ns()
    replay = verify(store, bundle, analysis, block, trust, payload, expected_id=witness_id,
                    limits=replay_limits, alpha=replay_pricing[0], beta=replay_pricing[1])
    execution = candidate["execution"]
    execution.update(replay=replay["execution"], verification=replay["execution"]["verification"],
                     witness_input_bytes=len(payload), generation_duration_ns=replay_started - receipt.started)
    wire_bytes = len(canonical(candidate))
    elapsed = perf_counter_ns() - receipt.started
    execution["end_to_end_ns"] = elapsed
    wire_bytes += len(f',"end_to_end_ns":{elapsed}')
    if replay["status"] != "verified" or wire_bytes > MAX_WITNESS_BYTES:
        status, causes = ("budget_exhausted", ["Witness and receipts exceed the serialization limit"])
        if replay["status"] != "verified":
            status, causes = replay["status"], replay["causes"]
        return {"status": status, "causes": causes, "witness_id": None, "execution": execution}
    return candidate


def generate(store: AnalysisStore, bundle: ModelBundle, analysis: str, block: str, trust: str, *,
             limits: Limits = DEFAULT_LIMITS, replay_limits: Limits | None = None, planner: Planner = DEFAULT_PLANNER,
             include_contributions: bool = False,
             replay_pricing: tuple[int, int] = (1, 64),
             ) -> dict:
    """Select evidence, then certify only when a fresh independent replay succeeds."""
    receipt = Receipt(planner.strategy + "/1")
    replay_limits = limits if replay_limits is None else replay_limits
    causes = ()
    try:
        with open_verified_session(store, bundle, analysis, block, trust, limits, receipt) as (
            session, retrieval, scorer, profile,
        ):
            retrieval.max_span = planner.max_span
            proof, reason = _acquire(session, retrieval, scorer, bundle, planner, receipt)
            if proof is None:
                causes = (reason,)
                if not planner.fallback and planner.strategy != "full":
                    if reason.startswith("candidate_budget") or reason == "simulated_set_budget":
                        status = "budget_exhausted"
                    elif "count_box_exceeds_numerical_limits" in reason or not reason.endswith("mixed_label_box"):
                        status = "numerical_ambiguity"
                    else:
                        status = "insufficient_evidence"
                    raise EvidenceError(status, "The planner stopped without a proof")
                receipt.fallback_reason = reason
                proof = _full(session, retrieval, scorer, bundle, planner, trust, replay_limits,
                              replay_pricing=replay_pricing)
            semantic = seal(session, retrieval, scorer, profile, proof, trust, replay_limits,
                            replay_pricing=replay_pricing)
            attribution = scorer.full_attribution() if include_contributions else None
        return seal_and_replay(store, bundle, analysis, block, trust, semantic, receipt, planner, replay_limits,
                               replay_pricing=replay_pricing, attribution=attribution)
    except OPERATION_ERRORS as error:
        return failure(error, receipt, causes=causes)
