import { useIsMutating, useMutation } from '@tanstack/react-query'
import { Boxes } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { api, ApiError, matchesCertificate } from '../../api/client'
import type { CertifiedInvestigation, Contribution, EvidenceBudget, EvidenceCoreOptions, EvidenceCoreResponse,
  EvidenceFailure, EvidenceTrust, SignedContributions, WorkReceipt } from '../../api/evidenceCoreTypes'
import type { SessionDetail } from '../../api/investigationTypes'
import { ExactValue, Field, PredictionPill } from '../../components/Inspection'
import { ErrorState, formatCount, LoadState, Pill } from '../../components/ui'
import { evidencePath } from './shared'

const mutationKey = ['evidencecore']
const trustLabel: Record<EvidenceTrust, string> = { 'trusted-local': 'Trusted local', 'whole-source-hash': 'Whole-source hash' }
const modes = { index_only: 'Index only', partial: 'Partial witness', full: 'Full evidence' }
const failures: Record<EvidenceFailure, string> = {
  integrity_failure: 'Evidence integrity check failed', unsupported_input: 'Unsupported analysis or runtime',
  unscorable: 'Unscorable session', budget_exhausted: 'Budget exhausted',
  numerical_ambiguity: 'Numerical proof unresolved', insufficient_evidence: 'Insufficient evidence',
}

const bytes = (value: number) => formatCount(value) + ' bytes'
const milliseconds = (ns: number) => (ns / 1_000_000).toLocaleString(undefined, { maximumFractionDigits: 3 }) + ' ms'

function ReceiptRow({ label, work }: { label: string; work: WorkReceipt | null }) {
  return <tr><th scope="row">{label}</th>{work ? <>
    <td>{bytes(work.logical_bytes)}</td><td>{formatCount(work.read_calls)}</td>
    <td>{bytes(work.hash_bytes)} / {formatCount(work.hash_calls)} {work.hash_calls === 1 ? 'call' : 'calls'}</td>
    <td>{formatCount(work.proof_rows)}</td><td>{milliseconds(work.elapsed_ns)}</td>
  </> : <td colSpan={5}>Not run</td>}</tr>
}

function Receipt({ result }: { result: EvidenceCoreResponse }) {
  const receipt = result.execution
  if (!receipt.generation && !receipt.replay) return null
  return <section className="ec-section" aria-label="Retrieval accounting">
    <h3>Retrieval accounting</h3>
    <div className="table-scroll ec-cost-table" role="region" tabIndex={0} aria-label="Measured retrieval costs">
      <table><thead><tr><th scope="col">Phase</th><th scope="col">Logical source bytes</th><th scope="col">Read calls</th>
        <th scope="col">Hashing included</th><th scope="col">Score rows</th><th scope="col">Elapsed</th></tr></thead>
        <tbody><ReceiptRow label="Generation" work={receipt.generation} />
          <ReceiptRow label="Independent replay" work={receipt.replay} /></tbody></table>
    </div>
    <dl className="inspect-grid">
      {receipt.combined_logical_bytes !== null && <Field label="Combined logical bytes">{bytes(receipt.combined_logical_bytes)}</Field>}
      {receipt.planning_ns !== null && <Field label="Planning time">{milliseconds(receipt.planning_ns)}</Field>}
      {receipt.end_to_end_ns !== null && <Field label="Total investigation time">{milliseconds(receipt.end_to_end_ns)}</Field>}
    </dl>
    {receipt.fallback_reason && <p><strong>Full fallback attempted.</strong> {receipt.fallback_reason}</p>}
    <p>Source read calls are measured at the application file interface. Score rows include full-score parity checks.</p>
  </section>
}

function Terms({ title, terms, magnitude, tone }: {
  title: string; terms: Contribution[]; magnitude: number; tone: 'positive' | 'negative'
}) {
  return <div><h4>{title}</h4>
    {terms.length ? <ul className="frequency-list ec-terms" aria-label={title}>{terms.map((term) =>
      <li key={term.column}>
        <div><span className="ec-template">{term.description || term.component || 'Template column ' + term.column}</span>
          <strong className="mono">{term.logit_delta > 0 ? '+' : ''}{term.logit_delta.toPrecision(6)}</strong></div>
        <span className={'bar-track ec-' + tone} aria-hidden="true">
          <span style={{ width: Math.abs(term.logit_delta) / magnitude * 100 + '%' }} /></span>
        <small>{formatCount(term.count)} {term.count === 1 ? 'event' : 'events'} · {term.component}</small>
      </li>)}</ul> : <p>No contributions in this direction.</p>}
  </div>
}

