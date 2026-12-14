import type { AnalysisAccepted, AnalysisList, AnalysisSummary, ErrorResponse, Health, ModelMetadata } from './types'
import type { CertifiedInvestigation, EvidenceCoreOptions, EvidenceCoreResponse } from './evidenceCoreTypes'
import type { CursorPage, EvaluationReport, EvidenceFilters, EvidencePage, PredictionRequest, PredictionResponse, SessionDetail, SessionFilters, SessionSummary } from './investigationTypes'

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
const listOf = (guard: Guard): Guard => (value) => Array.isArray(value) && value.every(guard)
const boolean: Guard = (value) => typeof value === 'boolean'
const shape = (fields: Record<string, Guard>): Guard => (value) => object(value) &&
  Object.entries(fields).every(([key, guard]) => guard(value[key]))

export const isAnalysisId = (value: unknown): value is string => typeof value === 'string' && /^[0-9a-f]{32}$/.test(value)
export const isBlockId = (value: unknown): value is string =>
  typeof value === 'string' && value.length <= 128 && /^blk_-?[0-9]+$/.test(value)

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
const evaluationFields = {
  rows: count, average_precision: nullable(fraction), roc_auc: nullable(fraction), precision: fraction,
  recall: nullable(fraction), f1: fraction, false_positive_rate: nullable(fraction), tp: count, tn: count, fp: count, fn: count,
}
const evaluation = shape(evaluationFields)
const model = shape({
  ...analysisModel,
  model_name: string, model_type: literal('logistic_regression'), model_version: id, experiment_id: id,
  feature_schema_version: count, evaluation_protocol: literal('chronological_v1'), feature_configuration: literal('A'),
  feature_dimension: count, known_vocabulary_size: count, parser_version: string, normalization_version: string,
  decision_rule: literal('score_gte'), class_mapping: shape({ Normal: literal(0), Anomaly: literal(1) }),
  score_orientation: literal('higher_is_more_anomalous'), plan_id: id, final_evaluation_id: id,
  validation: evaluation, test: evaluation, limitations: strings,
})

