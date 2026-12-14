# EvidenceCore investigation and verification

EvidenceCore certifies the frozen label of one scorable session from a completed LogIntel upload. It proves that every independent deletion of unverified eligible occurrences from that session preserves the stored label on the same pinned reference scorer. A witness credits unique physical occurrences. The trusted index establishes the ceiling on observed eligible counts. Uploaded history can be incomplete. Signed contributions describe evidence for the model's prediction. Ground truth and operational causality require separate evidence.

## Mechanism

- `evidence.py` reconciles unpaginated session-template counts, eligible and excluded block associations, physical spans, timestamps, severity, distinct templates and the unknown-bucket total. It uses the existing analysis store, read-only SQLite snapshot, shared template mapping and HDFS parser. One unknown feature can represent multiple distinct template IDs. Selected records are reparsed and SHA-256 covers their full original bytes, including a terminator when present.
- `bounds.py` builds canonical one-row float32 CSR through the shared builder and first reproduces the full stored score bit for bit. It computes exact dyadic real logit bounds from the fitted scaler's float32 output and the fitted binary64 parameters. For the deployed proof it streams every admitted count tuple through the fitted scorer and records attained score extrema. The empty internal row and the zero-coefficient unknown column remain in the domain. Anomalies use the inclusive frozen threshold and normal labels use the strict comparison.
- `planner.py` greedily chooses helpful single records or consecutive pairs in source order. It ranks by capped adverse-bound gain per incremental cost, including guards, gaps and rereads. The default objective uses one unit per logical byte and 64 per read call. After each acquisition it tries the deployed proof. If planning cannot finish, affordable full fallback reparses all missing eligible records, reconciles the full aggregate and verifies the singleton. It also prices the prospective replay before the fallback.
- `witness.py` encodes versioned canonical UTF-8 JSON. The semantic identity binds provenance, exact binary64 hex values, both vectors, record identities and digests, the arithmetic profile and the trust mode. Execution receipts are separate from the semantic hash. `verifier.verify` independently reopens the analysis, reconstructs the ceiling and prediction, revalidates the selected byte ranges and exhaustively rechecks the count box. It can enforce a caller-retained witness ID. The digest identifies the object and provides no origin authentication.
- `planner.generate` returns a successful `index_only`, `partial` or `full` witness only after successful independent replay. Bounded failures return a reason and execution receipt. The common executor also supports fixed-set coalescing, contribution-ranked singletons and pairs, lowest-byte selection, metadata simulation followed by one-shot retrieval, and eligible-only full indexed retrieval. `oracle.py` provides an independent row-construction check and an exact small fixed-set cost reference for up to 12 eligible lines.

The Windows x86-64 smoke used the frozen CPython 3.12.14 environment and primary bundle `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017`. The numerical profile checks bundle-pinned versions, nearest-even rounding, gradual underflow and single-threaded libraries. The fingerprint includes CPU dispatch features and hashes of the relevant implementations. Replay requires the same profile. The x86-64 Linux path has no development smoke measurement. On the pinned Windows build, the immediate predecessor of the computed logit threshold still scored exactly at the inclusive threshold `0x1.fee733275b788p-1`. The 87th predecessor scored `0x1.fee733275b786p-1`. Real logit comparisons guide candidate selection. Only deployed enumeration authorizes a certificate.

## Trust and limits

The corrected application uses `canonical-single-csr/2`. It requires scikit-learn's active binary sigmoid to be the compiled SciPy `_special_ufuncs.expit` and hashes that artifact plus the Logistic Regression Python implementation alongside the existing runtime dependencies. Build hashes are cached in each process. Install dependencies before starting the application and keep the environment immutable while it runs. Restart after changes. Missing implementations and mismatched profiles produce `unsupported_input`. Evaluator `/1` witnesses retain their original identity and replay only through the pinned historical implementation and runtime. The 13 December measurements below used `/1`. See the [remediation and historical instructions](audits/final_remediation.md).

