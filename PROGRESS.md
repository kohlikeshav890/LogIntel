# Project progress

## 9 December 2026 · Task 1.1 complete

Initialized the empty Git repository. Added the project specification, architecture, roadmap, draft API contract, contributor instructions, and research and local storage guides. Created the `src`-layout package with setuptools, version `0.1.0`, and a package identity smoke test.

The foundation uses the standard library at runtime. The development extra contains pytest and Ruff. Python 3.11 is preferred. The local verification used the bundled Python 3.12.14 because the Windows launcher found no installed interpreters.

### Verification

| Command | Actual result |
| --- | --- |
| `git --version` | Git `2.51.0.windows.1`. |
| `python --version` and `py --list-paths` | WindowsApps Python alias failed with “The file cannot be accessed by the system.” The launcher reported “No installed Pythons found!” |
| `& $bundledPython --version` and `& $bundledPython -m venv .venv` | Python `3.12.14` from the locally bundled interpreter. Created the project virtual environment. |
| `git init` | Initial sandboxed call returned `.git: Permission denied`. The approved retry initialized the repository at the workspace root. |
| `python -m pip install -e '.[dev]'` using the virtual environment | Initial sandboxed call failed resolving PyPI with `[Errno 11001] getaddrinfo failed` and `No matching distribution found for setuptools>=64`. |
| `python -m pip --isolated install --index-url https://pypi.org/simple -e '.[dev]'` using the virtual environment | Approved retry installed editable `logintel 0.1.0`, pytest `9.2.0`, Ruff `0.17.6`, and their dependencies. |
| `python -c "import logintel; print(logintel.__version__); print(logintel.__file__)"` using the virtual environment | Printed `0.1.0` and the package path under `src/logintel`. |
| `python -m pip check` using the virtual environment | No broken requirements found. |
| `python -m pytest` using the virtual environment | One test passed. |
| `python -m ruff check .` using the virtual environment | All checks passed. |
| `git status --short --untracked-files=all` and `git check-ignore` | Task files are untracked and unstaged. Ten generated or local paths are ignored. Five fixture, documentation, and example configuration paths are visible to Git. |

### Pending work

Verification passed on Python 3.12.14. Python 3.11 is unavailable locally and remains untested. The API contract, training and inference pipelines, and React investigation workflow remain planned. Local dataset integrity, session coverage, and experiment metrics remain unmeasured.

## 9 December 2026 · Task 1.2 complete

Implemented and exercised the standard-library dataset CLI. It uses the explicit data directory, then `LOGINTEL_DATA_DIR`, then the platform default. It verifies the official archive MD5 before publication, validates ZIP paths and size limits before staged extraction, and streams verification of the required files. Existing files are checked against the trusted archive before updating the versioned manifest.

### Acquisition and verification

- Ran `.\.venv\Scripts\python.exe -m logintel.ingestion.dataset --data-dir (Join-Path $env:LOCALAPPDATA 'LogIntel\data')` with scoped network and local-storage permission. Downloaded and verified the official 186,645,559-byte ZIP. Actual and published MD5 matched at `76a24b4d9a6164d543fb275f89773260`. The first run took 346.516 seconds including 6.719 seconds for inspection.
- Listed the verified ZIP with `python -m zipfile -l`. Found eight entries, including the publisher's README, `HDFS.log` (1,577,982,906 bytes), and `preprocessed/anomaly_label.csv` (18,637,554 bytes). Retained the archive contents and added the LogHub dataset notice.
- Observed 11,175,629 log lines, 575,061 distinct labelled blocks, 558,223 normal labels, and 16,838 anomalous labels (2.928037%). All four counts matched the published reference values. Invalid labels, invalid block IDs, malformed rows, duplicate rows, duplicate block IDs, and conflicting duplicate IDs were each zero. The CSV header was `BlockId,Label`. All five sampled records matched the expected header shape.
- Reran the same CLI with `--inspect`. It reused the verified ZIP and extracted files without network access, passed in 6.797 seconds including 6.266 seconds for inspection, and refreshed `%LOCALAPPDATA%\LogIntel\data\HDFS_v1\dataset_manifest.json`. The manifest includes provenance, both SHA-256 hashes, relative paths, counts, sampled format, timestamps, timings, and attribution.

### Environment and repository checks

- Reused the Python 3.12.14 virtual environment. Its `pyvenv.cfg` points to the Codex-bundled interpreter in `%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe`. The environment depends on that path and should be recreated after moving to another machine or losing the base interpreter.
- Ran `python -m pytest` with the project virtual environment. All 23 tests passed. `python -m ruff check .` passed and `python -m pip check` found no broken requirements. The tests use synthetic ZIPs and mocked network responses.
- Checked Git status, tracked paths, and ignore rules. The dataset, partial files, local environment, and generated artifacts are absent from tracked files.

Verification is complete for the pinned HDFS v1 archive. An altered cached file produces a verification error and requires a clean data root or a user-managed repair.

**Next task · HDFS raw log parsing and normalization.**

## 9 December 2026 · Task 2.1 complete · HDFS raw log parsing and normalization

Added a strict UTF-8 header parser, slotted success and failure records, ordered distinct block extraction, and versioned deterministic normalization. The same one-record parser backs the bounded file iterator. The diagnostics CLI reconciles physical-line and block-ID counts, keeps bounded previews and template cardinality, and checks complete scans against the Task 1.2 manifest.

### Verification

- Inspected 70 records across seven bounded regions of the verified raw log before implementation. Used the existing local dataset and Python 3.12.14 virtual environment. The audit read the raw log and manifest without opening the label CSV.
- The initial `--max-lines 100000` audit revealed a normalization error for addresses attached to `:Transmitted`. Corrected endpoint handling and added a regression case. The corrected run scanned 100,000 physical lines in 3.248 seconds at 30,789 lines per second. It parsed all 100,000 lines, each with one distinct block ID, and found 20 distinct template IDs. The report records `complete: false` and is stored externally as `HDFS_v1/parser_diagnostics_first_100000_final.json`.
- Ran `.\.venv\Scripts\python.exe -m logintel.ingestion.diagnostics --data-dir <verified-external-root>` for the full scan. Exit code was `0`. It parsed all 11,175,629 physical lines in 313.757 seconds at 35,619 lines per second. Every line had one distinct block ID. Failure, no-block, multiple-block, unexpected-severity, and out-of-order timestamp counts were each zero. The audit found 140 distinct template IDs across nine components. `HDFS_v1/parser_diagnostics_full.json` records `complete: true` and confirms the manifest SHA-256 and physical-line count.
- Independently loaded both reports and reconciled total, parsed, and failed lines, block-ID categories, severity, and component counts. The full scan covered all 1,577,982,906 bytes and matched the verified log SHA-256. Peak memory was unmeasured.
- Ran `.\.venv\Scripts\python.exe -m pytest` on the full suite. All 68 tests passed, including the 23 existing tests. `.\.venv\Scripts\python.exe -m ruff check .` passed, and `.\.venv\Scripts\python.exe -m pip check` found no broken requirements. Independent Python processes with `PYTHONHASHSEED` values `11` and `211` produced the same template ID.
- The sandbox redirected `%LOCALAPPDATA%` and denied writes to the existing external data directory. Used an explicit `--data-dir` to resolve the established manifest and scoped execution permission to publish reports externally.
- Ran `git status --short --untracked-files=all`, `git ls-files --cached`, `git diff --check`, and `git check-ignore -v`. Only Task 2.1 source, documentation, and tests appear as repository changes. The dataset, diagnostics, and local environment are outside Git. Ignore rules cover equivalent generated paths under the checkout.

**Next task · Task 2.2 — Memory-efficient block sessionization and intermediate storage.**

## 9 December 2026 · Task 2.2 complete · HDFS block sessionization

Implemented shared block aggregation, an offline SQLite store with separately streamed ground truth, source checksum verification, and a build and inspection CLI. Database schema `1` retains timestamp and source-line extrema, total events, and sparse template and severity counts per block. The full store records the source scope so downstream split generation can distinguish it from a partial audit.

### Verification

