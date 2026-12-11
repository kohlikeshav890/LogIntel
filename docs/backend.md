# Local FastAPI backend

The backend serves readiness and public metadata for the frozen chronological balanced Logistic Regression Set A detector. It accepts HDFS uploads, serves persistent investigation results, scores structured sessions, and publishes approved benchmark summaries. The ASGI factory is `logintel.api.main:create_app`. It accepts an explicit `Settings` object for tests and reads the environment by default.

## Install and run

Use the existing project virtual environment for the primary bundle. The bundle pins Python 3.12.14 and the numerical runtime shown below. The base package and ingestion CLIs have no unconditional third-party dependencies.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -e '.[backend]'
$env:LOGINTEL_DATA_DIR = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
& $python -m logintel.api
```

The last command starts one Uvicorn process and requires ASGI lifespan startup. It binds to `127.0.0.1:8000` by default. Stop the local server with Ctrl+C. An ASGI runner can call the factory directly. With the Uvicorn CLI, specify its server settings as flags.

```powershell
& $python -m uvicorn logintel.api.main:create_app --factory --host 127.0.0.1 --port 8000 --lifespan on --no-proxy-headers
```

| Stack | Versions verified on Windows |
| --- | --- |
| Web runtime | FastAPI 0.166.0, Starlette 1.10.0, Pydantic 2.14.4, pydantic-core 2.50.5, python-multipart 0.0.34, Uvicorn 0.56.0 |
| Primary model runtime | Python 3.12.14, NumPy 2.2.6, SciPy 1.15.3, scikit-learn 1.7.2, Joblib 1.5.2, threadpoolctl 3.6.0 |
| Test and lint | HTTPX2 2.18.1, httpcore2 2.18.1, pytest 9.2.0, Ruff 0.17.6 |
| Additional resolved dependencies | annotated-doc 0.0.7, annotated-types 0.8.0, AnyIO 4.16.0, Click 8.5.1, h11 0.16.0, idna 3.22, OpenTelemetry API 1.46.1, truststore 0.10.5, typing-extensions 4.16.0, typing-inspection 0.4.5 |

## Environment

Set variables in the shell that starts the server. The checked-in [example](../.env.example) is a reference.

| Variable | Default | Behaviour |
| --- | --- | --- |
| `LOGINTEL_APP_NAME` | `LogIntel` | Application title in OpenAPI. |
| `LOGINTEL_APP_VERSION` | Installed package version | Version in readiness and OpenAPI. |
| `LOGINTEL_ENVIRONMENT` | `local` | Lowercase deployment identifier used in logs. |
| `LOGINTEL_DATA_DIR` | Existing platform data root | On Windows this is normally `%LOCALAPPDATA%\LogIntel\data`. |
| `LOGINTEL_MODEL_BUNDLE_PATH` | `HDFS_v1/model_bundles/logintel_primary_v1` | A directory relative to the external data root or an absolute path. |
| `LOGINTEL_EXPECTED_BUNDLE_ID` | `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017` | Full lowercase SHA-256 identity from the trusted release record. |
| `LOGINTEL_API_PREFIX` | `/api/v1` | Prefix for API routes, without a trailing slash. |
| `LOGINTEL_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated HTTP(S) origins. An empty value disables cross-origin access. Explicit origins may include ports. |
| `LOGINTEL_LOG_LEVEL` | `info` | Python launcher log level. Supported values are `critical`, `error`, `warning`, `info`, and `debug`. |
| `LOGINTEL_HOST` | `127.0.0.1` | Python launcher bind IP. |
| `LOGINTEL_PORT` | `8000` | Python launcher bind port from 1 to 65535. |

