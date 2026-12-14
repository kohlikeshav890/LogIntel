# Task 7.4 · Independent release verification

**15 December 2026 · Private · FAIL — required corrections remain.**

**H2 remains open.** Chrome displayed a certified result with six verified completions and zero replay score rows. It also displayed a different analysis's certificate under the requested analysis URL. Both reproductions used controlled response substitutions. The real, unaltered backend returned consistent results on all six development cases. All four successful browser witness IDs matched independently replayed objects.

## 1. Scope

I reviewed the [audit](final_independent_audit.md), [remediation](final_remediation.md), contributor instructions, specification, application architecture and API contract, progress history, roadmap, EvidenceCore guide and P1 results. I inspected the 24-file Task 7.3 diff (`git diff HEAD^ HEAD` at `1b5c91f33f63ef85aa4070d4816f6389c87fabf3`), the affected paths, installed prediction dispatch and new regressions. Verification covered the local Windows research application and preservation of the historical experiment. All new application traffic used synthetic data. The only repository edits are this report and the progress entry.

## 2. Independent disposition

| Finding | Status | Decisive evidence |
| --- | --- | --- |
| H1 · Sigmoid fingerprint | Fixed within the documented immutable-process boundary | Live callable check, provider and dispatch hashes, real cross-version replay and boundary probes passed. See section 3 for the cache limit. |
| H2 · Contradictory certificates | **Partially fixed · release blocker** | Original normal contradiction rejected. Impossible replay, count, reference and route combinations still certified in Chrome. |
| M1 · Attributed witness | Fixed | The old engine verified plain bytes and rejected its own attributed output. Under /2 both forms verified with the same semantic ID. Replacing an attribution hex string with a JSON float returned `integrity_failure`. |
| M2 · Cancellation | Fixed for the tested asyncio lifecycle | Both request types retained capacity through repeated cancellation, excluded the other workflow and drained before store closure. |
| M3 · Missing warnings | Fixed | Removing warnings from a disposable index failed fresh generation and retained-ID replay under both policies, including a separate fresh check of an otherwise unscorable block. |
| M4 · Pooled integrity evidence | Mitigation sufficient | The saved report contains 13 trusted-local and one strict case in one B1 eligible-only suite. Gate 2 uses this shared evidence. No policy-by-planner fault matrix was established. |
| M5 · Incidental records | Mitigation sufficient | Local warm repeat 1 yielded 1,237 reported joint intersections and 879 distinct nonselected intersections summed per request. B3 online yielded 1,504 and 899. The revised acquisition-time definition fits these counts. |
| L1 · First access | Fixed with a wording caveat | Per policy, 3,584 first-process requests included 224 flagged first analysis accesses. The results guide distinguishes these in its private-artifacts section. Earlier “first-open” wording is a pass name. OS cache state is unknown. |
| L2 · Setup | Fixed for the pinned Windows setup | A new virtual environment and locked npm install served the four-file demo. The complete regression workflow also needs a Git checkout for revision provenance. |
| L3 · SQL work | Mitigation sufficient | On the disposable index, `EXPLAIN QUERY PLAN SELECT min(line_number), max(line_number) FROM events` showed a covering-index scan. The guide limits the budget claim to application source reads. |

For M2 I held the real upload or investigation behind an event in a separate ASGI app, cancelled the request task five times and attempted the opposite operation. Each returned HTTP 429 while the original worker held one token. Shutdown waited, the upload stream remained open, the worker returned before storage closed, and the token count reached zero. An initial probe incorrectly expected the lifespan context's exit value to be `None`. With its actual `False` return, both order checks passed. The suite's two cancellation tests also passed.

For M3 the normal block had unknown templates, excluded multi-block evidence and uncertain completeness. The evidence-only block had the no-eligible-events warning. Replacing the arrays with `[]` produced `integrity_failure` in all six checks. Ingest and reconciliation share the warning rules. For M5 I intersected the saved generation ranges with the frozen source spans and subtracted all final selected lines per request across 256 cases per method. The distinction affects interpretation of incidental counts. It leaves charged bytes, calls and historical gates unchanged.

## 3. Numerical profile

