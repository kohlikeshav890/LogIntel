# LogIntel

**LogIntel — Explainable Machine Learning-Based System Log Anomaly Detection and Investigation Platform**

Keshav Kohli ([GitHub](https://github.com/kohlikeshav890)) · VIT Vellore · B.Tech Information Technology, Semester 6

The project provides CLIs to verify LogHub HDFS v1, build an audited SQLite block-session store, publish evaluation splits, generate sparse features from training-fitted vocabularies, and run offline anomaly detection baselines. The target MVP date is 15 December 2026.

## Local setup on Windows

Use Python 3.11 where available. The package requires Python 3.11 or newer. Ingestion and splitting use the standard library. The optional `features` extra supplies NumPy and SciPy. The `training` extra installs the feature dependencies and the CPU training stack. From the repository root in PowerShell, substitute the path to your Python executable if you use a standalone interpreter.

```powershell
git --version
py --list-paths
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev,training]'
.\.venv\Scripts\python.exe -c "import logintel; print(logintel.__version__)"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
git status --short --untracked-files=all
```

The current package version is `0.1.0`. The `dev` extra installs pytest and Ruff. The `features` extra pins NumPy 2.2.6 and SciPy 1.15.3. The `training` extra pins scikit-learn 1.7.2, Joblib 1.5.2, and threadpoolctl 3.6.0. The `advanced` extra includes training and XGBoost 3.1.3. Use `pip install -e .` for a lightweight ingestion and splitting installation. You can set `LOGINTEL_DATA_DIR` in the shell to change the CLI's storage location. See [.env.example](.env.example).

Task 2.3A used a Python 3.12.14 virtual environment backed by the Codex-bundled interpreter. Before final delivery, establish a standalone Python installation, rebuild the environment from it, and rerun the verification commands.

## Acquire and verify HDFS v1

```powershell
.\.venv\Scripts\python.exe -m logintel.ingestion.dataset
.\.venv\Scripts\python.exe -m logintel.ingestion.dataset --inspect
```

On Windows the data root defaults to `%LOCALAPPDATA%\LogIntel\data`, outside the OneDrive workspace. The CLI verifies the pinned archive checksum, discovers the raw log and label CSV by filename, checks the extracted files, and writes a JSON manifest. See the [storage and CLI guide](data/README.md) for custom locations, offline use, and the manual download fallback.

## Audit raw HDFS parsing

```powershell
.\.venv\Scripts\python.exe -m logintel.ingestion.diagnostics --max-lines 100000
.\.venv\Scripts\python.exe -m logintel.ingestion.diagnostics
```

The CLI resolves `HDFS.log` from the verified manifest and stores a JSON report in the external `HDFS_v1` directory. Use `--data-dir` to override the configured data root or `--log-file` to scan a standalone file. To repeat an audit, use `--output` with a fresh report path. See the [parsing guide](docs/parsing.md) for reusable Python entry points, normalization rules, and measured coverage.

## Build and verify block sessions

```powershell
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
$store = Join-Path $data 'HDFS_v1\sessionization\sessions_v1_full.sqlite3'
.\.venv\Scripts\python.exe -m logintel.ingestion.sessionize --data-dir $data --max-lines 100000
.\.venv\Scripts\python.exe -m logintel.ingestion.sessionize --data-dir $data
.\.venv\Scripts\python.exe -m logintel.ingestion.sessionize --data-dir $data --inspect $store
```

The first command builds an explicitly partial store, and the second builds the full store. Each writes a SQLite database and a JSON report under the external data root. Use `--inspect` for an existing pair or choose new paths with `--output` and `--report` to rebuild. See the [sessionization guide](docs/sessionization.md) for the schema, scope, and measured coverage.

## Generate and verify dataset splits

```powershell
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
$splits = Join-Path $data 'HDFS_v1\splits'
.\.venv\Scripts\python.exe -m logintel.features.split_cli --data-dir $data --protocol both --seed 42
.\.venv\Scripts\python.exe -m logintel.features.split_cli --data-dir $data --inspect (Join-Path $splits 'chronological_v1') --inspect (Join-Path $splits 'stratified_v1')
```

The CLI verifies the previously built full session store and rehashes the current raw log and label CSV. It publishes a small manifest and an ordered membership CSV per protocol. Use `--inspect` on existing splits or `--output` with a fresh location to regenerate. See the [eligibility rules, reproduction instructions, and measured distributions](docs/splitting.md).

## Generate and verify sparse features

```powershell
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
.\.venv\Scripts\python.exe -m logintel.features.feature_cli --data-dir $data --protocol both --configuration all
.\.venv\Scripts\python.exe -m logintel.features.feature_cli --data-dir $data --protocol both --inspect
```

The builder reuses the verified session database and approved memberships. It fits a vocabulary from training blocks for each protocol and publishes CSR matrices, schemas, shared targets, row IDs, and separate exact-pattern flags. Use `--output` with a fresh destination to build again. See the [feature engineering contract and measurements](docs/feature_engineering.md).

## Run baseline training

```powershell
.\.venv\Scripts\python.exe -m logintel.training.train_cli --protocol both --configuration A --model all
```

This runs the always-normal dummy, normal-only rarity, and two Logistic Regression candidates for each protocol, using the approved feature files. Chronological is primary. Average Precision is the ranking metric. Learned decision thresholds maximize validation F1 under the documented tie rules. This training command reports validation comparisons. See the [training guide and measured results](docs/training.md).

## Run advanced training and validation comparison

```powershell
$python = '.\.venv\Scripts\python.exe'
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
& $python -m pip install -e '.[dev,advanced]'
& $python -m logintel.training.train_cli --data-dir $data --protocol both --suite task3.2
& $python -m logintel.training.train_cli --data-dir $data --compare (Join-Path $data 'HDFS_v1\comparisons\task-3.2')
```

The suite fits Isolation Forest, Random Forest, and XGBoost on Sets A, B, and C and extends Logistic Regression to Sets B and C. It verifies and reuses completed suite candidates. The comparison combines their validation results with the verified Set A baselines. See [model configurations, measured results, and inspection commands](docs/model_experiments.md).

## Final evaluation and primary model

Task 3.3B evaluates the eight approved comparisons from the immutable plan. The evaluator requires the pinned plan ID and explicit authorization. Completed results support read-only inspection. The primary model bundle contains the original chronological balanced Logistic Regression Set A model and supports local schema-bound scoring. See the [final evaluation](docs/final_evaluation.md) and [bundle loading guide](docs/model_bundle.md).

## Run the local API

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[backend]'
$env:LOGINTEL_DATA_DIR = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
.\.venv\Scripts\python.exe -m logintel.api
```

Use the Python and numerical dependency versions recorded by the trusted primary bundle. The API binds to `127.0.0.1:8000` by default and serves readiness, model metadata, log upload, saved analyses, session and evidence investigation, EvidenceCore, structured prediction, and published evaluation. The training dataset is unnecessary at startup. See the [backend guide](docs/backend.md), [frontend integration guide](docs/investigation_api.md), and [local Swagger UI](http://127.0.0.1:8000/docs).

Upload one uncompressed HDFS log with multipart field `file`. The default limit is 25 MiB. The API returns a status URL after local analysis and stores the original bytes and evidence index under the external data root. See the [upload examples and storage guide](docs/analysis_storage.md).

## Run the React workspace

Keep the API running in its own terminal. From the repository root, start Vite in a second terminal.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open [http://localhost:5173](http://localhost:5173) for HDFS upload, saved analyses, block investigation, indexed log previews, benchmark evaluation, model metadata, and structured prediction. See [frontend setup and verification](docs/frontend.md).

Choose **EvidenceCore**, then open a completed upload and a block session. Select a trust policy and budget and generate a witness. A certified result includes the original decision, a deployed-score interval, independently replayed record evidence, and measured retrieval costs. See the [scope and reproduction guide](docs/evidencecore.md).

## Architecture

The Python modular monolith provides shared HDFS parsing, sessionization, feature extraction, offline CPU training, and a versioned FastAPI backend with persistent upload analysis. The React workspace covers investigation, evidence browsing, and the published benchmark. EvidenceCore is a local research prototype shared by the CLI and web investigation workflow. Sentinel integration remains planned.

See the [project specification](PROJECT_SPEC.md), [architecture](ARCHITECTURE.md), [API contract](API_CONTRACT.md), [9–15 December roadmap](ROADMAP.md), and [progress log](PROGRESS.md).

## Dataset and research

The project uses LogHub HDFS v1 for academic research. Attribute the dataset to LOGPAI and cite the LogHub paper where applicable. See the [dataset card](docs/dataset_card.md), [dataset repository](https://github.com/logpai/loghub), [Zenodo record](https://zenodo.org/records/8196385), and [research references](docs/references.md).
