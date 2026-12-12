# Architecture

LogIntel runs as a Python modular monolith with a separately built React client. The installed `src/logintel` package provides dataset verification, HDFS parsing, disk-backed sessionization, reproducible dataset splitting, and shared sparse feature extraction. The table describes the module responsibilities.

| Module | Responsibility |
| --- | --- |
| `ingestion` | Parse HDFS headers, normalize variable values, group records by block, track coverage, and preserve source references. |
| `features` | Verify session eligibility and split assignments, fit training-only vocabularies, and build versioned sparse features shared with in-memory inference. |
| `training` | Verify train and validation features, fit CPU candidates, choose validation thresholds, and publish candidate artifacts and comparisons. |
| `explainability` (planned) | Compute model-compatible local attributions and global summaries, then connect features to log evidence. |
| `api` | Verify and retain the model at startup. Serve uploads, persistent summaries, session investigation, indexed log previews, structured prediction, and approved evaluation. |

## Offline training

```mermaid
flowchart LR
    A[Verified HDFS log and labels] --> B[Shared parsing and sessionization]
    B --> I0[Versioned SQLite sessions and labels]
    I0 --> C[Create split manifests]
    C --> D[Fit training vocabulary and store sparse feature bundles]
    D --> E[Train candidates]
    E --> F[Select model and threshold on validation]
    F --> G[Evaluate frozen choices on test]
    F --> H[Publish versioned model bundle]
    G --> I[Publish evaluation report for model version]
```

Persist a split manifest before fitting learned transforms. Validation and test transforms load the training-fitted state. Record session exclusions, split and feature provenance, timing conditions, and exact dependencies with the run.

The implemented split gate verifies the full SQLite artifact and current raw inputs, then admits only the complete schema-1 benchmark with zero record exclusions and exact label coverage. The primary split assigns chronological membership from session bounds and excludes sessions that cross either cutoff. The secondary split uses seeded, per-class block assignment. Both record exact repeated-pattern diagnostics for interpretation and retain membership before any future fitting. See the [split contract and measured results](docs/splitting.md).

The feature builder verifies that same split membership, fits template IDs on its training rows, and streams the retained aggregates through one shared transformation. It stages schemas, CSR matrices, and separately aligned metadata. A future scorer can load the frozen schema and transform a `SessionAggregate` in memory. See the [feature engineering contract](docs/feature_engineering.md).

Training verifies the raw source and session database once per run, then checks each requested split, ordered feature schema, and feature checksums. It opens train and validation matrices as CSR, and compares their row identities and targets against verified membership and stored labels. Test feature files are hashed for integrity without numerical loading. The candidate loop reuses matrices within each protocol and feature configuration. Fit, including sparse scaling and class weighting, uses training rows. Isolation Forest uses normal training rows. XGBoost converts its own inputs to dense float32 through the same ordered adapter for fit and scoring, with implicit CSR entries preserved as numeric zeros and scoring performed in bounded batches. Learned thresholds use validation F1, with Average Precision as the primary ranking metric. The primary chronological and secondary stratified protocols have distinct candidate identities and share the underlying HDFS population. See the [training and validation contract](docs/training.md) and [advanced experiments](docs/model_experiments.md).

## Application inference

```mermaid
flowchart LR
    A[React workspace] --> B[Versioned FastAPI API]
    S[Future Sentinel] -->|Structured sessions| B
    B --> C[Shared parsing and session validation]
    C --> D[Shared feature transform]
    E[Versioned artifact bundle] --> D
    E --> F[Schema-bound scoring]
    D --> F
    C -->|Source references| G[Investigation results]
    F --> G
    G --> B
```

Raw uploads use the same parser and session aggregation as training. They retain source byte offsets and line numbers and run eligible aggregates through the frozen feature schema and fitted model. Structured prediction validates complete event lists or equivalent frequency aggregates and uses the same schema-bound scorer.

Structured requests canonicalize offset-bearing timestamps to UTC before comparisons or aggregation. Aggregate requests with two naive timestamps preserve their wall times, as do uploaded HDFS logs. Multi-block records remain associated with every distinct block and update observed bounds. Only single-block records contribute to predictive aggregates.

## React workspace

`frontend/` contains the Vite application. React Router owns overview, upload, saved analyses, session and evidence investigation, evaluation, model inspection, and structured prediction. TanStack Query owns server state. The API client checks response shapes and preserves nullable data. The upload form sends one multipart file and waits for the completion acknowledgement. Investigation queries bind analysis and session identities, server filters, sort, and the opaque cursor to their cache keys. The URL carries current filters and pagination for browser navigation. Shared views present persisted predictions and record coverage. The evaluation dashboard reads the verified benchmark and optional candidate metadata, and structured prediction explicitly submits either supported JSON representation. See the [frontend guide](docs/frontend.md).

