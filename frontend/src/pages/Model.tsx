import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { modelQuery } from '../api/queries'
import { ExactValue, Field } from '../components/Inspection'
import { ErrorState, formatCount, LoadState, PageHeading, Pill } from '../components/ui'

export default function Model() {
  const query = useQuery(modelQuery)
  const data = query.data
  return <>
    <PageHeading title="Model inspector" description="Active detector and frozen scoring contract"
      action={<Link className="button primary" to="/predict">Structured prediction</Link>} />
    {query.isPending ? <div className="panel"><LoadState label="Loading model metadata…" /></div>
      : query.isError ? <div className="panel"><ErrorState title="Model metadata unavailable" detail={query.error.message} retry={() => void query.refetch()} /></div>
      : data && <>
        <div className="summary-grid">
          <section className="panel"><div className="panel-heading panel-between"><div><h2>Deployed detector</h2><p><code>{data.model_name}</code></p></div><Pill tone="green">Verified</Pill></div>
            <dl className="inspect-grid inspect-body">
              <Field label="Model family">Logistic regression</Field>
              <Field label="Feature configuration">Set {data.feature_configuration}</Field>
              <Field label="Feature dimension">{formatCount(data.feature_dimension)}</Field>
              <Field label="Known vocabulary">{formatCount(data.known_vocabulary_size)} templates</Field>
              <Field label="Class mapping">Normal {data.class_mapping.Normal} · Anomaly {data.class_mapping.Anomaly}</Field>
              <Field label="Evaluation protocol"><code>{data.evaluation_protocol}</code></Field>
            </dl>
          </section>
          <section className="panel"><div className="panel-heading"><div><h2>Scoring contract</h2><p>Stored decision rule and interpretation</p></div></div>
            <dl className="inspect-grid inspect-body">
              <Field label="Score kind"><code>{data.score_kind}</code></Field>
              <Field label="Calibration">Uncalibrated</Field>
              <Field label="Score orientation">Higher is more anomalous</Field>
              <Field label="Decision rule">Anomalous when score ≥ threshold</Field>
              <Field label="Frozen threshold"><ExactValue label="frozen threshold" value={data.threshold} /></Field>
            </dl>
          </section>
        </div>
        <section className="panel"><div className="panel-heading"><div><h2>Artifact identities</h2><p>The active bundle serves predictions. Research candidates appear in <Link className="text-link" to="/evaluation">evaluation</Link>.</p></div></div>
          <dl className="inspect-grid inspect-body">
            <Field label="Bundle ID"><ExactValue label="bundle ID" value={data.bundle_id} /></Field>
            <Field label="Model version"><ExactValue label="model version" value={data.model_version} /></Field>
            <Field label="Feature schema ID"><ExactValue label="feature schema ID" value={data.feature_schema_id} /></Field>
            <Field label="Evaluation ID"><ExactValue label="evaluation ID" value={data.final_evaluation_id} /></Field>
            <Field label="Experiment ID"><ExactValue label="experiment ID" value={data.experiment_id} /></Field>
            <Field label="Frozen plan ID"><ExactValue label="frozen plan ID" value={data.plan_id} /></Field>
            <Field label="Feature schema version">{data.feature_schema_version}</Field>
            <Field label="Parser version"><code>{data.parser_version}</code></Field>
            <Field label="Normalization version"><code>{data.normalization_version}</code></Field>
          </dl>
        </section>
        <details className="panel panel-details"><summary>Model limitations</summary>
          <ul className="inspect-body methodology">{data.limitations.map((line) => <li key={line}>{line}</li>)}</ul>
        </details>
      </>}
  </>
}
