"""Independent replay of a semantic witness against trusted local authorities."""

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from time import perf_counter_ns

from logintel.api.analysis_schemas import ANALYSIS_ID_PATTERN
from logintel.api.analysis_store import AnalysisStore, UnsupportedIndexVersion
from logintel.api.errors import ApiError
from logintel.features.schema import SHA256, json_identity
from logintel.ingestion.dataset import BLOCK_ID, DatasetError
from logintel.model_bundle import ModelBundle

from .bounds import CountScorer, numeric_profile
from .evidence import (
    Receipt,
    Retrieval,
    Session,
    _binding,
    coalesce,
    configure,
    reconcile,
)
from .limits import DEFAULT_LIMITS, TRUST_POLICIES, EvidenceError, Limits
from .witness import canonical, parse_witness, semantic_document


@contextmanager
def open_verified_session(store: AnalysisStore, bundle: ModelBundle, analysis: str, block: str, trust: str,
                          limits: Limits, receipt: Receipt, *, selected: set[int] | None = None,
                          claimed_binding: dict | None = None, claimed_profile: dict | None = None,
                          retain_context: bool = False, defer_source_hash: bool = False,
                          ) -> Iterator[tuple[Session, Retrieval, CountScorer, dict]]:
    if (not re.fullmatch(ANALYSIS_ID_PATTERN, analysis) or len(block) > 128 or not BLOCK_ID.fullmatch(block)
            or trust not in TRUST_POLICIES):
        raise EvidenceError("unsupported_input", "Invalid analysis, session or trust policy")
    started = perf_counter_ns()
    with store.open_evidence_index(analysis) as index, index.open_source() as stream:
        receipt.catalog_index_open_ns = perf_counter_ns() - started
        receipt.catalog_opens = receipt.index_opens = 1
        receipt.metadata_ns += receipt.catalog_index_open_ns
        binding = _binding(index, bundle, block)
        if claimed_binding is not None and canonical(claimed_binding) != canonical(binding):
            raise ValueError("Witness binding differs from the trusted analysis")
        lines = configure(index, receipt, limits)
        with numeric_profile(bundle) as profile:
            if claimed_profile is not None and canonical(claimed_profile) != canonical(profile):
                raise EvidenceError("unsupported_input", "Witness numerical build or runtime differs")
            session = reconcile(index, bundle, block, lines, receipt, selected=selected, binding=binding,
                                retain_context=retain_context)
            receipt.original = session.full
            scorer = CountScorer(bundle, session.ceiling, receipt.limits["proof_rows"])
            try:
                original = scorer.score(session.ceiling)
                receipt.score_parity = (original.hex() == session.full["score"]
                                        and (original >= session.threshold) == session.anomalous)
                if not receipt.score_parity:
                    raise ValueError("Stored batched prediction differs from the canonical full-row prediction")
                retrieval = Retrieval(index, stream, receipt)
                if trust == "whole-source-hash" and not defer_source_hash:
                    retrieval.verify_source()
                yield session, retrieval, scorer, profile
            finally:
                receipt.proof_rows = scorer.rows
                receipt.transform_rows = scorer.transform_rows


def failure(error: Exception, receipt: Receipt, *, causes: tuple[str, ...] = ()) -> dict:
    if isinstance(error, EvidenceError):
        status = error.status
    elif isinstance(error, (ApiError, UnsupportedIndexVersion, DatasetError, FloatingPointError)):
        status = "unsupported_input"
    else:
        status = "integrity_failure"
    outcome = "failed" if status == "integrity_failure" else "incomplete"
    return {"witness_id": None, "status": status, "causes": [str(error), *causes], "execution": receipt.document(outcome)}


OPERATION_ERRORS = (
    ValueError, OSError, sqlite3.Error, OverflowError, FloatingPointError, ApiError, DatasetError, KeyError, TypeError,
)


def verify(store: AnalysisStore, bundle: ModelBundle, analysis: str, block: str, trust: str,
           payload: bytes, *, expected_id: str | None = None, limits: Limits = DEFAULT_LIMITS,
           alpha: int = 1, beta: int = 64) -> dict:
    """Reopen the supplied trusted analysis and establish every asserted semantic field."""
    receipt = Receipt("independent-replay/1")
    try:
        if type(alpha) is not int or type(beta) is not int or not 1 <= alpha <= 4096 or not 0 <= beta <= 4096:
            raise EvidenceError("unsupported_input", "Unsupported replay cost parameters")
        if expected_id is not None and (not isinstance(expected_id, str) or not SHA256.fullmatch(expected_id)):
            raise EvidenceError("unsupported_input", "Expected witness identity must be a lowercase SHA-256")
        document = parse_witness(payload, expected_id)
        semantic = document["semantic"]
        if semantic["result"]["trust"] != trust:
            raise ValueError("Witness uses a different trust policy")
        records = semantic["records"]
        with open_verified_session(
            store, bundle, analysis, block, trust, limits, receipt, selected={record["line"] for record in records},
            claimed_binding=semantic["binding"], claimed_profile=semantic["numeric_profile"],
        ) as (session, retrieval, scorer, profile):
            if (list(session.ceiling) != semantic["ceiling"] or canonical(session.full) != canonical(semantic["full"])
                    or len(records) != len(session.postings)):
                raise ValueError("Witness ceiling, full prediction or selected posting IDs differ")
            for claimed, posting in zip(records, session.postings, strict=True):
                if (claimed["line"], claimed["offset"], claimed["length"], claimed["template_id"], claimed["column"]) != (
                    posting.line, posting.offset, posting.length, posting.template_id, posting.column
                ):
                    raise ValueError("Selected record binding differs from the trusted posting")
            retrieval.fetch(tuple(coalesce(session.postings, alpha=alpha, beta=beta)), block, bundle, phase_name="replay",
                            expected_digests={record["line"]: record["raw_sha256"] for record in records})
            retrieved_records = list(retrieval.credited.values())
            if records != retrieved_records or retrieval.counts != semantic["verified"]:
                raise ValueError("Selected byte digests or verified counts differ")
            if len(records) == session.full["eligible_count"] and retrieval.aggregate != session.aggregate:
                raise ValueError("The full replay aggregate differs from the original")
            proof = scorer.prove(retrieval.counts, receipt.limits["completions"])
            if proof is None:
                raise EvidenceError("budget_exhausted", "Independent replay cannot enumerate the box within its limits")
            if not proof.agrees(session.threshold, session.anomalous):
                raise ValueError("The claimed certificate admits a contrary deployed decision")
            if proof.completions == 1 and proof.minimum.hex() != session.full["score"]:
                raise ValueError("Replayed singleton score differs from the original full score")
            computed = semantic_document(session, retrieval.counts, retrieved_records, profile,
                                         scorer.outward_bounds(retrieval.counts), proof, trust)
            if canonical(computed) != canonical(semantic) or json_identity(computed) != document["witness_id"]:
                raise ValueError("Replayed semantic fields or identity differ")
    except OPERATION_ERRORS as error:
        return failure(error, receipt)
    return {"status": "verified", "witness_id": document["witness_id"], "execution": receipt.document("verified")}