function Attribution({ values }: { values: SignedContributions }) {
  const magnitude = Math.max(1, ...[...values.positive, ...values.negative].map((term) => Math.abs(term.logit_delta)))
  return <section className="ec-section" aria-label="Signed model contributions">
    <h3>Signed model contributions</h3>
    <p>Each contribution is the fitted coefficient times the transformed count for the original session.
      The chart shows up to six templates in each direction. These values explain model evidence for the prediction.</p>
    <div className="ec-term-grid">
      <Terms title="Positive · toward anomaly" terms={values.positive} magnitude={magnitude} tone="positive" />
      <Terms title="Negative · toward normal" terms={values.negative} magnitude={magnitude} tone="negative" />
    </div>
    <dl className="inspect-grid">
      <Field label="Unknown-template column"><code>{values.unknown.logit_delta}</code> · {formatCount(values.unknown.count)} events</Field>
      <Field label="Fitted intercept"><code>{values.intercept}</code></Field>
      <Field label="Reconstructed full logit"><code>{values.reconstructed_logit}</code></Field>
      <Field label="Deployed full logit"><code>{values.deployed_logit}</code></Field>
      <Field label="Absolute logit difference"><code>{values.absolute_logit_difference}</code></Field>
      <Field label="Exact real/deployed logit parity">{values.exact_logit_parity ? 'Equal' : 'Different'}</Field>
    </dl>
  </section>
}

function Witness({ result }: { result: CertifiedInvestigation }) {
  const { evidence, prediction, proof, binding } = result
  const selectedWidth = evidence.selected_records / evidence.eligible_records * 100
  return <>
    <section className="ec-section" aria-label="Verified witness">
      <div className="panel-between action-row">
        <h3>Witness result</h3><div className="action-row"><PredictionPill label={prediction.label} />
          <Pill tone="green">Certified</Pill><Pill>{modes[evidence.mode]}</Pill></div>
      </div>
      <dl className="inspect-grid">
        <Field label="Original score"><ExactValue label="original EvidenceCore score" value={prediction.score} /></Field>
        <Field label="Exact frozen threshold"><ExactValue label="EvidenceCore threshold" value={prediction.threshold} /></Field>
        <Field label="Original score and label">Exact parity</Field>
        <Field label="Independent replay">Verified on the local backend</Field>
        <Field label="Completions verified">{formatCount(proof.completions)}</Field>
        <Field label="Selected evidence bytes">{bytes(evidence.selected_bytes)}</Field>
      </dl>
      <div className="ec-selection">
        <strong>{formatCount(evidence.selected_records)} of {formatCount(evidence.eligible_records)} eligible records selected</strong>
        <span className="bar-track" aria-hidden="true"><span style={{ width: selectedWidth + '%' }} /></span>
        <p>{formatCount(evidence.omitted_records)} eligible records omitted from the witness.
          {evidence.mode === 'index_only' && ' Zero raw evidence records were selected.'}
          {evidence.mode === 'full' && ' All eligible records were retrieved.'}</p>
      </div>
      <details className="inline-details">
        <summary>Witness and source provenance</summary>
        <dl className="inspect-grid">
          <Field label="Witness ID"><ExactValue label="witness ID" value={result.witness_id} /></Field>
          <Field label="Model bundle"><ExactValue label="witness model bundle" value={binding.bundle_id} /></Field>
          <Field label="Feature schema"><ExactValue label="witness feature schema" value={binding.feature_schema_id} /></Field>
          <Field label="Source SHA-256"><ExactValue label="witness source SHA-256" value={binding.source_sha256} /></Field>
          <Field label="Source size">{bytes(binding.source_bytes)}</Field>
          <Field label="Numerical evaluator"><code>{binding.numeric_profile.evaluator}</code></Field>
          <Field label="Numerical runtime"><ExactValue label="numerical runtime ID" value={binding.numeric_profile.runtime_id} /></Field>
        </dl>
      </details>
    </section>
    <section className="ec-section" aria-label="Numerical proof">
      <h3>Numerical proof</h3>
      <dl className="inspect-grid">
        <Field label="Verified minimum score"><ExactValue label="verified minimum score" value={proof.score_interval[0]} /></Field>
        <Field label="Verified maximum score"><ExactValue label="verified maximum score" value={proof.score_interval[1]} /></Field>
        <Field label="Method">{proof.method === 'singleton' ? 'Full singleton' : 'Exhaustive enumeration'}</Field>
      </dl>
      <p>The frozen scorer evaluates every admitted completion. An anomalous witness requires every score to meet
        or exceed the threshold. A normal witness requires every score to stay below it.</p>
      <details className="inline-details">
        <summary>Exact encodings and real-model reference bounds</summary>
        <dl className="inspect-grid">
          <Field label="Stored score (hex)"><code>{prediction.score_hex}</code></Field>
          <Field label="Threshold (hex)"><code>{prediction.threshold_hex}</code></Field>
          <Field label="Verified interval (hex)"><code>{proof.score_interval_hex.join(' to ')}</code></Field>
          <Field label="Reference logit bounds (hex)"><code>{proof.logit_reference_hex.join(' to ')}</code></Field>
        </dl>
        <p>The real-model logit bounds guide planning. The deployed-score checks establish the proof.</p>
      </details>
    </section>
    {evidence.references.length > 0 && <section className="ec-section">
      <h3>Selected records</h3>
      <p>These links open decoded previews in the raw evidence explorer. The backend replay used the original bytes.
        Omitted records can still matter to an operational investigation.</p>
      {evidence.references_truncated && <p>Showing the first {formatCount(evidence.references.length)} of
        {' '}{formatCount(evidence.selected_records)} selected records in source order.</p>}
      <ul className="ec-records" aria-label="Selected record references">
        {evidence.references.map((record) => <li key={record.line}>
          <Link className="text-link" to={evidencePath(result.analysis_id, { session_id: result.session_id, record_id: record.line })}>
            Line {formatCount(record.line)}
          </Link><span>Offset {formatCount(record.offset)} · {bytes(record.length)}</span>
        </li>)}
      </ul>
    </section>}
    <Receipt result={result} />
    {result.contributions && <Attribution values={result.contributions} />}
  </>
}

