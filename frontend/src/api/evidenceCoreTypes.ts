import type { Label } from './investigationTypes'

export type EvidenceTrust = 'trusted-local' | 'whole-source-hash'
export type EvidenceBudget = 'standard' | 'budgeted'
export type EvidenceMode = 'index_only' | 'partial' | 'full'
export type EvidenceFailure = 'integrity_failure' | 'unsupported_input' | 'unscorable' |
  'budget_exhausted' | 'numerical_ambiguity' | 'insufficient_evidence'

export interface EvidenceCoreOptions {
  trust: EvidenceTrust
  budget: EvidenceBudget
}

export interface WorkReceipt {
  logical_bytes: number
  read_calls: number
  hash_bytes: number
  hash_calls: number
  proof_rows: number
  elapsed_ns: number
}

interface Investigation {
  analysis_id: string
  session_id: string
  trust: EvidenceTrust
  budget: EvidenceBudget
  execution: {
    generation: WorkReceipt | null
    replay: WorkReceipt | null
    combined_logical_bytes: number | null
    planning_ns: number | null
    end_to_end_ns: number | null
    fallback_reason: string | null
  }
}

export interface Contribution {
  column: number
  count: number
  logit_delta: number
  template_id: string | null
  component: string | null
  description: string | null
}

export interface SignedContributions {
  positive: Contribution[]
  negative: Contribution[]
  unknown: Contribution
  intercept: number
  reconstructed_logit: number
  deployed_logit: number
  absolute_logit_difference: number
  exact_logit_parity: boolean
}

export interface CertifiedInvestigation extends Investigation {
  status: 'certified'
  witness_id: string
  binding: {
    source_sha256: string
    source_bytes: number
    bundle_id: string
    feature_schema_id: string
    numeric_profile: { evaluator: 'canonical-single-csr/1'; runtime_id: string;
      arithmetic: 'f32-transform/f64-scorer'; rounding: 'nearest-even' }
  }
  prediction: { score: number; score_hex: string; threshold: number; threshold_hex: string;
    label: Label; exact_parity: true }
  evidence: {
    mode: EvidenceMode
    eligible_records: number
    selected_records: number
    omitted_records: number
    selected_bytes: number
    references: { line: number; offset: number; length: number; raw_sha256: string; template_id: string; column: number }[]
    references_truncated: boolean
  }
  proof: { logit_reference_hex: [string, string]; logit_method: 'exact-products-outward-f64';
    score_interval: [number, number]; score_interval_hex: [string, string]; method: 'enumerated' | 'singleton';
    completions: number; independent_replay: 'verified' }
  contributions: SignedContributions | null
}

export type EvidenceCoreResponse = CertifiedInvestigation | (Investigation & { status: EvidenceFailure; message: string })
