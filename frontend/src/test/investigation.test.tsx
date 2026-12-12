import { fireEvent, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { apiFailure, completed, id, json, model } from './fixtures'
import { detail, evaluation, evidence, prediction, score, session, templateId, unscorable, unsafePreview } from './investigationFixtures'
import { mount } from './render'

const base = `/analyses/${id}`

describe('session investigation', () => {
  it('picks a saved analysis and sends exact server filters, sort, and cursor without reordering ties', async () => {
    const seen: URL[] = []
    const { user } = mount('/investigate', (url) => {
      if (url.pathname === '/api/v1/analyses') return json({ items: [completed], next_cursor: null })
      if (!url.pathname.endsWith('/sessions')) return
      seen.push(url)
      if (url.searchParams.has('cursor')) return json({ items: [unscorable], next_cursor: null })
      if (url.searchParams.get('label') === 'anomalous') return json({ items: [session], next_cursor: null })
      return json({ items: [session, { ...session, session_id: 'blk_-3' }], next_cursor: 'session-next' })
    })
    await user.click(await screen.findByRole('link', { name: completed.display_filename }))
    const table = await screen.findByRole('region', { name: 'Block sessions table' }, { timeout: 5000 })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows.map((row) => within(row).getByRole('link').textContent)).toEqual(['blk_-20', 'blk_-3'])
    expect(within(rows[0]!).getByText(String(score))).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Next page' }))
    const row = await screen.findByRole('row', { name: /blk_99/ })
    expect(within(row).getByText('—')).toBeVisible()
    expect(seen.at(-1)?.searchParams.get('cursor')).toBe('session-next')
    await user.selectOptions(screen.getByLabelText('Prediction'), 'anomalous')
    await user.selectOptions(screen.getByLabelText('Sort by'), 'event_count')
    await user.selectOptions(screen.getByLabelText('Direction'), 'asc')
    await user.type(screen.getByLabelText('Exact block ID'), 'blk_-20')
    await user.click(screen.getByRole('button', { name: 'Apply filters' }))
    expect(await screen.findByRole('link', { name: 'blk_-20' })).toBeVisible()
    expect(Object.fromEntries(seen.at(-1)!.searchParams)).toEqual({ label: 'anomalous', session_id: 'blk_-20', sort: 'event_count', direction: 'asc' })
  })

  it('recovers from a stale cursor and distinguishes empty session lists', async () => {
    const { user } = mount(`${base}/sessions?cursor=stale`, (url) => url.pathname.endsWith('/sessions')
      ? url.searchParams.has('cursor') ? apiFailure('invalid_cursor', 422) : json({ items: [], next_cursor: null }) : undefined)
    await user.click(await screen.findByRole('button', { name: 'Return to first page' }))
    expect(await screen.findByText('No matching sessions')).toBeVisible()
  })

  it('opens stored detail, exact scores, unknown templates, and template-scoped evidence links', async () => {
    const { user } = mount(`${base}/sessions`, (url) => {
      if (url.pathname.endsWith('/sessions')) return json({ items: [session], next_cursor: null })
      if (url.pathname.endsWith(session.session_id)) return json(detail)
    })
    await user.click(await screen.findByRole('link', { name: session.session_id }))
    expect(await screen.findByRole('heading', { name: 'Session overview' })).toBeVisible()
    expect(screen.getByText(String(score))).toBeVisible()
    expect(screen.getByText(String(model.threshold))).toBeVisible()
    expect(screen.getByText('Unknown template', { exact: true })).toBeVisible()
    expect(screen.getByRole('list', { name: 'Template frequency chart' })).toHaveTextContent('Received <BLOCK>')
    expect(screen.getByRole('list', { name: 'Severity frequency chart' })).toHaveTextContent('INFO3')
    expect(screen.getByRole('link', { name: 'View records' })).toHaveAttribute('href', `${base}/logs?session_id=blk_-20&template_id=${templateId}`)
    expect(screen.getByRole('heading', { name: 'EvidenceCore' })).toBeVisible()
  })

  it('renders unscorable deep links and handles a missing session', async () => {
    const { router } = mount(`${base}/sessions/blk_99`, (url) => {
      if (url.pathname.endsWith('/blk_99')) return json({ ...detail, ...unscorable, templates: [], severity_counts: {} })
      if (url.pathname.endsWith('/blk_100')) return apiFailure('session_not_found', 404)
    })
    expect(await screen.findByText('No eligible events to chart.')).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Copy anomaly score' })).not.toBeInTheDocument()
    await router.navigate(`${base}/sessions/blk_100`)
    expect(await screen.findByText('This block is absent from the saved analysis.')).toBeVisible()
  })
})

