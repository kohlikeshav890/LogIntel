import type { AnalysisModel, EvaluationSummary, ModelMetadata } from './types'

export type Label = 'normal' | 'anomalous'
export type SessionFilter = 'all' | Label | 'unscorable'
export type SessionSort = 'score' | 'event_count' | 'observed_timestamp'
export type ParseStatus = 'parsed' | 'failed'
export type Exclusion = 'no_block' | 'multiple_blocks' | 'empty_record' | 'malformed_header' | 'invalid_timestamp' | 'decoding_error' | 'record_too_long'

export interface SessionFilters {
  label?: SessionFilter
  session_id?: string
  sort?: SessionSort
  direction?: 'asc' | 'desc'
}

export interface EvidenceFilters {
  session_id?: string
  record_id?: number
  template_id?: string
  severity?: string
  parse_status?: ParseStatus
  eligible?: boolean
  exclusion_reason?: Exclusion
}

export interface CursorPage<T> {
  items: T[]
  next_cursor: string | null
}

export interface SessionSummary {
  analysis_id: string
  session_id: string
  first_observed_timestamp: string
  last_observed_timestamp: string
  eligible_event_count: number
  distinct_template_count: number
  unknown_template_event_count: number
  score: number | null
  label: Label | null
  status: 'scorable' | 'unscorable'
  warnings: string[]
}

export interface TemplateDescription {
  template_id: string
  component: string
  normalized_template: string
  description_truncated: boolean
}

export interface SessionTemplate extends TemplateDescription {
  event_count: number
  known: boolean | null
}

export interface RecordAssociations {
  associated_block_ids: string[]
  association_count: number
  associations_truncated: boolean
}

export interface SessionDetail extends SessionSummary {
  source_sha256: string
  source_bytes: number
  parser_version: string
  normalization_version: string
  model: AnalysisModel
  observed_duration_seconds: number
  first_eligible_timestamp: string | null
  last_eligible_timestamp: string | null
  severity_counts: Record<string, number>
  templates: SessionTemplate[]
  next_template_cursor: string | null
  excluded_evidence_count: number
  multi_block_evidence: (RecordAssociations & { line_number: number })[]
  coverage_limitations: string[]
}

export interface EvidenceRecord extends RecordAssociations {
  record_id: number
  line_number: number
  byte_offset: number
  raw_length: number
  parse_status: ParseStatus
  timestamp: string | null
  severity: string | null
  template: TemplateDescription | null
  eligible: boolean
  exclusion_reason: Exclusion | null
  raw_text_preview: string
  preview_bytes: number
  preview_truncated: boolean
}

export interface EvidencePage extends CursorPage<EvidenceRecord> {
  analysis_id: string
  source_sha256: string
  returned_preview_bytes: number
  retrieval: { records_read: number; logical_bytes_read: number; read_calls: number }
}

export type Protocol = 'chronological_v1' | 'stratified_v1'

export interface EvaluationPartition extends EvaluationSummary {
  normals: number
  anomalies: number
  prevalence: number | null
}

export interface BenchmarkComparison {
  protocol: Protocol
  model_id: string
  experiment_id: string
  roles: string[]
  feature_configuration: 'A' | 'B' | 'C'
  decision_policy: { kind: 'score_gte' | 'always_normal'; threshold: number | null }
  validation: EvaluationPartition
  test: EvaluationPartition
  subgroups: { seen: EvaluationPartition; unseen: EvaluationPartition }
}

export interface EvaluationReport extends Pick<ModelMetadata, 'bundle_id' | 'plan_id' | 'experiment_id' | 'feature_schema_id' |
  'model_name' | 'model_type' | 'feature_configuration' | 'threshold' | 'class_mapping' | 'decision_rule' |
  'score_kind' | 'score_orientation' | 'score_calibrated' | 'limitations'> {
  source: 'published_benchmark'
  evaluation_id: string
  protocol: 'chronological_v1'
  validation: EvaluationPartition
  test: EvaluationPartition
  comparisons_status: 'available' | 'unavailable' | 'invalid'
  comparisons: BenchmarkComparison[] | null
}

interface StructuredSession { session_id: string; complete: boolean }

export interface EventSession extends StructuredSession {
  schema_version: '1'
  parser_version?: string
  normalization_version?: string
  events: { timestamp: string; level: string; component: string; message: string; evidence_id?: string | null }[]
}

export interface AggregateSession extends StructuredSession {
  schema_version: '2'
  parser_version: string
  normalization_version: string
  first_timestamp: string
  last_timestamp: string
  eligible_event_count: number
  template_counts: { template_id: string; count: number }[]
  severity_counts: { severity: string; count: number }[]
}

export type PredictionRequest = EventSession | AggregateSession

export interface PredictionResponse extends Pick<ModelMetadata, 'bundle_id' | 'model_version' | 'feature_schema_id' |
  'feature_schema_version' | 'parser_version' | 'normalization_version' | 'decision_rule' | 'score_kind' |
  'score_orientation' | 'score_calibrated' | 'limitations' | 'threshold'> {
  schema_version: '1' | '2'
  session_id: string
  score: number
  label: Label
  eligible_event_count: number
  unknown_template_event_count: number
  unknown_template_count: number
  unknown_template_event_proportion: number
}
