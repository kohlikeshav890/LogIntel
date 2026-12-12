export interface Health {
  status: 'ready'
  app_version: string
  model_ready: true
  bundle_id: string
}

export interface EvaluationSummary {
  rows: number
  average_precision: number | null
  roc_auc: number | null
  precision: number
  recall: number | null
  f1: number
  false_positive_rate: number | null
  tp: number
  tn: number
  fp: number
  fn: number
}

export interface ModelMetadata {
  model_name: string
  model_type: 'logistic_regression'
  model_version: string
  bundle_id: string
  experiment_id: string
  feature_schema_id: string
  feature_schema_version: number
  evaluation_protocol: 'chronological_v1'
  feature_configuration: 'A'
  feature_dimension: number
  known_vocabulary_size: number
  parser_version: string
  normalization_version: string
  threshold: number
  decision_rule: 'score_gte'
  class_mapping: { Normal: 0; Anomaly: 1 }
  score_kind: 'anomaly_score'
  score_orientation: 'higher_is_more_anomalous'
  score_calibrated: false
  plan_id: string
  final_evaluation_id: string
  validation: EvaluationSummary
  test: EvaluationSummary
  limitations: string[]
}

export type AnalysisStatus = 'running' | 'completed' | 'failed'

export interface AnalysisModel {
  bundle_id: string
  feature_schema_id: string
  threshold: number
  score_kind: 'anomaly_score'
  score_calibrated: false
}

export interface AnalysisDiagnostics {
  physical_lines: number
  parsed_records: number
  parse_failures: number
  failure_categories: Record<string, number>
  no_block_records: number
  multi_block_records: number
  eligible_events: number
  evidence_associations: number
  observed_sessions: number
  scorable_sessions: number
  unscorable_sessions: number
  predicted_normal: number
  predicted_anomalous: number
  unknown_template_events: number
  sessions_with_unknown_templates: number
  anomaly_proportion: number | null
  parse_and_aggregate_seconds: number
  model_scoring_seconds: number
}

export interface AnalysisSummary {
  analysis_id: string
  status: AnalysisStatus
  display_filename: string
  source_sha256: string | null
  source_bytes: number | null
  created_at: string
  completed_at: string | null
  parser_version: string
  normalization_version: string
  model: AnalysisModel
  diagnostics: AnalysisDiagnostics | null
  processing_seconds: number | null
  warnings: string[]
  failure_code: string | null
}

export interface AnalysisList {
  items: AnalysisSummary[]
  next_cursor: number | null
}

export interface AnalysisAccepted {
  analysis_id: string
  status: 'completed'
  status_url: string
}

export interface ErrorResponse {
  error: {
    code: string
    message: string
    details: { location: (string | number)[]; code: string }[]
  }
}
