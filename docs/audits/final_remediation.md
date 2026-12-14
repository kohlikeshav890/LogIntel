# Task 7.3 · EvidenceCore release correctness

**14 December 2026 · Private · Implementation gate passed.** The corrected local application is ready for focused independent verification. The [Task 7.2 audit](final_independent_audit.md) remains the historical audit of revision `9b5ac36dc273535e214782c4d841129004039526`.

## Remediation checklist

| Finding and severity | Status | Reproduction, correction and verification | Historical benchmark impact |
| --- | --- | --- | --- |
| H1 · High · Unfingerprinted sigmoid | **FIXED** | Before edits, the deployed `sklearn.linear_model._base.expit` was identical to SciPy's compiled `_special_ufuncs.expit`, whose binary was absent from the profile. Evaluator `canonical-single-csr/2` checks the active binding and hashes its provider and `sklearn.linear_model._logistic`. Tests exercise stable and changed digests, a missing artifact, a substituted active provider, old profiles, exact parity and the threshold boundary. Real-bundle replay rejected a specimen carrying the exact historical profile. | P1 remains conditional on evaluator `/1` and its historical numerical build. Current witness IDs differ. |
| H2 · High · Contradictory certified summaries | **FIXED** | Before edits, the original React test passed while rendering a normal index-only badge with an interval wholly above the threshold and stale score hex. The typed client now checks returned identity, request and session context, exact values and internal proof/evidence consistency. The panel clears the prior result when options change. The original contradiction, interval and threshold edges, absent replay, bad counts and mismatched identities are covered. A real-bundle normal response with an anomalous interval was rejected by the current client. | P1 used the offline runner. |
| M1 · Medium · Contribution-bearing witness round trip | **FIXED** | Task 7.2 reproduced replay failure because attributed execution telemetry contained floats rejected by the witness parser. Optional attribution now uses canonical hex before sealing and replay. The API decodes those fields for display. A regression verifies the final attributed bytes with the same semantic ID as the unattributed form and rejects a JSON float inserted in the telemetry. | P1 did not request attribution. |
| M2 · Medium · Worker lifetime on cancellation | **FIXED** | Task 7.2 reproduced early capacity release by cancelling the server task while its thread was still running. Both upload and EvidenceCore now wait for their actual worker to finish, including under repeated direct task cancellation. The storage lifespan drains active workers before closing. Event-controlled ASGI regressions cover cancellation, cross-workflow 429 responses, teardown and upload file lifetime. | P1 used an offline runner without HTTP worker slots. |
| M3 · Medium · Lost index warnings | **FIXED** | Task 7.2 removed the warning array from a disposable index and fresh strict generation certified. Ingest and replay now share the rules for uncertain completeness, multi-block exclusions, zero eligible events and unknown templates. Missing or contradictory warnings produce an integrity failure. Disposable tests verify fresh generation and retained-witness rejection in both trust policies through the production engine. | The inspected P1 warnings were present. The new check does not reinterpret saved receipts. |
| M4 · Medium · Pooled integrity evidence | **MITIGATED WITH DOCUMENTED LIMITATION** | The saved B1 eligible-only integrity suite pooled 13 trusted-local and one strict case. The results guide now states that scope. The new warning-loss probes use production joint in both policies, and existing strict source mutation coverage passed. The historical suite still supports the declared pooled gate only. | Preserves gate 2 and its original denominator. A broader claim would need a prospectively scoped fault matrix. |
| M5 · Medium · Incidental lines overlap the final selection | **MITIGATED WITH DOCUMENTED LIMITATION** | The audit found 1,237 acquisition-time incidental intersections for local warm online joint, with 879 outside the final witness. The current guides state that incidental lines can be credited later. Use the saved ranges for disjoint final nonselected counts. Receipt fields retain the acquisition-time meaning. | No effect on bytes, calls, repeated reads or P1 gate totals. |
| L1 · Low · First-process and first-access terminology | **FIXED** | The results guide distinguishes 3,584 first-process requests per policy from the 224 flagged first analysis accesses. Operating-system cache state remains uncontrolled. | The warm-only gates and stored schedule are unchanged. |
| L2 · Low · Setup instructions | **FIXED** | The README separates lightweight ingestion from the complete pinned demo and test installation. It specifies Windows x86-64 CPython 3.12.14 and `.[backend-test,advanced]`. Checks ran in the existing pinned environment. A fresh standalone install remains unverified. | Setup clarification only. The historical reproduction procedure checks the original binaries as well as their versions. |
| L3 · Low · Hidden index work | **MITIGATED WITH DOCUMENTED LIMITATION** | The audit's SQLite query plan showed a covering-index scan for the combined line-extrema query, despite one returned row. The guides now separate indexed work, elapsed time and source-read budgets. The bound on application-level reads has the same meaning. | P1 SQL counters remain measures of returned data. No inference about SQLite pages or physical I/O follows. |