The clean installation reported `canonical-single-csr/2` with runtime ID `485f02e6fa94fe61791277d1d5f29fa5c5bb1ca04978feda281da8bf942649cb`. The fitted Set A pipeline still scales canonical single-row float32 CSR and scores with binary Logistic Regression. Installed `_logistic.py:1462` delegates to `_predict_proba_lr`. Its live global `expit` at `_base.py:391` was the compiled SciPy ufunc. Independently computed SHA-256 digests matched all four entries in `explainability/bounds.py`.

| Module | SHA-256 |
| --- | --- |
| `scipy.special._special_ufuncs` | `d9119d96b085734dbf1ee3b8ae192cbdae866c029d9427cf98aa89f5716ba3c0` |
| `scipy.special._ufuncs` | `2b244388c9ba2b62670ab85a1284c561a4ffef561302bc46c945125e29331c23` |
| `sklearn.linear_model._logistic` | `6014828a94808d602e348ef724a45c0e4d9715462ab8b5bb9d8c31260383ddda` |
| `sklearn.linear_model._base` | `9d9aa2d49d1deb7be10ab03c729e3f8ae4e19ed72b561f2aa2ed887cbfeb0f3f` |

- Substituting `numpy.exp` for the active binding after warming the cache returned `unsupported_input` for generation and replay. A version mismatch refused generation. A missing provider path with fresh caches refused both operations.
- I pointed the hash lookup at a disposable byte copy while leaving the loaded extension intact. Altering the copy after caching left replay usable until both caches were cleared. Fresh hashing then rejected the prior witness. Generation could issue a **different** runtime ID. The fingerprint enforces compatibility with a claimed build, with no universal allowlist of binary hashes. It cannot detect all in-process changes. Keep dependencies immutable and restart after replacement.
- A synthetic witness generated by the actual historical code verified there. The current verifier returned `unsupported_input` for those same bytes and retained ID. The old profile omitted the compiled provider.
- Threshold **0.9978576646369541** (`0x1.fee733275b788p-1`) remained inclusive for anomaly and strict for normal. The first 86 binary64 predecessors of the computed logit threshold scored exactly at threshold. The 87th scored `0x1.fee733275b786p-1`. This scalar probe checks rounding. The deployed scorer enumerates the admitted rows.

## 4. Frontend consistency and reproduction

The historical test `npm.cmd test -- src/test/evidencecore.test.tsx -t "shows a normal index-only witness"` reproduced the old certified normal presentation with score 0.05, stale anomalous hex and interval [0.9997726026663402, 1]. Its current negative regression passed. A separate Chrome run rejected that anomalous interval on the real normal session and also rejected stale score hex alone.

I captured genuine responses first, then used a separate Chrome context to substitute individual fields on the EvidenceCore POST. The client rejected changes to analysis, block, bundle, feature schema, source digest or length, policy, budget and evaluator. It rejected missing replay, a failed replay flag, incorrect omitted count, missing reference and inverted interval. Anomaly at the lower threshold passed and one ULP below failed. Normal at the upper threshold failed and one ULP below passed. These boundary cases exercise display validation only.

**Residual H2 reproductions** start from the live anomalous partial below unless indicated. Each row independently produced a certified panel.

| Controlled substitution | Contradiction the UI accepted |
| --- | --- |
| Change only `execution.replay.proof_rows` from 7 to 0 | The panel still said “Verified on the local backend” and showed six completions. Replay scores the original once plus every completion. |
| Set `proof.completions` to 9 and replay rows to 10 | Three omitted occurrences admit at most eight deletion subsets, hence at most eight distinct count vectors. |
| Set the second reference line to `binding.source_bytes + 1` | The panel linked line 774 in a 773-byte source, retaining offset 73. |
| Set `execution.combined_logical_bytes` to 0 | Generation and replay each showed 145 bytes. |
| On strict index-only, zero the replay hash and read bytes and calls, then adjust the combined total to generation alone | The certified whole-source replay claimed no scan of the 279-byte source. |

`frontend/src/api/client.ts:123–159,177–212` validates shapes, receipt presence, some bounds and selection arithmetic. It does not reconcile those fields with replay work or the physical limits above. `EvidenceCorePanel.tsx:94–104,220` renders the assurance after that check. The backend verifier actually performs parity and enumeration in `src/logintel/explainability/verifier.py`. The injected failures establish a display defect. I found no contrary completion accepted by the real engine.

