import { act, fireEvent, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { CertifiedInvestigation, EvidenceCoreResponse, EvidenceFailure } from '../api/evidenceCoreTypes'
import { apiFailure, id, json, model } from './fixtures'
import { detail, evidence, session, templateId } from './investigationFixtures'
import { mount } from './render'

const block = session.session_id
const base = '/analyses/' + id
const path = base + '/sessions/' + block
const button = 'Generate EvidenceCore witness'
const witness = 'c'.repeat(64)
const work = { logical_bytes: 142, read_calls: 1, hash_bytes: 0, hash_calls: 0, proof_rows: 7, elapsed_ns: 30_000_000 }
const receipt = { generation: work, replay: work, combined_logical_bytes: 284, planning_ns: 360_000,
  end_to_end_ns: 60_000_000, fallback_reason: null }
const common = { analysis_id: id, session_id: block, trust: 'trusted-local', budget: 'standard', execution: receipt } as const

const verified: CertifiedInvestigation = {
  ...common, status: 'certified', witness_id: witness,
  binding: { source_sha256: detail.source_sha256, source_bytes: detail.source_bytes,
    bundle_id: model.bundle_id, feature_schema_id: model.feature_schema_id,
    numeric_profile: { evaluator: 'canonical-single-csr/1', runtime_id: 'a'.repeat(64), arithmetic: 'f32-transform/f64-scorer',
      rounding: 'nearest-even' } },
  prediction: { score: 0.9997726026663402, score_hex: '0x1.ffe231cfc7081p-1', threshold: 0.9978576646369541,
    threshold_hex: '0x1.fee733275b788p-1', label: 'anomalous', exact_parity: true },
  evidence: { mode: 'partial', eligible_records: 5, selected_records: 2, omitted_records: 3, selected_bytes: 140,
    references: [{ line: 7, offset: 100, length: 70, raw_sha256: 'b'.repeat(64), template_id: templateId, column: 2 }],
    references_truncated: false },
  proof: { logit_reference_hex: ['0x1.0000000000000p+3', '0x1.0000000000000p+4'], logit_method: 'exact-products-outward-f64',
    score_interval: [0.9997726026663402, 1], score_interval_hex: ['0x1.ffe231cfc7081p-1', '0x1.0000000000000p+0'],
    method: 'enumerated', completions: 6, independent_replay: 'verified' },
  contributions: {
    positive: [{ column: 2, count: 2, logit_delta: 12.2, template_id: templateId,
      component: 'dfs.FSDataset', description: 'Deleting block <BLOCK>' }],
    negative: [{ column: 58, count: 1, logit_delta: -4.2, template_id: 'd'.repeat(64),
      component: 'dfs.FSNamesystem', description: 'Invalid block <BLOCK>' }],
    unknown: { column: 84, count: 2, logit_delta: 0, template_id: null, component: null, description: null },
    intercept: 1.1, reconstructed_logit: 9.1, deployed_logit: 9.1, absolute_logit_difference: 0, exact_logit_parity: true,
  },
}

function service(outcome: EvidenceCoreResponse) {
  return (url: URL) => {
    if (url.pathname.endsWith('/evidencecore')) return json(outcome)
    if (url.pathname.endsWith('/sessions/' + block)) return json(detail)
  }
}

describe('EvidenceCore session panel', () => {
  it('starts only on submit, prevents duplicate requests, and presents independent replay and exact results', async () => {
    const seen: RequestInit[] = []
    let finish!: (response: Response) => void
    const waiting = new Promise<Response>((resolve) => { finish = resolve })
    const { user } = mount(path, (url, init) => {
      if (url.pathname.endsWith('/evidencecore')) {
        seen.push(init ?? {})
        return waiting
      }
      if (url.pathname.endsWith('/sessions/' + block)) return json(detail)
      if (url.pathname.endsWith('/logs')) {
        expect(url.searchParams.get('record_id')).toBe('7')
        return json(evidence)
      }
    })
    const action = await screen.findByRole('button', { name: button })
    await user.selectOptions(screen.getByLabelText('Integrity policy'), 'whole-source-hash')
    await user.selectOptions(screen.getByLabelText('Investigation budget'), 'budgeted')
    expect(seen).toHaveLength(0)
    fireEvent.click(action)
    fireEvent.click(action)
    expect(await screen.findByText('Investigating evidence and replaying any proof…')).toBeVisible()
    expect(action).toBeDisabled()
    expect(seen).toHaveLength(1)
    expect(seen[0]).toMatchObject({ method: 'POST', body: '{"trust":"whole-source-hash","budget":"budgeted"}' })
    const hashWork = { ...work, logical_bytes: 714, hash_bytes: 572, hash_calls: 1, read_calls: 2 }
    finish(json({ ...verified, trust: 'whole-source-hash', budget: 'budgeted',
      execution: { ...receipt, generation: hashWork, replay: hashWork, combined_logical_bytes: 1428 } }))
    expect(await screen.findByText('Verified on the local backend')).toBeVisible()
    const result = screen.getByRole('region', { name: 'Verified witness' })
    expect(within(result).getByText('Anomalous')).toBeVisible()
    expect(within(result).getByText('Partial witness')).toBeVisible()
    expect(within(result).getByText('2 of 5 eligible records selected')).toBeVisible()
    expect(within(result).getByText('0.9997726026663402')).toBeVisible()
    expect(within(result).getByText('0.9978576646369541')).toBeVisible()
    const proof = screen.getByRole('region', { name: 'Numerical proof' })
    expect(within(proof).getByText('Verified maximum score')).toBeVisible()
    expect(within(proof).getByText('0.9997726026663402')).toBeVisible()
    const costs = screen.getByRole('region', { name: 'Retrieval accounting' })
    expect(within(costs).getAllByText('572 bytes / 1 call')).toHaveLength(2)
    expect(within(costs).getByText('1,428 bytes')).toBeVisible()
    expect(screen.queryByText(/speedup|% faster/i)).toBeNull()
    const contributions = screen.getByRole('region', { name: 'Signed model contributions' })
    expect(within(contributions).getByText('Deleting block <BLOCK>')).toBeVisible()
    expect(within(contributions).getByText('Invalid block <BLOCK>')).toBeVisible()
    expect(within(contributions).getByText('Unknown-template column')).toBeVisible()
    await user.click(screen.getByText('Witness and source provenance'))
    expect(within(result).getByText(witness)).toBeVisible()
    const selected = screen.getByRole('link', { name: 'Line 7' })
    expect(selected).toHaveAttribute('href', base + '/logs?session_id=' + block + '&record_id=7')
    await user.click(selected)
    expect(await screen.findByRole('article', { name: 'Physical line 7' })).toBeVisible()
  })

  it('shows a normal index-only witness explicitly with zero records', async () => {
    const { user } = mount(path, service({ ...verified,
      prediction: { ...verified.prediction, label: 'normal', score: 0.05 },
      evidence: { ...verified.evidence, mode: 'index_only', selected_records: 0, omitted_records: 5, selected_bytes: 0,
        references: [] },
    }))
    await user.click(await screen.findByRole('button', { name: button }))
    const result = await screen.findByRole('region', { name: 'Verified witness' })
    expect(within(result).getByText('Normal', { exact: true })).toBeVisible()
    expect(within(result).getByText('Index only')).toBeVisible()
    expect(within(result).getByText(/Zero raw evidence records were selected/)).toBeVisible()
    expect(screen.queryByRole('heading', { name: 'Selected records' })).toBeNull()
  })

  it('presents full fallback and real totals when reference display is truncated', async () => {
    const { user } = mount(path, service({ ...verified,
      execution: { ...receipt, fallback_reason: 'The session exceeded the adaptive planning posting limit.' },
      evidence: { ...verified.evidence, mode: 'full', eligible_records: 100, selected_records: 100, omitted_records: 0,
        references_truncated: true },
      proof: { ...verified.proof, method: 'singleton', completions: 1, score_interval: [1, 1] },
    }))
    await user.click(await screen.findByRole('button', { name: button }))
    expect(await screen.findByText(/All eligible records were retrieved/)).toBeVisible()
    expect(screen.getByText(/Full fallback attempted/)).toBeVisible()
    expect(screen.getByText(/Showing the first 1 of 100 selected records/)).toBeVisible()
    expect(screen.getByText('Full singleton')).toBeVisible()
  })

  it.each([
    ['budget_exhausted', 'Budget exhausted'], ['integrity_failure', 'Evidence integrity check failed'],
  ] as const)('renders %s with no certificate or score interval', async (status: EvidenceFailure, heading) => {
    const { user } = mount(path, service({ ...common, status, message: 'Investigation stopped.',
      execution: { ...receipt, replay: null } }))
    await user.click(await screen.findByRole('button', { name: button }))
    expect(await screen.findByRole('heading', { name: heading })).toBeVisible()
    expect(screen.getByText('Not run')).toBeVisible()
    expect(screen.queryByRole('region', { name: 'Numerical proof' })).toBeNull()
    expect(screen.queryByText('Certified', { exact: true })).toBeNull()
  })

  it('keeps a delayed witness scoped to the original session and never retries a failed POST', async () => {
    const other = 'blk_808'
    let finish!: (response: Response) => void
    const delayed = new Promise<Response>((resolve) => { finish = resolve })
    let calls = 0
    const { router, user } = mount(path, (url) => {
      if (url.pathname.endsWith('/evidencecore')) {
        calls += 1
        return calls === 1 ? delayed : apiFailure('evidencecore_busy', 429)
      }
      if (url.pathname.endsWith('/sessions/' + block)) return json(detail)
      if (url.pathname.endsWith('/sessions/' + other)) return json({ ...detail, session_id: other, label: 'normal' })
    })
    await user.click(await screen.findByRole('button', { name: button }))
    expect(await screen.findByText('Investigating evidence and replaying any proof…')).toBeVisible()
    await router.navigate(base + '/sessions/' + other)
    expect(await screen.findByRole('heading', { name: other })).toBeVisible()
    await act(async () => { finish(json(verified)) })
    expect(screen.queryByText('Certified', { exact: true })).toBeNull()
    await user.click(await screen.findByRole('button', { name: button }))
    expect(await screen.findByRole('heading', { name: 'Investigation request failed' })).toBeVisible()
    expect(calls).toBe(2)
  })
})
