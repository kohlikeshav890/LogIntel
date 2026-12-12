import { useQuery } from '@tanstack/react-query'
import { FileText } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { api, isBlockId } from '../api/client'
import type { SessionFilters } from '../api/investigationTypes'
import type { AnalysisSummary } from '../api/types'
import { CursorControls, FilterForm, ObservedTime, PredictionPill, useResetPage } from '../components/Inspection'
import { formatCount, LoadState, missing, PageHeading } from '../components/ui'
import { CompletedAnalysis, evidencePath, InvestigationError, sessionPath, warningText } from '../features/investigation/shared'

const fields: Parameters<typeof FilterForm>[0]['fields'] = [
  { name: 'label', label: 'Prediction', choices: [['all', 'All sessions'], ['anomalous', 'Predicted anomalies'], ['normal', 'Predicted normal'], ['unscorable', 'Unscorable']] },
  { name: 'session_id', label: 'Exact block ID', placeholder: 'blk_…', maxLength: 128, pattern: 'blk_[\\-]?[0-9]+' },
  { name: 'sort', label: 'Sort by', choices: [['score', 'Anomaly score'], ['event_count', 'Eligible events'], ['observed_timestamp', 'Last observed timestamp']] },
  { name: 'direction', label: 'Direction', choices: [['desc', 'Descending'], ['asc', 'Ascending']] },
]

function SessionList({ analysis }: { analysis: AnalysisSummary }) {
  const [params] = useSearchParams()
  const cursor = params.get('cursor')
  const filters: SessionFilters = {
    label: (params.get('label') ?? 'all') as SessionFilters['label'],
    session_id: params.get('session_id') || undefined,
    sort: (params.get('sort') ?? 'score') as SessionFilters['sort'],
    direction: (params.get('direction') ?? 'desc') as SessionFilters['direction'],
  }
  const id = analysis.analysis_id
  const reset = useResetPage()
  const query = useQuery({
    queryKey: ['sessions', id, filters, cursor],
    queryFn: ({ signal }) => api.sessions(id, filters, cursor, signal),
  })

  return <>
    <PageHeading title="Session explorer" description={analysis.display_filename}
      action={<Link className="button secondary" to={evidencePath(id)}><FileText size={16} aria-hidden="true" /> Raw evidence</Link>} />
    <section className="panel">
      <div className="panel-heading"><div><h2>Block sessions</h2><p>Stored predictions · Ties use ascending block ID</p></div></div>
      <FilterForm fields={fields} />
      {query.isPending ? <LoadState label="Loading block sessions…" />
        : query.isError ? <InvestigationError error={query.error} title="Sessions unavailable" retry={() => void query.refetch()} reset={reset} />
        : <>
          {query.data.items.length ? <div className="table-scroll investigation-table" tabIndex={0} role="region" aria-label="Block sessions table">
            <table>
              <thead><tr><th scope="col">Block ID</th><th scope="col">Prediction</th><th scope="col">Score</th>
                <th scope="col">Scorable status</th><th scope="col" className="number">Events</th><th scope="col" className="number">Templates</th>
                <th scope="col" className="number">Unknown events</th><th scope="col">Observed range</th><th scope="col">Coverage</th></tr></thead>
              <tbody>{query.data.items.map((item) => <tr key={item.session_id}>
                <th scope="row" className="identifier-cell"><code>{isBlockId(item.session_id)
                  ? <Link className="text-link" to={sessionPath(id, item.session_id)}>{item.session_id}</Link> : item.session_id}</code></th>
                <td><PredictionPill label={item.label} /></td><td><code>{item.score ?? missing}</code></td>
                <td>{item.status === 'scorable' ? 'Scorable' : 'Unscorable'}</td>
                <td className="number">{formatCount(item.eligible_event_count)}</td><td className="number">{formatCount(item.distinct_template_count)}</td>
                <td className="number">{formatCount(item.unknown_template_event_count)}</td>
                <td className="observed-cell"><ObservedTime value={item.first_observed_timestamp} /><ObservedTime value={item.last_observed_timestamp} /></td>
                <td className="warning-cell">{item.warnings.length ? item.warnings.map((warning) => <span key={warning}>{warningText(warning)}</span>) : missing}</td>
              </tr>)}</tbody>
            </table>
          </div> : <div className="state empty"><h3>No matching sessions</h3><p>Change the filters or check the exact block ID.</p></div>}
          <CursorControls count={query.data.items.length} unit="session" next={query.data.next_cursor} />
        </>}
    </section>
  </>
}

export default function Sessions() {
  return <CompletedAnalysis>{(analysis) => <SessionList analysis={analysis} />}</CompletedAnalysis>
}