- `trusted-local` relies on controlled immutable storage, the original ingest digest, catalog/index binding, a read-only snapshot, final source-handle and path checks, and exact selected-record reparsing. A pre-generation same-size, restored-mtime change that preserves the normalized event can escape detection.
- `whole-source-hash` hashes the full same open handle before crediting evidence in generation and replay. It rejects a digest mismatch and charges both scans. Budget exhaustion preserves that policy. Both modes rely on original index completeness.
- Newly ingested indexes persist the original parser cap in an additive table. Legacy indexes use the accepted-record mode with a supported 1 MiB payload maximum. That mode relies on the historical eligibility flag and cannot audit the cap that excluded old records.
- Default per-phase limits are four times source length plus 256 KiB, four times physical line count plus 256 read calls, and the lower of physical line count and 65,536 selected records. The alternate condition permits 8 KiB, 8 calls and 16 records per phase. Witness input is limited to 16 MiB, with a 65,536-entry bound on reconciled template or severity cardinality. Limits can be tightened for development. Oversized representations can abstain even when source I/O alone fits.
- The numerical limit is 256 completions per box and 4,096 scorer calls per phase, including original-score parity. Generation reserves a row for full fallback. The CPU planner allows 2,048 associated postings and 64 rounds. Fresh coalescing uses a 128 KiB guarded span with bounded adjacent reads for longer mandatory records.
- Receipts count file read attempts, actual returned logical bytes, seeks, failures, guards, gaps, repeated bytes and incidental lines. Incidental lines are counted at acquisition time and can overlap the final selected records. SQL row counts and compact payload bytes describe returned metadata. The query for both line extrema scans the covering index and returns one row. Source-read budgets do not bound the index work or elapsed time. SQLite VFS traffic and actual disk IOPS are unmeasured.

## Offline reproduction

Use the configured trusted model bundle and analysis directory. The CLI opens completed analyses read-only. Generation writes a new private witness file under local application data by default. `--output` selects an unused path outside Git, OneDrive and analysis or frozen-artifact storage. The witness includes source references and digests.

```powershell
$python = '.\.venv\Scripts\python.exe'
$env:LOGINTEL_DATA_DIR = 'C:\Users\LENOVO\AppData\Local\LogIntel\data'
$smoke = Join-Path $env:LOCALAPPDATA ('LogIntel\evidencecore-smoke-' + [guid]::NewGuid().ToString('N'))
& $python tests/evidencecore_smoke.py $smoke

$env:LOGINTEL_ANALYSIS_STORAGE_DIR = Join-Path $smoke 'analyses'
$r = Get-Content -Raw (Join-Path $smoke 'results.json') | ConvertFrom-Json
$analysis = $r.anomalous_partial.analysis_id
$expected = $r.anomalous_partial.result.witness_id
$witness = Join-Path $smoke 'cli-anomalous.json'
& $python -m logintel.explainability.cli generate --analysis $analysis --session blk_620 --trust trusted-local --output $witness
& $python -m logintel.explainability.cli verify --analysis $analysis --session blk_620 --trust trusted-local --expected-witness-id $expected $witness
```

Use `--help` on either command for resource overrides. Exit codes are 0 for success, 2 for command-line usage, 3 for integrity failure, 4 for unsupported input, 5 for unscorable, 6 for budget exhaustion, 7 for numerical ambiguity, and 8 for insufficient evidence. Fresh ingest assigns a new analysis ID, so rerunning the smoke creates new witness IDs. Repeated execution on the same immutable analysis, selected set and runtime produces the same semantic ID.

## Development measurements on 13 December 2026

The smoke used five newly persisted synthetic uploads. A separate straight-line reparse and the bundle prediction matched the exact stored score and decision for each success. Independent exhaustive scoring with a separate CSR construction matched the attained interval for every accepted box. A fresh verifier invocation also accepted each original successful witness. One observed generation and its mandatory replay are reported per case. Rows include original-score parity. Generation can check multiple boxes, including rejected ones. Each timing includes metadata, scorer and source work. The first generation includes numerical fingerprint setup.

