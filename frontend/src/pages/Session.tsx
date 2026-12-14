import { useQuery } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router'
import { api, ApiError, isAnalysisId, isBlockId, type EvidenceContext } from '../api/client'
import type { SessionDetail } from '../api/investigationTypes'
import type { AnalysisSummary } from '../api/types'
import { CursorControls, ExactValue, Field, ObservedTime, PredictionPill, useResetPage } from '../components/Inspection'
import { ErrorState, formatCount, LoadState, PageHeading, Pill } from '../components/ui'
import { EvidenceCorePanel } from '../features/investigation/EvidenceCorePanel'
import { CompletedAnalysis, evidencePath, InvestigationError, sessionPath, warningText } from '../features/investigation/shared'

function FrequencyList({ entries, label }: { entries: { id: string; label: string; count: number }[]; label: string }) {
  if (!entries.length) return <p>No eligible events to chart.</p>
  const largest = Math.max(...entries.map((entry) => entry.count))
  return <ul className="frequency-list" aria-label={label}>{entries.map((entry) => <li key={entry.id}>
    <div><span className="frequency-label" title={entry.label}>{entry.label}</span><strong>{formatCount(entry.count)}</strong></div>
    <span className="bar-track" aria-hidden="true"><span style={{ width: `${entry.count / largest * 100}%` }} /></span>
  </li>)}</ul>
}

function Templates({ session }: { session: SessionDetail }) {
  const top = [...session.templates].sort((a, b) => b.event_count - a.event_count || a.template_id.localeCompare(b.template_id)).slice(0, 6)
  return <section className="panel">
    <div className="panel-heading"><div><h2>Template frequencies</h2><p>Eligible event counts · Template pages follow canonical ID order</p></div></div>
    {top.length > 0 && <div className="inspect-body"><h3>Highest frequencies on this page · {top.length} shown</h3>
      <FrequencyList label="Template frequency chart" entries={top.map((row) => ({
        id: row.template_id, label: row.normalized_template || row.component, count: row.event_count,
      }))} /></div>}
    {session.templates.length > 0 ? <div className="table-scroll investigation-table" role="region" tabIndex={0} aria-label="Session template table">
      <table><thead><tr><th scope="col">Normalized template and ID</th><th scope="col" className="number">Events</th>
        <th scope="col">Vocabulary</th><th scope="col">Evidence</th></tr></thead>
        <tbody>{session.templates.map((row) => <tr key={row.template_id}>
          <th scope="row" className="template-cell"><code>{row.component} · {row.normalized_template}</code>
            <code className="muted">{row.template_id}</code>{row.description_truncated && <small className="amber">Description truncated</small>}</th>
          <td className="number">{formatCount(row.event_count)}</td>
          <td><Pill tone={row.known === null ? 'neutral' : row.known ? 'green' : 'amber'}>{row.known === null ? 'Schema unavailable' : row.known ? 'Known' : 'Unknown template'}</Pill></td>
          <td><Link className="text-link" to={evidencePath(session.analysis_id, { session_id: session.session_id, template_id: row.template_id })}>View records</Link></td>
        </tr>)}</tbody></table>
    </div> : <div className="state"><p>No eligible templates on this page.</p></div>}
    <CursorControls count={session.templates.length} unit="template" next={session.next_template_cursor} cursorKey="template_cursor" />
  </section>
}

function SessionCoverage({ session }: { session: SessionDetail }) {
  const multiBlock = evidencePath(session.analysis_id, { session_id: session.session_id, exclusion_reason: 'multiple_blocks' })
  return <section className="panel coverage">
    <div className="panel-heading"><div><h2>Session coverage</h2><p>Included events and indexed evidence</p></div></div>
    <div className="coverage-body">
      <dl className="inspect-grid">
        <Field label="Eligible events">{formatCount(session.eligible_event_count)}</Field>
        <Field label="Distinct templates">{formatCount(session.distinct_template_count)}</Field>
        <Field label="Known-template events">{formatCount(session.eligible_event_count - session.unknown_template_event_count)}</Field>
        <Field label="Unknown-template events"><span className="amber">{formatCount(session.unknown_template_event_count)}</span></Field>
        <Field label="Excluded evidence records">{formatCount(session.excluded_evidence_count)}</Field>
        <Field label="Multi-block references shown">{formatCount(session.multi_block_evidence.length)}</Field>
      </dl>
      {session.warnings.length > 0 && <ul>{session.warnings.map((warning) => <li key={warning}>{warningText(warning)}</li>)}</ul>}
      {session.coverage_limitations.length > 0 && <ul>{session.coverage_limitations.map((item) => <li key={item}>{item}</li>)}</ul>}
      {session.multi_block_evidence.length > 0 && <details className="inline-details">
        <summary>Multi-block references · First {session.multi_block_evidence.length} in source order</summary>
        <ul>{session.multi_block_evidence.map((row) => <li key={row.line_number}>
          Line {formatCount(row.line_number)} · {formatCount(row.association_count)} associations
          {row.associated_block_ids.length > 0 && <> · <code>{row.associated_block_ids.join(', ')}</code></>}
          {row.associations_truncated && ' · Association preview truncated'}
        </li>)}</ul>
        <Link className="text-link" to={multiBlock}>View all multi-block evidence for this session</Link>
      </details>}
    </div>
  </section>
}