const cursor = nullable((value) => typeof value === 'string' && value.length > 0 && value.length <= 90)
const label = literal('normal', 'anomalous')
const session = {
  analysis_id: isAnalysisId, session_id: string, first_observed_timestamp: date, last_observed_timestamp: date,
  eligible_event_count: count, distinct_template_count: count, unknown_template_event_count: count,
  score: nullable(fraction), label: nullable(label), status: literal('scorable', 'unscorable'), warnings: strings,
}
const template = { template_id: id, component: string, normalized_template: string, description_truncated: boolean }
const associations = { associated_block_ids: strings, association_count: count, associations_truncated: boolean }
const sessionDetail = shape({
  ...session, source_sha256: id, source_bytes: count, parser_version: string, normalization_version: string,
  model: shape(analysisModel), observed_duration_seconds: numeric, first_eligible_timestamp: nullable(date),
  last_eligible_timestamp: nullable(date), severity_counts: (value) => object(value) && Object.values(value).every(count),
  templates: listOf(shape({ ...template, event_count: count, known: nullable(boolean) })), next_template_cursor: cursor,
  excluded_evidence_count: count, multi_block_evidence: listOf(shape({ ...associations, line_number: count })),
  coverage_limitations: strings,
})
const evidence = shape({
  ...associations, record_id: count, line_number: count, byte_offset: count, raw_length: count,
  parse_status: literal('parsed', 'failed'), timestamp: nullable(date), severity: nullable(string),
  template: nullable(shape(template)), eligible: boolean,
  exclusion_reason: nullable(literal('no_block', 'multiple_blocks', 'empty_record', 'malformed_header',
    'invalid_timestamp', 'decoding_error', 'record_too_long')),
  raw_text_preview: string, preview_bytes: count, preview_truncated: boolean,
})
const evidencePage = shape({
  analysis_id: isAnalysisId, source_sha256: id, items: listOf(evidence), next_cursor: cursor,
  returned_preview_bytes: count, retrieval: shape({ records_read: count, logical_bytes_read: count, read_calls: count }),
})
const partition = shape({ ...evaluationFields, normals: count, anomalies: count, prevalence: nullable(fraction) })
const comparison = shape({
  protocol: literal('chronological_v1', 'stratified_v1'), model_id: string, experiment_id: id, roles: strings,
  feature_configuration: literal('A', 'B', 'C'),
  decision_policy: shape({ kind: literal('score_gte', 'always_normal'),
    threshold: nullable((value) => typeof value === 'number' && Number.isFinite(value)) }),
  validation: partition, test: partition, subgroups: shape({ seen: partition, unseen: partition }),
})
const scoreSemantics = {
  decision_rule: literal('score_gte'), score_kind: literal('anomaly_score'),
  score_orientation: literal('higher_is_more_anomalous'), score_calibrated: literal(false),
}
const report = shape({
  ...scoreSemantics, source: literal('published_benchmark'), evaluation_id: id, protocol: literal('chronological_v1'),
  bundle_id: id, plan_id: id, experiment_id: id, feature_schema_id: id, model_name: string,
  model_type: literal('logistic_regression'), feature_configuration: literal('A'), threshold: fraction,
  class_mapping: shape({ Normal: literal(0), Anomaly: literal(1) }), limitations: strings,
  validation: partition, test: partition, comparisons_status: literal('available', 'unavailable', 'invalid'),
  comparisons: nullable(listOf(comparison)),
})
const prediction = shape({
  ...scoreSemantics, schema_version: literal('1', '2'), session_id: isBlockId, score: fraction, threshold: fraction, label,
  bundle_id: id, model_version: id, feature_schema_id: id, feature_schema_version: count,
  parser_version: string, normalization_version: string, eligible_event_count: count,
  unknown_template_event_count: count, unknown_template_count: count, unknown_template_event_proportion: fraction,
  limitations: strings,
})
const trust = literal('trusted-local', 'whole-source-hash')
const budget = literal('standard', 'budgeted')
const finite: Guard = (value) => typeof value === 'number' && Number.isFinite(value)
const hexFloat: Guard = (value) => typeof value === 'string' && /^-?0x[01]\.[0-9a-f]+p[+-][0-9]+$/.test(value)
const pairOf = (guard: Guard): Guard => (value) => Array.isArray(value) && value.length === 2 && value.every(guard)
const boundedList = (guard: Guard, limit: number): Guard => (value) =>
  Array.isArray(value) && value.length <= limit && value.every(guard)
const workReceipt = nullable(shape({
  logical_bytes: count, read_calls: count, hash_bytes: count, hash_calls: count, proof_rows: count, elapsed_ns: count,
}))
const contribution = shape({
  column: count, count, logit_delta: finite, template_id: nullable(id), component: nullable(string), description: nullable(string),
})
const investigation = shape({
  analysis_id: isAnalysisId, session_id: isBlockId, trust, budget,
  execution: shape({ generation: workReceipt, replay: workReceipt, combined_logical_bytes: nullable(count),
    planning_ns: nullable(count), end_to_end_ns: nullable(count), fallback_reason: nullable(string) }),
})
const certified = shape({
  witness_id: id,
  binding: shape({ source_sha256: id, source_bytes: count, bundle_id: id, feature_schema_id: id, numeric_profile: shape({
    evaluator: literal('canonical-single-csr/2'), runtime_id: id, arithmetic: literal('f32-transform/f64-scorer'),
    rounding: literal('nearest-even'),
  }) }),
  prediction: shape({ score: fraction, score_hex: hexFloat, threshold: fraction, threshold_hex: hexFloat,
    label, exact_parity: literal(true) }),
  evidence: shape({
    mode: literal('index_only', 'partial', 'full'), eligible_records: count, selected_records: count, omitted_records: count,
    selected_bytes: count, references_truncated: boolean,
    references: boundedList(shape({ line: count, offset: count, length: count, raw_sha256: id, template_id: id, column: count }), 24),
  }),
  proof: shape({
    logit_reference_hex: pairOf(hexFloat), logit_method: literal('exact-products-outward-f64'),
    score_interval: pairOf(fraction), score_interval_hex: pairOf(hexFloat),
    method: literal('enumerated', 'singleton'), completions: count, independent_replay: literal('verified'),
  }),
  contributions: nullable(shape({
    positive: boundedList(contribution, 6), negative: boundedList(contribution, 6), unknown: contribution,
    intercept: finite, reconstructed_logit: finite, deployed_logit: finite, absolute_logit_difference: numeric,
    exact_logit_parity: boolean,
  })),
})
const evidenceCore: Guard = (value) => object(value) && investigation(value) &&
  (value.status === 'certified' ? certified(value) :
    literal('integrity_failure', 'unsupported_input', 'unscorable', 'budget_exhausted',
      'numerical_ambiguity', 'insufficient_evidence')(value.status) && string(value.message))