export function EvidenceCorePanel({ session }: { session: SessionDetail }) {
  const [trust, setTrust] = useState<EvidenceTrust>('trusted-local')
  const [budget, setBudget] = useState<EvidenceBudget>('standard')
  const locking = useRef(false)
  const active = useIsMutating({ mutationKey })
  const investigation = useMutation({
    mutationKey, mutationFn: (options: EvidenceCoreOptions) => api.evidenceCore(session, options),
    retry: false, networkMode: 'always', onSettled: () => { locking.current = false },
  })
  const result = investigation.data
  const current = result && result.trust === trust && result.budget === budget
  const inconsistent = current && result.status === 'certified' && !matchesCertificate(result, session)
  const error = inconsistent ? new ApiError('invalid_evidencecore_response', 200) : investigation.error
  const invalid = error instanceof ApiError && error.code === 'invalid_evidencecore_response'
  return <section id="evidencecore" className="panel ec-panel" aria-labelledby="evidencecore-title">
    <div className="panel-heading">
      <span className="icon-box"><Boxes size={19} aria-hidden="true" /></span>
      <div><h2 id="evidencecore-title">EvidenceCore</h2>
        <p>Verify whether deleting unselected eligible occurrences from this upload could change the stored prediction.</p></div>
    </div>
    <div className="ec-body">
      <form className="ec-controls" onSubmit={(event) => {
        event.preventDefault()
        if (locking.current || active) return
        locking.current = true
        investigation.mutate({ trust, budget })
      }}>
        <label className="form-label"><span>Integrity policy</span>
          <select value={trust} disabled={investigation.isPending}
            onChange={(event) => {
              setTrust(event.target.value as EvidenceTrust)
              investigation.reset()
            }}>
            <option value="trusted-local">Trusted local</option>
            <option value="whole-source-hash">Whole-source hash</option>
          </select></label>
        <label className="form-label"><span>Investigation budget</span>
          <select value={budget} disabled={investigation.isPending}
            onChange={(event) => {
              setBudget(event.target.value as EvidenceBudget)
              investigation.reset()
            }}>
            <option value="standard">Standard research budget</option>
            <option value="budgeted">Budgeted · 8 KiB / 8 calls / 16 records</option>
          </select></label>
        <button className="button primary" type="submit" disabled={active > 0 || investigation.isPending}>
          Generate EvidenceCore witness
        </button>
      </form>
      {investigation.isPending ? <LoadState label="Investigating evidence and replaying any proof…" />
        : active > 0 && <p role="status">Another EvidenceCore investigation is running.</p>}
      {error && <ErrorState title={invalid ? 'Invalid EvidenceCore response' : 'Investigation request failed'} detail={error.message} />}
      {current && !inconsistent && <div className="ec-result" aria-live="polite">
        <p className="ec-config">{trustLabel[result.trust]} · {result.budget === 'budgeted' ? 'Budgeted' : 'Standard'} investigation</p>
        {result.status === 'certified' ? <Witness result={result} /> : <>
          <ErrorState title={failures[result.status]} detail={result.message} />
          <Receipt result={result} />
        </>}
      </div>}
      <details className="inline-details ec-limitations">
        <summary>Scope and integrity policies</summary>
        <ul>
          <li>The certificate assumes a complete and correct index of eligible records in this upload.</li>
          <li>Scores are uncalibrated. Ground truth, causal root cause, and events outside the upload fall outside the proof.</li>
          <li>Trusted local mode relies on controlled source storage. A change made before generation can escape
            detection if size, modification time and normalized event semantics are unchanged.</li>
          <li>Whole-source hash mode reads and hashes the upload during generation and replay.</li>
        </ul>
      </details>
    </div>
  </section>
}
