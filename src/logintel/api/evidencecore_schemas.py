"""Bounded public projection of an EvidenceCore investigation."""

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    NonNegativeInt,
    PositiveInt,
    StringConstraints,
)

from logintel.api.analysis_schemas import AnalysisID
from logintel.api.config import BundleID
from logintel.api.investigation_schemas import BlockID, Label
from logintel.api.schemas import UnitInterval

REFERENCE_LIMIT = 24
CONTRIBUTION_LIMIT = 6
Trust = Literal["trusted-local", "whole-source-hash"]
Budget = Literal["standard", "budgeted"]
Failure = Literal["integrity_failure", "unsupported_input", "unscorable", "budget_exhausted",
                  "numerical_ambiguity", "insufficient_evidence"]
HexFloat = Annotated[str, StringConstraints(max_length=32, pattern=r"^-?0x[01]\.[0-9a-f]+p[+-][0-9]+$")]


class EvidenceCoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trust: Trust
    budget: Budget


class NumericProfile(BaseModel):
    evaluator: Literal["canonical-single-csr/2"]
    runtime_id: BundleID
    arithmetic: Literal["f32-transform/f64-scorer"]
    rounding: Literal["nearest-even"]


class WitnessBinding(BaseModel):
    source_sha256: BundleID
    source_bytes: PositiveInt
    bundle_id: BundleID
    feature_schema_id: BundleID
    numeric_profile: NumericProfile


class OriginalPrediction(BaseModel):
    score: UnitInterval
    score_hex: HexFloat
    threshold: UnitInterval
    threshold_hex: HexFloat
    label: Label
    exact_parity: Literal[True]


class SelectedRecord(BaseModel):
    line: PositiveInt
    offset: NonNegativeInt
    length: PositiveInt
    raw_sha256: BundleID
    template_id: BundleID
    column: Annotated[int, Field(ge=0, le=84)]


class EvidenceSelection(BaseModel):
    mode: Literal["index_only", "partial", "full"]
    eligible_records: PositiveInt
    selected_records: NonNegativeInt
    omitted_records: NonNegativeInt
    selected_bytes: NonNegativeInt
    references: Annotated[list[SelectedRecord], Field(max_length=REFERENCE_LIMIT)]
    references_truncated: bool


class NumericalProof(BaseModel):
    logit_reference_hex: tuple[HexFloat, HexFloat]
    logit_method: Literal["exact-products-outward-f64"]
    score_interval: tuple[UnitInterval, UnitInterval]
    score_interval_hex: tuple[HexFloat, HexFloat]
    method: Literal["enumerated", "singleton"]
    completions: PositiveInt
    independent_replay: Literal["verified"]


class WorkReceipt(BaseModel):
    logical_bytes: NonNegativeInt
    read_calls: NonNegativeInt
    hash_bytes: NonNegativeInt
    hash_calls: NonNegativeInt
    proof_rows: NonNegativeInt
    elapsed_ns: NonNegativeInt


class InvestigationReceipt(BaseModel):
    generation: WorkReceipt | None
    replay: WorkReceipt | None
    combined_logical_bytes: NonNegativeInt | None
    planning_ns: NonNegativeInt | None
    end_to_end_ns: NonNegativeInt | None
    fallback_reason: str | None


class Contribution(BaseModel):
    column: Annotated[int, Field(ge=0, le=84)]
    count: NonNegativeInt
    logit_delta: FiniteFloat
    template_id: BundleID | None = None
    component: Annotated[str, StringConstraints(max_length=256)] | None = None
    description: Annotated[str, StringConstraints(max_length=512)] | None = None


class SignedContributions(BaseModel):
    positive: Annotated[list[Contribution], Field(max_length=CONTRIBUTION_LIMIT)]
    negative: Annotated[list[Contribution], Field(max_length=CONTRIBUTION_LIMIT)]
    unknown: Contribution
    intercept: FiniteFloat
    reconstructed_logit: FiniteFloat
    deployed_logit: FiniteFloat
    absolute_logit_difference: FiniteFloat
    exact_logit_parity: bool


class Investigation(BaseModel):
    analysis_id: AnalysisID
    session_id: BlockID
    trust: Trust
    budget: Budget
    execution: InvestigationReceipt


class CertifiedInvestigation(Investigation):
    status: Literal["certified"]
    witness_id: BundleID
    binding: WitnessBinding
    prediction: OriginalPrediction
    evidence: EvidenceSelection
    proof: NumericalProof
    contributions: SignedContributions | None


class FailedInvestigation(Investigation):
    status: Failure
    message: str


EvidenceCoreResponse = Annotated[CertifiedInvestigation | FailedInvestigation, Field(discriminator="status")]
