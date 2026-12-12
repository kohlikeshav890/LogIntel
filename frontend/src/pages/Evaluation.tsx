import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api/client'
import type { BenchmarkComparison, EvaluationPartition, EvaluationReport, Protocol } from '../api/investigationTypes'
import { ErrorState, formatCount, LoadState, missing, PageHeading, Pill } from '../components/ui'

const percentage = new Intl.NumberFormat(undefined, { style: 'percent', maximumFractionDigits: 4 })
const percent = (value: number | null) => value === null ? missing : percentage.format(value)
const accuracy = (row: EvaluationPartition) => row.rows ? (row.tp + row.tn) / row.rows : null
const metrics = [
  ['Average precision', (row: EvaluationPartition) => row.average_precision],
  ['ROC-AUC', (row: EvaluationPartition) => row.roc_auc],
  ['Precision', (row: EvaluationPartition) => row.precision],
  ['Recall', (row: EvaluationPartition) => row.recall],
  ['F1', (row: EvaluationPartition) => row.f1],
  ['FPR', (row: EvaluationPartition) => row.false_positive_rate],
  ['Accuracy', accuracy],
] as const

const names: Record<string, string> = {
  logistic_balanced: 'Balanced Logistic Regression',
  logistic_unweighted: 'Unweighted Logistic Regression',
  dummy_normal: 'Always-normal dummy',
  statistical_rarity: 'Statistical rarity',
  random_forest: 'Random Forest',
}
const candidateName = (row: BenchmarkComparison) => `${Object.hasOwn(names, row.model_id) ? names[row.model_id] : row.model_id} · ${row.feature_configuration}`

function MetricValue({ value }: { value: number | null }) {
  return <span title={value === null ? 'Undefined for this population' : String(value)}>{percent(value)}</span>
}

function Confusion({ report }: { report: EvaluationReport }) {
  const [partition, setPartition] = useState<'validation' | 'test'>('test')
  const row = report[partition]
  return <section className="panel">
    <div className="panel-heading panel-between"><div><h2>Confusion matrix</h2><p>Anomaly is the positive class</p></div>
      <label className="form-label"><span className="sr-only">Matrix partition</span>
        <select value={partition} onChange={(event) => setPartition(event.target.value === 'validation' ? 'validation' : 'test')}>
          <option value="test">Test</option><option value="validation">Validation</option>
        </select></label></div>
    <div className="inspect-body table-scroll" tabIndex={0} role="region" aria-label="Selected partition confusion matrix">
      <table className="confusion-table" aria-label="Confusion matrix">
        <thead><tr><th scope="col">Actual class</th><th scope="col">Predicted normal</th><th scope="col">Predicted anomaly</th></tr></thead>
        <tbody><tr><th scope="row">Normal</th><td className="green">{formatCount(row.tn)} <small>TN</small></td><td className="red">{formatCount(row.fp)} <small>FP</small></td></tr>
          <tr><th scope="row">Anomaly</th><td className="amber">{formatCount(row.fn)} <small>FN</small></td><td className="green">{formatCount(row.tp)} <small>TP</small></td></tr></tbody>
      </table>
    </div>
  </section>
}

function PrimaryBenchmark({ report }: { report: EvaluationReport }) {
  return <div className="summary-grid">
    <section className="panel">
      <div className="panel-heading panel-between"><div><h2>Primary detector</h2><p>Logistic regression · Feature Set {report.feature_configuration} · <code>{report.protocol}</code></p></div>
        <Pill tone="green">Deployed</Pill></div>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Primary validation and test results">
        <table>
          <thead><tr><th scope="col">Metric</th><th scope="col" className="number">Validation</th><th scope="col" className="number">Test</th></tr></thead>
          <tbody><tr><th scope="row">Evaluated sessions</th><td className="number">{formatCount(report.validation.rows)}</td><td className="number">{formatCount(report.test.rows)}</td></tr>
            <tr><th scope="row">Actual anomalies</th><td className="number">{formatCount(report.validation.anomalies)}</td><td className="number">{formatCount(report.test.anomalies)}</td></tr>
            {metrics.map(([label, measure]) => <tr key={label}><th scope="row">{label}</th>
              <td className="number"><MetricValue value={measure(report.validation)} /></td>
              <td className="number"><MetricValue value={measure(report.test)} /></td></tr>)}
          </tbody>
        </table>
      </div>
    </section>
    <Confusion report={report} />
  </div>
}

function ComparisonTable({ entries, deployed }: { entries: BenchmarkComparison[]; deployed: string }) {
  const [partition, setPartition] = useState<'validation' | 'test'>('test')
  return <div>
    <div className="inspect-body panel-between"><h3>Candidate metrics</h3>
      <label className="form-label"><span className="sr-only">Candidate metrics partition</span>
        <select value={partition} onChange={(event) => setPartition(event.target.value === 'validation' ? 'validation' : 'test')}>
          <option value="test">Test results</option><option value="validation">Validation results</option>
        </select></label>
    </div>
    <div className="table-scroll investigation-table candidate-table" role="region" aria-label="Candidate metrics table" tabIndex={0}>
      <table><thead><tr><th scope="col">Candidate</th><th scope="col" className="number">Sessions</th><th scope="col" className="number">Anomalies</th>
        {metrics.map(([name]) => <th key={name} scope="col" className="number">{name}</th>)}
        <th scope="col">TP / TN / FP / FN</th><th scope="col">Frozen rule</th></tr></thead>
        <tbody>{entries.map((entry) => {
          const row = entry[partition]
          return <tr key={entry.experiment_id}>
            <th scope="row" className="candidate-label">{candidateName(entry)}{entry.experiment_id === deployed && <Pill tone="green">Deployed</Pill>}</th>
            <td className="number">{formatCount(row.rows)}</td><td className="number">{formatCount(row.anomalies)}</td>
            {metrics.map(([name, measure]) => <td className="number" key={name}><MetricValue value={measure(row)} /></td>)}
            <td>{[row.tp, row.tn, row.fp, row.fn].map(formatCount).join(' / ')}</td>
            <td><code>{entry.decision_policy.kind === 'always_normal' ? 'Always normal' : `≥ ${entry.decision_policy.threshold ?? missing}`}</code></td>
          </tr>
        })}</tbody>
      </table>
    </div>
  </div>
}

