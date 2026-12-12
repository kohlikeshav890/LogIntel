import { ChevronLeft, ChevronRight, Copy } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import type { Label } from '../api/investigationTypes'
import { formatCount, missing, Pill } from './ui'

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt>{label}</dt><dd>{children}</dd></div>
}

export function CopyButton({ label, value }: { label: string; value: string }) {
  const [status, setStatus] = useState('')
  return <span className="copy-control">
    <button className="icon-button" type="button" aria-label={`Copy ${label}`} title={`Copy ${label}`} onClick={async () => {
      try {
        await navigator.clipboard.writeText(value)
        setStatus('Copied')
      } catch {
        setStatus('Clipboard unavailable')
      }
    }}><Copy size={14} aria-hidden="true" /></button>
    <span className={status ? 'copy-feedback' : 'sr-only'} role="status">{status}</span>
  </span>
}

export function ExactValue({ label, value }: { label: string; value: string | number | null }) {
  if (value === null) return missing
  const text = String(value)
  return <span className="exact-value"><code>{text}</code><CopyButton key={text} label={label} value={text} /></span>
}

export function PredictionPill({ label }: { label: Label | null }) {
  if (!label) return <Pill tone="amber">Unscorable</Pill>
  return <Pill tone={label === 'anomalous' ? 'red' : 'green'}>{label === 'anomalous' ? 'Anomalous' : 'Normal'}</Pill>
}

// HDFS source timestamps use their original wall time. Catalog timestamps use the local timezone formatter.
export function ObservedTime({ value }: { value: string | null }) {
  return value ? <time dateTime={value}>{value.replace('T', ' ')}</time> : missing
}

export function CursorControls({ count, unit, next, cursorKey = 'cursor' }: {
  count: number; unit: string; next: string | null; cursorKey?: string
}) {
  const [params, setParams] = useSearchParams()
  const move = (cursor: string | null) => {
    const updated = new URLSearchParams(params)
    if (cursor) updated.set(cursorKey, cursor)
    else updated.delete(cursorKey)
    setParams(updated, { preventScrollReset: true })
  }
  return <div className="table-footer">
    <span role="status">{formatCount(count)} {count === 1 ? unit : `${unit}s`} on this page</span>
    <div className="action-row">
      {params.has(cursorKey) && <button className="button secondary" type="button" onClick={() => move(null)}><ChevronLeft size={15} aria-hidden="true" /> First page</button>}
      {next !== null && <button className="button secondary" type="button" onClick={() => move(next)}>Next page <ChevronRight size={15} aria-hidden="true" /></button>}
    </div>
  </div>
}

export function useResetPage(cursorKey = 'cursor') {
  const [params, setParams] = useSearchParams()
  return () => {
    const updated = new URLSearchParams(params)
    updated.delete(cursorKey)
    setParams(updated, { replace: true })
  }
}

interface FilterField {
  name: string
  label: string
  choices?: [string, string][]
  placeholder?: string
  pattern?: string
  maxLength?: number
}

export function FilterForm({ fields }: { fields: FilterField[] }) {
  const [params, setParams] = useSearchParams()
  const filters = new URLSearchParams()
  for (const field of fields) {
    const value = params.get(field.name)
    if (value) filters.set(field.name, value)
  }
  return <form className="filter-form" key={filters.toString()} onSubmit={(event) => {
    event.preventDefault()
    const next = new URLSearchParams()
    for (const [key, value] of new FormData(event.currentTarget)) {
      if (typeof value === 'string' && value.trim()) next.set(key, value.trim())
    }
    setParams(next, { preventScrollReset: true })
  }}>
    {fields.map(({ name, label, choices, placeholder, pattern, maxLength }) => <label key={name} className="form-label">
      <span>{label}</span>
      {choices ? <select name={name} defaultValue={filters.get(name) ?? choices[0]?.[0]}>
        {choices.map(([value, text]) => <option value={value} key={value}>{text}</option>)}
      </select> : <input name={name} className="mono" defaultValue={filters.get(name) ?? ''} autoComplete="off"
        placeholder={placeholder} pattern={pattern} maxLength={maxLength} spellCheck={false} />}
    </label>)}
    <div className="action-row"><button className="button primary" type="submit">Apply filters</button>
      <button className="button secondary" type="reset" onClick={() => setParams({})}>Clear</button></div>
  </form>
}
