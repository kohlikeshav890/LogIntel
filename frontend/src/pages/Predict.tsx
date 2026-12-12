import { useMutation } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { ApiError, api, isBlockId } from '../api/client'
import type { EventSession, PredictionRequest, PredictionResponse } from '../api/investigationTypes'
import { ExactValue, Field, PredictionPill } from '../components/Inspection'
import { ErrorState, formatCount, formatPercent, LoadState, PageHeading } from '../components/ui'

const example: EventSession = {
  schema_version: '1', session_id: 'blk_123', complete: true,
  events: [{ timestamp: '2008-11-10T00:00:00Z', level: 'INFO', component: 'dfs.DataNode', message: 'Receiving block blk_123' }],
}
const exampleJson = JSON.stringify(example, null, 2)

function parseInput(input: string): PredictionRequest {
  let value: unknown
  try { value = JSON.parse(input) } catch { throw new Error('Enter valid JSON before submitting.') }
  if (typeof value !== 'object' || value === null || Array.isArray(value)) throw new Error('Enter one session as a JSON object.')
  const fields = value as Record<string, unknown>
  if (fields.schema_version !== '1' && fields.schema_version !== '2') throw new Error('Set schema_version to the string "1" for events or "2" for aggregates.')
  if (!isBlockId(fields.session_id)) throw new Error('Use a valid HDFS session_id, such as blk_123.')
  if (fields.complete !== true) throw new Error('Confirm session completeness with complete: true.')
  if (fields.schema_version === '1' && (!Array.isArray(fields.events) || !fields.events.length)) {
    throw new Error('Schema 1 requires a nonempty events array.')
  }
  if (fields.schema_version === '2' && (!Array.isArray(fields.template_counts) || !Array.isArray(fields.severity_counts))) {
    throw new Error('Schema 2 requires template_counts and severity_counts arrays.')
  }
  // FastAPI validates the nested fields, version compatibility, and event membership.
  return value as PredictionRequest
}

function ValidationDetails({ error }: { error: ApiError }) {
  const fields = error.details.slice(0, 8).map((detail) => detail.location
    .filter((part) => typeof part === 'number' || /^[a-zA-Z0-9_-]{1,64}$/.test(part)).join('.'))
  if (!fields.some(Boolean)) return null
  return <p>Check fields <code>{fields.filter(Boolean).join(', ')}</code>.</p>
}

function PredictionResult({ result }: { result: PredictionResponse }) {
  return <section className="panel">
    <div className="panel-heading panel-between"><div><h2>Prediction result</h2><p><code>{result.session_id}</code> · Uncalibrated anomaly score</p></div>
      <PredictionPill label={result.label} /></div>
    <dl className="inspect-grid inspect-body">
      <Field label="Anomaly score"><ExactValue label="anomaly score" value={result.score} /></Field>
      <Field label="Frozen threshold"><ExactValue label="frozen threshold" value={result.threshold} /></Field>
      <Field label="Eligible events">{formatCount(result.eligible_event_count)}</Field>
      <Field label="Unknown-template events">{formatCount(result.unknown_template_event_count)} · {formatPercent(result.unknown_template_event_proportion)}</Field>
      <Field label="Distinct unknown templates">{formatCount(result.unknown_template_count)}</Field>
      <Field label="Request schema"><code>{result.schema_version}</code></Field>
      <Field label="Bundle ID"><ExactValue label="bundle ID" value={result.bundle_id} /></Field>
      <Field label="Feature schema"><ExactValue label="feature schema" value={result.feature_schema_id} /></Field>
      <Field label="Parser version"><code>{result.parser_version}</code></Field>
      <Field label="Normalization version"><code>{result.normalization_version}</code></Field>
    </dl>
    <ul className="inspect-body methodology">{result.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
  </section>
}

export default function Predict() {
  const [input, setInput] = useState(exampleJson)
  const [localError, setLocalError] = useState('')
  const lock = useRef(false)
  const prediction = useMutation({ mutationFn: api.predict, retry: false, networkMode: 'always', onSettled: () => { lock.current = false } })
  function edit(value: string) {
    setInput(value)
    setLocalError('')
    prediction.reset()
  }
  return <>
    <PageHeading title="Structured prediction" description="Score one complete HDFS block through the versioned API."
      action={<Link className="button secondary" to="/model">Model inspector</Link>} />
    <form className="panel" onSubmit={(event) => {
      event.preventDefault()
      if (lock.current) return
      let payload: PredictionRequest
      try { payload = parseInput(input) } catch (error) {
        setLocalError(error instanceof Error ? error.message : 'Check the request JSON.')
        return
      }
      setLocalError('')
      lock.current = true
      prediction.mutate(payload)
    }}>
      <div className="panel-heading"><div><h2>Request JSON</h2><p><code>POST /api/v1/predict</code> · The default example is synthetic.</p></div></div>
      <div className="inspect-body editor-body">
        <label className="form-label"><span>Session payload</span>
          <textarea value={input} disabled={prediction.isPending} spellCheck={false} rows={13} onChange={(event) => edit(event.target.value)} /></label>
        <p>Schema 1 accepts ordered, offset-bearing events. Schema 2 accepts template and severity frequencies using the active parser and normalization versions. Prediction has no saved analysis or raw evidence record.</p>
        {localError && <ErrorState title="Invalid prediction request" detail={localError} />}
        {prediction.isError && <ErrorState title="Prediction request failed" detail={prediction.error.message}>
          {prediction.error instanceof ApiError && <ValidationDetails error={prediction.error} />}
        </ErrorState>}
        {prediction.isPending && <LoadState label="Scoring session…" />}
      </div>
      <div className="form-footer">
        <button className="button secondary" type="button" disabled={prediction.isPending} onClick={() => edit(exampleJson)}>Restore synthetic example</button>
        <button className="button primary" type="submit" disabled={prediction.isPending}>Submit prediction</button>
      </div>
    </form>
    {prediction.data && <PredictionResult result={prediction.data} />}
  </>
}
