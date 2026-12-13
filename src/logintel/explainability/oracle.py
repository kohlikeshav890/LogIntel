"""Small offline reference oracle for synthetic sessions up to twelve eligible lines."""

from itertools import product

import numpy as np
from scipy.sparse import csr_matrix

from logintel.model_bundle import ModelBundle

from .bounds import Proof, completion_count
from .evidence import Posting, Range
from .limits import DIMENSION, MAX_SPAN

MAX_ORACLE_RECORDS = 12


def _score(bundle: ModelBundle, counts: tuple[int, ...]) -> float:
    # Independent row construction, using the same fitted numerical authority.
    return float(bundle._model.score_anomaly(csr_matrix(np.asarray([counts], dtype=np.float32)))[0])


def audit_box(bundle: ModelBundle, ceiling: list[int], verified: list[int]) -> Proof:
    size = completion_count(verified, ceiling, 2**MAX_ORACLE_RECORDS)
    if size > 2**MAX_ORACLE_RECORDS:
        raise ValueError("Box exceeds the offline reference row limit")
    scores = [_score(bundle, counts)
              for counts in product(*(range(c, n + 1) for c, n in zip(verified, ceiling, strict=True)))]
    return Proof(min(scores), max(scores), size)


def _cheapest_cover(records: list[Posting], alpha: int, beta: int, max_span: int) -> int:
    costs = [0]
    for end in range(1, len(records) + 1):
        best = None
        for start in range(end - 1, -1, -1):
            span = records[end - 1].end - records[start].start
            if end - start > 1 and span > max_span:
                break
            size, calls, _ = Range(tuple(records[start:end])).price(max_span)
            price = costs[start] + alpha * size + beta * calls
            best = price if best is None else min(best, price)
        costs.append(best)
    return costs[-1]


def minimum_witness(bundle: ModelBundle, postings: list[Posting], anomalous: bool, *,
                    alpha: int = 1, beta: int = 64, max_span: int = MAX_SPAN,
                    completion_cap: int | None = None) -> tuple[int, tuple[int, ...]]:
    """Return the minimum fixed-set source cost and ordered IDs under the small reference model."""
    optima, _ = witness_optima(bundle, postings, anomalous, (completion_cap,), alpha=alpha, beta=beta, max_span=max_span)
    return optima[completion_cap]


def witness_optima(bundle: ModelBundle, postings: list[Posting], anomalous: bool, completion_caps,
                    *, alpha: int = 1, beta: int = 64, max_span: int = MAX_SPAN):
    """Compute multiple cap-constrained optima from one enumeration of actual scores."""
    if not 1 <= len(postings) <= MAX_ORACLE_RECORDS:
        raise ValueError("Oracle requires one to twelve eligible postings")
    records = sorted(postings, key=lambda item: item.line)
    scores = {}
    agree = []
    keys = []
    for mask in range(1 << len(records)):
        counts = [0] * DIMENSION
        for index, record in enumerate(records):
            if mask & (1 << index):
                counts[record.column] += 1
        counts = tuple(counts)
        if counts not in scores:
            scores[counts] = _score(bundle, counts)
        agree.append((scores[counts] >= bundle.threshold) == anomalous)
        keys.append(counts)
    for position in range(len(records)):
        bit = 1 << position
        for mask, same_label in enumerate(agree):
            if same_label and not mask & bit:
                agree[mask] = agree[mask | bit]
    best = dict.fromkeys(completion_caps)
    for mask, sufficient in enumerate(agree):
        if not sufficient:
            continue
        selected = [record for index, record in enumerate(records) if mask & (1 << index)]
        key = (_cheapest_cover(selected, alpha, beta, max_span), sum(record.length for record in selected),
               len(selected), tuple(record.line for record in selected))
        for cap, current in best.items():
            if cap is not None and completion_count(keys[mask], keys[-1], cap) > cap:
                continue
            if current is None or key < current:
                best[cap] = key
    if any(value is None for value in best.values()):
        raise ValueError("The full oracle row does not reproduce the target class within the box cap")
    return {cap: (value[0], value[3]) for cap, value in best.items()}, len(scores)
