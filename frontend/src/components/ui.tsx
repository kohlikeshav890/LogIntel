import { AlertCircle, ArrowUpRight, FileSearch, LoaderCircle, Plus } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import type { AnalysisStatus } from '../api/types'

export const missing = '—'
const integer = new Intl.NumberFormat()
const percentage = new Intl.NumberFormat(undefined, { style: 'percent', maximumFractionDigits: 2 })
const timestamp = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export const formatCount = (value: number | null | undefined) => value == null ? missing : integer.format(value)
export const formatPercent = (value: number | null | undefined) => value == null ? missing : percentage.format(value)
export function formatBytes(value: number | null) {
  if (value === null) return missing
  if (value < 1024) return `${formatCount(value)} B`
  if (value < 1024 ** 2) return `${Number((value / 1024).toFixed(1))} KiB`
  return `${Number((value / 1024 ** 2).toFixed(2))} MiB`
}

export function DateTime({ value }: { value: string | null }) {
  return value ? <time dateTime={value} title={value}>{timestamp.format(new Date(value))}</time> : missing
}

export function NewAnalysisLink() {
  return <Link className="button primary" to="/analyses/new"><Plus size={17} aria-hidden="true" /> New analysis</Link>
}

export function PageHeading({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="page-heading">
    <div><h1>{title}</h1><p>{description}</p></div>
    {action}
  </div>
}

export function Pill({ tone = 'neutral', children }: { tone?: 'neutral' | 'green' | 'amber' | 'red' | 'blue'; children: ReactNode }) {
  return <span className={`pill ${tone}`}><span className="status-dot" aria-hidden="true" />{children}</span>
}

export function Status({ status }: { status: AnalysisStatus }) {
  const tone = { completed: 'green', failed: 'red', running: 'blue' } as const
  return <Pill tone={tone[status]}>{status[0]?.toUpperCase()}{status.slice(1)}</Pill>
}

export function LoadState({ label }: { label: string }) {
  return <div className="state loading" role="status">
    <LoaderCircle className="spinner" size={19} aria-hidden="true" />
    <span>{label}</span>
  </div>
}

export function ErrorState({ title, detail, retry, children }: { title: string; detail?: string; retry?: () => void; children?: ReactNode }) {
  return <div className="state error" role="alert">
    <AlertCircle size={19} aria-hidden="true" />
    <div><h3>{title}</h3>{detail && <p>{detail}</p>}
      {(retry || children) && <div className="state-actions">
        {retry && <button className="button secondary" type="button" onClick={retry}>Try again</button>}{children}
      </div>}
    </div>
  </div>
}

export function EmptyAnalyses() {
  return <div className="state empty">
    <span className="icon-box"><FileSearch size={22} aria-hidden="true" /></span>
    <h3>No saved analyses</h3>
    <p>Upload an HDFS log to classify its block sessions and see record coverage.</p>
    <NewAnalysisLink />
  </div>
}

export function Metric({ label, value, detail, tone }: { label: string; value: string; detail?: string; tone?: 'green' | 'red' | 'amber' }) {
  return <div className="metric"><dt>{label}</dt><dd className={tone}>{value}</dd>{detail && <dd className="metric-detail">{detail}</dd>}</div>
}

export function OpenAnalysis({ id, filename }: { id: string; filename: string }) {
  return <Link className="icon-button open-link" to={`/analyses/${id}`} aria-label={`Open analysis ${filename}`} title="Open analysis">
    <ArrowUpRight size={17} aria-hidden="true" />
  </Link>
}
