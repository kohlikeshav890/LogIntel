import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, ChartNoAxesColumn, CircleAlert, Cpu, FileText, ScanSearch } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { ApiError, isAnalysisId } from '../api/client'
import { analysisQuery } from '../api/queries'
import type { AnalysisDiagnostics, AnalysisSummary } from '../api/types'
import { DateTime, ErrorState, formatBytes, formatCount, formatPercent, LoadState, Metric, missing, PageHeading, Status } from '../components/ui'
import { ClassificationChart, EligibilityChart } from '../features/analyses/Charts'
import { evidencePath, sessionPath } from '../features/investigation/shared'

function Results({ data }: { data: AnalysisDiagnostics }) {
  return <>
    <dl className="summary-metrics" aria-label="Session prediction counts">
      <Metric label="Observed sessions" value={formatCount(data.observed_sessions)} detail="Distinct HDFS blocks" />
      <Metric label="Scored sessions" value={formatCount(data.scorable_sessions)} detail="Blocks with eligible events" />
      <Metric label="Predicted normal" value={formatCount(data.predicted_normal)} tone="green" />
      <Metric label="Predicted anomalous" value={formatCount(data.predicted_anomalous)} tone="red" detail={data.anomaly_proportion === null ? 'No scored sessions' : `${formatPercent(data.anomaly_proportion)} of scored sessions`} />
      <Metric label="Unscorable sessions" value={formatCount(data.unscorable_sessions)} tone="amber" detail="No eligible events" />
    </dl>
    <div className="summary-grid">
      <section className="panel" aria-labelledby="class-title">
        <div className="panel-heading"><span className="icon-box"><ChartNoAxesColumn size={18} aria-hidden="true" /></span><div><h2 id="class-title">Session classification</h2><p>Model predictions for observed blocks</p></div></div>
        <ClassificationChart data={data} />
      </section>
      <section className="panel" aria-labelledby="record-title">
        <div className="panel-heading"><span className="icon-box"><FileText size={18} aria-hidden="true" /></span><div><h2 id="record-title">Physical record eligibility</h2><p>{formatCount(data.physical_lines)} physical records · Each record counted once</p></div></div>
        <EligibilityChart data={data} />
      </section>
    </div>
  </>
}

function Provenance({ result }: { result: AnalysisSummary }) {
  return <section className="panel" aria-labelledby="provenance-title">
    <div className="panel-heading"><span className="icon-box"><Cpu size={18} aria-hidden="true" /></span><div><h2 id="provenance-title">Model provenance</h2><p>Frozen identities recorded with this analysis</p></div></div>
    <dl className="provenance-grid">
      <div className="full"><dt>Model bundle</dt><dd><code>{result.model.bundle_id}</code></dd></div>
      <div className="full"><dt>Feature schema</dt><dd><code>{result.model.feature_schema_id}</code></dd></div>
      <div><dt>Decision threshold</dt><dd><code>{result.model.threshold}</code></dd></div>
      <div><dt>Score type</dt><dd>Uncalibrated anomaly score</dd></div>
      <div><dt>Parser version</dt><dd><code>{result.parser_version}</code></dd></div>
      <div><dt>Normalization version</dt><dd><code>{result.normalization_version}</code></dd></div>
    </dl>
  </section>
}

function Coverage({ result, data }: { result: AnalysisSummary; data: AnalysisDiagnostics }) {
  return <section className="panel coverage" aria-labelledby="coverage-title">
    <div className="panel-heading"><span className="icon-box"><CircleAlert size={19} aria-hidden="true" /></span><div><h2 id="coverage-title">Coverage and limitations</h2><p>HDFS-specific detector · Predictions on the provided records</p></div></div>
    <div className="coverage-body">
      <dl className="coverage-metrics"><Metric label="Unknown-template events" value={formatCount(data.unknown_template_events)} /><Metric label="Affected sessions" value={formatCount(data.sessions_with_unknown_templates)} /></dl>
      {result.warnings.length > 0 && <ul>{result.warnings.map((warning, index) => <li key={`${index}-${warning}`}>{warning}</li>)}</ul>}
    </div>
  </section>
}