// Decode the canonical finite binary64 form emitted by Python's float.hex().
function exactHex(encoded: string): number {
  if (encoded === '0x0.0p+0') return 0
  if (encoded === '-0x0.0p+0') return -0
  const match = /^(-?)0x([01])\.([0-9a-f]{13})p([+-](?:0|[1-9][0-9]{0,3}))$/.exec(encoded)
  if (!match || match[4] === '-0') return NaN
  const exponent = Number(match[4])
  const fractionBits = Number.parseInt(match[3] ?? '', 16)
  if (exponent < -1022 || exponent > 1023
      || (match[2] === '0' && (exponent !== -1022 || fractionBits === 0))) return NaN
  const magnitude = (Number(match[2]) + fractionBits / 2 ** 52) * 2 ** exponent
  return match[1] ? -magnitude : magnitude
}

export interface EvidenceContext {
  analysisId: string
  sessionId: string
  session: SessionDetail
  physicalLines: number
}

// A column with n omitted occurrences contributes a factor n + 1. Check that
// some partition could give this count, without reconstructing the actual box.
// The 256-completion cap bounds factorization depth to eight.
function possibleCompletions(omitted: number, count: number): boolean {
  if (count > 256 || count < omitted + 1) return false
  if (count === omitted + 1) return true
  for (let width = 2; width * width <= count; width++) {
    if (count % width === 0 && width <= omitted && possibleCompletions(omitted - (width - 1), count / width)) return true
  }
  return false
}

