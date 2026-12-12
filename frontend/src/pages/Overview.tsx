import { useQuery } from '@tanstack/react-query'
import { ArrowRight, BarChart3, Cpu, FileInput, Radio } from 'lucide-react'
import { Link } from 'react-router'
import { modelQuery, recentAnalyses } from '../api/queries'
import { useReadiness } from '../app/Shell'
import { AnalysisTable } from '../components/AnalysisTable'
import { EmptyAnalyses, ErrorState, formatCount, formatPercent, LoadState, Metric, NewAnalysisLink, PageHeading } from '../components/ui'

export function Overview() {
  const health = useReadiness()
  const metadata = useQuery({ ...modelQuery, enabled: health.model === 'ready' })
  const recent = useQuery(recentAnalyses)
  const model = health.model === 'ready' ? metadata.data : undefined
  return <>
    <PageHeading title="Overview" description="Analyze HDFS block sessions and review saved results." />
    <section className="upload-banner panel" aria-labelledby="start-title">
      <div className="banner-content">
        <span className="icon-box banner-icon"><FileInput size={23} aria-hidden="true" /></span>
        <div><h2 id="start-title">Analyze an HDFS log</h2><p>Upload an uncompressed HDFS text log to score block sessions and review prediction coverage.</p></div>
      </div>
      <NewAnalysisLink />
    </section>
    <div className="overview-grid">
      <section className="panel" aria-labelledby="system-title">
        <div className="panel-heading"><span className="icon-box"><Radio size={18} aria-hidden="true" /></span><div><h2 id="system-title">System status</h2><p>Local API and verified detector</p></div></div>
        <dl className="status-grid">
          <div><dt>Backend</dt><dd>{({ connected: 'Connected', reachable: 'Reachable', offline: 'Unavailable', checking: 'Checking…' })[health.connected]}</dd></div>
          <div><dt>Model</dt><dd>{({ ready: 'Ready', unavailable: 'Unavailable', unknown: 'Unknown', checking: 'Checking…' })[health.model]}</dd></div>
          <div className="full"><dt>Detector</dt><dd>{model ? <>Logistic regression · <code>{model.model_name}</code></> : '—'}</dd></div>
          <div><dt>Bundle ID</dt><dd className="mono" title={health.data?.bundle_id}>{health.data ? `${health.data.bundle_id.slice(0, 12)}…` : '—'}</dd></div>
          <div><dt>Input format</dt><dd>HDFS text log</dd></div>
        </dl>
        {health.isError && <ErrorState title="Readiness check failed" detail={health.error.message} retry={() => void health.refetch()} />}
        {health.model === 'ready' && metadata.isError && <ErrorState title="Model metadata unavailable" detail={metadata.error.message} retry={() => void metadata.refetch()} />}
      </section>
      <section className="panel" aria-labelledby="benchmark-title">
        <div className="panel-heading"><span className="icon-box"><BarChart3 size={18} aria-hidden="true" /></span><div><h2 id="benchmark-title">Offline benchmark</h2><p>Primary held-out HDFS v1 test partition</p></div></div>
        {model ? <div className="benchmark-body">
          <dl className="benchmark-grid">
            <Metric label="Average precision" value={formatPercent(model.test.average_precision)} />
            <Metric label="Precision" value={formatPercent(model.test.precision)} />
            <Metric label="Recall" value={formatPercent(model.test.recall)} />
            <Metric label="F1" value={formatPercent(model.test.f1)} />
          </dl>
          <div className="benchmark-foot"><Cpu size={16} aria-hidden="true" /><div><strong>{formatCount(model.test.rows)} labeled block sessions</strong><p>Protocol <code>{model.evaluation_protocol}</code> · Feature Set {model.feature_configuration}</p></div></div>
        </div> : health.isPending || (health.model === 'ready' && metadata.isPending)
          ? <LoadState label="Loading verified benchmark…" />
          : <div className="state compact-state"><p>Benchmark metrics are available when the verified model metadata loads.</p></div>}
      </section>
    </div>
    <section className="panel" aria-labelledby="recent-title">
      <div className="panel-heading recent-heading"><div><h2 id="recent-title">Recent analyses</h2><p>Up to five of the latest saved uploads</p></div>
        <Link className="text-link" to="/analyses">View analysis history <ArrowRight size={16} aria-hidden="true" /></Link>
      </div>
      {recent.isPending ? <LoadState label="Loading recent analyses…" />
        : recent.isError ? <ErrorState title="Recent analyses unavailable" detail={recent.error.message} retry={() => void recent.refetch()} />
        : recent.data.items.length ? <AnalysisTable items={recent.data.items} compact /> : <EmptyAnalyses />}
    </section>
  </>
}