function SessionView({ analysis, id, block }: { analysis: AnalysisSummary; id: string; block: string }) {
  const [params] = useSearchParams()
  const cursor = params.get('template_cursor')
  const reset = useResetPage('template_cursor')
  const query = useQuery({
    queryKey: ['session', id, block, cursor],
    queryFn: ({ signal }) => api.session(id, block, cursor, signal),
  })
  const session = query.data
  const lines = analysis.diagnostics?.physical_lines
  // Check the current pair even on cache hits or after a background refetch.
  const matches = session && analysis.analysis_id === id && session.analysis_id === id && session.session_id === block
    && session.source_sha256 === analysis.source_sha256 && session.source_bytes === analysis.source_bytes
    && session.model.bundle_id === analysis.model.bundle_id && session.model.feature_schema_id === analysis.model.feature_schema_id
    && session.model.threshold === analysis.model.threshold && session.parser_version === analysis.parser_version
    && session.normalization_version === analysis.normalization_version
  return <>
    <PageHeading title={block} description={analysis.display_filename} action={<div className="action-row">
      <Link className="button secondary" to={sessionPath(id)}>Session explorer</Link>
      <Link className="button primary" to={evidencePath(id, { session_id: block })}>Raw evidence for this session</Link>
      <a className="button secondary" href="#evidencecore">EvidenceCore</a>
    </div>} />
    {query.isPending ? <div className="panel"><LoadState label="Loading session investigation…" /></div>
      : query.isError || !matches || !lines ? <div className="panel"><InvestigationError
          error={query.error ?? new ApiError('unexpected_response', 200)} title="Session unavailable"
          retry={() => void query.refetch()} reset={reset} /></div>
      : <SessionOverview key={id + '/' + block} analysisId={id} sessionId={block} session={session} physicalLines={lines} />}
  </>
}

function SessionOverview(context: EvidenceContext) {
  const { session } = context
  return <>
    <div className="summary-grid">
      <section className="panel">
        <div className="panel-heading panel-between"><div><h2>Session overview</h2><p>Stored decision · Uncalibrated anomaly score</p></div><PredictionPill label={session.label} /></div>
        <dl className="inspect-grid inspect-body">
          <Field label="Anomaly score"><ExactValue label="anomaly score" value={session.score} /></Field>
          <Field label="Frozen threshold"><ExactValue label="frozen threshold" value={session.model.threshold} /></Field>
          <Field label="First observed"><ObservedTime value={session.first_observed_timestamp} /></Field>
          <Field label="Last observed"><ObservedTime value={session.last_observed_timestamp} /></Field>
          <Field label="Observed duration">{session.observed_duration_seconds} s</Field>
          <Field label="Scorable status">{session.status === 'scorable' ? 'Scorable' : 'Unscorable'}</Field>
        </dl>
      </section>
      <SessionCoverage session={session} />
    </div>
    <EvidenceCorePanel {...context} />
    <section className="panel">
      <div className="panel-heading"><div><h2>Severity frequencies</h2><p>Severity counts across eligible events</p></div></div>
      <div className="inspect-body"><FrequencyList label="Severity frequency chart"
        entries={Object.entries(session.severity_counts).sort(([a], [b]) => a.localeCompare(b)).map(([level, count]) => ({ id: level, label: level, count }))} /></div>
    </section>
    <Templates session={session} />
    <details className="panel panel-details">
      <summary>Model and source provenance</summary>
      <dl className="inspect-grid inspect-body">
        <Field label="Session ID"><ExactValue label="session ID" value={session.session_id} /></Field>
        <Field label="Analysis ID"><ExactValue label="analysis ID" value={session.analysis_id} /></Field>
        <Field label="Model bundle"><ExactValue label="model bundle" value={session.model.bundle_id} /></Field>
        <Field label="Feature schema"><ExactValue label="feature schema" value={session.model.feature_schema_id} /></Field>
        <Field label="Source SHA-256"><ExactValue label="source SHA-256" value={session.source_sha256} /></Field>
        <Field label="Source size">{formatCount(session.source_bytes)} bytes</Field>
        <Field label="Parser version"><code>{session.parser_version}</code></Field>
        <Field label="Normalization version"><code>{session.normalization_version}</code></Field>
      </dl>
    </details>
  </>
}

export default function Session() {
  const { analysisId, sessionId } = useParams()
  return <CompletedAnalysis>{(analysis) => isAnalysisId(analysisId) && isBlockId(sessionId)
    ? <SessionView analysis={analysis} id={analysisId} block={sessionId} />
    : <div className="panel"><ErrorState title="Invalid block ID" detail="Use a block ID from the session explorer.">
      <Link className="text-link" to={sessionPath(analysis.analysis_id)}>Open session explorer</Link>
    </ErrorState></div>}</CompletedAnalysis>
}
