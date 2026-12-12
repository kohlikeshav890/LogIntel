import { useIsMutating, useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, FileText, Info, LoaderCircle, Play, UploadCloud, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '../api/client'
import { analysesKey } from '../api/queries'
import { useReadiness } from '../app/Shell'
import { ErrorState, formatBytes, formatCount, PageHeading } from '../components/ui'

const defaultMax = 25 * 1024 ** 2
const configuredMax = Number(import.meta.env.VITE_MAX_UPLOAD_BYTES)
const maxBytes = configuredMax > 0 && Number.isSafeInteger(configuredMax) ? configuredMax : defaultMax
const limit = `${formatBytes(maxBytes)} (${formatCount(maxBytes)} bytes)`
const uploadKey = ['upload-analysis'] as const

function validateFiles(files: FileList | null): string | File {
  const file = files?.[0]
  if (!file || files?.length !== 1) return 'Select exactly one HDFS log file.'
  if (file.size === 0) return 'The file is empty. Select a log with at least one record.'
  if (file.size > maxBytes) return `The file exceeds the ${limit} limit.`
  if (/\.(zip|gz|gzip|rar|7z|tar|bz2|xz|zst|tgz)$/i.test(file.name)) return 'Extract the archive and select the uncompressed HDFS text log.'
  return file
}

export function Upload() {
  const [file, setFile] = useState<File | null>(null)
  const [validation, setValidation] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const lock = useRef(false)
  const health = useReadiness()
  const client = useQueryClient()
  const navigate = useNavigate()
  const upload = useMutation({
    mutationKey: uploadKey,
    mutationFn: api.upload,
    retry: false,
    networkMode: 'always',
    onSettled: () => {
      lock.current = false
      void client.invalidateQueries({ queryKey: analysesKey })
    },
  })
  const pending = useIsMutating({ mutationKey: uploadKey }) > 0

  function select(files: FileList | null) {
    if (pending) return
    const result = validateFiles(files)
    setFile(typeof result === 'string' ? null : result)
    setValidation(typeof result === 'string' ? result : null)
    upload.reset()
  }

  return <>
    <Link to="/analyses" className="text-link back-link"><ArrowLeft size={16} aria-hidden="true" /> Analysis history</Link>
    <PageHeading title="New analysis" description="Upload one HDFS text log to analyze its block sessions." />
    <div className="upload-grid">
      <form className="panel" onSubmit={(event) => {
        event.preventDefault()
        if (lock.current || pending || !file || health.model !== 'ready') return
        lock.current = true
        upload.mutate(file, { onSuccess: ({ analysis_id }) => { void navigate(`/analyses/${analysis_id}`) } })
      }}>
        <div className="panel-heading"><span className="icon-box"><FileText size={19} aria-hidden="true" /></span><div><h2>Source file</h2><p>One uncompressed HDFS text log</p></div></div>
        <div className="upload-body">
          <input ref={input} id="log-file" type="file" aria-label="HDFS log file" hidden disabled={pending} onChange={(event) => {
            if (event.currentTarget.files?.length) select(event.currentTarget.files)
            event.currentTarget.value = ''
          }} />
          <div className={`dropzone${dragging ? ' dragging' : ''}`} onDragOver={(event) => {
            event.preventDefault()
            event.dataTransfer.dropEffect = pending ? 'none' : 'copy'
            if (!pending) setDragging(true)
          }} onDragLeave={(event) => {
            if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) setDragging(false)
          }} onDrop={(event) => {
            event.preventDefault()
            setDragging(false)
            select(event.dataTransfer.files)
          }}>
            <span className="icon-box drop-icon"><UploadCloud size={25} aria-hidden="true" /></span>
            <strong>Drag and drop your log here</strong><p>Maximum file size {limit}</p>
            <button className="button secondary" type="button" disabled={pending} onClick={() => input.current?.click()}>{file ? 'Replace file' : 'Choose file'}</button>
          </div>
          {file && <div className="selected-file"><FileText size={20} aria-hidden="true" /><div><strong>{file.name}</strong><small title={`${formatCount(file.size)} bytes`}>{formatBytes(file.size)}</small></div><button className="icon-button" type="button" aria-label="Remove selected file" disabled={pending} onClick={() => { setFile(null); upload.reset() }}><X size={19} aria-hidden="true" /></button></div>}
          {validation && <ErrorState title="Select a supported file" detail={validation} />}
          {upload.isError && <ErrorState title="Upload did not complete" detail={upload.error.message}>
            <Link className="text-link" to="/analyses">Check analysis history before retrying</Link>
          </ErrorState>}
          {health.isError && <ErrorState title="Analysis is unavailable" detail={health.error.message} retry={() => { void health.refetch() }} />}
          {pending && <div className="upload-pending" role="status"><LoaderCircle className="spinner" size={20} aria-hidden="true" /><div><strong>Analysis request in progress</strong><p>The local request stays open until processing completes.</p></div></div>}
        </div>
        <div className="form-footer"><Link className="text-link" to="/analyses">Back to history</Link><button className="button primary" type="submit" disabled={!file || pending || health.model !== 'ready'}>
          <Play size={15} aria-hidden="true" /> Start analysis
        </button></div>
      </form>
      <aside className="panel upload-notes" aria-labelledby="upload-notes-title">
        <div className="panel-heading"><span className="icon-box"><Info size={18} aria-hidden="true" /></span><div><h2 id="upload-notes-title">Input guidance</h2></div></div>
        <div className="notes-body"><h3>HDFS log format</h3><p>Use raw HDFS logs with six-digit date and time fields, a severity and component, and block identifiers in the event message.</p>
          <h3>Session coverage</h3><p>Include as much of each block’s activity as possible. Partial logs can omit events needed to represent a complete block session.</p>
          <h3>Saved results</h3><p>Completed analyses are stored locally and can be reopened from analysis history.</p>
        </div>
      </aside>
    </div>
  </>
}