**Analysis binding also fails one step earlier.** Open the index-only analysis A at block `blk_6301`, whose actual A detail returned 404. Substitute only the response to `GET /analyses/A` with the valid partials summary B. Leave all session and witness calls live. Chrome stayed at A's URL but fetched B's session, posted to B and displayed B's certified witness. `client.ts:298–299` accepts a summary by shape, `shared.tsx:54` passes it on and `Session.tsx:75–78` uses its returned ID. Later checks compare consistently against B. A mismatched certificate response alone was correctly rejected.

## 5. Fresh standalone installation

I exported the reviewed commit with `git archive` outside Git and OneDrive. All 137 tracked files under source, tests, frontend and `pyproject.toml` matched after newline normalization, including the lockfile. I used a fresh venv from the recorded Windows x86-64 CPython 3.12.14 base interpreter (MSC 1944) and a clean frontend directory. The existing environment remained intact.

- Ran `& $pinnedPython -m venv <private-venv>`, then `python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -e '.[backend-test,advanced]'` and `npm.cmd ci --no-audit --no-fund`. Initial sandbox runs hit pip DNS error 11001 for setuptools and npm “Exit handler never called!”. Approved retries installed the requested extras and 304 npm packages. Node was 24.14.1 and npm 11.11.0.
- NumPy 2.2.6, SciPy 1.15.3, scikit-learn 1.7.2, Joblib 1.5.2 and threadpoolctl 3.6.0 matched. No profile changes were needed. The data root contained just the copied model, schema, linear sidecar and bundle manifest. All four matched the originals byte for byte. No training data, feature matrices or evaluation sidecars were supplied to the app.
- Ran `python tests/evidencecore_web_fixtures.py <private-web-root>`, `python -m logintel.api` and `node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5274 --strictPort`. The environment used separate analysis storage, API port 8274, the matching loopback CORS origin and Vite API base URL. Sandboxed listeners timed out. Restarting both servers with approved loopback access resolved it.
- HTTP 200 for the frontend, Swagger, ReDoc, OpenAPI, health, model, analysis list, evaluation and the documented schema 1 synthetic prediction. Health reported the pinned bundle ready. Evaluation retained primary metrics with optional comparisons unavailable as expected. Both verification servers were stopped after use.

## 6. Real browser and independent replay

Playwright drove **headless Google Chrome 159.0.8154.58** against the live FastAPI and Vite servers without response interception in this run. Overview showed API online and model ready. Uploading a fresh copy of the synthetic partials log through the form sent browser multipart data and returned HTTP 202. The summary showed three blocks, one normal, one anomalous and one unscorable. I followed the session explorer into both scored blocks.

| Case | Observed presentation | Generation / replay logical bytes | Generation / replay score rows |
| --- | --- | ---: | ---: |
| Anomalous partial | 2 of 5, score 0.9997726026663402, six completions | 145 / 145 | 25 / 7 |
| Normal partial | 1 of 4, score 0.041013552029296206, eight completions | 116 / 116 | 21 / 9 |
| Whole-source index-only | 0 of 3, six completions, one hash per phase | 279 / 279 | 7 / 7 |
| Full fallback after posting limit | 2,049 of 2,049, 24 references displayed, singleton | 147,529 / 147,529 | 2 / 2 |
| Budgeted full case | Budget exhausted, no certificate or proof | 0 / unstarted | 1 / unstarted |
| Strict restored-mtime edit | Integrity failure, no certificate or proof | 187 / unstarted | 1 / unstarted |

Both partials displayed the exact decimal threshold and its binary64 hex encoding. The deployed intervals were [0.9997726026663402, 0.9999988362196456] and [0.00008130013446705729, 0.8931450880260404]. The anomaly chart showed positive and negative model evidence (+12.5306 and −5.27525 displayed) and two unknown events contributing zero. Selected line 1 opened the matching block and record with offset zero and the original preview. Changing trust, changing budget and returning to standard, and navigating to another block cleared old results. Repeating the anomaly reproduced its ID.

In a separate Python process I regenerated all four full attributed objects against the same synthetic analyses. Each ID matched Chrome's response. The independent `tests/evidencecore_smoke.py::check_source` reparse and box check agreed. A further process called `verify` on the final bytes with each browser ID as `expected_id`. All four returned `verified` under /2.