| Case | Selected / eligible | Generation bytes / calls / rows | Replay bytes / calls / rows | Admitted rows | Generation / replay / end-to-end ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Anomalous partial `blk_620` | 2 / 5 | 143 / 1 / 25 | 143 / 1 / 7 | 6 | 536.568 / 34.620 / 571.262 |
| Normal partial `blk_621` | 1 / 4 | 115 / 1 / 21 | 115 / 1 / 9 | 8 | 37.342 / 33.791 / 71.212 |
| Index-only normal `blk_622` | 0 / 3 | 0 / 0 / 7 | 0 / 0 / 7 | 6 | 35.330 / 32.199 / 67.595 |
| Full fallback, box cap 1 `blk_620` | 5 / 5 | 359 / 2 / 2 | 358 / 1 / 2 | 1 | 33.045 / 33.093 / 66.217 |
| Strict hash index-only `blk_622` | 0 / 3 | 276 / 1 / 7 | 276 / 1 / 7 | 6 | 34.468 / 31.236 / 65.773 |
| Joint synthetic layout `blk_624` | 2 / 4 | 144 / 2 / 25 | 180 / 1 / 5 | 4 | 38.246 / 32.687 / 71.012 |
| Contribution selection with one-shot coalescing `blk_624` | 1 / 4 | 627 / 1 / 25 | 627 / 1 / 7 | 6 | 40.305 / 32.733 / 73.119 |

| Witness | Stored score in canonical binary64 hex | Witness ID |
| --- | --- | --- |
| Anomalous partial | `0x1.ffe231cfc7081p-1` | `20a8c7965ea922d53c76887d11f53a032810ed274cd3713e4491aefaabaf8885` |
| Normal partial | `0x1.4ffba715136dbp-5` | `2eff8acd55a9d1244b11d844207281c2fa65f51bc65466bb16727b77f37afb0a` |
| Index-only normal | `0x1.54ff5acbec0abp-14` | `564da0456894e3fdbdd79cab5d94387433c4a8be78f721cc17ced1add894e767` |
| Full fallback | `0x1.ffe231cfc7081p-1` | `4ca106888ea72d2c0120e2beda18ebc5a0865b680722cb2626a835c93bfca921` |
| Strict hash index-only | `0x1.54ff5acbec0abp-14` | `48d46426a4b120bd9535048e79e18fb0f3c9d98e24e0077943902f8fe494f64d` |
| Joint synthetic layout | `0x1.0000000000000p+0` | `61ffcfd8edd7cbd79efa2f9eff582050f5c8733aec662b022381b9003f89ea5c` |
| Contribution synthetic layout | `0x1.0000000000000p+0` | `e88011faf670ee212a0ca5ef14e830bf0ce30cb392ca038143bc58c0e7481b9c` |

The joint planner spent 272 byte-equivalents in generation and 516 including replay. Contribution selection with one fresh coalesced pass spent 691 and 1,382 respectively. The offline fresh guarded-cover oracle priced the two short records at 244. The layout was constructed for development. Workload coverage, warm latency and comparative improvement still require the prespecified benchmark.

A zero-byte cap produced `budget_exhausted` with zero source calls and 19 score rows on the anomalous upload. The same cap in strict mode refused the required hash before reading. Inflating an indexed count produced `integrity_failure` before any raw read or score call. On an isolated disposable upload, a same-size, restored-mtime edit of a normalized-away IP preserved the trusted-local index-only witness. Strict generation and independent replay of the original strict witness both rejected it after one 276-byte hash read. The CLI reproduced the anomalous semantic ID in separate processes and returned exit code 6 with a one-row replay budget.

The primary frozen bundle, dataset, model artifacts and evaluation remain read-only. The development smoke reads synthetic files and the verified bundle. Task 7.1 retains the original [benchmark protocol](research/evidencecore_benchmark_plan.md) and improvement gates.

## Task 6.3 browser verification

