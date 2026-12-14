"""Run the trusted EvidenceCore workflow and expose a bounded display summary."""

import logging
import sqlite3
from typing import Annotated

from anyio import WouldBlock
from fastapi import APIRouter, Depends, Request, Response

from logintel.api.analysis_routes import get_analysis_store
from logintel.api.analysis_schemas import AnalysisID
from logintel.api.analysis_store import AnalysisStore, UnsupportedIndexVersion
from logintel.api.errors import ApiError
from logintel.api.evidencecore_schemas import (
    CONTRIBUTION_LIMIT,
    REFERENCE_LIMIT,
    CertifiedInvestigation,
    Contribution,
    EvidenceCoreRequest,
    EvidenceCoreResponse,
    EvidenceSelection,
    FailedInvestigation,
    InvestigationReceipt,
    NumericalProof,
    OriginalPrediction,
    SignedContributions,
    WitnessBinding,
    WorkReceipt,
)
from logintel.api.investigation import require_session
from logintel.api.investigation_schemas import BlockID
from logintel.api.request_body import BoundedJSONRoute
from logintel.api.routes import get_model_service
from logintel.api.schemas import ErrorResponse
from logintel.api.service import ModelService
from logintel.explainability import planner
from logintel.explainability.limits import DEFAULT_LIMITS, Limits

logger = logging.getLogger("uvicorn.error.logintel")

_FAILURE_MESSAGES = {
    "integrity_failure": "The source, evidence index, or verification binding is inconsistent.",
    "unsupported_input": "The analysis or numerical runtime is incompatible with EvidenceCore.",
    "unscorable": "This block has no eligible events and has no stored decision to verify.",
    "budget_exhausted": "The investigation or independent replay exceeded the selected budget.",
    "numerical_ambiguity": "The available work could not establish a deployed-score proof.",
    "insufficient_evidence": "The verified records did not establish decision invariance.",
}
_FALLBACK_MESSAGES = {
    "associated_posting_limit": "The session exceeded the adaptive planning posting limit.",
    "planner_round_limit": "Adaptive planning reached its round limit.",
    "candidate_budget": "No useful candidate fit the remaining budget.",
    "no_helpful_candidate": "No remaining candidate improved the adverse bound.",
    "count_box_exceeds_numerical_limits": "The remaining count box exceeded the numerical limits.",
}
_REQUEST_BYTES = 1024


class EvidenceCoreBodyRoute(BoundedJSONRoute):
    def body_limit(self, request: Request) -> int:
        return _REQUEST_BYTES


router = APIRouter(route_class=EvidenceCoreBodyRoute, tags=["investigation"])


def _work(receipt: dict | None) -> WorkReceipt | None:
    if receipt is None:
        return None
    phases = receipt["phases"]
    hashes = [phase for phase in phases if phase["name"] == "source_hash"]
    return WorkReceipt(
        logical_bytes=sum(phase["logical_bytes"] for phase in phases),
        read_calls=sum(phase["read_calls"] for phase in phases),
        hash_bytes=sum(phase["logical_bytes"] for phase in hashes),
        hash_calls=sum(phase["read_calls"] for phase in hashes),
        proof_rows=receipt["proof_rows"], elapsed_ns=receipt["elapsed_ns"],
    )


def _receipt(result: dict | None = None) -> InvestigationReceipt:
    generation = _work(result)
    replay = _work(result.get("replay")) if result else None
    reason = result.get("fallback_reason") if result else None
    return InvestigationReceipt(
        generation=generation, replay=replay,
        combined_logical_bytes=(generation.logical_bytes + (replay.logical_bytes if replay else 0)
                                if generation else None),
        planning_ns=result.get("planning_ns") if result else None,
        end_to_end_ns=result.get("end_to_end_ns") if result else None,
        fallback_reason=(_FALLBACK_MESSAGES.get(reason.split(":", 1)[0], "Adaptive planning used full retrieval.")
                         if reason else None),
    )


def _signed_summary(values: dict | None, service: ModelService) -> SignedContributions | None:
    if values is None:
        return None
    vocab = service.bundle.schema.vocabulary
    terms = [(count, float.fromhex(delta)) for count, delta in values["terms"]]

    def term(column: int) -> Contribution:
        template = vocab.templates[column] if column < vocab.unknown_index else None
        count, delta = terms[column]
        return Contribution(column=column, count=count, logit_delta=delta,
                            template_id=template.template_id if template else None,
                            component=(template.component or "")[:256] if template else None,
                            description=(template.normalized_template or "")[:512] if template else None)

    known = range(vocab.unknown_index)
    positive = sorted((col for col in known if terms[col][1] > 0), key=lambda col: (-terms[col][1], col))
    negative = sorted((col for col in known if terms[col][1] < 0), key=lambda col: (terms[col][1], col))
    return SignedContributions(
        positive=[term(col) for col in positive[:CONTRIBUTION_LIMIT]],
        negative=[term(col) for col in negative[:CONTRIBUTION_LIMIT]],
        unknown=term(vocab.unknown_index),
        intercept=float.fromhex(values["intercept"]),
        reconstructed_logit=float.fromhex(values["reconstructed_logit"]),
        deployed_logit=float.fromhex(values["deployed_logit"]),
        absolute_logit_difference=float.fromhex(values["absolute_logit_difference"]),
        exact_logit_parity=values["exact_logit_parity"],
    )