- Ran `.\.venv\Scripts\python.exe -m pytest`, `.\.venv\Scripts\python.exe -m ruff check .`, and `.\.venv\Scripts\python.exe -m pip check` using the existing Python 3.12.14 environment. All 88 tests passed, including the 68 existing tests. Ruff passed and pip reported no broken requirements. The initial sandboxed tests rejected Windows hard-link publication. Publication now uses no-clobber rename on Windows, and the concurrent-output and interruption tests pass.
- Ran `.\.venv\Scripts\python.exe -m logintel.ingestion.sessionize --data-dir <verified-external-root> --max-lines 100000`. The smoke test included all 100,000 events in two 50,000-line batches, yielding 7,940 observed sessions, 7,940 matches, and 567,121 labels without sessions in the bounded scope. It stored 20 canonical templates. The build took 19.320 seconds, including verification of both complete source files and insertion of all labels. The database was 27,856,896 bytes, and the peak Windows process working set was 79,245,312 bytes. Retained the default batch size for the full build.
- Reopened the smoke-test database with `--inspect` and verified its checksum, partial status, per-session counts, source metadata, database integrity, and foreign keys. The SQLite database and matching report are in the external `HDFS_v1/sessionization` directory. Publishing there used scoped local-storage permission.
- Ran `.\.venv\Scripts\python.exe -m logintel.ingestion.sessionize --data-dir <verified-external-root>` with the default batch size. It exited `0` after 845.660 seconds at 13,215 physical lines per second. The raw-log and label SHA-256 values matched the source manifest. All 11,175,629 physical lines were included in 224 batches, with zero parser failures and zero block-category exclusions. The complete store is 572,231,680 bytes. Its peak process working set was 114,823,168 bytes, measured on Windows using `GetProcessMemoryInfo`.
- The full store contains 575,061 matched sessions and labels, with 558,223 `Normal` and 16,838 `Anomaly`. Both unmatched counts were zero. It stores 140 canonical templates, 4,170,736 block-template count rows, and 709,301 block-severity count rows. Per-session, global reconciliation, SQLite integrity, and foreign-key checks all passed.
- Ran `--inspect` on `sessions_v1_full.sqlite3`. It exited `0`, rechecked the database SHA-256 against the report, and reproduced the stored coverage and distribution statistics from the read-only database. The finalized database SHA-256 is `951b191d83861c256690527b9e80dd9db5991579af90ab4c229817e438db58cd`.
- Ran `git status --short --untracked-files=all`, `git diff --check`, and `git check-ignore -v`. Only Task 2.2 source, tests, and documentation are repository changes. Both database and report pairs are outside OneDrive and Git, and the default artifact paths are covered by the existing ignore rules.

**Next task · Task 2.3 — Leakage-safe data splitting and feature engineering.**

## 9 December 2026 · Task 2.3A complete · Audit remediation and dataset splitting

Separated database verification from current-source verification. Split eligibility requires both. Current log and label hashes match by logical role, size, and digest, with paths retained as provenance. Cached acquisition now compares each extracted source against the streamed SHA-256 of the corresponding pinned ZIP member. Replaced deprecated Windows reserved-path checking with portable device-name rules. Added direct in-memory and SQLite aggregation parity tests, source mutation and relocation tests, and ignore rules for SQLite, staging, and split outputs.

### Verification

- Used the existing Codex-backed Python 3.12.14 environment with SQLite 3.53.1. `.\.venv\Scripts\python.exe -m pytest` passed all 115 tests, including the original 88. `.\.venv\Scripts\python.exe -m ruff check .`, `.\.venv\Scripts\python.exe -m pip check`, and `git diff --check` passed. `git check-ignore` confirmed generated database, sidecar, staging, CSV, and manifest exclusions while preserving fixture and documentation paths.
- Rechecked the pinned ZIP and both required extracted files through `dataset.archive_digest`, `dataset.verify_digest`, and `dataset.inspect_dataset` in a read-only command. Each extracted SHA-256 matched its archive member and acquisition manifest. The existing dataset and full session database were reused. Independent hashing confirmed the full database still had SHA-256 `951b191d83861c256690527b9e80dd9db5991579af90ab4c229817e438db58cd`.
- Ran `.\.venv\Scripts\python.exe -m logintel.features.split_cli --data-dir <verified-external-root> --protocol both --seed 42`. The store passed strict schema-1 eligibility. Both protocols assigned all 575,061 eligible IDs exactly once, counting chronological exclusions as rows. The chronological split reproduced both audit cutoffs, all audited class and exclusion counts, and exact pattern-overlap session counts. It retained 438,985 sessions and excluded 136,076 at the boundaries. The stratified protocol retained all sessions with 345,037 train, 115,013 validation, and 115,011 test.
- Generation reported 129.335 seconds through membership hashing and 150,126,592 bytes of peak process working set. Reports and CSVs are in `HDFS_v1/splits/chronological_v1` and `HDFS_v1/splits/stratified_v1` in the external data root. The [splitting guide](docs/splitting.md) records distribution measurements, overlap, split IDs, and membership hashes.
- Ran `split_cli --inspect` for both protocols in a separate invocation. It regenerated identical membership SHA-256 hashes, stable split IDs, distributions, and pattern-overlap statistics. An independent ordered CSV-to-SQLite check reconciled all 575,061 blocks for each protocol. Seed 43 changed the full stratified membership hash while preserving per-class allocations. An inspection using the first-100,000-line database exited `1` for incomplete coverage and preserved that database's SHA-256.

The offline benchmark freezes `hdfs-regex-v1`. Future serving must canonicalize offset-bearing structured timestamps before session aggregation and preserve the unknown timezone semantics of raw HDFS logs. Future upload eligibility must account for temporal bounds affected by multi-block events and retain their evidence. Establish a standalone Python installation before final delivery. Feature Set C is a desirable future ablation of enhanced features with duration removed.

**Next task · Task 2.3B — Shared feature engineering and training-only vocabulary fitting.**

## 9 December 2026 · Task 2.3B complete · Shared sparse feature engineering

Added a shared aggregate-to-CSR transformer, frozen versioned feature schemas, and a feature CLI. It verifies existing source and split artifacts once per run and fits a separate training-only vocabulary per protocol. Each protocol stores Sets A, B, and C, with shared targets, row identities, and exact pre-vocabulary pattern flags. Model training begins in the next task.

### Verification

- Installed the optional `features` extra with the existing Python 3.12.14 virtual environment using `pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -e '.[features]'` and scoped network permission. NumPy 2.2.6 and SciPy 1.15.3 imported successfully. The base ingestion and splitting install remains standard-library only.
- Ran `.\.venv\Scripts\python.exe -m pytest`. All 133 tests passed, including the original 115. The synthetic raw-log smoke test compared SQLite and independently aggregated in-memory features for all three configurations under both protocols. It also checked sparse operation, output protection, and corrupted artifacts. `.\.venv\Scripts\python.exe -m ruff check .` and `.\.venv\Scripts\python.exe -m pip check` passed.
- Ran `.\.venv\Scripts\python.exe -m logintel.features.feature_cli --data-dir <verified-external-root> --protocol both --configuration all`. It published six bundles with 18 matrices under the external `HDFS_v1/features` directory. Chronological training selected 84 template IDs and stratified training selected 104. Chronological A/B/C dimensions are 85/91/90 and stratified dimensions are 105/111/110. Each partition matched the approved membership and class counts.
- The chronological validation partition contained 7 unknown events across 3 sessions and the chronological test partition had zero. Stratified validation had 26 unknown events across 10 sessions and test had 22 across 10 sessions. Both training unknown buckets were zero. The [feature guide](docs/feature_engineering.md) records every matrix shape and sparsity, semantic artifact IDs, and constant-column diagnostics.
- Generation took 165.696 seconds through staged numerical readback and configuration manifests. The complete feature output totals 42,086,605 bytes and peaked at 252,542,976 bytes of process working set. These are observed Windows measurements using `GetProcessMemoryInfo` for memory.
- A separate `feature_cli --protocol both --inspect` completed in 136.309 seconds. It reproduced all artifact IDs and verified all matrix values by canonical content hash. An independent CSV-to-SQLite and sparse matrix check confirmed row and target alignment, every row's count conservation, exact A/B/C projections, and pattern flags. The pinned session database and both original membership CSV hashes remain unchanged.
- `git status`, `git diff --check`, and `git check-ignore` confirmed that the generated feature artifacts and staging paths are excluded and that only Task 2.3B source, tests, dependency configuration, and documentation appear as changes.

**Next task · Task 3.1 — Baseline and machine learning training infrastructure.**

## 10 December 2026 · Task 3.1 complete · Baseline training and validation

