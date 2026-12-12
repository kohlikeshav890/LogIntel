import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'
import { api, isBlockId } from '../api/client'
import type { EvidenceFilters, EvidenceRecord } from '../api/investigationTypes'
import type { AnalysisSummary } from '../api/types'
import { CopyButton, CursorControls, Field, FilterForm, ObservedTime, useResetPage } from '../components/Inspection'
import { formatCount, LoadState, missing, PageHeading, Pill } from '../components/ui'
import { CompletedAnalysis, exclusionText, InvestigationError, sessionPath } from '../features/investigation/shared'

const fields: Parameters<typeof FilterForm>[0]['fields'] = [
  { name: 'session_id', label: 'Exact block ID', placeholder: 'blk_…', maxLength: 128, pattern: 'blk_[\\-]?[0-9]+' },
  { name: 'record_id', label: 'Physical record ID', placeholder: 'e.g. 12', maxLength: 7, pattern: '[1-9][0-9]*' },
  { name: 'template_id', label: 'Exact template ID', placeholder: '64 hex characters', maxLength: 64, pattern: '[0-9a-f]{64}' },
  { name: 'severity', label: 'Exact severity', placeholder: 'e.g. INFO', maxLength: 64, pattern: '[A-Za-z][A-Za-z0-9_\\-]*' },
  { name: 'parse_status', label: 'Parse status', choices: [['', 'Any'], ['parsed', 'Parsed'], ['failed', 'Failed']] },
  { name: 'eligible', label: 'Predictive eligibility', choices: [['', 'Any'], ['true', 'Eligible'], ['false', 'Excluded']] },
  { name: 'exclusion_reason', label: 'Exclusion reason', choices: [['', 'Any'], ...Object.entries(exclusionText)] },
]

function RecordCard({ row, id }: { row: EvidenceRecord; id: string }) {
  return <article className="evidence-record" aria-label={`Physical line ${row.line_number}`}>
    <div className="record-heading">
      <div className="action-row"><h3>Line {formatCount(row.line_number)}</h3>
        <span className="observed-cell"><ObservedTime value={row.timestamp} /></span>
        {row.severity && <code>{row.severity}</code>}
        <Pill tone={row.eligible ? 'green' : 'amber'}>{row.eligible ? 'Eligible' : 'Excluded'}</Pill>
        {row.parse_status === 'failed' && <Pill tone="red">Parse failed</Pill>}
        {row.exclusion_reason && <span className="amber">{exclusionText[row.exclusion_reason]}</span>}
      </div>
      <CopyButton label={`line ${row.line_number} preview`} value={row.raw_text_preview} />
    </div>
    <pre className="evidence-preview" tabIndex={0} aria-label={`Original-text preview for line ${row.line_number}`}>{row.raw_text_preview}</pre>
    <div className="record-meta">
      {row.preview_truncated && <strong className="amber">Preview truncated · </strong>}
      {formatCount(row.preview_bytes)} of {formatCount(row.raw_length)} source bytes
      {row.template && <> · <code>{row.template.component}</code></>}
      {' · '}{formatCount(row.association_count)} block {row.association_count === 1 ? 'association' : 'associations'}
    </div>
    <details className="record-details">
      <summary>Record details</summary>
      <dl className="inspect-grid">
        <Field label="Byte offset"><code>{row.byte_offset}</code></Field>
        <Field label="Component"><code>{row.template?.component ?? missing}</code></Field>
        {row.template && <>
          <Field label="Normalized template"><code>{row.template.normalized_template}</code>
            {row.template.description_truncated && <p className="amber">Template description truncated</p>}</Field>
          <Field label="Template ID"><code>{row.template.template_id}</code></Field>
        </>}
        <Field label="Associated blocks">
          {row.associated_block_ids.length ? <ul className="id-list">{row.associated_block_ids.map((block) => <li key={block}>
            {isBlockId(block) ? <Link className="text-link mono" to={sessionPath(id, block)}>{block}</Link> : <code>{block}</code>}
          </li>)}</ul> : missing}
          {row.associations_truncated && <p className="amber">Showing {row.associated_block_ids.length} of {formatCount(row.association_count)} associations</p>}
        </Field>
      </dl>
    </details>
  </article>
}

function EvidenceList({ analysis }: { analysis: AnalysisSummary }) {
  const [params] = useSearchParams()
  const cursor = params.get('cursor')
  const eligible = params.get('eligible')
  const recordId = params.get('record_id')
  const filters: EvidenceFilters = {
    session_id: params.get('session_id') || undefined,
    record_id: recordId ? Number(recordId) : undefined,
    template_id: params.get('template_id') || undefined,
    severity: params.get('severity') || undefined,
    parse_status: (params.get('parse_status') || undefined) as EvidenceFilters['parse_status'],
    eligible: eligible === 'true' || eligible === 'false' ? eligible === 'true' : undefined,
    exclusion_reason: (params.get('exclusion_reason') || undefined) as EvidenceFilters['exclusion_reason'],
  }
  const id = analysis.analysis_id
  const reset = useResetPage()
  const query = useQuery({
    queryKey: ['logs', id, filters, cursor],
    queryFn: ({ signal }) => api.logs(id, filters, cursor, signal),
  })
  const block = filters.session_id
  return <>
    <PageHeading title="Raw evidence explorer" description={analysis.display_filename}
      action={<Link className="button secondary" to={sessionPath(id, isBlockId(block) ? block : undefined)}>
        {isBlockId(block) ? 'Open session' : 'Session explorer'}
      </Link>} />
    <section className="panel">
      <div className="panel-heading"><div><h2>Indexed log records</h2>
        <p>Source line order · Bounded UTF-8 previews may substitute characters at invalid byte sequences.</p></div></div>
      <FilterForm fields={fields} />
      {query.isPending ? <LoadState label="Loading indexed records…" />
        : query.isError ? <InvestigationError error={query.error} title="Evidence unavailable" retry={() => void query.refetch()} reset={reset} />
        : <>
          {query.data.items.length ? <div className="evidence-list">{query.data.items.map((row) => <RecordCard key={row.record_id} row={row} id={id} />)}</div>
            : <div className="state empty"><h3>No matching records</h3><p>Broaden the filters to see more of the saved log.</p></div>}
          <CursorControls count={query.data.items.length} unit="record" next={query.data.next_cursor} />
        </>}
    </section>
  </>
}

export default function Evidence() {
  return <CompletedAnalysis>{(analysis) => <EvidenceList analysis={analysis} />}</CompletedAnalysis>
}