## Numerical profile and witness compatibility

The reference scorer still uses the fitted float32 sparse scaler and binary Logistic Regression. Its `predict_proba` path delegates to `LinearClassifierMixin._predict_proba_lr`, which calls SciPy's binary64 `expit`. The current profile checks the live callable identity and hashes the `_special_ufuncs` compiled artifact, the `_ufuncs` re-export and the Python dispatch modules. The fingerprint retains the original Python, NumPy and sparse kernel identities, fitted scaler and sparse scaling modules, CPU capabilities, rounding checks and single-threaded library identities. It encodes named content digests, independent of installation paths. Binary digests are cached for the process. Treat the loaded environment as immutable and restart after installing or replacing dependencies.

The observed current Windows runtime ID was `485f02e6fa94fe61791277d1d5f29fa5c5bb1ca04978feda281da8bf942649cb`. A different supported build can produce a different ID. The verifier checks the complete claimed profile before scoring the completion box and returns `unsupported_input` on a mismatch or missing implementation. The profile is part of the semantic digest. Original `/1` witnesses retain their identity and require the historical source and environment. Generate a fresh witness under `/2` to use the current release. The score comparison remains `score >= threshold` for anomaly and `score < threshold` for normal.

## Verification

| Command | Result |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest --tb=short` | 320 passed in 233.97 s, comprising the original 311 and nine added cases. |
| `.\.venv\Scripts\python.exe -m ruff check .` | Passed. |
| `.\.venv\Scripts\python.exe -m pip check` | No broken requirements. |
| `npm.cmd test` from `frontend/` | 47 passed in four files in 35.30 s, comprising the original 34 and 13 added cases. |
| `npm.cmd run typecheck`, `npm.cmd run lint`, `npm.cmd run build` from `frontend/` | All passed. Vite 8.4.2 built 2,399 modules. |
| `git diff --check` and new-file whitespace check | Passed. |
| `git check-ignore -v` | Eight representative virtual environment, secret, dataset, model, Node dependency, build and cache paths matched. |

The existing `tests/evidencecore_smoke.py` completed on the primary bundle with new synthetic uploads and independent replay. The deployed threshold was exactly `0.9978576646369541` (`0x1.fee733275b788p-1`). A separate TestClient smoke used the existing `tests/evidencecore_web_fixtures.py` cases and the real API.

| Real-bundle HTTP check | Observed result |
| --- | --- |
| Anomalous partial | Certified 2 of 5 records. Exact original score `0x1.ffe231cfc7081p-1` (0.9997726026663402). |
| Normal partial | Certified 1 of 4 records. Exact original score `0x1.4ffba715136dbp-5` (0.041013552029296206). |
| Strict index-only | Certified 0 of 3. Whole source hashed in generation and replay. |
| Full fallback | Certified 2,049 of 2,049. The response included 24 references and marked them truncated. |
| Budgeted full case and altered strict source | `budget_exhausted` and `integrity_failure` respectively, with no certificate or proof. |
| Ordinary multipart upload and drill-down | HTTP 202, completed analysis, four eligible records and successful EvidenceCore investigation. Exact reference links resolved to the indexed records. |
| Independent replay of final attributed witness | `verified` under `/2`. A synthetic envelope carrying the exact historical `/1` profile produced `unsupported_input`. |

The current TypeScript API client accepted those six actual HTTP summaries from the isolated smoke and returned `invalid_evidencecore_response` for the normal response with a contradictory interval. The frontend suite also verifies the certified, index-only, full and failure presentation, stale navigation and manual retry availability. These were in-process HTTP checks and browser-DOM tests. A live post-fix browser exercise and an independent review remain separate gates.

## Historical reproduction

- The manifest records the pre-harness commit `4afdf5b`. The evaluated harness was introduced by `c6c37eae1759e42615265bfa50548dda7f949ab1`. Use **`9b5ac36dc273535e214782c4d841129004039526`** for the evaluated sources, four frozen protocol files and both staged runner tools together. All 83 entries matched their declared SHA-256 and lengths in this task.
- Use the original Windows 11 x86-64 build (`10.0.26300`), CPython 3.12.14 (`main, Aug 25 2026, 14:01:42`, MSC v.1944 AMD64), NumPy 2.2.6, SciPy 1.15.3, scikit-learn 1.7.2, Joblib 1.5.2, threadpoolctl 3.6.0 and SQLite 3.53.1. The freeze also binds detected CPU features, the exact binaries and single-threaded profile, 12 logical CPUs and the Balanced power scheme. The historic evaluator is `canonical-single-csr/1` with runtime ID `0ab13bdcd29f9f6cebbcc4d91f11152ddac8ddf7888230983a580c12bff493c2`. Reuse the original environment or one whose build identities pass the historical scope check.
- Keep the logs, data, primary bundle, manifest, checkpoint and working receipts at their existing external locations. Only source needs a separate checkout. The manifest is `3400b8cfe6da063e1ac2fe94416271d95fab5a6d034a20a3f62015dfdbbee489`, the model is `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017`, the feature schema is `60d3a71e6143e3da085515e0ef14f94500008ca0008685eba2ea504aac3cf190` and the final ML evaluation is `91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a`.

From the current checkout in a dedicated PowerShell session, use the original interpreter and a detached source worktree. The frozen sources have LF bytes except for the CRLF checkout of `tests/unit/conftest.py`.

```powershell
$historical = 'C:\Users\LENOVO\.codex\worktrees\evidencecore-historical\LogIntel'
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
$env:LOGINTEL_HISTORY_ROOT = 'C:\Users\LENOVO\.codex\visualizations\2026\12\13\01a26f31-d6e9-7d93-a883-446b1d496720'
$env:LOGINTEL_HISTORY_DATA = 'C:\Users\LENOVO\AppData\Local\LogIntel\data'
git -c core.autocrlf=false worktree add --detach $historical 9b5ac36dc273535e214782c4d841129004039526
if ($LASTEXITCODE -ne 0) { throw 'Historical checkout was not created.' }
Set-Location $historical
$env:PYTHONPATH = Join-Path $historical 'src'
@'
from pathlib import Path
p = Path("tests/unit/conftest.py")
p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
'@ | & $python -B -
if ($LASTEXITCODE -ne 0) { throw 'Historical line-ending preparation failed.' }
@'
import os
from pathlib import Path
from tools.evidencecore_7_1b import load_scope