Added verified train and validation loading, reusable sparse anomaly estimators, binary metrics, validation-only threshold selection, and staged external candidate publication. The primary chronological and secondary stratified runs each used the existing Set A files. Final selection and test scoring are deferred. The [training guide](docs/training.md) records exact settings, validation results, confusion counts, rarity coverage, runtimes, and reproduction commands.

### Verification

- Installed the optional stack in the reused environment from PyPI and ran `python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -e '.[dev,training]'`. The Windows run used Python 3.12.14, NumPy 2.2.6, SciPy 1.15.3, scikit-learn 1.7.2, Joblib 1.5.2, and threadpoolctl 3.6.0. Setup and external publication used scoped permissions. The installed base package still declares no unconditional runtime dependencies. The parser smoke test and all four base CLI help commands passed with numerical and ML imports blocked.
- Ran `python -m logintel.training.train_cli --data-dir <verified-external-root> --protocol both --configuration A --model all`. All eight candidates published under `HDFS_v1/experiments`. Chronological train and validation covered 272,902 and 51,065 rows. Stratified covered 345,037 and 115,013 rows. All four Logistic Regression fits converged. The run took 205.873 seconds, reaching 366,555,136 bytes of peak Windows process working set. Candidate directories total 22,661,292 bytes. Both observed BLAS pools and the OpenMP pool used one thread.
- Reopened all eight candidates in one `train_cli --inspect` invocation. Independently reproduced AP from precision-recall steps, ROC-AUC, selected thresholds, the Logistic Regression default decisions, confusion counts, and derived metrics from saved validation scores and original targets. All eight trusted local reloads reproduced the complete validation score arrays and decisions exactly. Saved validation row IDs and targets matched the original feature files byte for byte. Independent checks also reconciled Logistic Regression training counts and weights and the rarity tables' normal-only frequency totals.
- Hashes of all 56 original feature, split, and sessionization files matched before and after the benchmark and again during independent inspection. The database SHA-256 remains `951b191d83861c256690527b9e80dd9db5991579af90ab4c229817e438db58cd`. Chronological and stratified membership CSV SHA-256 values remain `8575752ad130913c647a48080c21e3633facbfdd0b6b62d24e863b0a7bc8f043` and `3918ff24fc77ef5767133bcc86bc48b8f34ed2a60afcd8fb7de8c172ce1c4090`. The unchanged-input inventory and experiment identities are in the external `HDFS_v1/experiments/task_3_1_run.json`.
- The first full test pass found that a live SQLite cursor masked two expected row-alignment errors during Windows scratch cleanup. Explicitly closed the cursor on both success and failure. `python -m pytest --tb=short` then passed all 161 tests, including the original 133. `python -m ruff check .`, `python -m pip check`, and `git diff --check` passed. Git status and ignore checks confirmed that the generated model, score, split, and feature paths and the local environment are excluded.

The local environment still uses the Codex-backed Python 3.12 interpreter. A standalone setup and Python 3.11 verification remain deferred. Complete-session validation and behavioural-pattern recurrence bound the interpretation of these results.

**Next task · Task 3.2 — Additional ML models, feature ablation and validation experiments.**

## 10 December 2026 · Task 3.2 complete · Advanced validation experiments

Added normal-only Isolation Forest, sparse Random Forest, and CPU histogram XGBoost to the existing training CLI. XGBoost uses one dense float32 fit input, bounded dense scoring batches, and native UBJSON. Ran the fixed 26-candidate suite and combined its validation results with the eight verified Task 3.1 candidates. The [advanced experiment guide](docs/model_experiments.md) gives exact configurations, all AP and F1 results, ablations, pattern subgroup support, and reproduction commands.

### Verification

- Installed the optional environment with `python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -e '.[dev,advanced]'`. The existing Windows environment ran Python 3.12.14, NumPy 2.2.6, SciPy 1.15.3, scikit-learn 1.7.2, Joblib 1.5.2, threadpoolctl 3.6.0, and XGBoost 3.1.3. `python -m pip check` reported no broken requirements. Feature, baseline, and scikit-learn tree imports passed with XGBoost imports blocked.
- Ran `python -m logintel.training.train_cli --data-dir <verified-external-root> --protocol both --suite task3.2`. The 26 new runs completed with zero failures or incomplete candidates. Wall time was 546.033 seconds, and the Windows peak process working set was 561,020,928 bytes. New candidate files total 79,643,167 bytes including 6,000,339 bytes of model state. All 34 candidate directories together total 102,304,459 bytes. BLAS was limited to one thread and tree fit used two workers. One-worker Random Forest score aggregation preserves exact score ordering across reloads.
- Ran `train_cli --protocol both --run-report <task_3_2_run.json> --compare <external-comparison-dir>` against the approved inputs and candidate root. It published Markdown and JSON for 34 completed candidates. The comparison reproduced AP, operating-point metrics, validation-only thresholds, feature ablations, and seen/unseen subgroups with verified row alignment. The chronological balanced Logistic Regression Set A score margin was 0.000180298202. Independent methodological scrutiny of that result remains the next gate.
- Independently recalculated validation metrics and selected and default decisions from the saved arrays and original validation targets. Reloaded all 34 trusted candidates and reproduced all validation scores and decisions exactly. Checked XGBoost's training-derived weights and measured adapter allocations, Isolation Forest's normal-only fit counts, and Logistic Regression scaler fit coverage. Rehashed 120 unchanged originals, including the dataset archive and extracted inputs, session database, split memberships, features, and Task 3.1 candidates. The database SHA-256 remains `951b191d83861c256690527b9e80dd9db5991579af90ab4c229817e438db58cd`.
- Ran `python -m pytest --tb=short` with all Task 3.2 dependencies installed. All 168 tests passed, including the original 161, with zero skips. `python -m ruff check .`, `git diff --check`, Git status, and ignore checks passed. Synthetic tests covered safe native reload failure and resume, exact dense zero semantics, and subgroup alignment against the training-pattern index.

All results come from train and validation partitions. No final detector has been selected, and test scoring remains deferred. The protocols share the HDFS population. Chronological validation shares 30,396 blocks with stratified training and 10,332 blocks with stratified validation. Probability calibration and the effect of high pattern recurrence remain limitations.

**Next task · Task 3.2R — Independent ML methodology and implementation audit.**

## 10 December 2026 · Task 3.3A complete · Audit remediation and frozen evaluation plan

Task 3.2R passed with required fixes on `634f534c96f8b148f4ba6f765fb0a575896f7c42`. Added a holdout-isolated selection path, full configuration and audited report checks, round-trip threshold display, an explicit always-normal dummy, and a versioned plan with exact AP tie-breaking. The [frozen plan guide](docs/final_evaluation_plan.md) records the chosen comparisons, exact thresholds, methodology, and deferred serving gates.

### Verification

- Ran `python -m logintel.training.final_plan --data-dir <verified-external-root> --output <external-evaluation-dir>`. Published plan `6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a` under `HDFS_v1/evaluations/task-3.3a`. Verified all 34 configurations, artifact hashes, validation row IDs, and validation decision vectors. Frozen detector APs were 0.9999999999999999 for chronological balanced Logistic Regression A and 0.9999260741134337 for stratified Random Forest B.
- Independently inspected the real plan with guards against SQLite connections and test numerical loading, recalculated exact rational AP rankings for both protocols, and reproduced all eight frozen validation score arrays and decisions on trusted reload. Chronological balanced Logistic Regression B and C tie at `1824175/1824446`. C has one fewer column. Independently reproduced the audit result that nine-decimal rounding changed 17 historical validation decision vectors. One ULP above the frozen chronological detector threshold loses one validation anomaly.
- Rehashed the 120 original files recorded in the Task 3.2 inventory, including the dataset, session database, split memberships, feature artifacts, and Task 3.1 candidates. All matched. All 34 original candidate report and model hashes also matched the pinned run inventories. Membership-only checks reproduced the chronological exclusions and overlaps with stratified train and validation.
- Ran `python -m pytest --tb=short`. All 175 tests passed, including the original 168. `python -m ruff check .`, `python -m pip check`, and `git diff --check` passed. Git ignore checks cover generated evaluation plans and staging paths.

Training and full-store recertification remain available as separate historical operations. Task 3.3A kept the original fitted candidate artifacts and thresholds. Test scoring remains deferred.

**Next gate · Task 3.3B — Final Test Evaluation and Deployable Model Bundle, subject to separate approval.**

## 11 December 2026 · Task 3.3B complete · Held-out evaluation and primary bundle

