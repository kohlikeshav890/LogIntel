# LogIntel

**LogIntel — Explainable Machine Learning-Based System Log Anomaly Detection and Investigation Platform**

Keshav Kohli ([GitHub](https://github.com/kohlikeshav890)) · VIT Vellore · B.Tech Information Technology, Semester 6

Task 1.1 provides an installable Python package, a package identity smoke test, and the project design. HDFS ingestion, trained models, API serving, and the web application are planned. The target MVP date is 15 December 2026.

## Local setup on Windows

Use Python 3.11 where available. The foundation requires Python 3.11 or newer and has no runtime dependencies outside the standard library. From the repository root in PowerShell, substitute the path to your Python executable if you use a standalone interpreter.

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

The current package version is `0.1.0`. The `dev` extra installs pytest and Ruff. `.env.example` documents a safe default for the planned API. The package currently requires no environment configuration.

## Planned architecture

The Python modular monolith will share HDFS parsing, sessionization, and feature extraction between offline training and online inference. FastAPI will expose a versioned REST API for the decoupled React frontend and future Sentinel integration. Planned Python dependencies are NumPy, Pandas, scikit-learn, XGBoost, SHAP, FastAPI, Pydantic, and Uvicorn. The frontend will use React, TypeScript, Vite, Tailwind CSS, and Recharts.

See the [project specification](PROJECT_SPEC.md), [architecture](ARCHITECTURE.md), [draft API contract](API_CONTRACT.md), [9–15 December roadmap](ROADMAP.md), and [progress log](PROGRESS.md).

## Dataset and research

The project will use LogHub HDFS v1 for academic research. Attribute the dataset to LOGPAI and cite the LogHub paper where applicable. See the [dataset repository](https://github.com/logpai/loghub), [Zenodo record](https://zenodo.org/records/8196385), [local data layout](data/README.md), and [research references](docs/references.md).
