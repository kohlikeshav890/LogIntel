import { useInfiniteQuery } from '@tanstack/react-query'
import { ChevronDown } from 'lucide-react'
import { useSearchParams } from 'react-router'
import { api } from '../api/client'
import { analysesKey } from '../api/queries'
import { AnalysisTable } from '../components/AnalysisTable'
import { EmptyAnalyses, ErrorState, formatCount, LoadState, NewAnalysisLink, PageHeading } from '../components/ui'

export function Analyses({ investigate = false }: { investigate?: boolean }) {
  const [params] = useSearchParams()
  const evidenceCore = investigate && params.get('workflow') === 'evidencecore'
  const history = useInfiniteQuery({
    queryKey: [...analysesKey, 'history'],
    queryFn: ({ pageParam, signal }) => api.list(null, pageParam, signal),
    initialPageParam: null as number | null,
    getNextPageParam: (page) => page.next_cursor,
  })
  const items = history.data?.pages.flatMap((page) => page.items) ?? []
  return <>
    <PageHeading title={evidenceCore ? 'Investigate with EvidenceCore' : investigate ? 'Investigate' : 'Analysis history'}
      description={investigate ? (evidenceCore
        ? 'Choose a completed upload, then open a block session to generate a witness.'
        : 'Choose a completed upload to inspect its block sessions.') : 'Review HDFS analyses saved by the local backend.'}
      action={<NewAnalysisLink />} />
    <section className="panel" aria-labelledby="history-title">
      <div className="panel-heading"><div><h2 id="history-title">Saved analyses</h2><p>Newest first · Counts reflect model predictions</p></div></div>
      {history.isPending ? <LoadState label="Loading analysis history…" /> : <>
        {items.length ? <AnalysisTable items={items} investigate={investigate} /> : !history.isError && <EmptyAnalyses />}
        {history.isError && <ErrorState title={history.isFetchNextPageError ? 'Could not load more analyses' : 'Analysis history unavailable'} detail={history.error.message}
          retry={() => void (history.isFetchNextPageError ? history.fetchNextPage() : history.refetch())} />}
        {items.length > 0 && <div className="table-footer">
          <span role="status">{formatCount(items.length)} {items.length === 1 ? 'analysis' : 'analyses'} shown</span>
          {history.hasNextPage && !history.isFetchNextPageError && <button className="button secondary" type="button" disabled={history.isFetching} onClick={() => void history.fetchNextPage()}>
            {history.isFetchingNextPage ? 'Loading…' : 'Load more'} <ChevronDown size={16} aria-hidden="true" />
          </button>}
        </div>}
      </>}
    </section>
  </>
}