// Check the displayed summary against the HTTP planner's phase limits. Only the
// backend has the complete postings and fitted scorer needed to verify a witness.
function consistentWork(result: CertifiedInvestigation, lines: number, guards: number): boolean {
  const { generation, replay, combined_logical_bytes, planning_ns, end_to_end_ns, fallback_reason } = result.execution
  const { selected_records: selected, selected_bytes: bytes, omitted_records: omitted, mode } = result.evidence
  const { completions } = result.proof
  const size = result.binding.source_bytes
  const span = 128 * 1024
  const budgeted = result.budget === 'budgeted'
  const hashBytes = result.trust === 'whole-source-hash' ? size : 0
  const hashCalls = Math.ceil(hashBytes / span)

  if (!possibleCompletions(omitted, completions)
      || selected > (budgeted ? 16 : 65_536) || (mode !== 'full' && fallback_reason !== null)) return false
  // Replay evaluates parity and exactly one box. Generation can try earlier boxes.
  // With at most eight events the initial empty selection always fits the cap.
  const initialRows = selected && result.evidence.eligible_records <= 8 ? result.evidence.eligible_records + 1 : 0
  if (!generation || !replay || replay.proof_rows !== completions + 1
      || generation.proof_rows < replay.proof_rows + initialRows || generation.proof_rows > 4096
      || (selected === 0 && generation.proof_rows !== replay.proof_rows)
      || combined_logical_bytes !== generation.logical_bytes + replay.logical_bytes
      || planning_ns === null || end_to_end_ns === null || planning_ns > generation.elapsed_ns
      || generation.elapsed_ns + replay.elapsed_ns > end_to_end_ns) return false

  for (const phase of [generation, replay]) {
    if (phase.hash_bytes !== hashBytes || phase.hash_calls !== hashCalls
        || phase.logical_bytes > (budgeted ? 8192 : 4 * size + 256 * 1024)
        || phase.read_calls > (budgeted ? 8 : 4 * lines + 256)) return false
    // The mandatory hash never substitutes for the guarded evidence reads.
    const raw = phase.logical_bytes - hashBytes
    const calls = phase.read_calls - hashCalls
    if (selected === 0) {
      if (raw !== 0 || calls !== 0) return false
    } else if (calls < 1 || raw < bytes + guards || raw < calls || raw > calls * Math.min(size, span)
        || calls > selected + Math.floor((raw - 1) / span)) return false
  }
  // Fresh replay spans are ordered. Only a one-byte boundary guard can overlap
  // a previous span. With all references visible the outer endpoints are known.
  const first = result.evidence.references[0]
  const last = result.evidence.references.at(-1)
  const extent = first && last && !result.evidence.references_truncated
    ? last.offset + last.length - Math.max(0, first.offset - 1) : size
  return replay.logical_bytes - hashBytes <= extent + Math.max(0, replay.read_calls - hashCalls - 1)
}

function matchesCertificate(result: CertifiedInvestigation, session: SessionDetail, lines: number): boolean {
  const { binding, prediction, proof, evidence } = result
  if (session.status !== 'scorable' || result.analysis_id !== session.analysis_id || result.session_id !== session.session_id
      || binding.source_sha256 !== session.source_sha256 || binding.source_bytes !== session.source_bytes
      || binding.bundle_id !== session.model.bundle_id || binding.feature_schema_id !== session.model.feature_schema_id
      || prediction.score !== session.score || prediction.label !== session.label
      || prediction.threshold !== session.model.threshold || evidence.eligible_records !== session.eligible_event_count) return false

  const { score, threshold } = prediction
  const [low, high] = proof.score_interval
  const logitLow = exactHex(proof.logit_reference_hex[0])
  const logitHigh = exactHex(proof.logit_reference_hex[1])
  if (!Object.is(score, exactHex(prediction.score_hex)) || !Object.is(threshold, exactHex(prediction.threshold_hex))
      || !Object.is(low, exactHex(proof.score_interval_hex[0])) || !Object.is(high, exactHex(proof.score_interval_hex[1]))
      || !(logitLow <= logitHigh && low <= score && score <= high)
      || !(prediction.label === 'anomalous' ? low >= threshold : high < threshold)) return false

  const { mode, eligible_records: eligible, selected_records: selected, selected_bytes: bytes, references } = evidence
  if (eligible < 1 || eligible > lines || lines > 1_000_000 || binding.source_bytes > 100 * 1024 ** 2
      || (selected === lines && bytes !== binding.source_bytes)
      || selected + evidence.omitted_records !== eligible || bytes + lines - selected > binding.source_bytes
      || references.length !== Math.min(selected, 24) || evidence.references_truncated !== (selected > 24)) return false
  if (mode === 'full' ? selected !== eligible || proof.method !== 'singleton' || proof.completions !== 1 || low !== high
    : proof.method !== 'enumerated' || proof.completions < 2 || selected >= eligible
      || (mode === 'index_only' ? selected !== 0 || bytes !== 0 : selected === 0)) return false

  let previousLine = 0
  let previousEnd = 0
  let shownBytes = 0
  let guards = 0
  for (const record of references) {
    const skipped = record.line - previousLine - 1
    const gap = record.offset - previousEnd
    if (skipped < 0 || gap < skipped || (skipped === 0 && gap !== 0) || record.line > lines
        || (record.line === lines && record.offset + record.length !== binding.source_bytes)
        || record.length < 1 || record.column > 84
        || record.offset + record.length + lines - record.line > binding.source_bytes) return false
    if (gap > 0) guards++
    previousLine = record.line
    previousEnd = record.offset + record.length
    shownBytes += record.length
  }
  const hidden = selected - references.length
  const remaining = lines - previousLine
  if (hidden > remaining || (hidden === 0 ? shownBytes !== bytes : shownBytes + hidden > bytes)
      || bytes - shownBytes + remaining - hidden > binding.source_bytes - previousEnd) return false
  return consistentWork(result, lines, guards)
}

