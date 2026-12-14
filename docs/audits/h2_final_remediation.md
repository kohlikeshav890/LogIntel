# Task 7.5 · EvidenceCore H2 remediation

**15 December 2026 · Private · Implementation checks passed. Independent recheck pending.**

Both [Task 7.4 reproductions](final_release_verification.md#4-frontend-consistency-and-reproduction) failed closed in Chrome on the corrected frontend. The previous audit and failed verification report remain unchanged. This is an implementation result for the local research application. Final acceptance remains open.

## Root causes and reproduction

I ran the checkout against the pinned API and a new synthetic catalog before editing. The following substitutions were confined to the browser. The unmodified backend did not originate the contradictory responses.

| Controlled case | Before | After |
| --- | --- | --- |
| Capture the 2-of-5 anomalous partial and change only `execution.replay.proof_rows` from 7 to 0. | Chrome showed “Certified”, “Verified on the local backend”, six completions and zero replay rows. | “Invalid EvidenceCore response” replaced the result. No badge, proof or accepted replay remained. Manual generation with the valid response succeeded. |
| Request `blk_6301` under the index-only analysis A. Confirm a real HTTP 404 for that detail. Substitute the valid partials summary B for only `GET /analyses/A`. | The URL stayed on A while the client fetched B's session and posted to B. Chrome certified B's result. | “Saved analysis unavailable” appeared with Try again. The browser issued zero dependent session or witness requests. Removing the substitution and retrying showed the correct missing-block error for A. |

**Accounting.** The previous shape checks permitted zero counters. The consistency check required two present receipts and the verified literal but never related replay rows to original-score parity and proof enumeration. It also missed impossible reference positions, byte totals and mandatory source scans.

**Identity.** The summary validator accepted any well-formed analysis. Session detail was checked against an ID taken from that response, and the POST target came from the returned session. A consistent chain for B could therefore satisfy every later check while the requested route still identified A.

## Corrected behavior

- The client compares the analysis summary to the requested analysis ID before returning it to the query cache. Session list items and log pages also have to match their requested analysis. The detail request still checks both IDs.
- The session page takes both IDs from React Router parameters. It uses the decoded strings without numeric conversion, case folding or another decoding pass. Analysis IDs use 32 lowercase hexadecimal characters. Block IDs follow `blk_-?[0-9]+` with a 128-character limit. Request paths encode each segment once.
- The route supplies the detail query key, URL, mutation target and component key. The page checks current detail against the route and the completed analysis's source digest and length, bundle, feature schema, threshold, parser and normalization versions. A mismatched detail cannot initiate a POST. The client validates echoed IDs, submitted trust and budget and checks the certificate against the validated session. Rendering repeats the checks with the current context.
- Route changes remount the result owner. Options reset the mutation and controls are disabled while it is pending. A failed replacement leaves no previous success visible. Recovery uses Try again for GET errors or the explicit Generate action for a POST. Automatic POST retries remain disabled.

### Receipt checks

The browser checks consistency of the available summary. The backend retains sole responsibility for reparsing the source, scoring completions and independently replaying the full witness. A consistent summary alone cannot establish authenticity or prove an omitted record's contents.

| Evidence | Enforced relationship for a certified result |
| --- | --- |
| Proof work | Both phase receipts must exist. Replay scores the original row once plus exactly one row per admitted completion. Generation must cover that work and may try earlier boxes. For a nonempty selection from at most eight eligible records, the initial empty-selection box always fits and adds at least eligible count plus one rows. Index-only generation and replay use equal row counts. The cap is 4,096 per phase. |
| Count box | A column with n omitted events contributes a width of n + 1. A bounded factor check requires some partition of the omissions to admit the reported product, capped at 256. Three omissions permit 4, 6 or 8 completions. Full selection requires the singleton score. The original exact encodings, interval order, inclusive anomaly and strict normal checks remain. |
| Physical evidence | Selected plus omitted must equal the eligible count. References must be ordered and fit the physical line and byte bounds, including intervening lines, adjacent offsets, visible lengths, and room for hidden references. The first 24 references and truncation flag must agree with selection size. |
| Source work | Combined bytes must equal both phases' sum. Whole-source mode charges the source size and one call per 128 KiB chunk, rounded up, in each phase. Local mode charges no hash. After subtracting hash work, a nonempty selection needs reads covering the selected bytes and visible predecessor guards. Reads must fit the chunk and source bounds. Fresh replay has ordered spans with at most one byte of guard overlap at a boundary. Index-only uses zero evidence reads under either policy. |
| Limits | Standard per-phase limits are four times source size plus 256 KiB, four times physical lines plus 256 calls, and at most 65,536 selected physical records. Budgeted limits are 8 KiB, eight calls and 16 selected records. Counters must be nonnegative safe integers. Measured planning and phase times must fit their enclosing durations. Failure outcomes retain nullable unstarted work and no certificate. |

The checks follow `api/evidencecore_routes.py`, `explainability/limits.py`, `evidence.py`, `planner.py`, `bounds.py` and `verifier.py` under `src/logintel/`. No backend, scorer or planner code changed.

## Browser evidence

I ran `python tests/evidencecore_web_fixtures.py <private-web-root>`, `python -m logintel.api` on 127.0.0.1 port 8274 and the checkout's Vite CLI on port 5274. Playwright drove headless Chrome 159.0.8154.58. The synthetic catalog and verified four-file bundle copy were external to the repository. Both servers were stopped after testing.

**Untouched HTTP responses.** The overview reported readiness. A multipart upload returned 202. The summary contained one anomalous, one normal and one unscorable block. Chrome showed the exact threshold `0.9978576646369541`, its hex encoding and evaluator `canonical-single-csr/2`.

| Live case | Selected / eligible | Completions / replay rows | Result |
| --- | ---: | ---: | --- |
| Anomalous partial | 2 / 5 | 6 / 7 | Score 0.9997726026663402, signed contributions and exact selected line 1 at offset zero |
| Normal partial | 1 / 4 | 8 / 9 | Score 0.041013552029296206, inspected at 390 px width |
| Local index-only | 0 / 3 | 6 / 7 | Zero source reads |
| Strict index-only | 0 / 3 | 6 / 7 | 279 bytes hashed once per phase |
| Full fallback | 2,049 / 2,049 | 1 / 2 | 24 displayed references, truncation and fallback reported |

Navigation between blocks and from the index-only analysis through history to the full analysis cleared previous results. Budget and policy changes cleared successful results, including on switching back. Repeating the anomaly reproduced its ID. Budget exhaustion and the strict restored-mtime edit displayed failures without certificates.

**Separate injection run.** In addition to both original cases, Chrome rejected a substituted detail, missing or failed replay, strict replay with its scan removed and totals adjusted, nine completions for three omissions, line 774 in a 773-byte source, and zero combined bytes for two 145-byte phases. It rejected mismatched identities, source, options, old evaluator, stale score hex and contradictory intervals. Anomaly equality passed and normal equality failed. The adjacent lower binary64 value reversed those boundary outcomes. Removing the bad detail and manually retrying restored the correct session.

Private screenshots are in `C:\Users\LENOVO\.codex\visualizations\2026\12\14\01a275da-10c5-7eb3-b321-88fcae1f0c7c\v75\screens\`. The pairs are `before-zero.png` / `after-zero.png` and `before-summary.png` / `after-summary.png`. Additional captures are `after-detail.png`, `after-hash.png`, `anomaly.png`, `normal-mobile.png` and `strict-failure.png`. The parent directory holds the private browser scripts and test logs.

## Source changes and regression results

| Changed path | Purpose |
| --- | --- |
| `frontend/src/api/client.ts` | Bind responses to requests and validate receipt, proof and reference relationships. |
| `frontend/src/pages/Session.tsx` | Use route IDs and reconcile current session and summary before mounting the result owner. |
| `frontend/src/features/investigation/EvidenceCorePanel.tsx` | Submit the route context and recheck results at presentation. |
| `frontend/src/test/evidencecore.test.tsx` | Exercise both reproductions, recovery, matching wrong detail and certificate, wrong block, late navigation, option resets, valid modes, failure states and malformed counters. |
| `frontend/src/test/investigationFixtures.ts` | Align the shared synthetic session's source length with its parent summary. |

Documentation changes are this report and the Task 7.5 entry in `PROGRESS.md`.

| Command | Observed outcome |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest --tb=short` | 320 passed in 141.46 s from the Git checkout. |
| Same interpreter, `-m ruff check .` and `-m pip check` | Passed. No broken requirements. |
| `npm.cmd test -- --reporter=verbose` in `frontend/` | First complete run passed 78 in 24.52 s. After three additional boundary regressions the final complete run passed **81 in four files in 20.89 s**. No timeout changes. |
| `npm.cmd run typecheck`, `npm.cmd run lint`, `npm.cmd run build` | All exited 0. Final Vite 8.4.2 build transformed 2,399 modules in 1.21 s. |
| `git diff --check`, new-file whitespace check and `git check-ignore -v` | Passed. Eight representative environment, secret, dataset, model, witness, dependency, build and cache paths were ignored. |

The Task 7.4 Python failure was a reproducible setup issue. The export lacked Git metadata required by the synthetic final-plan provenance test. It passed in the checkout. The prior frontend timeout at `investigation.test.tsx:10` did not recur. The unchanged saved-analysis test took 1,817 ms and 2,058 ms in the two full runs against a 5,000 ms timeout. Resource contention during the prior concurrent installation is plausible. These observations cannot establish its cause or exclude intermittent timing failures. No repeatable assertion failure was found.

## Preservation and next gate

The canonical manifest identity remained `3400b8cfe6da063e1ac2fe94416271d95fab5a6d034a20a3f62015dfdbbee489`. The four original files matched the verified bundle copy for `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017`. SHA-256 checks of the P1-only archive, report and ID inventory matched the [published pins](../evidencecore_benchmark_results.md#private-artifacts-and-future-commands).

Historical /1 results remain 50,176 requests and 46,592 independently checked certificates with nine passing and five failing gates per policy. The acquisition-cost hypothesis failed. Lower warm latency remains exploratory. P2 stays paused at 204 receipts and P3 unopened. No benchmark execution, mixed-stage database inspection, retraining, numerical profile change or retrieval change occurred.

No unresolved H2 reproduction remains in these checks. The next gate is a focused independent H2 recheck before final project acceptance.

**Suggested commit message** · `fix(frontend): bind EvidenceCore to the requested session and reject inconsistent replay receipts`