describe('raw evidence', () => {
  it('uses URL filters and cursor results and displays truncated log text literally', async () => {
    const seen: URL[] = []
    const { user } = mount(`${base}/logs?session_id=blk_-20&template_id=${templateId}`, (url) => {
      if (!url.pathname.endsWith('/logs')) return
      seen.push(url)
      return json(evidence)
    })
    const record = await screen.findByRole('article', { name: 'Physical line 7' })
    expect(within(record).getByText(/Preview truncated/)).toBeVisible()
    expect(within(record).getByText(unsafePreview, { exact: true })).toBeVisible()
    expect(record.querySelector('img, script')).toBeNull()
    await user.selectOptions(screen.getByLabelText('Predictive eligibility'), 'false')
    await user.selectOptions(screen.getByLabelText('Exclusion reason'), 'record_too_long')
    await user.click(screen.getByRole('button', { name: 'Apply filters' }))
    expect(await screen.findByRole('article', { name: 'Physical line 7' })).toBeVisible()
    expect(Object.fromEntries(seen.at(-1)!.searchParams)).toEqual({
      session_id: 'blk_-20', template_id: templateId, eligible: 'false', exclusion_reason: 'record_too_long',
    })
    await user.click(screen.getByRole('button', { name: 'Next page' }))
    expect(await screen.findByRole('article', { name: 'Physical line 7' })).toBeVisible()
    expect(seen.at(-1)?.searchParams.get('cursor')).toBe('logs-next')
  })
})

describe('model and evaluation', () => {
  it('switches comparison protocols and keeps the primary confusion matrix', async () => {
    const { user } = mount('/evaluation', (url) => url.pathname.endsWith('/evaluation') ? json(evaluation) : undefined)
    const matrix = await screen.findByRole('table', { name: 'Confusion matrix' })
    expect(within(matrix).getByText(/19/)).toHaveTextContent('19 TP')
    expect(await screen.findByText('Primary chronological protocol')).toBeVisible()
    await user.selectOptions(screen.getByLabelText('Comparison protocol'), 'stratified_v1')
    expect(await screen.findByText('Secondary stratified research protocol')).toBeVisible()
    const table = screen.getByRole('region', { name: 'Candidate metrics table' })
    expect(within(table).getByRole('rowheader', { name: 'Random Forest · B' })).toBeVisible()
    expect(within(table).queryByText('Deployed')).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Pattern subgroup metrics' })).toHaveTextContent('Unseen')
    expect(matrix).toBeVisible()
  })

  it('retains primary metrics when bundle-only comparisons are unavailable', async () => {
    mount('/evaluation', (url) => url.pathname.endsWith('/evaluation')
      ? json({ ...evaluation, comparisons_status: 'unavailable', comparisons: null }) : undefined)
    expect(await screen.findByText(/Optional comparison artifacts are unavailable/)).toBeVisible()
    expect(screen.getByRole('table', { name: 'Confusion matrix' })).toBeVisible()
    expect(screen.queryByLabelText('Comparison protocol')).not.toBeInTheDocument()
  })

  it('shows verified model metadata with copy controls and precise threshold', async () => {
    mount('/model')
    expect(await screen.findByText(model.model_name)).toBeVisible()
    expect(screen.getByText(String(model.threshold))).toBeVisible()
    expect(screen.getByRole('button', { name: 'Copy evaluation ID' })).toBeVisible()
    expect(screen.getByText('Uncalibrated')).toBeVisible()
  })
})

describe('structured prediction', () => {
  it('posts the synthetic example only after submission and displays the exact returned decision', async () => {
    const { user, fetchMock } = mount('/predict', (_, init) => init?.method === 'POST' ? json(prediction) : undefined)
    const button = await screen.findByRole('button', { name: 'Submit prediction' })
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)
    await user.click(button)
    expect(await screen.findByText('Anomalous')).toBeVisible()
    expect(screen.getByText(String(score))).toBeVisible()
    expect(screen.getByText(String(model.threshold))).toBeVisible()
    const request = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST')?.[1]
    expect(new Headers(request?.headers).get('Content-Type')).toBe('application/json')
    expect(JSON.parse(String(request?.body))).toMatchObject({ schema_version: '1', complete: true, session_id: 'blk_123' })
  })

  it('validates malformed JSON locally and shows sanitized server-side field errors', async () => {
    const { user, fetchMock } = mount('/predict', (_, init) => init?.method === 'POST'
      ? json({ error: { code: 'invalid_request', message: 'Private details', details: [{ location: ['body', '1', 'events', 0, 'level'], code: 'missing' }] } }, 422) : undefined)
    const editor = await screen.findByLabelText('Session payload')
    fireEvent.change(editor, { target: { value: '{"broken"' } })
    const submit = screen.getByRole('button', { name: 'Submit prediction' })
    await user.click(submit)
    expect(screen.getByText('Enter valid JSON before submitting.')).toBeVisible()
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)
    await user.click(screen.getByRole('button', { name: 'Restore synthetic example' }))
    await user.click(submit)
    expect(await screen.findByText('body.1.events.0.level')).toBeVisible()
    expect(screen.queryByText('Private details')).not.toBeInTheDocument()
  })
})