## Shared HDFS parsing

`logintel.ingestion.parser` exposes one-record parsing and bounded iterators. Uploads use the indexed iterator to capture exact byte offsets and raw lengths. Each outcome carries the original line number. Successful records retain the raw text, message, and ordered distinct block IDs. Failed records carry an explicit category and a bounded preview. `logintel.ingestion.templates` assigns versioned deterministic template IDs without a fit step. The diagnostics CLI checks physical-line coverage against the source manifest and reports all three block-ID categories. See the [parsing guide](docs/parsing.md).

## Shared block aggregation and offline storage

`logintel.ingestion.sessions` aggregates single-block events using timestamp and line-number extrema and sparse counts by template ID and severity. Uploads call the shared aggregate in memory under explicit input limits. The offline CLI flushes bounded batches into SQLite and merges interleaved block histories across batches. It validates source checksums, streams ground truth into a separate table, reconciles global and per-session counts, and stages publication of the audited database and report. Later split generation reads session bounds and labels from the store. Training alone determines the feature vocabulary. See the [sessionization guide](docs/sessionization.md).

## Artifact compatibility and serving

A training candidate records a stable configuration and feature-bound experiment identity, a unique execution ID, and the exact schema alongside fitted Joblib or native XGBoost UBJSON state. A new directory is published after checksum checks and validation score and decision parity on reload. Only trusted local runs are eligible for deserialization. The comparison command checks candidate provenance and recomputes metrics from aligned saved validation scores. Pattern flags are queried against the approved training-pattern index for subgroup analysis. The primary serving bundle records the frozen model decision, evaluation linkage, and signed linear parameters. API, payload schema, feature schema, and model versions evolve independently.

The final-plan command selects from the audited candidates without SQLite. It uses pinned artifact hashes and validation-only numerical reads. Public inference requires the bound feature schema, the shared session transformer, and count and range validation before the estimator interface. See the [frozen evaluation plan](docs/final_evaluation_plan.md).

The separate final evaluator verifies the frozen plan before loading test data. It shares held-out feature matrices by protocol and configuration and reconciles test labels against approved membership. The primary model loader takes only the local trusted bundle and its expected ID. It binds the original scaler and Logistic Regression model to validated HDFS session aggregation. See the [final evaluation](docs/final_evaluation.md) and [model bundle](docs/model_bundle.md).

`logintel.api.main.create_app` constructs a FastAPI application with validated configuration. Its lifespan loads the verified detector and acquires exclusive ownership of the external analysis root for the running server. The upload route bounds concurrent multipart intake and runs file storage, parsing, SQLite writes and scoring in a worker thread. It publishes raw and indexed evidence under a generated ID and commits the completed catalog state last. Summary endpoints read the catalog across restarts. See the [backend guide](docs/backend.md) and [analysis storage guide](docs/analysis_storage.md).

Investigation joins bounded SQLite pages with source prefixes read through one verified index and file handle per evidence page. Structured prediction and investigation run on worker threads. The evaluation route serves cached metadata projected from the verified bundle and the optional checksummed comparison JSON. The evaluation sidecars and benchmark dataset are unnecessary for serving. See the [investigation API guide](docs/investigation_api.md).

## EvidenceCore investigation

The shared EvidenceCore package reconciles the original index and score, acquires guarded raw-byte evidence and independently replays an exact deployed-score proof for a bounded deletion domain. Both the CLI and FastAPI use this engine with completed analyses and the frozen local bundle. FastAPI runs the blocking workflow on a worker thread under one investigation slot, with mutual exclusion for active uploads. The typed response projects up to 24 record references and summarized proof and execution receipts. See the [EvidenceCore guide](docs/evidencecore.md).

The React session detail panel starts a TanStack Query mutation on explicit submission and keeps its response scoped to its analysis and block. Selected record links open the existing raw evidence route with exact session and physical line filters. Signed contributions reuse the fitted products for the original full feature row and appear separately from the certified proof.

## Memory and integration

Process input line by line and batch transforms. The SQLite intermediate store groups eligible events by block across the full source, with partial scopes identified in metadata. Use sparse event-count features where supported, bound batch sizes and concurrent uploads, and profile CPU time and peak memory on the target laptop.

The React application consumes `/api/v1` through the documented contract. Sentinel can call the same API from its own ingestion and correlation pipeline. LogIntel's local upload and structured scoring paths operate independently of Sentinel.