private = Path(os.environ["LOGINTEL_HISTORY_ROOT"])
load_scope(private / "evidencecore-7.1a-freeze" / "manifest.json",
           Path(os.environ["LOGINTEL_HISTORY_DATA"]), private / "evidencecore-7.1b-results",
           "a5337190f243c8d2dd01b5d025bad92892791cac426d22cc6707f23c10de3e88")
print("Frozen historical scope, implementation, workload, model and runtime verified")
'@ | & $python -B -
```

This task ran the same read-only scope check from a byte-matched export of the 83 historical files. It verified the frozen workload, model and runtime without opening the working receipts. The P1-only archive, report JSON and full ID inventory separately matched their pinned SHA-256 digests. Use the P1-only checkpoint for historical analysis. A separately authorized resume would use the historical runner and interpreter with the original scope and working directory arguments in the [P1 results](../evidencecore_benchmark_results.md#private-artifacts-and-future-commands).

P1 recorded 50,176 requests, 46,592 independently checked acceptances, zero invalid acceptances observed and exact original score and decision parity. The original gates passed nine and failed five under each policy. Under trusted-local, online joint cost 14.34% more to generate than B3 one-pass. Additional incremental calls and guard bytes account for 92.54% of that gap. The lower warm median latency remains exploratory. The prespecified cost improvement failed, and general acquisition-efficiency superiority, inventive step and patentability remain unestablished. P2 remains at 204 committed receipts with unanalyzed outcomes. P3 remains at zero. The corrected application's evidence comes from the targeted regressions and development smoke above.

## Changed files

| Area | Files |
| --- | --- |
| Numerical proof and witness generation | `src/logintel/explainability/bounds.py`, `src/logintel/explainability/planner.py`, `src/logintel/explainability/evidence.py` |
| API, ingest and lifecycle | `src/logintel/api/analysis_pipeline.py`, `src/logintel/api/analysis_routes.py`, `src/logintel/api/evidencecore_routes.py`, `src/logintel/api/evidencecore_schemas.py`, `src/logintel/api/main.py`, `src/logintel/api/storage_workers.py` |
| React and API client | `frontend/src/api/client.ts`, `frontend/src/api/evidenceCoreTypes.ts`, `frontend/src/features/investigation/EvidenceCorePanel.tsx`, `frontend/src/pages/Session.tsx` |
| Regression tests | `tests/unit/test_evidencecore.py`, `tests/unit/test_evidencecore_api.py`, `frontend/src/test/evidencecore.test.tsx` |
| Documentation | `README.md`, `ROADMAP.md`, `PROGRESS.md`, `docs/audits/final_remediation.md`, `docs/evidencecore.md`, `docs/evidencecore_benchmark.md`, `docs/evidencecore_benchmark_results.md`, `docs/investigation_api.md` |

The local implementation gate has no unresolved audit blocker. The trust policies still assume a correct, controlled index and neither bounds whole-index work. The post-fix independent verification and final project review remain the release sign-off gates.