Upload and storage settings are documented in the [analysis guide](analysis_storage.md#configuration). Evidence, prediction, and optional evaluation settings are recorded in the [investigation guide](investigation_api.md#limits-and-errors).

## Startup and trust

The lifespan resolves the model directory and calls `logintel.model_bundle.load_model_bundle`. The loader checks the pinned identity, bundle inventory and checksums, recorded runtime, canonical ordered feature schema, parser and normalization versions, class mapping, and frozen decision policy. It loads the fitted Joblib pipeline and verifies its configuration and linear parameters. Startup needs the four bundle files. The original dataset, session store, feature matrices, and evaluation arrays are unnecessary.

Once the public metadata passes validation, FastAPI stores the service on the application state. The routes read the same instance throughout the lifespan. Shutdown clears that reference. Invalid or missing bundles fail startup with details in the server log and a pointer to the relevant settings.

Use bundles from a trusted local release and keep their directory under trusted write control. Checksums verify artifact identity and integrity. Joblib deserialization can execute code, so provenance remains essential. HTTP clients have no control over model paths. Server logs retain private failure diagnostics while HTTP errors return a sanitized envelope. CORS permits GET and POST from explicit frontend origins with credentials disabled. The application is designed for a trusted local user.

## Endpoints

| Route | Response |
| --- | --- |
| `GET /api/v1/health` | `200` with readiness, application version and bundle identity. |
| `GET /api/v1/model` | `200` with the active model metadata and approved benchmark summaries. |
| `POST /api/v1/analyses` | `202` with the completed analysis ID and status URL. |
| `GET /api/v1/analyses` | `200` with paginated saved analysis summaries. |
| `GET /api/v1/analyses/{analysis_id}` | `200` with status, model provenance and available diagnostics. |
| `GET /api/v1/analyses/{analysis_id}/sessions` | `200` with filtered, sorted, paginated session summaries. |
| `GET /api/v1/analyses/{analysis_id}/sessions/{session_id}` | `200` with stored prediction, observed bounds, frequency counts, and evidence references. |
| `GET /api/v1/analyses/{analysis_id}/logs` | `200` with bounded indexed raw-log previews and source metadata. |
| `POST /api/v1/predict` | `200` with a schema-bound structured prediction. |
| `GET /api/v1/evaluation` | `200` with primary benchmark metrics and optional verified comparisons. |
| `GET /docs` | Interactive Swagger UI. |
| `GET /openapi.json` | Machine-readable API schema, including response models. |
| `GET /redoc` | Alternate API documentation. |

Readiness and metadata use HTTP `503` with `model_unavailable` if the application is serving without a model. CORS preflight is handled by Starlette.

Observed `GET /api/v1/health` response

```json
{
  "status": "ready",
  "app_version": "0.1.0",
  "model_ready": true,
  "bundle_id": "48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017"
}
```

Observed `GET /api/v1/model` response

```json
{
  "model_name": "logintel_primary_v1",
  "model_type": "logistic_regression",
  "model_version": "48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017",
  "bundle_id": "48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017",
  "experiment_id": "ca1502cd8613cf4108db8a0229bc87f7540869f176c6c0bdcf2d6b761a9bc279",
  "feature_schema_id": "60d3a71e6143e3da085515e0ef14f94500008ca0008685eba2ea504aac3cf190",
  "feature_schema_version": 1,
  "evaluation_protocol": "chronological_v1",
  "feature_configuration": "A",
  "feature_dimension": 85,
  "known_vocabulary_size": 84,
  "parser_version": "hdfs-header-v1",
  "normalization_version": "hdfs-regex-v1",
  "threshold": 0.9978576646369541,
  "decision_rule": "score_gte",
  "class_mapping": {"Normal": 0, "Anomaly": 1},
  "score_kind": "anomaly_score",
  "score_orientation": "higher_is_more_anomalous",
  "score_calibrated": false,
  "plan_id": "6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a",
  "final_evaluation_id": "91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a",
  "validation": {
    "rows": 51065, "average_precision": 0.9999999999999999, "roc_auc": 1.0,
    "precision": 1.0, "recall": 1.0, "f1": 1.0, "false_positive_rate": 0.0,
    "tp": 1222, "tn": 49843, "fp": 0, "fn": 0
  },
  "test": {
    "rows": 115018, "average_precision": 0.9989480686754402, "roc_auc": 0.9999806205458767,
    "precision": 1.0, "recall": 0.9946428571428572, "f1": 0.9973142345568488, "false_positive_rate": 0.0,
    "tp": 1671, "tn": 113338, "fp": 0, "fn": 9
  },
  "limitations": [
    "The protocols share the HDFS v1 population. Within-protocol separation does not establish global holdout independence.",
    "High behavioural-pattern recurrence limits novelty claims. The perfect chronological validation result is benchmark-specific.",
    "The publisher documents handcrafted label-generation rules at a high level. The published detail is insufficient to rule out circularity.",
    "Scores are uncalibrated. This evaluation concerns complete observed sessions. Early warning requires prefix-based evaluation."
  ]
}
```

## Verification

```powershell
& $python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -e '.[backend-test,advanced]'
& $python -m pytest tests/unit/test_api.py tests/unit/test_model_bundle.py --tb=short
& $python -m pytest tests/unit/test_analysis_api.py --tb=short
& $python -m pytest tests/unit/test_investigation_api.py --tb=short
& $python -m pytest --tb=short
& $python -m ruff check .
& $python -m pip check
git diff --check
```

The API tests use a synthetic bundle and the FastAPI test client. The loopback smoke check starts the real server, reads both API routes and both Swagger resources, compares metadata with the bundle, and repeats with only the four bundle files in a temporary data root. To check a running server manually, run these requests in a second PowerShell session.

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/health'
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/model'
(Invoke-WebRequest 'http://127.0.0.1:8000/docs').StatusCode
Invoke-RestMethod 'http://127.0.0.1:8000/openapi.json'
```

## Analysis and investigation

Uploads pass through the shared parser, session aggregation, and eligibility checks before scoring with the loaded bundle. Task 4.3 query endpoints read the persisted sessions and indexed records. Structured predictions pass validated aggregates through the same frozen scorer. Generation of signed attribution views and the React client remain planned. See the [analysis storage guide](analysis_storage.md) and [frontend handoff](investigation_api.md).

An investigation service is the future integration point for EvidenceCore. It can reuse the loaded bundle, ordered feature schema, fitted preprocessing, and signed logit contributions without retraining. A future decision certificate would establish consistency with the frozen model. Causal claims require separate evidence. See the [contribution semantics](model_bundle.md#signed-logit-reconstruction).
