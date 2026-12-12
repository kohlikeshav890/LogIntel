import { useQuery } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError, isAnalysisId } from '../../api/client'
import { analysisQuery } from '../../api/queries'
import type { AnalysisSummary } from '../../api/types'
import type { EvidenceFilters, Exclusion } from '../../api/investigationTypes'
import { ErrorState, LoadState } from '../../components/ui'

export const sessionPath = (id: string, block?: string) =>
  `/analyses/${id}/sessions${block ? `/${encodeURIComponent(block)}` : ''}`

export function evidencePath(id: string, filters: EvidenceFilters = {}) {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) {
    if (value != null) search.set(key, String(value))
  }
  return `/analyses/${id}/logs${search.size ? `?${search}` : ''}`
}

export const exclusionText: Record<Exclusion, string> = {
  no_block: 'No block', multiple_blocks: 'Multiple blocks', empty_record: 'Empty record', malformed_header: 'Malformed header',
  invalid_timestamp: 'Invalid timestamp', decoding_error: 'Decoding error', record_too_long: 'Record too long',
}

const warnings: Record<string, string> = {
  uncertain_completeness: 'Completeness uncertain',
  unknown_templates: 'Unknown templates',
  multi_block_evidence_excluded: 'Multi-block evidence excluded',
  no_eligible_events: 'No eligible events',
}

export function warningText(code: string) {
  return Object.hasOwn(warnings, code) ? warnings[code] : code
}

export function InvestigationError({ error, title, retry, reset }: { error: Error; title: string; retry: () => void; reset: () => void }) {
  const invalid = error instanceof ApiError && error.code === 'invalid_cursor'
  const missing = error instanceof ApiError && [404, 409].includes(error.status ?? 0)
  return <ErrorState title={title} detail={error.message} retry={invalid || missing ? undefined : retry}>
    {invalid && <button className="button secondary" type="button" onClick={reset}>Return to first page</button>}
  </ErrorState>
}

function SavedAnalysis({ id, children }: { id: string; children: (data: AnalysisSummary) => ReactNode }) {
  const query = useQuery(analysisQuery(id))
  if (query.isPending) return <div className="panel"><LoadState label="Loading saved analysis…" /></div>
  if (query.isError) return <div className="panel"><ErrorState title="Saved analysis unavailable" detail={query.error.message}
    retry={query.error instanceof ApiError && query.error.status === 404 ? undefined : () => void query.refetch()} /></div>
  if (query.data.status !== 'completed') return <div className="panel"><ErrorState title="Analysis has no completed investigation"
    detail={query.data.status === 'failed' ? 'This upload failed. Choose a completed analysis.' : 'Wait for the upload to finish, then try again.'}
    retry={query.data.status === 'running' ? () => void query.refetch() : undefined} /></div>
  return children(query.data)
}

export function CompletedAnalysis({ children }: { children: (data: AnalysisSummary) => ReactNode }) {
  const { analysisId } = useParams()
  const valid = isAnalysisId(analysisId)
  return <>
    <Link className="text-link back-link" to={valid ? `/analyses/${analysisId}` : '/analyses'}>
      <ArrowLeft size={15} aria-hidden="true" /> {valid ? 'Analysis summary' : 'Analysis history'}
    </Link>
    {valid ? <SavedAnalysis id={analysisId}>{children}</SavedAnalysis>
      : <div className="panel"><ErrorState title="Invalid analysis ID" detail="Choose a completed analysis from history." /></div>}
  </>
}
