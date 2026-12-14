import { act, fireEvent, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { CertifiedInvestigation, EvidenceFailure } from '../api/evidenceCoreTypes'
import { apiFailure, completed, id, json, model } from './fixtures'
import { detail, evidence, session, templateId } from './investigationFixtures'
import { mount } from './render'

const block = session.session_id
const base = '/analyses/' + id
const path = base + '/sessions/' + block
const button = 'Generate EvidenceCore witness'
const witness = 'c'.repeat(64)
// Counts, spans and phase work follow the synthetic browser fixtures in tests/evidencecore_web_fixtures.py.
const work = { logical_bytes: 145, read_calls: 1, hash_bytes: 0, hash_calls: 0, proof_rows: 7, elapsed_ns: 30_000_000 }
const receipt = { generation: { ...work, proof_rows: 25 }, replay: work, combined_logical_bytes: 290, planning_ns: 360_000,
  end_to_end_ns: 61_000_000, fallback_reason: null }
const common = { analysis_id: id, session_id: block, trust: 'trusted-local', budget: 'standard', execution: receipt } as const
const threshold = 0.9978576646369541
const thresholdHex = '0x1.fee733275b788p-1'
const score = 0.9997726026663402
const scoreHex = '0x1.ffe231cfc7081p-1'
const stored = { ...detail, score, source_bytes: 773, eligible_event_count: 5, model: { ...detail.model, threshold } }
const record = { line: 1, offset: 0, length: 73, raw_sha256: 'b'.repeat(64), template_id: templateId, column: 2 }
const summary = { ...completed, source_bytes: stored.source_bytes, model: stored.model }

const verified: CertifiedInvestigation = {
  ...common, status: 'certified', witness_id: witness,
  binding: { source_sha256: stored.source_sha256, source_bytes: stored.source_bytes,
    bundle_id: model.bundle_id, feature_schema_id: model.feature_schema_id,
    numeric_profile: { evaluator: 'canonical-single-csr/2', runtime_id: 'a'.repeat(64), arithmetic: 'f32-transform/f64-scorer',
      rounding: 'nearest-even' } },
  prediction: { score, score_hex: scoreHex, threshold, threshold_hex: thresholdHex, label: 'anomalous', exact_parity: true },
  evidence: { mode: 'partial', eligible_records: 5, selected_records: 2, omitted_records: 3, selected_bytes: 145,
    references: [record, { ...record, line: 2, offset: 73, length: 72 }],
    references_truncated: false },
  proof: { logit_reference_hex: ['0x1.0000000000000p+3', '0x1.0000000000000p+4'], logit_method: 'exact-products-outward-f64',
    score_interval: [score, 0.9999988362196456], score_interval_hex: [scoreHex, '0x1.ffffd8f333efbp-1'],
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

const indexSession = { ...stored, label: 'normal' as const, score: 0.00008130013446705729,
  eligible_event_count: 3, source_bytes: 279 }
function indexOnly(trust: CertifiedInvestigation['trust']): CertifiedInvestigation {
  const strict = trust === 'whole-source-hash'
  const phase = { ...work, hash_bytes: strict ? 279 : 0, hash_calls: strict ? 1 : 0,
    logical_bytes: strict ? 279 : 0, read_calls: strict ? 1 : 0 }
  return { ...verified, trust,
    binding: { ...verified.binding, source_bytes: 279 },
    execution: { ...receipt, generation: phase, replay: phase, combined_logical_bytes: strict ? 558 : 0, planning_ns: 0 },
    prediction: { ...verified.prediction, label: 'normal', score: indexSession.score, score_hex: '0x1.54ff5acbec0abp-14' },
    evidence: { ...verified.evidence, mode: 'index_only', eligible_records: 3, selected_records: 0, omitted_records: 3,
      selected_bytes: 0, references: [] },
    proof: { ...verified.proof, score_interval: [indexSession.score, 0.7564329035899479],
      score_interval_hex: ['0x1.54ff5acbec0abp-14', '0x1.834b2c6d1304fp-1'],
      logit_reference_hex: ['-0x1.2d5a5ee8919d5p+3', '0x1.221acbe5090ebp+0'] }, contributions: null }
}

function service(outcome: unknown, sessionDetail = stored, lines = 10) {
  return (url: URL) => {
    if (url.pathname.endsWith(base)) return json({ ...summary, source_bytes: sessionDetail.source_bytes,
      diagnostics: { ...summary.diagnostics, physical_lines: lines, eligible_events: sessionDetail.eligible_event_count } })
    if (url.pathname.endsWith('/evidencecore')) return json(outcome)
    if (url.pathname.endsWith('/sessions/' + block)) return json(sessionDetail)
  }
}

describe('EvidenceCore session panel', () => {
  it('blocks a substituted analysis before any dependent request and supports manual recovery', async () => {
    let substitute = true
    const calls: string[] = []
    const { user } = mount(path, url => {
      if (url.pathname.endsWith(base) && substitute) return json({ ...summary, analysis_id: 'f'.repeat(32) })
      if (url.pathname.includes('/sessions/')) calls.push(url.pathname)
      return service(verified)(url)
    })
    expect(await screen.findByText('Saved analysis unavailable')).toBeVisible()
    expect(screen.queryByText(button)).toBeNull()
    expect(calls).toEqual([])
    substitute = false
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    await user.click(await screen.findByText(button))
    expect(await screen.findByText('Certified')).toBeVisible()
    expect(calls).toEqual(['/api/v1' + path, '/api/v1' + path + '/evidencecore'])
  })

  it.each([
    ['wrong analysis', { analysis_id: 'e'.repeat(32) }],
    ['wrong session', { session_id: 'blk_999' }],
    ['wrong source', { source_sha256: '1'.repeat(64) }],
    ['wrong model', { model: { ...stored.model, bundle_id: '2'.repeat(64) } }],
    ['wrong schema', { model: { ...stored.model, feature_schema_id: '3'.repeat(64) } }],
  ] as const)('rejects matching detail and certificate for the %s before POST', async (_, patch) => {
    const other = { ...stored, ...patch }
    const post = vi.fn(() => json({ ...verified, analysis_id: other.analysis_id, session_id: other.session_id,
      binding: { ...verified.binding, source_sha256: other.source_sha256, bundle_id: other.model.bundle_id,
        feature_schema_id: other.model.feature_schema_id } }))
    mount(path, url => {
      if (url.pathname.endsWith(base)) return json(summary)
      if (url.pathname.endsWith('/evidencecore')) return post()
      if (url.pathname.endsWith('/sessions/' + block)) return json(other)
    })
    expect(await screen.findByText('Session unavailable')).toBeVisible()
    expect(screen.getByText('Try again')).toBeEnabled()
    expect(screen.queryByText(button)).toBeNull()
    expect(screen.queryByText('Certified')).toBeNull()
    expect(post).not.toHaveBeenCalled()
  })

  it('clears a previous certificate on a zero-row replay, then permits manual retry', async () => {
    let posts = 0
    const { user } = mount(path.replace('blk_-20', 'blk_%2D20'), url => {
      if (url.pathname.endsWith('/evidencecore') && ++posts === 2) return json({ ...verified,
        execution: { ...receipt, replay: { ...work, proof_rows: 0 } } })
      return service(verified)(url)
    })
    const action = await screen.findByText(button)
    await user.click(action)
    expect(await screen.findByText('Certified')).toBeVisible()
    await user.click(action)
    expect(await screen.findByText('Invalid EvidenceCore response')).toBeVisible()
    expect(screen.queryByText('Verified on the local backend')).toBeNull()
    expect(screen.queryByText('Certified')).toBeNull()
    expect(screen.queryByText('Numerical proof')).toBeNull()
    expect(posts).toBe(2)
    await user.click(action)
    expect(await screen.findByText('Certified')).toBeVisible()
    await user.selectOptions(screen.getByLabelText('Integrity policy'), 'whole-source-hash')
    expect(screen.queryByText('Certified')).toBeNull()
    expect(posts).toBe(3)
  })

  it('accepts a normal partial with a guarded selection', async () => {
    const normal = { ...stored, label: 'normal' as const, score: 0.041013552029296206, eligible_event_count: 4 }
    const phase = { ...work, logical_bytes: 116 }
    const { user } = mount(path, service({ ...verified,
      execution: { ...receipt, generation: { ...phase, proof_rows: 21 }, replay: { ...phase, proof_rows: 9 },
        combined_logical_bytes: 232 },
      prediction: { ...verified.prediction, label: 'normal', score: normal.score, score_hex: '0x1.4ffba715136dbp-5' },
      evidence: { ...verified.evidence, eligible_records: 4, selected_records: 1, selected_bytes: 115,
        references: [{ ...record, line: 7, offset: 437, length: 115, column: 58 }] },
      proof: { ...verified.proof, completions: 8, score_interval: [indexSession.score, 0.8931450880260404],
        score_interval_hex: ['0x1.54ff5acbec0abp-14', '0x1.c94a501f4f4d1p-1'],
        logit_reference_hex: ['-0x1.2d5a5ee8919d5p+3', '0x1.0fc78b2c6a525p+1'] }, contributions: null,
    }, normal))
    await user.click(await screen.findByText(button))
    expect(await screen.findByText('1 of 4 eligible records selected')).toBeVisible()
    expect(screen.getByText('Certified')).toBeVisible()
  })

  it('rejects strict index-only replay with the mandatory scan removed', async () => {
    const strict = indexOnly('whole-source-hash')
    strict.execution.replay = indexOnly('trusted-local').execution.replay
    strict.execution.combined_logical_bytes = 279
    const { user } = mount(path, service(strict, indexSession, 3))
    await user.selectOptions(await screen.findByLabelText('Integrity policy'), strict.trust)
    await user.click(screen.getByText(button))
    expect(await screen.findByText('Invalid EvidenceCore response')).toBeVisible()
    expect(screen.queryByText('Certified')).toBeNull()
  })

  it('starts only on submit, prevents duplicate requests, and presents independent replay and exact results', async () => {
    const seen: RequestInit[] = []
    let finish!: (response: Response) => void
    const waiting = new Promise<Response>((resolve) => { finish = resolve })
    const { user } = mount(path, (url, init) => {
      if (url.pathname.endsWith(base)) return json(summary)
      if (url.pathname.endsWith('/evidencecore')) {
        seen.push(init ?? {})
        return waiting
      }
      if (url.pathname.endsWith('/sessions/' + block)) return json(stored)
      if (url.pathname.endsWith('/logs')) {
        expect(url.searchParams.get('record_id')).toBe('1')
        return json({ ...evidence, items: evidence.items.map(item => ({ ...item, record_id: 1, line_number: 1,
          byte_offset: 0, raw_length: 73 })) })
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
    const hashWork = { ...work, logical_bytes: 918, hash_bytes: 773, hash_calls: 1, read_calls: 2 }
    finish(json({ ...verified, trust: 'whole-source-hash', budget: 'budgeted',
      execution: { ...receipt, generation: { ...hashWork, proof_rows: 25 }, replay: hashWork, combined_logical_bytes: 1836 } }))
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
    expect(within(costs).getAllByText('773 bytes / 1 call')).toHaveLength(2)
    expect(within(costs).getByText('1,836 bytes')).toBeVisible()
    expect(screen.queryByText(/speedup|% faster/i)).toBeNull()
    const contributions = screen.getByRole('region', { name: 'Signed model contributions' })
    expect(within(contributions).getByText('Deleting block <BLOCK>')).toBeVisible()
    expect(within(contributions).getByText('Invalid block <BLOCK>')).toBeVisible()
    expect(within(contributions).getByText('Unknown-template column')).toBeVisible()
    await user.click(screen.getByText('Witness and source provenance'))
    expect(within(result).getByText(witness)).toBeVisible()
    const selected = screen.getByRole('link', { name: 'Line 1' })
    expect(selected).toHaveAttribute('href', base + '/logs?session_id=' + block + '&record_id=1')
    await user.click(selected)
    expect(await screen.findByRole('article', { name: 'Physical line 1' })).toBeVisible()
  })

  it.each(['trusted-local', 'whole-source-hash'] as const)('shows a normal index-only witness under %s', async trust => {
    const { user } = mount(path, service(indexOnly(trust), indexSession, 3))
    if (trust === 'whole-source-hash') await user.selectOptions(await screen.findByLabelText('Integrity policy'), trust)
    await user.click(await screen.findByRole('button', { name: button }))
    const result = await screen.findByRole('region', { name: 'Verified witness' })
    expect(within(result).getByText('Normal', { exact: true })).toBeVisible()
    expect(within(result).getByText('Index only')).toBeVisible()
    expect(within(result).getByText(/Zero raw evidence records were selected/)).toBeVisible()
    expect(screen.queryByRole('heading', { name: 'Selected records' })).toBeNull()
  })

  it('presents full fallback and real totals when reference display is truncated', async () => {
    const fullWork = { ...work, logical_bytes: 147529, read_calls: 2, proof_rows: 2 }
    const { user } = mount(path, service({ ...verified,
      binding: { ...verified.binding, source_bytes: 147528 },
      prediction: { ...verified.prediction, score: 1, score_hex: '0x1.0000000000000p+0' },
      execution: { ...receipt, generation: fullWork, replay: fullWork, combined_logical_bytes: 295058,
        planning_ns: 0, fallback_reason: 'The session exceeded the adaptive planning posting limit.' },
      evidence: { ...verified.evidence, mode: 'full', eligible_records: 2049, selected_records: 2049, omitted_records: 0,
        selected_bytes: 147528, references: Array.from({ length: 24 }, (_, i) => ({ ...record, line: i + 1, offset: i * 72, length: 72 })),
        references_truncated: true },
      proof: { ...verified.proof, method: 'singleton', completions: 1, score_interval: [1, 1],
        score_interval_hex: ['0x1.0000000000000p+0', '0x1.0000000000000p+0'] }, contributions: null,
    }, { ...stored, score: 1, eligible_event_count: 2049, source_bytes: 147528 }, 2049))
    await user.click(await screen.findByRole('button', { name: button }))
    expect(await screen.findByText(/All eligible records were retrieved/)).toBeVisible()
    expect(screen.getByText(/Full fallback attempted/)).toBeVisible()
    expect(screen.getByText(/Showing the first 24 of 2,049 selected records/)).toBeVisible()
    expect(screen.getByText('Full singleton')).toBeVisible()
  })

  it.each([
    ['budget_exhausted', 'Budget exhausted'], ['integrity_failure', 'Evidence integrity check failed'],
  ] as const)('renders %s with no certificate or score interval', async (status: EvidenceFailure, heading) => {
    const { user } = mount(path, service({ ...common, status, message: 'Investigation stopped.',
      execution: { ...receipt, replay: null, combined_logical_bytes: work.logical_bytes } }))
    await user.click(await screen.findByRole('button', { name: button }))
    expect(await screen.findByRole('heading', { name: heading })).toBeVisible()
    expect(screen.getByText('Not run')).toBeVisible()
    expect(screen.queryByRole('region', { name: 'Numerical proof' })).toBeNull()
    expect(screen.queryByText('Certified', { exact: true })).toBeNull()
  })

  it.each(['session', 'analysis'])('discards a late witness after %s navigation and never retries a failed POST', async change => {
    const other = change === 'session' ? 'blk_808' : block
    const otherId = change === 'analysis' ? '8'.repeat(32) : id
    let finish!: (response: Response) => void
    const delayed = new Promise<Response>((resolve) => { finish = resolve })
    let calls = 0
    const { router, user } = mount(path, (url) => {
      if (url.pathname.endsWith(base)) return json(summary)
      if (url.pathname.endsWith('/analyses/' + otherId)) return json({ ...summary, analysis_id: otherId })
      if (url.pathname.endsWith('/evidencecore')) {
        calls += 1
        return calls === 1 ? delayed : apiFailure('evidencecore_busy', 429)
      }
      if (url.pathname.endsWith(path)) return json(stored)
      if (url.pathname.endsWith('/sessions/' + other)) return json({ ...stored, analysis_id: otherId, session_id: other })
    })
    await user.click(await screen.findByRole('button', { name: button }))
    expect(await screen.findByText('Investigating evidence and replaying any proof…')).toBeVisible()
    await router.navigate('/analyses/' + otherId + '/sessions/' + other)
    expect(await screen.findByRole('heading', { name: other })).toBeVisible()
    await act(async () => { finish(json(verified)) })
    expect(screen.queryByText('Certified', { exact: true })).toBeNull()
    await user.click(await screen.findByRole('button', { name: button }))
    expect(await screen.findByRole('heading', { name: 'Investigation request failed' })).toBeVisible()
    expect(calls).toBe(2)
  })

  it.each([
    ['the original contradictory normal fixture', {
      prediction: { ...verified.prediction, label: 'normal', score: 0.05 },
      evidence: { ...verified.evidence, mode: 'index_only', selected_records: 0, omitted_records: 5,
        selected_bytes: 0, references: [] },
    }, { ...stored, score: 0.05, label: 'normal' as const }],
    ['normal equality', {
      prediction: { ...verified.prediction, label: 'normal', score: 0.5, score_hex: '0x1.0000000000000p-1' },
      proof: { ...verified.proof, score_interval: [0.5, threshold], score_interval_hex: ['0x1.0000000000000p-1', thresholdHex] },
    }, { ...stored, score: 0.5, label: 'normal' as const }],
    ['anomaly one ULP below threshold', {
      proof: { ...verified.proof, score_interval: [threshold - Number.EPSILON / 2, 1],
        score_interval_hex: ['0x1.fee733275b787p-1', '0x1.0000000000000p+0'] },
    }, stored],
    ['inverted interval', { proof: { ...verified.proof, score_interval: [1, score],
      score_interval_hex: ['0x1.0000000000000p+0', scoreHex] } }, stored],
    ['missing replay flag', { proof: { ...verified.proof, independent_replay: undefined } }, stored],
    ['missing replay receipt', { execution: { ...receipt, replay: null } }, stored],
    ['contradictory counts', { evidence: { ...verified.evidence, omitted_records: 4 } }, stored],
    ['missing reference', { evidence: { ...verified.evidence, references: [record] } }, stored],
    ['stale session identity', { session_id: 'blk_827' }, stored],
    ['different model identity', { binding: { ...verified.binding, bundle_id: '9'.repeat(64) } }, stored],
    ['different source', { binding: { ...verified.binding, source_sha256: '9'.repeat(64) } }, stored],
    ['wrong request policy', { trust: 'whole-source-hash' }, stored],
  ])('rejects %s and allows a manual retry', async (_name, patch, sessionDetail) => {
    const { user } = mount(path, service({ ...verified, ...patch }, sessionDetail))
    const action = await screen.findByRole('button', { name: button })
    await user.click(action)
    expect(await screen.findByRole('heading', { name: 'Invalid EvidenceCore response' })).toBeVisible()
    expect(screen.queryByRole('region', { name: 'Verified witness' })).toBeNull()
    expect(screen.queryByRole('region', { name: 'Numerical proof' })).toBeNull()
    expect(action).toBeEnabled()
  })

  it('accepts anomalous threshold equality and clears the certificate when options change', async () => {
    const { user } = mount(path, service({ ...verified,
      proof: { ...verified.proof, score_interval: [threshold, 1], score_interval_hex: [thresholdHex, '0x1.0000000000000p+0'] },
    }))
    await user.click(await screen.findByRole('button', { name: button }))
    expect(await screen.findByRole('region', { name: 'Verified witness' })).toBeVisible()
    await user.selectOptions(screen.getByLabelText('Investigation budget'), 'budgeted')
    expect(screen.queryByRole('region', { name: 'Verified witness' })).toBeNull()
    await user.selectOptions(screen.getByLabelText('Investigation budget'), 'standard')
    expect(screen.queryByRole('region', { name: 'Verified witness' })).toBeNull()
  })
})

describe('EvidenceCore receipt validation', () => {
  const context = { analysisId: id, sessionId: block, session: stored, physicalLines: 10 }
  const cases: [string, (value: CertifiedInvestigation) => void][] = [
    ['no evidence reads', r => {
      r.execution.replay = { ...work, read_calls: 0, logical_bytes: 0 }
      r.execution.combined_logical_bytes = 145
    }],
    ['no generation calls', r => { r.execution.generation!.read_calls = 0 }],
    ['insufficient selected bytes', r => {
      r.execution.replay!.logical_bytes = 144
      r.execution.combined_logical_bytes = 289
    }],
    ['one replay read beyond the visible selection', r => {
      r.execution.replay!.logical_bytes = 146
      r.execution.combined_logical_bytes = 291
    }],
    ['hash charged to local trust', r => { r.execution.generation!.hash_bytes = 1 }],
    ['incorrect combined bytes', r => { r.execution.combined_logical_bytes = 0 }],
    ['missing combined bytes', r => { r.execution.combined_logical_bytes = null }],
    ['generation omitting parity', r => { r.execution.generation!.proof_rows = 6 }],
    ['generation skipping the initial small box', r => { r.execution.generation!.proof_rows = 7 }],
    ['generation above cap', r => { r.execution.generation!.proof_rows = 4097 }],
    ['extra replay row', r => { r.execution.replay!.proof_rows = 8 }],
    ['nine completions from three omissions', r => { r.proof.completions = 9; r.execution.replay!.proof_rows = 10 }],
    ['five completions from three omissions', r => { r.proof.completions = 5; r.execution.replay!.proof_rows = 6 }],
    ['too few completions', r => { r.proof.completions = 3; r.execution.replay!.proof_rows = 4 }],
    ['impossible line', r => { r.evidence.references[1]!.line = r.binding.source_bytes + 1 }],
    ['negative counter', r => { r.execution.replay!.read_calls = -1 }],
    ['fractional counter', r => { r.execution.replay!.read_calls = 0.5 }],
    ['nonfinite counter', r => { r.execution.generation!.elapsed_ns = Infinity }],
    ['unsafe integer', r => { r.execution.end_to_end_ns = 2 ** 53 }],
    ['different analysis', r => { r.analysis_id = '9'.repeat(32) }],
    ['different schema', r => { r.binding.feature_schema_id = '9'.repeat(64) }],
    ['different budget', r => { r.budget = 'budgeted' }],
  ]
  it.each(cases)('rejects %s', async (_, change) => {
    const response = structuredClone(verified)
    change(response)
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(response))
    await expect(api.evidenceCore(context, { trust: 'trusted-local', budget: 'standard' }))
      .rejects.toMatchObject({ code: 'invalid_evidencecore_response' })
  })

  it('does not certify a standard-size source scan under the smaller budget', async () => {
    const response = indexOnly('whole-source-hash')
    response.budget = 'budgeted'
    response.binding.source_bytes = 8193
    const scan = { ...work, hash_bytes: 8193, hash_calls: 1, logical_bytes: 8193 }
    response.execution = { ...response.execution, generation: scan, replay: scan, combined_logical_bytes: 16386 }
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(response))
    await expect(api.evidenceCore({ ...context, session: { ...indexSession, source_bytes: 8193 }, physicalLines: 3 },
      { trust: 'whole-source-hash', budget: 'budgeted' })).rejects.toMatchObject({ code: 'invalid_evidencecore_response' })
  })
})
