import type { AnalysisAccepted, AnalysisList, AnalysisSummary, ErrorResponse, Health, ModelMetadata } from './types'

type ObjectData = Record<string, unknown>
type Guard = (value: unknown) => boolean
const object = (value: unknown): value is ObjectData => typeof value === 'object' && value !== null && !Array.isArray(value)
const string: Guard = (value) => typeof value === 'string'
const numeric: Guard = (value) => typeof value === 'number' && Number.isFinite(value) && value >= 0
const count: Guard = (value) => numeric(value) && Number.isSafeInteger(value)
const fraction: Guard = (value) => typeof value === 'number' && value >= 0 && value <= 1
const strings: Guard = (value) => Array.isArray(value) && value.every(string)
const date: Guard = (value) => typeof value === 'string' && Number.isFinite(Date.parse(value))
const id: Guard = (value) => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value)
const nullable = (guard: Guard): Guard => (value) => value === null || guard(value)
const literal = (...allowed: unknown[]): Guard => (value) => allowed.includes(value)
const shape = (fields: Record<string, Guard>): Guard => (value) => object(value) &&
  Object.entries(fields).every(([key, guard]) => guard(value[key]))

export const isAnalysisId = (value: unknown): value is string => typeof value === 'string' && /^[0-9a-f]{32}$/.test(value)

const analysisModel = {
  bundle_id: id, feature_schema_id: id, threshold: fraction,
  score_kind: literal('anomaly_score'), score_calibrated: literal(false),
}
const diagnostics = shape({
  physical_lines: count, parsed_records: count, parse_failures: count, no_block_records: count,
  multi_block_records: count, eligible_events: count, evidence_associations: count, observed_sessions: count,
  scorable_sessions: count, unscorable_sessions: count, predicted_normal: count, predicted_anomalous: count,
  unknown_template_events: count, sessions_with_unknown_templates: count, anomaly_proportion: nullable(fraction),
  parse_and_aggregate_seconds: numeric, model_scoring_seconds: numeric,
  failure_categories: (value) => object(value) && Object.values(value).every(count),
})
const analysis = shape({
  analysis_id: isAnalysisId, status: literal('running', 'completed', 'failed'), display_filename: string,
  source_sha256: nullable(id), source_bytes: nullable(count), created_at: date, completed_at: nullable(date),
  parser_version: string, normalization_version: string, model: shape(analysisModel),
  diagnostics: nullable(diagnostics), processing_seconds: nullable(numeric), warnings: strings,
  failure_code: nullable(string),
})
const evaluation = shape({
  rows: count, average_precision: nullable(fraction), roc_auc: nullable(fraction), precision: fraction,
  recall: nullable(fraction), f1: fraction, false_positive_rate: nullable(fraction), tp: count, tn: count, fp: count, fn: count,
})
const model = shape({
  ...analysisModel,
  model_name: string, model_type: literal('logistic_regression'), model_version: id, experiment_id: id,
  feature_schema_version: count, evaluation_protocol: literal('chronological_v1'), feature_configuration: literal('A'),
  feature_dimension: count, known_vocabulary_size: count, parser_version: string, normalization_version: string,
  decision_rule: literal('score_gte'), class_mapping: shape({ Normal: literal(0), Anomaly: literal(1) }),
  score_orientation: literal('higher_is_more_anomalous'), plan_id: id, final_evaluation_id: id,
  validation: evaluation, test: evaluation, limitations: strings,
})

const errorEnvelope = shape({ error: shape({ code: string, message: string, details: Array.isArray }) })
const messages: Record<string, string> = {
  network: 'Could not reach the LogIntel API. Check that the local backend is running and the browser origin is allowed.',
  unexpected_response: 'The API returned an unexpected response. Check the API base URL and backend version.',
  model_unavailable: 'The backend is reachable. Check that its verified model bundle is configured and loaded.',
  analysis_unavailable: 'Saved analyses are unavailable. Check the local analysis storage configuration.',
  analysis_not_found: 'This analysis could not be found in local storage.',
  analysis_busy: 'The backend is processing another upload. Check analysis history before trying again.',
  request_too_large: 'The upload exceeds the backend’s request limit.',
  file_too_large: 'The file exceeds the backend’s file-size limit.',
  empty_file: 'Select an HDFS log with at least one record.',
  unsupported_log: 'Choose an uncompressed HDFS text log with supported records.',
  unsupported_media: 'Choose an uncompressed HDFS text log.',
  malformed_upload: 'The backend did not receive one complete file. Check the file and your connection.',
  invalid_request: 'The backend could not validate the request. Check the file or refresh the page.',
  insufficient_storage: 'The backend has insufficient storage for this analysis.',
  catalog_limit: 'The local analysis catalog has reached its retention limit.',
  too_many_lines: 'The log exceeds the backend’s physical record limit. Choose a smaller extract.',
  too_many_sessions: 'The log exceeds the backend’s block session limit. Choose a smaller extract.',
  too_many_associations: 'The log exceeds the backend’s evidence association limit. Choose a smaller extract.',
}

export class ApiError extends Error {
  constructor(public readonly code: string, public readonly status: number | null) {
    super(Object.hasOwn(messages, code) ? messages[code] : 'The backend could not complete this request. Check the local service and try again.')
    this.name = 'ApiError'
  }
}

const baseUrl = (import.meta.env.VITE_API_BASE_URL?.trim() || 'http://127.0.0.1:8000/api/v1').replace(/\/+$/, '')

async function request<T>(path: string, guard: Guard, options?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${baseUrl}${path}`, { ...options, headers: { Accept: 'application/json' } })
  } catch (error) {
    if (options?.signal?.aborted) throw error
    throw new ApiError('network', null)
  }

  const body: unknown = await response.json().catch(() => undefined)
  if (!response.ok) {
    const code = errorEnvelope(body) ? (body as ErrorResponse).error.code : 'unexpected_response'
    throw new ApiError(code, response.status)
  }
  if (!guard(body)) throw new ApiError('unexpected_response', response.status)
  return body as T
}

export const api = {
  health: (signal?: AbortSignal) => request<Health>('/health', shape({
    status: literal('ready'), app_version: string, model_ready: literal(true), bundle_id: id,
  }), { signal }),
  model: (signal?: AbortSignal) => request<ModelMetadata>('/model', model, { signal }),
  analysis: (analysisId: string, signal?: AbortSignal) =>
    request<AnalysisSummary>(`/analyses/${encodeURIComponent(analysisId)}`, analysis, { signal }),
  list: (limit: number | null, cursor: number | null, signal?: AbortSignal) => {
    const params = new URLSearchParams()
    if (limit !== null) params.set('limit', String(limit))
    if (cursor !== null) params.set('cursor', String(cursor))
    return request<AnalysisList>(params.size ? `/analyses?${params}` : '/analyses', shape({
      items: (value) => Array.isArray(value) && value.every(analysis), next_cursor: nullable(count),
    }), { signal })
  },
  upload: (file: File) => {
    const body = new FormData()
    body.set('file', file)
    return request<AnalysisAccepted>('/analyses', shape({
      analysis_id: isAnalysisId, status: literal('completed'), status_url: string,
    }), { method: 'POST', body })
  },
}