def investigate(store: AnalysisStore, service: ModelService, analysis: str, block: str,
                request: EvidenceCoreRequest) -> EvidenceCoreResponse:
    common = {"analysis_id": analysis, "session_id": block, "trust": request.trust, "budget": request.budget}
    try:
        with store.open_evidence_index(analysis) as index:
            require_session(index, block)
    except (ValueError, OSError, sqlite3.Error) as error:
        logger.warning("EvidenceCore could not open analysis %s", analysis, exc_info=error)
        status = "unsupported_input" if isinstance(error, UnsupportedIndexVersion) else "integrity_failure"
        return FailedInvestigation(**common, status=status, message=_FAILURE_MESSAGES[status], execution=_receipt())

    limits = Limits.budgeted() if request.budget == "budgeted" else DEFAULT_LIMITS
    result = planner.generate(store, service.bundle, analysis, block, request.trust, limits=limits,
                              include_contributions=True)
    execution = result["execution"]
    receipt = _receipt(execution)
    if result["witness_id"] is None:
        status = result["status"]
        logger.info("EvidenceCore outcome %s for analysis %s session %s", status, analysis, block)
        return FailedInvestigation(**common, status=status, message=_FAILURE_MESSAGES[status], execution=receipt)
    if execution.get("verification") != "verified" or execution.get("replay", {}).get("verification") != "verified":
        return FailedInvestigation(**common, status="integrity_failure", message=_FAILURE_MESSAGES["integrity_failure"],
                                   execution=receipt)

    semantic = result["semantic"]
    bound, full, box = semantic["binding"], semantic["full"], semantic["bounds"]
    records = semantic["records"]
    return CertifiedInvestigation(
        **common, status="certified", witness_id=result["witness_id"],
        binding=WitnessBinding(source_sha256=bound["source_sha256"], source_bytes=bound["source_bytes"],
                               bundle_id=bound["bundle_id"], feature_schema_id=bound["feature_schema_id"],
                               numeric_profile=semantic["numeric_profile"]),
        prediction=OriginalPrediction(score=float.fromhex(full["score"]), score_hex=full["score"],
                                      threshold=float.fromhex(bound["threshold"]), threshold_hex=bound["threshold"],
                                      label=full["label"], exact_parity=True),
        evidence=EvidenceSelection(mode=semantic["result"]["evidence_mode"], eligible_records=full["eligible_count"],
                                   selected_records=len(records), omitted_records=full["eligible_count"] - len(records),
                                   selected_bytes=execution["selected_bytes"], references=records[:REFERENCE_LIMIT],
                                   references_truncated=len(records) > REFERENCE_LIMIT),
        proof=NumericalProof(logit_reference_hex=box["logit"], logit_method=box["logit_method"],
                             score_interval=tuple(map(float.fromhex, box["score"])), score_interval_hex=box["score"],
                             method=box["score_method"], completions=box["completions_evaluated"],
                             independent_replay="verified"),
        execution=receipt, contributions=_signed_summary(execution.get("attribution"), service),
    )


@router.post("/analyses/{analysis_id}/sessions/{session_id}/evidencecore", response_model=EvidenceCoreResponse,
             responses={code: {"model": ErrorResponse} for code in (400, 404, 409, 413, 415, 422, 429, 500, 503)})
async def evidencecore(
    analysis_id: AnalysisID, session_id: BlockID, options: EvidenceCoreRequest, request: Request, response: Response,
    store: Annotated[AnalysisStore, Depends(get_analysis_store)],
    service: Annotated[ModelService, Depends(get_model_service)],
) -> EvidenceCoreResponse:
    response.headers["Cache-Control"] = "no-store"
    state = request.app.state
    slot = state.evidencecore_slot
    if state.analysis_slots.borrowed_tokens:
        raise ApiError(429, "evidencecore_busy", "An upload currently holds the investigation resources")
    try:
        slot.acquire_nowait()
    except WouldBlock as error:
        raise ApiError(429, "evidencecore_busy", "An EvidenceCore investigation is already active") from error
    try:
        return await state.storage_workers.run(investigate, store, service, analysis_id, session_id, options)
    finally:
        slot.release()