Verified the committed Task 3.3A checkpoint `f3f9ddf2e51826422939863a1473eaf5bb94c5f9` and the pinned plan `6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a`. The holdout-isolated gate verified all 34 candidate records and exact validation score and decision parity for the eight frozen comparisons. Inspection uses the recorded order without reranking. Added a separate final evaluator and a schema-bound primary bundle loader for future application integration.

### Verification

- Ran `python -m pytest --tb=short` with the existing virtual environment. All 182 tests passed, including the original 175. Ruff, `python -m pip check`, `git diff --check`, and Git ignore checks passed.
- Ran `python -m logintel.training.final_evaluate --data-dir <external-root> --expected-plan-id <frozen-id> --authorize-final-test --output <external-evaluation-dir>`. All eight comparisons published in `HDFS_v1/evaluations/task-3.3b` with evaluation ID `91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a`. The run took 29.940 s through readback verification and used 14,387,549 bytes. The source label checks queried only the approved test memberships. Independently recalculated AP, ROC-AUC, operating metrics, confusion counts, and all subgroup metrics from the saved arrays.
- The chronological principal scored 115,018 test sessions with AP 0.998948 and F1 0.997314. It detected 1,671 of 1,680 anomalies with zero false positives. The stratified principal scored 115,011 sessions with AP 0.999834 and F1 0.998218. The [final evaluation guide](docs/final_evaluation.md) records the eight comparisons, exact confusion counts, validation changes, subgroup support, and primary error diagnostics.
- Ran `python -m logintel.training.export_bundle --data-dir <external-root> --evaluation <external-evaluation-dir> --expected-plan-id <frozen-id> --authorize-final-test --output <external-bundle-dir>`. Published bundle `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017` at `HDFS_v1/model_bundles/logintel_primary_v1`. Export and verification took 12.811 s. The bundle uses 61,475 bytes and copies the original fitted pipeline. All 51,065 validation and 115,018 test scores and decisions matched exactly. Single-row and batch scores matched on five probe rows per partition, including the threshold-nearest rows. Signed logit reconstruction from actual float32 scaled values had zero observed error on both partitions. After 20 warm-ups and 250 timed calls, the prepared-row model-only median was 469.50 µs and p95 was 853.90 µs. See the [bundle guide](docs/model_bundle.md).
- Both artifact inspection CLIs passed. Rehashed the 120 input inventory files and verified all 34 original candidate directories and both original plan files against their previous checksums. No benchmark candidate was fit or selected again. Deployment and API work remain future steps.

EvidenceCore is reserved for future research and requires prior-art investigation, mathematical verification, and measured improvements. Complete-session HDFS scope, repeated patterns, cross-protocol overlap, label-rule uncertainty, and lack of calibration remain limitations.

**Next task · Task 4.1 — FastAPI Foundation and Model Loading.**

## 11 December 2026 · Task 4.1 complete · FastAPI foundation and verified model loading

Added the validated FastAPI factory, lifespan-managed model service, readiness and metadata routes, sanitized error responses, explicit CORS, loopback launcher, and API tests. The model service reuses the trusted bundle loader and retains the schema-bound scoring interface for the planned upload and investigation paths. The [backend guide](docs/backend.md) records the configuration, installed versions, exact HTTP response values, and local commands.

### Verification

- Installed `.[backend-test]` into the existing Python 3.12.14 virtual environment with `python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -e '.[backend-test]'`. The sandboxed attempt could not resolve PyPI. The scoped network retry succeeded. The final environment used FastAPI 0.166.0, Starlette 1.10.0, Pydantic 2.14.4, Uvicorn 0.56.0, and HTTPX2 2.18.1 with the original pinned numerical packages. An ingestion check imported the dataset and parser with optional web and numerical imports blocked and confirmed there are no unconditional package requirements.
- Ran `python -m pytest --tb=short` in the project environment. All 202 tests passed in 76.20 s, including the original 182 and 20 API cases, with zero skips and warnings. `python -m ruff check .`, `python -m pip check`, and `git diff --check` passed. Generated directories and model artifacts remain ignored.
- Started `python -m logintel.api` against the original pinned local bundle on `127.0.0.1:8000`. Readiness, metadata, Swagger UI, and OpenAPI returned HTTP 200. A separate process started from an isolated data root containing an exact copy of the four bundle files and passed the same requests. Time from process launch to first successful HTTP health request was 4.350 s for the original and 4.331 s for the copy. Lifespan verification took 0.025 s and 0.026 s respectively. Each measurement is one observed launch. Both temporary servers shut down cleanly.
- Both servers reported bundle `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017`, 85 columns, 84 known templates, and threshold `0.9978576646369541` at full precision. The HTTP summaries matched the bundle fields under final evaluation `91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a`. Test AP was 0.9989480686754402 with 1,671 TP, 113,338 TN, zero FP, and nine FN. This verification read the published metadata without rerunning the benchmark. All four original bundle file hashes matched before and after the checks.

Task 4.1 has no remaining verification blocker. The published bundle requires its recorded runtime, and standalone Python 3.11 serving remains unverified locally.

**Next task · Task 4.2 — Log Upload, Session Analysis and Evidence-Ready Storage.**

## 11 December 2026 · Task 4.2 complete · HDFS upload, analysis and evidence storage

Added bounded multipart intake, immutable source storage, persistent SQLite analysis summaries, exact per-line evidence ranges, and schema-bound scoring with the verified model. The upload request waits for completion and returns HTTP 202 with a status URL. Detailed investigation and structured prediction remain planned. See the [analysis guide](docs/analysis_storage.md).

### Verification

- Installed the optional backend with `python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -e '.[backend-test,advanced]'` in the existing Python 3.12.14 environment. Added python-multipart 0.0.34, and used SQLite 3.53.1 from Python's standard library. FastAPI 0.166.0, Starlette 1.10.0, Pydantic 2.14.4, Uvicorn 0.56.0, HTTPX2 2.18.1, and the frozen numerical runtime were reused.
- Ran `python -m pytest --tb=short`. All 225 tests passed in 92.33 seconds, including the original 202 and 23 added cases. The initial targeted run exposed that TestClient coalesced the request stream. The regression test now feeds separate ASGI chunks through HTTPX2's ASGI transport and verifies spool cleanup. `python -m ruff check .`, `python -m pip check`, `git diff --check`, and Git ignore checks passed.
- Started `python -m logintel.api` with the real pinned bundle and temporary external analysis storage on `127.0.0.1:8000`. The loopback harness used Python's standard HTTP client after the first HTTPX2 socket probe timed out. The final run received HTTP 200 for health, model, Swagger, and OpenAPI. The training membership selection used a full read-only log scan, after an initial 100,000-line selection did not yield three eligible normal training blocks. Both uploads returned HTTP 202. List and summary snapshots matched after stopping and restarting the server.
- The training-source upload contained 9,935 bytes, 69 physical lines and eligible events, and six scored blocks. It returned three normal and three anomalous predictions with zero unknown-template events and zero exclusions. The synthetic upload contained 65,769 bytes and six lines, including two eligible unknown-template events, one multi-block record, one no-block record, one malformed line, and one oversized line. Two blocks were scored and one was unscorable. Both used exact threshold `0.9978576646369541`.
- Training parse/aggregation, scoring, and HTTP acknowledgement took 29.808 ms, 3.665 ms, and 186.265 ms. The synthetic run took 87.857 ms, 1.414 ms, and 229.352 ms. The evidence databases used 65,536 and 49,152 bytes, the shared catalog used 16,384 bytes, and the server peak Windows working set was 141,148,160 bytes. Direct retrieval matched every byte of all 75 records after restart. Both index integrity and foreign-key checks passed. SHA-256 checks matched for all 310 original benchmark and bundle files.

The storage root is exclusive to one local server and the upload occupies its slot through processing. The observed small-file measurements leave maximum-size timing and memory unmeasured. No Task 4.2 verification blockers remain.

**Next task · Task 4.3 — Session Investigation, Raw Evidence and Structured Prediction Endpoints.**

## 11 December 2026 · Task 4.3 complete · Investigation, structured prediction and evaluation

Added completed-analysis session lists, stored details, bounded indexed log previews, structured prediction schemas, and published evaluation metadata. Cursors are scoped to the analysis and view. Investigations preserve the original source and feature identities. Structured inputs reuse the frozen bundle and handle offset-bearing timestamps through UTC normalization. The [frontend handoff](docs/investigation_api.md) records typed routes, field nullability, examples, limits, and observed responses.

### Verification