function PatternResults({ entries }: { entries: BenchmarkComparison[] }) {
  return <details className="panel panel-details" open>
    <summary>Exact event-count pattern subgroups · Test</summary>
    <p className="inspect-body">Seen means the exact event-count pattern occurred in the protocol’s training data. An unseen pattern can contain known templates. Check subgroup support and prevalence when interpreting small samples.</p>
    <div className="table-scroll" role="region" aria-label="Pattern subgroup metrics" tabIndex={0}>
      <table><thead><tr><th scope="col">Candidate</th><th scope="col">Pattern</th>
        <th scope="col" className="number">Sessions</th><th scope="col" className="number">Anomalies</th><th scope="col" className="number">Prevalence</th>
        {metrics.map(([name]) => <th scope="col" className="number" key={name}>{name}</th>)}
      </tr></thead>
        <tbody>{entries.flatMap((entry) => (['seen', 'unseen'] as const).map((group) => {
          const row = entry.subgroups[group]
          return <tr key={`${entry.experiment_id}-${group}`}><th scope="row">{candidateName(entry)}</th>
            <td>{group === 'seen' ? 'Seen' : 'Unseen'}</td><td className="number">{formatCount(row.rows)}</td><td className="number">{formatCount(row.anomalies)}</td>
            <td className="number"><MetricValue value={row.prevalence} /></td>
            {metrics.map(([name, measure]) => <td className="number" key={name}><MetricValue value={measure(row)} /></td>)}
          </tr>
        }))}</tbody>
      </table>
    </div>
  </details>
}

function Comparisons({ report }: { report: EvaluationReport }) {
  const [protocol, setProtocol] = useState<Protocol>(report.protocol)
  if (report.comparisons_status !== 'available' || !report.comparisons?.length) {
    return <section className="panel"><div className="panel-heading"><h2>Frozen candidate comparisons</h2></div>
      <div className="state"><p>{report.comparisons_status === 'invalid'
        ? 'The optional comparison release failed verification. Check the configured evaluation release.'
        : 'Optional comparison artifacts are unavailable. Primary metrics are still available from the verified bundle.'}</p></div>
    </section>
  }
  const entries = report.comparisons.filter((entry) => entry.protocol === protocol)
  return <>
    <section className="panel">
      <div className="panel-heading panel-between"><div><h2>Frozen candidate comparisons</h2>
        <p>{protocol === report.protocol ? 'Primary chronological protocol' : 'Secondary stratified research protocol'}</p></div>
        <label className="form-label"><span className="sr-only">Comparison protocol</span>
          <select value={protocol} onChange={(event) => setProtocol(event.target.value === 'stratified_v1' ? 'stratified_v1' : 'chronological_v1')}>
            <option value="chronological_v1">Chronological</option><option value="stratified_v1">Stratified</option>
          </select></label>
      </div>
      <div className="inspect-body">
        <h3>Held-out test AP and F1</h3>
        {entries.length ? <ul className="comparison-chart" aria-label="Candidate comparison chart">
          {entries.map((entry) => <li key={entry.experiment_id}><strong>{candidateName(entry)}</strong>
            {([['AP', entry.test.average_precision], ['F1', entry.test.f1]] as const).map(([label, value]) => <div key={label}>
              <span>{label}</span><span className={`bar-track ${label.toLowerCase()}`} aria-hidden="true">
                <span style={{ width: `${(value ?? 0) * 100}%` }} /></span><MetricValue value={value} />
            </div>)}
          </li>)}
        </ul> : <p>No verified candidates for this protocol.</p>}
      </div>
      {entries.length > 0 && <ComparisonTable entries={entries} deployed={report.experiment_id} />}
    </section>
    {entries.length > 0 && <PatternResults entries={entries} />}
  </>
}

export default function Evaluation() {
  const query = useQuery({ queryKey: ['evaluation'], queryFn: ({ signal }) => api.evaluation(signal) })
  return <>
    <PageHeading title="Model evaluation" description="Published offline HDFS v1 benchmark · Validation and held-out test" action={<Link className="button secondary" to="/model">Model inspector</Link>} />
    {query.isPending ? <div className="panel"><LoadState label="Loading published evaluation…" /></div>
      : query.isError ? <div className="panel"><ErrorState title="Evaluation unavailable" detail={query.error.message} retry={() => void query.refetch()} /></div>
      : <>
        <PrimaryBenchmark report={query.data} />
        <Comparisons report={query.data} />
        <details className="panel panel-details">
          <summary>Methodology and limitations</summary>
          <div className="inspect-body methodology">
            <p>Each protocol fits learned preprocessing and feature vocabulary on training sessions. Validation selects candidates and freezes their decision thresholds before test scoring. Chronological splitting excludes sessions that cross partition boundaries.</p>
            <p>Each test result is measured within its own protocol. Chronological and stratified populations share HDFS v1 sessions. The benchmark covers complete observed HDFS blocks.</p>
            <ul>{query.data.limitations.map((line) => <li key={line}>{line}</li>)}</ul>
            <p>Evaluation ID <code>{query.data.evaluation_id}</code></p>
          </div>
        </details>
      </>}
  </>
}
