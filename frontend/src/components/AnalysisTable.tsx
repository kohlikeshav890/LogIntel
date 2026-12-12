import { FileText } from 'lucide-react'
import { useId } from 'react'
import { Link } from 'react-router'
import type { AnalysisSummary } from '../api/types'
import { DateTime, formatBytes, formatCount, OpenAnalysis, Status } from './ui'

export function AnalysisTable({ items, compact = false, investigate = false }: { items: AnalysisSummary[]; compact?: boolean; investigate?: boolean }) {
  const hintId = useId()
  return <>
    <p className={`table-hint${compact ? ' compact' : ''}`} id={hintId}>Scroll the table to see all columns.</p>
    <div className="table-scroll" tabIndex={0} role="region" aria-describedby={hintId} aria-label={compact ? 'Recent analyses table' : 'Saved analyses table'}>
      <table>
        <thead><tr>
          <th scope="col">Source file</th><th scope="col">Status</th><th scope="col">Created</th>
          {!compact && <th scope="col" className="number">Size</th>}
          <th scope="col" className="number">Scored</th>
          {!compact && <th scope="col" className="number">Normal</th>}
          <th scope="col" className="number">Anomalous</th>
          {!compact && <th scope="col" className="number">Unscorable</th>}
          <th scope="col"><span className="sr-only">Open</span></th>
        </tr></thead>
        <tbody>{items.map((item) => {
          const path = `/analyses/${item.analysis_id}${investigate && item.status === 'completed' ? '/sessions' : ''}`
          return <tr key={item.analysis_id}>
          <th scope="row" className="source-cell"><Link to={path}><FileText size={16} aria-hidden="true" /><span>{item.display_filename}</span></Link></th>
          <td><Status status={item.status} /></td><td><DateTime value={item.created_at} /></td>
          {!compact && <td className="number">{formatBytes(item.source_bytes)}</td>}
          <td className="number">{formatCount(item.diagnostics?.scorable_sessions)}</td>
          {!compact && <td className="number">{formatCount(item.diagnostics?.predicted_normal)}</td>}
          <td className="number">{formatCount(item.diagnostics?.predicted_anomalous)}</td>
          {!compact && <td className="number">{formatCount(item.diagnostics?.unscorable_sessions)}</td>}
          <td className="open-cell"><OpenAnalysis to={path} filename={item.display_filename} /></td>
        </tr>})}</tbody>
      </table>
    </div>
  </>
}