export function matchesInvestigation(result: EvidenceCoreResponse, context: EvidenceContext, options: EvidenceCoreOptions) {
  return result.analysis_id === context.analysisId && result.session_id === context.sessionId
    && result.trust === options.trust && result.budget === options.budget
    && (result.status !== 'certified' || matchesCertificate(result, context.session, context.physicalLines))
}
const errorEnvelope = shape({ error: shape({ code: string, message: string, details: listOf(shape({
  location: listOf((value) => string(value) || count(value)), code: string,
})) }) })
const messages: Record<string, string> = {
  network: 'Could not reach the LogIntel API. Check that the local backend is running and the browser origin is allowed.',
  unexpected_response: 'The API returned an unexpected response. Check the API base URL and backend version.',
  invalid_evidencecore_response: 'The EvidenceCore response could not be verified for this session and configuration. Try generating the witness again.',
  model_unavailable: 'The backend is reachable. Check that its verified model bundle is configured and loaded.',
  analysis_unavailable: 'Saved analyses are unavailable. Check the local analysis storage configuration.',
  analysis_not_found: 'This analysis could not be found in local storage.',
  analysis_busy: 'The backend is processing an upload or EvidenceCore investigation. Try again when it finishes.',
  evidencecore_busy: 'An upload or EvidenceCore investigation is already running. Try again when it finishes.',
  request_too_large: 'The request exceeds the backend’s byte limit. Use a smaller input.',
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
  session_not_found: 'This block is absent from the saved analysis.',
  analysis_not_completed: 'Investigation is available after the analysis completes.',
  evidence_unavailable: 'The saved evidence is unavailable or inconsistent. Check the local source and evidence index.',
  invalid_cursor: 'This page cursor does not match the current view. Return to the first page.',
  page_size_limit: 'The page exceeds the backend’s configured size limit.',
  invalid_json: 'The backend received malformed JSON.',
  incomplete_session: 'The caller must confirm completeness with complete: true.',
  invalid_timestamps: 'Use ordered timestamps. Schema 1 requires an explicit UTC offset. Schema 2 requires matching timestamp forms.',
  invalid_membership: 'Every event must belong exclusively to the request’s block ID.',
  incompatible_versions: 'Use the parser and normalization versions shown in the model inspector.',
  duplicate_counts: 'Each template ID and severity must appear once in its frequency list.',
  count_mismatch: 'Each frequency list must add up to the eligible event count.',
  too_many_events: 'The session exceeds the backend’s structured event limit.',
}

export class ApiError extends Error {
  constructor(public readonly code: string, public readonly status: number | null,
    public readonly details: ErrorResponse['error']['details'] = []) {
    super(Object.hasOwn(messages, code) ? messages[code] : 'The backend could not complete this request. Check the local service and try again.')
    this.name = 'ApiError'
  }
}

const baseUrl = (import.meta.env.VITE_API_BASE_URL?.trim() || 'http://127.0.0.1:8000/api/v1').replace(/\/+$/, '')

