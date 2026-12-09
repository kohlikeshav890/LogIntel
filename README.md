# LogIntel

**LogIntel — Explainable Machine Learning-Based System Log Anomaly Detection and Investigation Platform**

Keshav Kohli ([GitHub](https://github.com/kohlikeshav890)) · VIT Vellore · B.Tech Information Technology, Semester 6

The project provides CLIs to acquire and verify LogHub HDFS v1, audit raw logs with a deterministic streaming parser, and build a verified SQLite store of block sessions and labels. The target MVP date is 15 December 2026.

## Local setup on Windows

Use Python 3.11 where available. The package requires Python 3.11 or newer and has no runtime dependencies outside the standard library. From the repository root in PowerShell, substitute the path to your Python executable if you use a standalone interpreter.

```powershell
git --version
py --list-paths
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -c "import logintel; print(logintel.__version__)"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
git status --short --untracked-files=all
```

The current package version is `0.1.0`. The `dev` extra installs pytest and Ruff. You can set `LOGINTEL_DATA_DIR` in the shell to change the CLI's storage location. See [.env.example](.env.example).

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

## Planned architecture

The Python modular monolith will share HDFS parsing, sessionization, and feature extraction between offline training and online inference. FastAPI will expose a versioned REST API for the decoupled React frontend and future Sentinel integration. Planned Python dependencies are NumPy, Pandas, scikit-learn, XGBoost, SHAP, FastAPI, Pydantic, and Uvicorn. The frontend will use React, TypeScript, Vite, Tailwind CSS, and Recharts.

See the [project specification](PROJECT_SPEC.md), [architecture](ARCHITECTURE.md), [draft API contract](API_CONTRACT.md), [9–15 December roadmap](ROADMAP.md), and [progress log](PROGRESS.md).

## Dataset and research

The project uses LogHub HDFS v1 for academic research. Attribute the dataset to LOGPAI and cite the LogHub paper where applicable. See the [dataset card](docs/dataset_card.md), [dataset repository](https://github.com/logpai/loghub), [Zenodo record](https://zenodo.org/records/8196385), and [research references](docs/references.md).
