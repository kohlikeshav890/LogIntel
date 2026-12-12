import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '../api/queries'
import { routes } from '../app/router'
import { accepted, apiFailure, completed, health, id, json, model } from './fixtures'

function mount(path: string, custom?: (url: URL, init?: RequestInit) => Response | Promise<Response> | undefined) {
  const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = new URL(String(input))
    const override = custom?.(url, init)
    if (override) return override
    if (url.pathname.endsWith('/health')) return json(health)
    if (url.pathname.endsWith('/model')) return json(model)
    if (url.pathname.endsWith(`/analyses/${id}`)) return json(completed)
    if (url.pathname.endsWith('/analyses')) return json({ items: [], next_cursor: null })
    throw new Error(`Unhandled test request ${url.pathname}`)
  })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const client = createQueryClient()
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>)
  return { fetchMock, router, user: userEvent.setup() }
}

function metric(label: string, value: string) {
  const group = screen.getByText(label, { selector: 'dt' }).parentElement!
  expect(within(group).getByText(value)).toBeVisible()
}

describe('readiness and saved analyses', () => {
  it('shows ready status, verified detector, and a held-out benchmark', async () => {
    mount('/')
    expect(await screen.findByText('API online')).toBeVisible()
    expect(await screen.findByText('Model ready')).toBeVisible()
    expect(await screen.findByText('Fixture detector')).toBeVisible()
    expect(screen.getByText('chronological_v1')).toBeVisible()
    expect(screen.getByText('200 labeled block sessions')).toBeVisible()
  })

  it('distinguishes a reachable backend with no model', async () => {
    mount('/analyses/new', (url) => url.pathname.endsWith('/health') ? apiFailure('model_unavailable', 503) : undefined)
    expect(await screen.findByText('API reachable')).toBeVisible()
    expect(screen.getByText('Model unavailable')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Start analysis' })).toBeDisabled()
  })

  it('reports backend and history availability when the connection fails', async () => {
    mount('/analyses', () => Promise.reject(new TypeError('network down')))
    expect(await screen.findByText('API offline')).toBeVisible()
    expect(await screen.findByText('Analysis history unavailable')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeVisible()
  })

  it('provides an empty history and a route to upload', async () => {
    mount('/analyses')
    expect(await screen.findByText('No saved analyses')).toBeVisible()
    expect(screen.getAllByRole('link', { name: 'New analysis' })[0]).toHaveAttribute('href', '/analyses/new')
  })

  it('renders persistent counts and follows the returned cursor', async () => {
    const newer = completed
    const older = { ...completed, analysis_id: 'c'.repeat(32), display_filename: 'older.log', status: 'failed', diagnostics: null, source_bytes: null }
    const { fetchMock, user } = mount('/analyses', (url) => url.pathname.endsWith('/analyses')
      ? json(url.searchParams.get('cursor') === '47' ? { items: [older], next_cursor: null } : { items: [newer], next_cursor: 47 }) : undefined)
    const row = await screen.findByRole('row', { name: /fixture.log/ })
    expect(within(row).getByText('180 B')).toBeVisible()
    for (const result of ['5', '4', '1', '2']) expect(within(row).getByText(result)).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Load more' }))
    expect(await screen.findByRole('link', { name: 'older.log' })).toBeVisible()
    expect(screen.getByRole('link', { name: 'fixture.log' })).toBeVisible()
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith('cursor=47'))).toBe(true)
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument()
  })
})