The desktop 1,440 × 1,000 and mobile 390 × 844 views had matching viewport and document widths. The mobile cost table scrolled within 320 px for 592 px of content. No material layout regression was visible. Four private captures are in the external verification directory `v74/screens/` under the current Codex visualization root. `anomaly.png`, `normal-mobile.png` and `strict-failure.png` are live results. `injected-zero-replay.png` is the controlled H2 counterexample.

## 7. Regression record

Each complete suite ran **once** in the fresh export. The targeted checks below do not replace the full-run results.

| Command | Outcome |
| --- | --- |
| `python -m pytest --tb=short` | **319 passed, 1 failed** of 320 in 146.74 s. The synthetic final evaluation provenance check ran `git rev-parse HEAD` in the export without a .git directory. |
| `python -B -m pytest --tb=short tests/unit/test_final_plan.py::test_final_evaluation_reuses_frozen_candidates_without_refit` | **1 passed** in 16.05 s from the real checkout with its `src` on PYTHONPATH and the same fresh interpreter. |
| `npm.cmd test` | **46 passed, 1 failed** of 47 in four files in 44.14 s. The saved-analysis filter and pagination case at `investigation.test.tsx:10` exceeded 5,000 ms. No assertion failure was reported. |
| `npm.cmd test -- src/test/investigation.test.tsx -t "picks a saved analysis"` | **1 passed**, nine deselected, 16.29 s overall, unchanged timeout. The cause of the full-run timeout remains uncertain. |
| `python -m ruff check .`, `python -m pip check` | Ruff passed in the export and checkout. Fresh environment had no broken requirements. |
| `npm.cmd run typecheck`, `npm.cmd run lint`, `npm.cmd run build` | All exited 0. Vite 8.4.2 built 2,399 modules in 4.93 s. |
| `git diff --check HEAD^ HEAD`, `git diff --check` and separate new-file whitespace check | Passed. |

## 8. Historical preservation

The historical [reproduction procedure](final_remediation.md#historical-reproduction) passed its read-only preflight. I exported `9b5ac36dc273535e214782c4d841129004039526` with autocrlf disabled, restored CRLF in `tests/unit/conftest.py`, set PYTHONPATH to the historical source and used the original interpreter. `tools.evidencecore_7_1b.load_scope` accepted scope `a5337190f243c8d2dd01b5d025bad92892791cac426d22cc6707f23c10de3e88`, the 77 implementation and 59 workload entries, protocols, staged tools, model and runtime.

| Authority | Verified identity |
| --- | --- |
| Manifest | `3400b8cfe6da063e1ac2fe94416271d95fab5a6d034a20a3f62015dfdbbee489` |
| Primary bundle | `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017` |
| Final evaluation manifest | `91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a` |
| Historical /1 runtime | `0ab13bdcd29f9f6cebbcc4d91f11152ddac8ddf7888230983a580c12bff493c2` |

The evaluation manifest identity, 24 listed sizes and listed JSON digests matched. The [P1 checkpoint](../evidencecore_benchmark_results.md#private-artifacts-and-future-commands) report, compressed ID inventory and P1-only database SHA-256 values matched their published pins. The archive was opened with `mode=ro&immutable=1`. Counts were 50,176 completed requests, 46,592 recorded independent audit passes and 3,584 without certificates. The report has nine passing and five failing gates per policy, including the pooled qualification in M4.

These are historical **/1** observations. The prespecified acquisition-cost hypothesis failed. The lower warm median latency against B3 one-pass remains exploratory. I verified reproducibility prerequisites and saved records without rerunning P1 or re-auditing every proof. P2 remains paused at 204 receipts per the preserved record. The working database stayed closed. P3 remained unopened. No project model was trained, no retrieval algorithm changed and no benchmark was executed.

## 9. Remaining limitations

The application assumes a correct controlled index and stable runtime. Source budgets exclude whole-index work and elapsed time. The browser check covered one installed Chrome build and an emulated mobile viewport. The new venv reused the compatible base interpreter on this host. Cross-machine portability and a clean single-pass regression result remain unestablished.

## 10. Release blocker

H2 is sufficient to withhold sign-off. Before approval, the display must reject impossible replay work, strict hashing, count, byte-total and reference combinations, and bind the loaded analysis to the requested route before dependent calls. The cases in section 4 provide focused acceptance checks. No production or test changes were made in this verification.

## 11. Final verdict

**FAIL — required corrections remain.** The next scheduled task is the final master-prompt project review. Carry H2 forward as open. This verification stops here.