The web investigation calls the same planner and verifier with the lifespan-managed bundle and analysis store. Select **EvidenceCore**, open a completed analysis and block, choose the trust and budget, then generate. The certified panel presents the independent backend replay, exact prediction and proof, selected physical records, and their measured retrieval costs. The separate signed contribution chart uses the original reconciled row and fitted products. It presents the unknown column, intercept, exact-product logit reconstruction and its numerical comparison to the frozen decision function. See the [HTTP contract](investigation_api.md#evidencecore).

On 13 December 2026 the Chromium-based in-app browser ran against real loopback FastAPI and Vite servers and the verified primary bundle. Both partials used a single shared synthetic upload. The browser opened the exact selected record, moved between anomaly and normal sessions, refreshed a direct normal session URL, displayed exact model provenance, and uploaded a fresh synthetic log through the existing form. The proof panel was inspected at the default viewport and at 1,024 px and 390 px viewport overrides. The document width fit both narrow viewports. The retrieval table scrolled within its own region at the mobile width.

These are single browser-triggered observations. Score rows include the original-score parity call and admitted checks. Hashing bytes are included in logical source bytes. Durations come from backend receipts.

| Browser result | Selected / eligible | Generation bytes / calls / score rows | Replay bytes / calls / score rows | Admitted completions | Generation / replay / total ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Anomalous partial `blk_6301` | 2 / 5 | 145 / 1 / 25 | 145 / 1 / 7 | 6 | 231.737 / 37.387 / 269.210 |
| Normal partial `blk_6302` | 1 / 4 | 116 / 1 / 21 | 116 / 1 / 9 | 8 | 47.861 / 37.613 / 85.569 |
| Strict hash index-only `blk_6303` | 0 / 3 | 279 / 1 / 7 | 279 / 1 / 7 | 6 | 40.379 / 33.212 / 73.672 |
| Full fallback `blk_6304` | 2,049 / 2,049 | 147,529 / 2 / 2 | 147,529 / 2 / 2 | 1 | 121.044 / 145.557 / 270.396 |
| Budgeted `blk_6304` | 0 / 2,049 | 0 / 0 / 1 | Unstarted | — | 58.095 / — / — |
| Strict source edit `blk_6305` | 0 selected | 187 / 1 / 1 | Unstarted | — | 43.922 / — / — |

The partials preserved stored scores `0.9997726026663402` and `0.041013552029296206` and the exact threshold `0.9978576646369541`. The strict index-only result read and hashed 279 bytes once per phase and credited zero records. Full fallback displayed 24 references with its full selection count. The budgeted request and the restored-mtime source edit returned typed failures. The anomalous browser witness ID was `fb82c2d57e28f53a3afa0736be9b752dd0e493f08b18d16a1212e8cad0ed0d1f`. These measurements cover constructed local examples. Comparative retrieval and latency claims require Task 7.1.

### Reproduce the browser run

Run these commands from the repository root. The fixture generator creates a new private catalog from synthetic inputs and seeds the full fallback and disposable source-edit conditions. The app serves on loopback with the pinned bundle.

```powershell
$python = '.\.venv\Scripts\python.exe'
$env:LOGINTEL_DATA_DIR = 'C:\Users\LENOVO\AppData\Local\LogIntel\data'
$caseRoot = Join-Path $env:LOCALAPPDATA ('LogIntel\evidencecore-web-' + [guid]::NewGuid().ToString('N'))
& $python tests/evidencecore_web_fixtures.py $caseRoot
$env:LOGINTEL_ANALYSIS_STORAGE_DIR = Join-Path $caseRoot 'analyses'
$env:LOGINTEL_CORS_ORIGINS = 'http://127.0.0.1:5263'
$env:LOGINTEL_PORT = '8203'
& $python -m logintel.api
```

In a second terminal start Vite, then open [the local workspace](http://127.0.0.1:5263).

```powershell
Set-Location frontend
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8203/api/v1'
npm.cmd run dev -- --host 127.0.0.1 --port 5263 --strictPort
```

Open the two sessions in `evidencecore-partials.log` with the standard trusted-local settings. Use whole-source hash for `evidencecore-index_only.log` and the disposable `evidencecore-corrupt.log`. On `evidencecore-full.log` run standard and budgeted investigations separately. For a direct HTTP check, load `cases.json` from the case directory in another terminal and submit the same options.

```powershell
$cases = Get-Content -Raw (Join-Path $caseRoot 'cases.json') | ConvertFrom-Json
$case = $cases.anomaly
$url = "http://127.0.0.1:8203/api/v1/analyses/$($case.analysis)/sessions/$($case.block)/evidencecore"
Invoke-RestMethod -Uri $url -Method Post -ContentType 'application/json' -Body '{"trust":"trusted-local","budget":"standard"}'
```

The browser summary is ephemeral. The offline CLI remains the complete witness format and independent exact-object verifier. Both paths require the original trusted count ceiling and use the supported numerical profile. The Task 6.3 browser gate was measured on Windows x86-64.
