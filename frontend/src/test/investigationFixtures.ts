import type { BenchmarkComparison, EvaluationPartition, EvaluationReport, EvidencePage, PredictionResponse, SessionDetail, SessionSummary } from '../api/investigationTypes'
import { bundle, completed, id, model } from './fixtures'

export const score = .9999999054946282
export const session: SessionSummary = {
  analysis_id: id, session_id: 'blk_-20', first_observed_timestamp: '2008-11-09T20:39:58',
  last_observed_timestamp: '2008-11-09T20:40:02', eligible_event_count: 4, distinct_template_count: 2,
  unknown_template_event_count: 1, score, label: 'anomalous', status: 'scorable', warnings: ['uncertain_completeness', 'unknown_templates'],
}
export const unscorable: SessionSummary = { ...session, session_id: 'blk_99', score: null, label: null,
  status: 'unscorable', eligible_event_count: 0, distinct_template_count: 0, unknown_template_event_count: 0, warnings: ['no_eligible_events'] }
export const templateId = 'd'.repeat(64)
const template = { template_id: templateId, component: 'dfs.Smoke', normalized_template: 'Received <BLOCK>', description_truncated: false }
export const detail: SessionDetail = {
  ...session, source_sha256: bundle, source_bytes: 212, parser_version: model.parser_version,
  normalization_version: model.normalization_version, model: completed.model, observed_duration_seconds: 4,
  first_eligible_timestamp: session.first_observed_timestamp, last_eligible_timestamp: session.last_observed_timestamp,
  severity_counts: { INFO: 3, WARN: 1 }, templates: [{ ...template, event_count: 1, known: false }], next_template_cursor: 'template-next',
  excluded_evidence_count: 1, multi_block_evidence: [{ line_number: 5, associated_block_ids: ['blk_-20', 'blk_99'],
    association_count: 2, associations_truncated: false }], coverage_limitations: ['Partial inputs can omit events.'],
}
export const unsafePreview = '<img src=x onerror=alert(1)><script>alert(2)</script>'
export const evidence: EvidencePage = {
  analysis_id: id, source_sha256: bundle, returned_preview_bytes: 52, next_cursor: 'logs-next',
  retrieval: { records_read: 1, logical_bytes_read: 52, read_calls: 1 },
  items: [{ record_id: 7, line_number: 7, byte_offset: 60, raw_length: 180, parse_status: 'failed',
    timestamp: null, severity: null, template: null, eligible: false, exclusion_reason: 'record_too_long',
    raw_text_preview: unsafePreview, preview_bytes: 52, preview_truncated: true, associated_block_ids: [],
    association_count: 0, associations_truncated: false }],
}
export const prediction: PredictionResponse = {
  ...model, schema_version: '1', session_id: 'blk_123', score, label: 'anomalous', eligible_event_count: 4,
  unknown_template_event_count: 1, unknown_template_count: 1, unknown_template_event_proportion: .25,
}
const test: EvaluationPartition = { ...model.test, normals: 180, anomalies: 20, prevalence: .1 }
const chronological: BenchmarkComparison = {
  protocol: 'chronological_v1', model_id: 'logistic_balanced', experiment_id: model.experiment_id, roles: ['principal'],
  feature_configuration: 'A', decision_policy: { kind: 'score_gte', threshold: model.threshold }, validation: test, test,
  subgroups: { seen: test, unseen: { ...test, rows: 0, normals: 0, anomalies: 0, prevalence: null, average_precision: null, roc_auc: null, recall: null } },
}
export const evaluation: EvaluationReport = {
  ...model, protocol: model.evaluation_protocol, source: 'published_benchmark', evaluation_id: model.final_evaluation_id,
  validation: test, test, comparisons_status: 'available',
  comparisons: [chronological, { ...chronological, protocol: 'stratified_v1', model_id: 'random_forest',
    experiment_id: 'c'.repeat(64), feature_configuration: 'B' }],
}