function Details({ id }: { id: string }) {
  const query = useQuery(analysisQuery(id))
  if (query.isPending) return <><PageHeading title="Analysis summary" description="Retrieving saved HDFS analysis." /><div className="panel"><LoadState label="Loading analysis summary…" /></div></>
  if (query.isError) {
    const missingAnalysis = query.error instanceof ApiError && query.error.status === 404
    return <><PageHeading title={missingAnalysis ? 'Analysis not found' : 'Analysis summary'} description="Saved HDFS analysis" />
      <div className="panel"><ErrorState title={missingAnalysis ? 'No matching analysis' : 'Analysis summary unavailable'} detail={query.error.message} retry={missingAnalysis ? undefined : () => void query.refetch()} /></div></>
  }

  const result = query.data
  const data = result.status === 'completed' ? result.diagnostics : null
  return <>
    <PageHeading title={result.display_filename} description="HDFS analysis summary" action={<div className="action-row">
      <Status status={result.status} />
      {result.status === 'completed' && <>
        <Link className="button primary" to={sessionPath(id)}><ScanSearch size={16} aria-hidden="true" /> Investigate sessions</Link>
        <Link className="button secondary" to={evidencePath(id)}><FileText size={16} aria-hidden="true" /> Raw evidence</Link>
      </>}
    </div>} />
    <section className="panel metadata" aria-label="Analysis metadata">
      <div className="identity"><FileText size={17} aria-hidden="true" /><span>Analysis ID</span><code>{result.analysis_id}</code></div>
      <dl className="metadata-grid">
        <div><dt>Source size</dt><dd title={result.source_bytes === null ? undefined : `${formatCount(result.source_bytes)} bytes`}>{result.source_bytes === null ? missing : `${formatCount(result.source_bytes)} bytes`}{result.source_bytes !== null && result.source_bytes >= 1024 && <small> · {formatBytes(result.source_bytes)}</small>}</dd></div>
        <div><dt>Created</dt><dd><DateTime value={result.created_at} /></dd></div>
        <div><dt>Completed</dt><dd><DateTime value={result.completed_at} /></dd></div>
        <div><dt>Processing duration</dt><dd>{result.processing_seconds === null ? missing : result.processing_seconds < 1 ? `${(result.processing_seconds * 1000).toFixed(1)} ms` : `${result.processing_seconds.toFixed(2)} s`}</dd></div>
      </dl>
    </section>
    {data ? <><Results data={data} /><div className="summary-grid"><Coverage result={result} data={data} /><Provenance result={result} /></div></> : <>
      <div className="panel">{result.status === 'failed' ? <ErrorState title="Analysis failed" detail="This saved attempt did not produce a completed result. Review backend service and storage, or choose another file." />
        : result.status === 'running' ? <div className="state"><div><h3>Analysis is running</h3><p>Refresh the summary when the upload request completes.</p><div className="state-actions"><button className="button secondary" type="button" disabled={query.isFetching} onClick={() => void query.refetch()}>Refresh summary</button></div></div></div>
          : <ErrorState title="Completed analysis has no diagnostics" detail="Refresh the summary to check the persisted results." retry={() => void query.refetch()} />}</div>
      <Provenance result={result} />
    </>}
  </>
}

export default function Analysis() {
  const { analysisId } = useParams()
  return <>
    <Link className="text-link back-link" to="/analyses"><ArrowLeft size={16} aria-hidden="true" /> Analysis history</Link>
    {isAnalysisId(analysisId) ? <Details id={analysisId} /> : <><PageHeading title="Invalid analysis ID" description="Open a saved analysis from your history." /><div className="panel"><ErrorState title="Invalid analysis link" detail="A LogIntel analysis ID contains 32 lowercase hexadecimal characters." /></div></>}
  </>
}