type RequestOptions = Omit<RequestInit, 'headers'> & { headers?: Record<string, string> }

async function request<T>(path: string, guard: Guard, options?: RequestOptions): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${baseUrl}${path}`, { ...options, headers: { Accept: 'application/json', ...options?.headers } })
  } catch (error) {
    if (options?.signal?.aborted) throw error
    throw new ApiError('network', null)
  }

  const body: unknown = await response.json().catch(() => undefined)
  if (!response.ok) {
    const error = errorEnvelope(body) ? (body as ErrorResponse).error : undefined
    throw new ApiError(error?.code ?? 'unexpected_response', response.status, error?.details)
  }
  if (!guard(body)) throw new ApiError('unexpected_response', response.status)
  return body as T
}

function withParams(path: string, filters: object) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) {
    if (value != null) params.set(key, String(value))
  }
  return params.size ? `${path}?${params}` : path
}

const investigationPath = (analysisId: string) => `/analyses/${encodeURIComponent(analysisId)}`

export const api = {
  health: (signal?: AbortSignal) => request<Health>('/health', shape({
    status: literal('ready'), app_version: string, model_ready: literal(true), bundle_id: id,
  }), { signal }),
  model: (signal?: AbortSignal) => request<ModelMetadata>('/model', model, { signal }),
  analysis: (analysisId: string, signal?: AbortSignal) =>
    request<AnalysisSummary>(investigationPath(analysisId),
      (value) => object(value) && value.analysis_id === analysisId && analysis(value), { signal }),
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
  sessions: (analysisId: string, filters: SessionFilters, page: string | null, signal?: AbortSignal) =>
    request<CursorPage<SessionSummary>>(withParams(`${investigationPath(analysisId)}/sessions`, { ...filters, cursor: page }),
      shape({ items: listOf(shape({ ...session, analysis_id: literal(analysisId) })), next_cursor: cursor }), { signal }),
  session: (analysisId: string, sessionId: string, page: string | null, signal?: AbortSignal) =>
    request<SessionDetail>(withParams(`${investigationPath(analysisId)}/sessions/${encodeURIComponent(sessionId)}`,
      { template_cursor: page }), (value) => object(value) && value.analysis_id === analysisId &&
        value.session_id === sessionId && sessionDetail(value), { signal }),
  logs: (analysisId: string, filters: EvidenceFilters, page: string | null, signal?: AbortSignal) =>
    request<EvidencePage>(withParams(`${investigationPath(analysisId)}/logs`, { ...filters, cursor: page }),
      (value) => object(value) && value.analysis_id === analysisId && evidencePage(value), { signal }),
  evidenceCore: async (context: EvidenceContext, options: EvidenceCoreOptions) => {
    const { analysisId, sessionId, session } = context
    if (session.analysis_id !== analysisId || session.session_id !== sessionId) {
      throw new ApiError('invalid_evidencecore_response', null)
    }
    try {
      const result = await request<EvidenceCoreResponse>(
        `${investigationPath(analysisId)}/sessions/${encodeURIComponent(sessionId)}/evidencecore`,
        evidenceCore, { method: 'POST', body: JSON.stringify(options), headers: { 'Content-Type': 'application/json' } },
      )
      if (!matchesInvestigation(result, context, options)) {
        throw new ApiError('invalid_evidencecore_response', 200)
      }
      return result
    } catch (error) {
      if (error instanceof ApiError && error.code === 'unexpected_response' && error.status === 200) {
        throw new ApiError('invalid_evidencecore_response', error.status)
      }
      throw error
    }
  },
  evaluation: (signal?: AbortSignal) => request<EvaluationReport>('/evaluation', report, { signal }),
  predict: (payload: PredictionRequest) => request<PredictionResponse>('/predict', prediction, {
    method: 'POST', body: JSON.stringify(payload), headers: { 'Content-Type': 'application/json' },
  }),
}