- Reused Python 3.12.14 and the existing backend and test extras. `python -m pytest tests/unit/test_investigation_api.py tests/unit/test_analysis_api.py tests/unit/test_api.py --tb=short` passed 71 focused tests. The first full run found a missing test import in a later nonfinite-count assertion. Restored the import, verified that case, and reran `python -m pytest --tb=short`. All 253 tests passed in 142.54 s, including the previous 225 and 28 added cases. `python -m ruff check .`, `python -m pip check`, `git diff --check`, and Git ignore checks passed. Ingestion imported with optional web and numerical modules blocked.
- Started `python -m logintel.api` on `127.0.0.1:8000` against the real pinned bundle. Reconstructed the previous 69-record training sample after verifying the six block IDs against chronological training membership and reconciling source bytes. Uploaded it and the six-record synthetic edge sample into temporary external storage. Health, model, analysis list and summary, session pages, normal and anomalous details, indexed logs, structured prediction, evaluation, Swagger and OpenAPI returned the expected statuses.
- Score-sorted pagination returned each of the six training blocks once. Anomaly filtering returned three. Normal block `blk_-1817820928454947202` returned score `0.0002634572447285221` and anomalous block `blk_-3048100091565287612` returned `0.9999999054946282`. Aggregate predictions matched both stored scores and labels exactly at threshold `0.9978576646369541`. The synthetic shared line retained both block associations, with the evidence-only block unscorable. The 65,550-byte line returned a bounded 1,024-byte preview.
- A restart reproduced stored analysis, session and log responses. A second restart used a separate data root containing only the verified four-file bundle and preserved the same primary evaluation metrics with comparisons unavailable. With the real release JSON present, evaluation `91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a` returned eight comparisons and their pattern subgroups. The code verifies the pinned manifest and comparison JSON, and reads no score arrays for serving. All three temporary servers shut down cleanly.
- Internal evidence retrieval matched all 75 original physical records byte for byte. Single loopback request measurements were 40.981 ms for the first session page, 52.461 ms for anomaly filtering, 21.471–25.137 ms for detail, 26.078–51.880 ms for training-session evidence, 7.217–24.861 ms for structured prediction, and 5.773 ms for evaluation. These checks used small samples. SHA-256 matched before and after for all 310 original benchmark and bundle files.

No Task 4.3 verification blockers remain. HTTP evidence is a bounded text view of verified indexed ranges. Signed attribution views and adaptive EvidenceCore retrieval remain planned.

**Next task · Task 5.1 — React Frontend Foundation and Analysis Dashboard.**

## 12 December 2026 · Task 5.1 complete · React frontend and analysis dashboard

Added the loopback React workspace under `frontend/` with a typed `/api/v1` client, shared dark theme, service and model readiness, a verified offline benchmark summary, single-file HDFS upload, cursor-based history, and a persisted results summary with coverage charts. Uploads wait for the HTTP 202 completion acknowledgement and link to history when a failed request may have saved a result. The [frontend guide](docs/frontend.md) records installation, exact dependency versions, configuration, routes, and reproduction steps.

### Verification

- Node.js 24.14.1 and npm 11.11.0 resolved the dependency lockfile. `npm.cmd ci --offline --no-audit --no-fund` installed 304 packages from the populated cache. From `frontend/`, `npm.cmd test` passed all 18 tests across two files. Strict TypeScript (`npm.cmd run typecheck`), ESLint (`npm.cmd run lint`), and the Vite production build (`npm.cmd run build`) passed.
- In the existing Python 3.12.14 environment, `.\.venv\Scripts\python.exe -m pytest --tb=short` passed all 253 tests in 154.17 seconds. `.\.venv\Scripts\python.exe -m ruff check .`, `git diff --check`, and Git ignore checks for dependencies, build output, coverage, cache, and local environment files passed.
- Started the actual FastAPI launcher against the verified primary bundle `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017` with an isolated catalog and default history page size set to one. Started Vite at `http://localhost:5173`. Chrome 159.0.8154.58 displayed API and model readiness, detector `logintel_primary_v1`, and the verified chronological test benchmark for 115,018 labeled blocks. AP was 99.89%, precision 100%, recall 99.46%, and F1 99.73%, as displayed. The browser check read published metadata.
- Rebuilt the Task 4.2 trace read-only from the approved chronological training membership. The verified sample was 9,935 bytes with SHA-256 `fb4c0d213604cd4abb7cdeb830301e4cff2d772022bb21add26608fbb1684f92`. Chrome sent one multipart `file` request with a browser-generated boundary, received HTTP 202, and opened analysis `8b405190b11d4d1685c16664c548eef6`. The API and UI reconciled 69 eligible records and six observed and scored sessions, with three predicted normal, three predicted anomalous, zero unscorable, and no unknown templates. The observed analysis processing time was 76.3 ms. The anomaly proportion was 50% of scored sessions.
- An independently persisted five-record coverage sample produced two eligible events, one parse failure, one no-block record, and one multi-block record. The summary reported three observed blocks, two predicted normal, one unscorable, and two unknown-template events affecting two sessions. The rendered record bar accounted for all five records. Completeness, exclusions, unknown templates, and unscorable states displayed the backend warnings.
- Verified existing records, history cursor loading, direct summary refresh, API-offline status and retry affordance, and identical persisted results after restarting FastAPI against the same catalog. Inspected desktop renders at 1,440 px and checked the layout at 1,024 px and 390 px. Corrected table-related page overflow and confined it to the scrollable table region. Captured the four requested pages plus coverage, mobile, and offline states under the private Codex visualization directory `task-5.1-screenshots/`, outside Git. The session covered Chrome and small local samples. Other browsers and near-limit upload timing remain unmeasured.

**Next task · Task 5.2 — Session Investigation, Evidence Explorer and Model Evaluation Dashboard.**

## 12 December 2026 · Task 5.2 complete · Session investigation and benchmark dashboard

Added an analysis selector, server-filtered session explorer, session details with exact scores and stored decisions, severity and template frequencies, and paginated indexed log previews. Evaluation displays published primary metrics and separate chronological and stratified comparisons with exact-pattern subgroups. Added the active model inspector and schema 1 and 2 structured prediction. EvidenceCore has a dedicated planned component in session detail. The [frontend guide](docs/frontend.md) documents the routes, data contracts, startup, reproduction, and display limits.

### Verification

- `npm.cmd test` passed all 28 frontend tests, including the original 18. `npm.cmd run typecheck`, `npm.cmd run lint`, and `npm.cmd run build` passed using the existing dependency lockfile. `.\.venv\Scripts\python.exe -m pytest --tb=short` passed all 253 backend tests in 167.00 seconds. `.\.venv\Scripts\python.exe -m ruff check .` and `git diff --check` passed.
- Started the existing API with the frozen primary bundle and a private analysis catalog, with a default page size of two. Started Vite and verified the live OpenAPI contract and served metadata. Chrome 159.0.8154.58 uploaded the 9,935-byte training trace, received HTTP 202, and displayed six scored blocks, three predicted anomalous, and three predicted normal. Verified completed-analysis links, a two-page anomaly filter with backend tie ordering, template and evidence pagination, browser Back, and refreshed direct session links.
- Anomalous block `blk_-3048100091565287612` displayed score `0.9999999054946282` with four INFO events and three template counts of 2, 1, and 1. The first template linked to two indexed records. Normal block `blk_-1817820928454947202` displayed score `0.0002634572447285221`. Schema 2 submitted through the UI matched the anomalous stored score and class exactly at threshold `0.9978576646369541`.
- Verified all 69 complete training trace previews against the original byte ranges in source order. A synthetic edge sample covered malformed headers, excluded multi-block evidence, unknown templates, an unscorable block, and a 65,595-byte record with a visibly truncated 1,024-byte preview. The HTML-like preview rendered as text. An exact severity filter with no matches displayed an empty state.
- The evaluation API returned 115,018 chronological test blocks, 1,680 anomalies, TP 1,671, TN 113,338, FP 0, FN 9, AP `0.9989480686754402`, and F1 `0.9973142345568488`. Chrome displayed four comparisons in each protocol and verified the deployed detector's bundle, schema, and exact threshold in Model Inspector. A separate four-file bundle installation retained both primary partitions with comparisons unavailable. The disconnected API state and empty analysis selector also passed.
- Inspected desktop renders at 1,440 px, the inspector at 1,024 px, and all new workflow pages at 390 px. Constrained template frequency labels and kept wide tables within their own scrolling regions. The seven requested screenshots and additional mobile, offline, and bundle-only captures are private under `task-5.2-screenshots/` in the Codex visualization directory. Browser verification used Chrome and small local logs.

