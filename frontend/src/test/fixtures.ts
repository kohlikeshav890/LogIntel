import type { AnalysisAccepted, AnalysisSummary, Health, ModelMetadata } from '../api/types'

export const id = 'a'.repeat(32)
export const bundle = 'b'.repeat(64)
export const health: Health = { status: 'ready', app_version: '0.1.0', model_ready: true, bundle_id: bundle }
const partition = { rows: 200, average_precision: .98, roc_auc: .97, precision: .96, recall: .95, f1: .9549,
  false_positive_rate: .01, tp: 19, tn: 179, fp: 1, fn: 1 }
export const model: ModelMetadata = {
  model_name: 'Fixture detector', model_type: 'logistic_regression', model_version: bundle, bundle_id: bundle,
  experiment_id: bundle, feature_schema_id: bundle, feature_schema_version: 1, evaluation_protocol: 'chronological_v1',
  feature_configuration: 'A', feature_dimension: 7, known_vocabulary_size: 6, parser_version: '1', normalization_version: '1',
  threshold: .8765432109876, decision_rule: 'score_gte', class_mapping: { Normal: 0, Anomaly: 1 },
  score_kind: 'anomaly_score', score_orientation: 'higher_is_more_anomalous', score_calibrated: false,
  plan_id: bundle, final_evaluation_id: bundle, validation: partition, test: partition, limitations: ['HDFS fixture'],
}
export const completed: AnalysisSummary = {
  analysis_id: id, status: 'completed', display_filename: 'fixture.log', source_sha256: bundle, source_bytes: 180,
  created_at: '2026-12-12T08:00:00Z', completed_at: '2026-12-12T08:00:01Z', parser_version: '1', normalization_version: '1',
  model: { bundle_id: bundle, feature_schema_id: bundle, threshold: model.threshold, score_calibrated: false, score_kind: 'anomaly_score' },
  diagnostics: { physical_lines: 10, parsed_records: 9, parse_failures: 1, failure_categories: { header: 1 },
    no_block_records: 1, multi_block_records: 1, eligible_events: 7, evidence_associations: 9,
    observed_sessions: 7, scorable_sessions: 5, unscorable_sessions: 2, predicted_normal: 4, predicted_anomalous: 1,
    unknown_template_events: 3, sessions_with_unknown_templates: 2, anomaly_proportion: .2, parse_and_aggregate_seconds: .4, model_scoring_seconds: .09 },
  processing_seconds: .5, warnings: ['Session completeness is uncertain.', 'Eligible unknown templates were counted in the frozen unknown feature.'],
  failure_code: null,
}
export const accepted: AnalysisAccepted = { analysis_id: id, status: 'completed', status_url: `/api/v1/analyses/${id}` }
export const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
export const apiFailure = (code: string, status: number) => json({ error: { code, message: 'Private C:/local/path', details: [] } }, status)