describe('upload', () => {
  it('selects and removes a file and rejects archives and oversized input', async () => {
    const { user } = mount('/analyses/new')
    const fileInput = screen.getByLabelText('HDFS log file')
    const start = screen.getByRole('button', { name: 'Start analysis' })
    await screen.findByText('Model ready')
    await user.upload(fileInput, new File(['abc'], 'trace.zip'))
    expect(await screen.findByText(/Extract the archive/)).toBeVisible()
    const oversized = new File(['abc'], 'big.log')
    Object.defineProperty(oversized, 'size', { value: 26 * 1024 ** 2 })
    await user.upload(fileInput, oversized)
    expect(await screen.findByText(/exceeds the 25 MiB/)).toBeVisible()
    expect(start).toBeDisabled()
    await user.upload(fileInput, new File(['abc'], 'trace.log'))
    expect(screen.getByText('trace.log')).toBeVisible()
    expect(screen.getByText('3 B')).toBeVisible()
    expect(start).toBeEnabled()
    await user.click(screen.getByRole('button', { name: 'Remove selected file' }))
    expect(start).toBeDisabled()
  })

  it('locks the in-flight upload and navigates on the real acknowledgement shape', { timeout: 20_000 }, async () => {
    let acknowledge!: (response: Response) => void
    const hold = new Promise<Response>((resolve) => { acknowledge = resolve })
    const { fetchMock, router, user } = mount('/analyses/new', (_, init) => init?.method === 'POST' ? hold : undefined)
    await screen.findByText('Model ready')
    await user.upload(screen.getByLabelText('HDFS log file'), new File(['abc'], 'trace.log'))
    const start = screen.getByRole('button', { name: 'Start analysis' })
    const form = start.closest('form')!
    fireEvent.submit(form)
    fireEvent.submit(form)
    expect(await screen.findByText('Analysis request in progress')).toBeVisible()
    expect(start).toBeDisabled()
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1)
    acknowledge(json(accepted, 202))
    await waitFor(() => expect(router.state.location.pathname).toBe(`/analyses/${id}`))
    expect(await screen.findByRole('heading', { name: completed.display_filename })).toBeVisible()
  })

  it('allows a manual retry after an ambiguous failure and offers history', async () => {
    const { fetchMock, user } = mount('/analyses/new', (_, init) => init?.method === 'POST' ? Promise.reject(new TypeError('network')) : undefined)
    await screen.findByText('Model ready')
    await user.upload(screen.getByLabelText('HDFS log file'), new File(['abc'], 'trace.log'))
    const start = screen.getByRole('button', { name: 'Start analysis' })
    await user.click(start)
    expect(await screen.findByRole('link', { name: 'Check analysis history before retrying' })).toHaveAttribute('href', '/analyses')
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1)
    expect(start).toBeEnabled()
    await user.click(start)
    await waitFor(() => expect(fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(2))
  })

  it('accepts one dropped file and reports the backend’s format validation', async () => {
    const { user } = mount('/analyses/new', (_, init) => init?.method === 'POST' ? apiFailure('unsupported_log', 415) : undefined)
    await screen.findByText('Model ready')
    const dropzone = screen.getByText('Drag and drop your log here').parentElement!
    const file = new File(['abc'], 'wrong-format.log')
    fireEvent.drop(dropzone, { dataTransfer: { files: [file, file] } })
    expect(screen.getByText('Select exactly one HDFS log file.')).toBeVisible()
    fireEvent.drop(dropzone, { dataTransfer: { files: [file] } })
    await user.click(screen.getByRole('button', { name: 'Start analysis' }))
    expect(await screen.findByText('Choose an uncompressed HDFS text log with supported records.')).toBeVisible()
  })
})

describe('analysis summary', () => {
  it('shows scored and unscorable counts, coverage and no uploaded-log accuracy', async () => {
    mount(`/analyses/${id}`)
    expect(await screen.findByRole('heading', { name: 'fixture.log' })).toBeVisible()
    metric('Scored sessions', '5')
    metric('Unscorable sessions', '2')
    metric('Unknown-template events', '3')
    expect(screen.getByText('20% of scored sessions')).toBeVisible()
    expect(screen.getByText('10 physical records · Each record counted once')).toBeVisible()
    expect(screen.getByText('Session completeness is uncertain.')).toBeVisible()
    expect(screen.getByText(String(model.threshold))).toBeVisible()
    expect(screen.queryByText(/^(Accuracy|Precision|Recall|F1)$/i)).not.toBeInTheDocument()
  })

  it('shows unknown timestamps and size in a failed nullable result', async () => {
    mount(`/analyses/${id}`, (url) => url.pathname.endsWith(id) ? json({ ...completed, status: 'failed', diagnostics: null,
      source_bytes: null, completed_at: null, processing_seconds: null, failure_code: 'internal_failure' }) : undefined)
    expect(await screen.findByText('Analysis failed')).toBeVisible()
    metric('Source size', '—')
    metric('Completed', '—')
    expect(screen.queryByText('Session classification')).not.toBeInTheDocument()
  })

  it('shows no observed blocks and a missing anomaly proportion when no block can be scored', async () => {
    mount(`/analyses/${id}`, (url) => url.pathname.endsWith(id) ? json({ ...completed, diagnostics: {
      ...completed.diagnostics, physical_lines: 1, parsed_records: 1, parse_failures: 0, failure_categories: {},
      no_block_records: 1, multi_block_records: 0, eligible_events: 0, evidence_associations: 0,
      observed_sessions: 0, scorable_sessions: 0, unscorable_sessions: 0, predicted_normal: 0, predicted_anomalous: 0,
      unknown_template_events: 0, sessions_with_unknown_templates: 0, anomaly_proportion: null,
    } }) : undefined)
    expect(await screen.findByText('No block sessions observed.')).toBeVisible()
    expect(screen.getByText('No scored sessions')).toBeVisible()
  })

  it('rejects malformed identifiers and gives a route back for missing analyses', async () => {
    const { fetchMock } = mount('/analyses/invalid')
    expect(await screen.findByText('Invalid analysis ID')).toBeVisible()
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith('/analyses/invalid'))).toBe(false)
  })

  it('shows a missing-analysis message for a valid unknown ID', async () => {
    mount(`/analyses/${id}`, (url) => url.pathname.endsWith(id) ? apiFailure('analysis_not_found', 404) : undefined)
    expect(await screen.findByRole('heading', { name: 'Analysis not found' })).toBeVisible()
    expect(screen.getByRole('link', { name: 'Analysis history' })).toHaveAttribute('href', '/analyses')
  })
})