**Next task · Task 6.1 — EvidenceCore Prior-Art Investigation and Mathematical Specification.**

## 12 December 2026 · Task 6.1 complete · EvidenceCore research design

Completed the private [prior-art investigation](docs/research/evidencecore_prior_art.md), [mathematical and storage specification](docs/research/evidencecore_specification.md) and [comparative benchmark protocol](docs/research/evidencecore_benchmark_plan.md). Reviewed all nine starting references and compared six patent publications at claim level. Linear sufficient reasons, robust cost-minimal explanations, cost-aware threshold evaluation and coalesced reads have close precedents. The recommendation is to narrow the work to replayable raw evidence under trusted count ceilings. The plan includes a contribution-ranked witness chosen from metadata and fetched in one coalesced pass as a strong control. Indian patent scope and a practical systems advantage remain unresolved.

### Verification

- Read-only PowerShell here-strings piped to `.\.venv\Scripts\python.exe -` loaded the real four-file primary bundle with `load_model_bundle(..., expected_id=...)`. The ID matched `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017`, along with the frozen plan/evaluation IDs and schema. The fitted model had 45 positive coefficients, 39 negative, and a zero unknown-column weight. The specification records exact parameter provenance, intercept, scales and runtime. Final `Get-FileHash -Algorithm SHA256` values for the model, schema and linear sidecar matched the pinned file digests.
- In that runtime the immediate binary64 predecessor of the computed logit threshold scored exactly `0.9978576646369541`. The two comparison rules disagreed. Across 48 synthetic feature rows and 599 count boxes the exact-product corner extrema matched enumeration. The 299 boxes classified invariant by the logit approximation had zero contrary deployed decisions in that grid. A four-record simulated layout gave a minimum of 177 byte-equivalents for two nearby records and 576 for the strongest single record. These are offline probes. Witness generation, verification and comparative retrieval measurements on actual uploads remain pending.
- `.\.venv\Scripts\python.exe -m pytest tests/unit/test_parser.py tests/unit/test_templates.py tests/unit/test_sessionize.py tests/unit/test_feature_engineering.py tests/unit/test_model_bundle.py tests/unit/test_analysis_api.py tests/unit/test_investigation_api.py --tb=short` passed 138 tests in 36.86 s. `.\.venv\Scripts\python.exe -m pytest --tb=short` passed all 253 tests in 136.18 s on repository fixtures. From `frontend/`, `npm.cmd test` passed 28 tests across three files. `.\.venv\Scripts\python.exe -m ruff check .` and `git diff --check` passed. Local link/fragment and Markdown delimiter checks passed for the research documents.

The gate ends at design. A fast universally sound bound for the compiled scorer remains open. The proposed MVP uses exhaustive deployed-score checks on small boxes and full verified fallback when needed. The local verifier must trust original index completeness. A strict whole-source hash can dominate I/O. A held-out retrieval workload has yet to be frozen. Benchmark inputs, fitted models, thresholds, analyses and published evaluations were read-only for this research.

**Next task · Task 6.2 — Implement and verify the offline contribution engine, count bounds, retrieval planner and witness verifier.**

## 13 December 2026 · Task 6.2 complete · Offline EvidenceCore

Implemented the bounded original-byte witness and independent replay in `src/logintel/explainability/`. Reused the frozen bundle, shared CSR builder and parser, analysis store and indexed line checks. New indexes record the original parser cap additively. Legacy indexes remain readable through the accepted-record policy. The offline proof only covers the pinned reference decision under independent deletions from the observed eligible session. The [implementation guide](docs/evidencecore.md) records the interfaces, exact-scope and trust limits, commands, witness identities, and stage timings.

### Verification

- `.\.venv\Scripts\python.exe -m pytest --tb=short` passed all 292 tests in 58.06 s, including the original 253 and 39 EvidenceCore cases. From `frontend/`, `npm.cmd test` passed 28 tests in three files. `.\.venv\Scripts\python.exe -m ruff check .`, `.\.venv\Scripts\python.exe -m pip check`, and `git diff --check` passed. `git check-ignore -v` matched all eight dataset, generated witness/index/model/evaluation/feature, Python environment and Node dependency paths tested.
- `.\.venv\Scripts\python.exe tests/evidencecore_smoke.py <new-private-directory>` used five persisted synthetic uploads and the verified primary bundle. Independent replay passed the anomalous partial witness (2 of 5 eligible records), normal partial witness (1 of 4), index-only normal witness (0 of 3), and full fallback (5 of 5). Generation/replay logical bytes, calls and scored rows were respectively 143/1/25 and 143/1/7, 115/1/21 and 115/1/9, 0/0/7 and 0/0/7, and 359/2/2 and 358/1/2. Straight-line reparsing matched each stored score and label exactly. The independent count checks enumerated all 6, 8, 6 and 1 admitted rows respectively. The immediate logit-threshold predecessor scored exactly at the inclusive threshold.
- The zero-byte limit abstained, and the modified index count failed before source acquisition. Strict index-only hashing read 276 bytes in one call in both generation and replay. A normalized-away IP edit with the original size and restored mtime passed in local trust and failed in strict generation and strict replay. The CLI generated the same anomalous witness identity with the 8 KiB / 8 calls / 16 records condition, verified it in a separate process and returned exit code 6 under a one-row replay budget.
- The constructed comparison used the same saturated anomalous decision for both planners. Joint selection cost 272 byte-equivalents versus 691 for contribution-ranked singletons fetched in one coalesced pass. Including replay, totals were 516 and 1,382. The bounded fresh-cover oracle gave 244. These are single synthetic runs.
- The before/after SHA-256 check matched all 169 inspected non-matrix files in the bundle, evaluation, feature, experiment and split directories. No frozen artifacts, completed user analyses, model thresholds or training inputs were edited. Validation/test feature matrices and the reserved retrieval-evaluation workload were left unopened. Private smoke output is outside Git and OneDrive.

Task 6.2 adds a 16 MiB wire limit and a 65,536-entry limit on selected records and reconciled metadata cardinality. Requests above these bounds can abstain. The runtime/profile smoke used Windows x86-64. Benchmark coverage, comparative latency, practical retrieval advantage and patentability remain unresolved.

**Next gate · Task 6.3 — FastAPI and React integration, pending separate approval.**

## 13 December 2026 · Task 6.3 complete · EvidenceCore in FastAPI and React

Added the session-scoped EvidenceCore POST with a 1 KiB JSON intake, one worker-thread investigation slot shared with uploads, two trust policies, and the predeclared standard and budgeted limits. The API calls the existing planner and independent verifier, and projects a bounded result with up to 24 selected references. The React panel presents the exact original prediction, verified score interval and measured replay, selected records and actual costs. Signed contributions reuse the fitted products for the original full row. Selected references open the exact record in the existing evidence explorer. See the [API contract](docs/investigation_api.md#evidencecore) and [browser reproduction](docs/evidencecore.md#task-63-browser-verification).

### Verification

- `.\.venv\Scripts\python.exe -m pytest tests/unit/test_evidencecore_api.py --tb=short` passed 11 tests in 4.33 s. The first full suite still expected the old OpenAPI route inventory. Updated that assertion for the added action and reran `.\.venv\Scripts\python.exe -m pytest --tb=short`. All 303 tests passed in 66.85 s, including the original 292. `.\.venv\Scripts\python.exe -m ruff check .`, `.\.venv\Scripts\python.exe -m pip check` and `git diff --check` passed. Eight representative data, artifact, dependency and build paths matched `git check-ignore -v`.
- From `frontend/`, `npm.cmd test` passed 34 tests in four files, including the original 28 and six panel tests. `npm.cmd run typecheck`, `npm.cmd run lint` and `npm.cmd run build` passed.
- Ran `.\.venv\Scripts\python.exe tests/evidencecore_web_fixtures.py <new-private-directory>` with the verified primary bundle. Started the local FastAPI and Vite processes on 8203 and 5263. The actual Chromium browser uploaded a synthetic log with a 202 completion, opened exact selected line 1 with the combined session and record filters, changed between blocks, and refreshed a deep-linked normal session without auto-triggering generation. The browser showed both partial labels, strict index-only, full fallback, bounded failure and strict corruption. At 390 px and 1,024 px viewport overrides, the page fit within the content width. The mobile retrieval table scrolled within its own region. Six private JPEGs and the observed screen receipts were stored outside Git and OneDrive under `evidencecore-task-6.3/`.
- Browser generation/replay bytes, read calls and score rows were 145/1/25 and 145/1/7 for the anomalous witness (2 of 5), 116/1/21 and 116/1/9 for the normal witness (1 of 4), 279/1/7 and 279/1/7 for strict index-only (0 of 3), and 147,529/2/2 in each phase for full fallback (2,049 of 2,049). The two partial scores were `0.9997726026663402` and `0.041013552029296206` with exact stored-score and label parity at `0.9978576646369541`. Strict index-only credited zero records. The budgeted fallback stopped before source I/O, and the same-size restored-mtime edit failed after one 187-byte hash read. Neither failure presented a certificate or score interval.
- The before/after inventory matched lengths and modification times for 293 frozen artifacts and SHA-256 for 171 non-array artifacts. The original validation/test feature matrices and reserved retrieval-evaluation outcomes were left unopened. The browser exercises used an isolated private catalog.

The API exposes an ephemeral display summary and the CLI retains the full private witness. Browser cancellation can leave the current worker running. The trusted-index assumption, numerical limits and existing benchmark gates remain in effect. The browser measurements describe individual synthetic uploads on Windows x86-64.

**Next task · Task 7.1A — EvidenceCore benchmark harness and workload freeze.**

## 13 December 2026 · Task 7.1A frozen · EvidenceCore retrieval benchmark

Added the offline harness, strong comparators, reference scorer and oracle, receipt scheduler, and private manifest tooling. The [implementation guide](docs/evidencecore_benchmark.md) records the method inventory, reproduction commands, accounting and prospective deviations.

The chronological training membership split into 136,408 development and 136,494 reserved sessions. Of 67 identified development IDs, 15 were in the reserved half, leaving 136,479 eligible reserved members. The freeze enrolled 128 per historical label. A single original-source pass reconstructed 16 uploads containing 653,601 bytes and 4,619 eligible records out of 1,577,982,906 bytes and 11,175,629 source lines. All 256 original and stored aggregates reconciled, including compacted line bounds and exact frozen scores. The stored predictions were 142 normal and 114 anomalous. No overflow split or enrollment shortfall occurred.

### Verification

- Prepared the capture workload using the approved membership and read-only original database, checked isolated stored severity counts, then published with the freeze pipeline's canonical assembly and same-volume publication. This reused the staged captures and avoided a second source pass. `python -m logintel.benchmark inspect <manifest> --expected-id 3400b8cfe6da063e1ac2fe94416271d95fab5a6d034a20a3f62015dfdbbee489` verified 59 workload files, 77 implementation files and the protocol hashes. The private Codex visualization directory contains `evidencecore-7.1a-freeze/manifest.json` and the inspection receipt.
- `python -m logintel.benchmark smoke --data-root <verified-local-root> --output <private-development-directory> --development-trace <approved-training-trace>` finished in 151.40 s. It exercised 952 standard requests and independently checked all 880 accepted certificates. The fixtures returned 42 insufficient-evidence, two numerical-ambiguity and 28 unscorable responses. Eight additional objective sensitivity probes replayed successfully. A strict budget probe abstained before source I/O. The oracle reported 29 optima and four size shortfalls. Fourteen disposable-copy integrity checks passed, including the declared out-of-trust pre-generation edit under trusted-local policy and rejection under strict hashing.
- `.\.venv\Scripts\python.exe -m pytest --tb=short` passed 311 tests in 103.54 s, including the original 303 and eight new benchmark regressions. `npm.cmd test` in `frontend/` passed all 34 tests in 16.85 s. `.\.venv\Scripts\python.exe -m ruff check .`, `.\.venv\Scripts\python.exe -m pip check`, and `git diff --check` passed. Eight representative data, artifact, SQLite, source log, Python environment and Node build paths matched `git check-ignore -v`.
- Before and after inventories matched sizes and modification times for 305 original files and SHA-256 for 183 of those files. The source and training database identities independently matched their pinned digests. Validation and test numerical matrices stayed unopened, and the bundle, thresholds and stored user analyses were preserved.

The manifest schedules 301,056 reserved requests across 14 methods, three objectives, two trust policies, two limits, and seven passes. No reserved retrieval method ran. Reconstructed captures compact the original physical layout. The receipt instruments application-level source reads and bounded metadata queries. SQLite VFS, physical I/O and network traffic remain unmeasured. Task 7.1B is pending separate approval.

**Next gate · Task 7.1B — Execute the frozen comparative retrieval benchmark after separate approval.**

## 13 December 2026 · Task 7.1B in progress · P1.01 checkpoint

Verified the original manifest after commit `c6c37ea`, including its 59 workload files, 77 implementation files, protocol hashes, frozen bundle and runtime. Published the separate prospective execution scope `a5337190f243c8d2dd01b5d025bad92892791cac426d22cc6707f23c10de3e88`. It defines P1, P2 and P3 in the requested order as eight matched capture waves per stage and preserves original request identities, method configuration and pass definitions. The initial estimate from 952 development requests and bounded audit and commit calibration was 2.29 h for P1 and 13.51 h for all stages.

P1.01 completed 6,272 of P1's 50,176 requests on `normal-01` and `anomaly-01` in 1,472.15 s. The census matched all 6,272 original request IDs. All original scores matched exactly. All 5,824 accepted certificates passed independent audit, witness identities were stable across passes, and the remaining 448 metadata requests supplied explicit abstentions. All 14 integrity cases met expectations. The separate synthetic suite audited 802 certificates across 868 requests. The oracle computed 65 exact optima for the original enrolled population and recorded 191 size shortfalls.

At this checkpoint B3 one-pass had the lowest indexed acquisition and replay-inclusive costs in both trust policies at equal coverage. Online joint was faster than B3 one-pass on warm median latency, but had higher acquisition cost. The checkpoint covers 32 sessions, and the original P1 workload gates remain open. See the [checkpoint report](docs/evidencecore_benchmark_results.md) for both complete method tables, strata, and diagnostics. The private receipt database measured 37,171,200 bytes at the checkpoint.

Original-artifact inventory matched the Task 7.1A snapshot for all 305 files, with 183 content hashes checked. `python -m pytest --tb=short` passed all 311 tests in 122.64 s, and `npm.cmd test` passed all 34 frontend tests in 16.08 s. Ruff, pip check and Git diff checks passed, and eight representative generated paths matched Git ignore rules.

Resumed the authorized staged runner with `--through P1.08`. It loaded 6,272 completed receipts and skipped P1.01.

**Next gate · Finish P1 in frozen wave order. P2 and P3 remain pending.**

## 13 December 2026 · Task 7.1B P1 complete · Technical cost claim failed

Completed all 50,176 P1 requests across 256 sessions, both trust policies and seven passes in 3 h 12 min 50 s of execution. The [full P1 report](docs/evidencecore_benchmark_results.md) contains all 14 method comparisons, coverage and witness modes, phase counters, direct fixed-K and fallback outcomes, paired differences, class and empty-witness strata, oracle diagnostics and the original gate decisions.

Correctness, stable identities, coverage, median latency and proper witnesses for both labels passed. All 46,592 accepted certificates passed the independent audit, all original scores and decisions matched exactly, and all 14 integrity checks met expectations. P1's other 3,584 requests produced explicit metadata abstentions.

B3 one-pass had the lowest indexed generation and replay-inclusive cost under both trust policies at 100% verified coverage. Online joint used 14.34% more generation cost and 7.71% more combined cost than B3 one-pass in the trusted-local comparison, with a 104.70 ms lower median warm latency. It saved 7.13% in generation versus B4, below the required 20%. The replay-inclusive and empty-insufficient cost gates failed. Under strict trust, the fused full scan was the lowest-cost certifying method.

The original freeze passed inspection after P1. All 305 original artifacts matched their inventory metadata and 183 content hashes matched. The private checkpoint `checkpoint-50176-21412506/` preserves the complete receipt inventory, machine-readable report, P1-only SQLite archive and audit. The archive was verified against the working database by its ordered raw receipt payload. The 311 Python and 34 frontend regressions, Ruff, pip check, Git diff and ignore checks passed during this task.

Stopped the already-started P2 continuation when the owner narrowed the task to P1. Its 204 committed receipts remain in the working database without outcome analysis. P3 has zero receipts. No new benchmark ran after the stop. The report lists separate future PowerShell commands for both pending stages.

**Next gate · P2 and P3 remain pending. Task 7.2 remains a separate independent audit.**

## 14 December 2026 · Task 7.2 complete · Independent EvidenceCore audit

The [private independent audit](docs/audits/final_independent_audit.md) rates the local application and the P1 experimental record **PASS WITH REQUIRED FIXES**. The prespecified cost-improvement hypothesis **failed**. Both policies reproduced nine passes and five failures. Trusted-local online joint cost 14.34% more to generate and 7.71% more including replay than B3 one-pass. Its lower warm median latency is exploratory.

Ran independent PowerShell here-strings through `.\.venv\Scripts\python.exe -B -` with the P1-only archive opened using `mode=ro&immutable=1`. SQLite integrity, frozen identities, 256 enrollments, 4,619 source positions and all 50,176 distinct scheduled requests reconciled. Recomputed the accepted boxes and receipt metrics without calling the benchmark reporter. All original scores and decisions matched. No invalid acceptance was found among 46,592 accepted receipts. Used disposable inputs for fault probes. The working database stayed closed. No validation or test numerical matrices were needed.

Ran `.\.venv\Scripts\python.exe -m pytest --tb=short` once with 311 passed in 235.42 s. The same interpreter passed `-m ruff check .` and `-m pip check`. In `frontend/`, `npm.cmd test` passed 34 tests in four files in 36.97 s. `npm.cmd run typecheck`, `npm.cmd run lint` and `npm.cmd run build` passed. Vite built 2,399 modules in 3.19 s. `git diff --check` and a separate whitespace check of the new report passed.

No audit execution blockers. Final sign-off requires coverage of the executing sigmoid provider and consistent UI verification of certified summaries. The audit also records witness round-trip, worker cancellation, warning reconciliation and reporting issues. No fixes, model changes or benchmark executions were made.

**Next gate · Address the required corrections in audit section 15 and verify the local MVP separately. P2 and P3 remain stopped.**

## 14 December 2026 · Task 7.3 complete · EvidenceCore release correctness

Reproduced the missing executing sigmoid provider and contradictory frontend certificate before changing the implementation. Evaluator `canonical-single-csr/2` fingerprints the compiled provider and Logistic Regression dispatch code. The React client checks the response against the session and submitted options, then presents an invalid-response error if those facts conflict. Corrected attribution serialization, cancelled worker lifetime and warning reconciliation. Clarified historical integrity coverage, incidental lines, first accesses, setup and index work. All ten findings have a disposition in the [remediation report](docs/audits/final_remediation.md).

- Ran `.\.venv\Scripts\python.exe -m pytest --tb=short` with **320 passed** in 233.97 s. The same interpreter passed `-m ruff check .` and `-m pip check`.
- From `frontend/`, `npm.cmd test` passed **47** tests in four files in 35.30 s. `npm.cmd run typecheck`, `npm.cmd run lint` and `npm.cmd run build` passed. Vite built 2,399 modules in 4.09 s.
- Ran the existing `tests/evidencecore_smoke.py` with the primary bundle and isolated development inputs. The first invocation resolved the sandbox's redirected local-data path. Using the configured absolute data root resolved it. A separate FastAPI TestClient smoke used `tests/evidencecore_web_fixtures.py`, confirmed multipart upload, both partial labels, strict index-only, full fallback, budget and integrity failures, exact stored scores and threshold, current attributed replay and old-profile refusal. The TypeScript client accepted the real summaries and rejected a contradictory variant.
- Ran historical `load_scope` in a byte-matched export of the 83 implementation, protocol and staged runner files. The original manifest, workload, bundle and runtime verified. The checkpoint report, inventory and P1-only receipt archive hashes matched. `git diff --check` and new-file whitespace checks passed, and `git check-ignore -v` matched eight representative local paths.

The original nine passes and five failures stand. The acquisition-cost hypothesis failed. P2 remains stopped with 204 committed receipts and P3 remains unopened. The implementation gate has no unresolved audit blocker. The verification used the existing pinned environment, in-process HTTP and frontend DOM tests.

**Next gate · Independently verify Task 7.3 remediation, then conduct the final master-prompt project review.**

## 15 December 2026 · Task 7.4 complete · Independent release verification

The [private verification report](docs/audits/final_release_verification.md) records **FAIL — required corrections remain** for `1b5c91f`. Six findings verified fixed within scope and three mitigations were sufficient. **H2 remains open.** Chrome rejected the original contradictory normal result but certified injected impossible replay, hash, count, reference and byte totals. Substituting an analysis summary also let a valid certificate for another analysis appear under the requested URL. The unmodified backend responses were consistent.

- Exported HEAD outside the checkout, created a new CPython 3.12.14 venv and ran `python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -e '.[backend-test,advanced]'` and `npm.cmd ci --no-audit --no-fund`. Approved retries resolved the initial sandbox install and loopback failures. The four-file bundle served the documented endpoints without training data or feature matrices.
- Ran `python tests/evidencecore_web_fixtures.py <private-root>`, `python -m logintel.api` and the local Vite CLI on loopback. Chrome 159 uploaded synthetic data, opened both partials, strict index-only and full fallback, and showed budget and integrity failures. Separate Python processes regenerated and verified all four attributed witnesses against the browser IDs under /2. A genuine synthetic /1 witness verified historically and was refused by /2. Repeated cancellation and lost-warning probes passed.
- In the export, `python -m pytest --tb=short` ran once with 319 passed and one Git provenance failure in 146.74 s. With checkout source and the fresh interpreter, `python -B -m pytest --tb=short tests/unit/test_final_plan.py::test_final_evaluation_reuses_frozen_candidates_without_refit` passed in 16.05 s. `npm.cmd test` ran once with 46 passed and one 5 s timeout in 44.14 s. `npm.cmd test -- src/test/investigation.test.tsx -t "picks a saved analysis"` passed in isolation with the same timeout.
- `python -m ruff check .`, `python -m pip check`, `npm.cmd run typecheck`, `npm.cmd run lint`, `npm.cmd run build`, `git diff --check` and new-report whitespace checks passed. Vite built 2,399 modules in 4.93 s.
- Historical `load_scope` at `9b5ac36` and the three P1-only checkpoint hashes matched. Read-only summaries confirmed 50,176 requests and 46,592 valid independent audits. The historical /1 gates remain nine passes and five failures per policy. The acquisition-cost hypothesis failed and the latency observation remains exploratory. No P1 rerun, P2 outcome inspection, P3 execution, retraining or application changes.

**Next task · Final master-prompt project review. H2 blocks release sign-off. P2 stays paused at 204 receipts and P3 stays unopened.**

## 15 December 2026 · Task 7.5 complete · H2 implementation checks passed

Reproduced the zero-row replay and cross-analysis summary substitution in Chrome before editing. Bound investigation requests to the original route, checked session and analysis provenance, and reconciled proof, reference and phase accounting before displaying a certificate. The [private remediation report](docs/audits/h2_final_remediation.md) records the implementation, before-and-after evidence and limitations. Independent acceptance remains pending.

- Ran `python tests/evidencecore_web_fixtures.py <private-web-root>`, `python -m logintel.api` and the checkout Vite CLI on loopback. Chrome 159 rejected both original substitutions, with zero dependent requests for the wrong summary. Manual recovery, both genuine partials, both index-only policies, full fallback, typed failures, selected-record navigation, analysis navigation and option resets passed. Captures are private under `v75/screens/` outside the repository.
- Ran `.\.venv\Scripts\python.exe -m pytest --tb=short` from the checkout. All 320 passed in 141.46 s, including the provenance case that required Git metadata. The same interpreter passed `-m ruff check .` and `-m pip check`.
- In `frontend/`, `npm.cmd test -- --reporter=verbose` passed 78 tests in 24.52 s and then all 81 in 20.89 s after three further boundary tests. The prior timeout did not recur at the original 5 s limit (1,817 and 2,058 ms). Its cause remains uncertain. `npm.cmd run typecheck`, `npm.cmd run lint` and `npm.cmd run build` passed. Vite built 2,399 modules in 1.21 s.
- `git diff --check`, new-report whitespace and eight `git check-ignore -v` probes passed. The model copy, manifest identity and P1 checkpoint hashes matched. No numerical, retrieval or historical result changes. The acquisition-cost hypothesis remains failed. P2 stays paused at 204 receipts and P3 unopened.

**Next gate · Focused independent H2 recheck before final project acceptance.**
