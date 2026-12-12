# REST API contract

The local API provides readiness, model metadata, multipart analysis, session investigation, EvidenceCore, structured prediction, and published evaluation.

| Method and path | Status | Behaviour |
| --- | --- | --- |
| `GET /api/v1/health` | Implemented | Return `200` with `status: "ready"`, `app_version`, `model_ready: true`, and `bundle_id`. |
| `GET /api/v1/model` | Implemented | Return `200` with the active model and feature identities, score semantics, frozen threshold, evaluation summaries, and limitations. |
| `POST /api/v1/analyses` | Implemented | Accept one uncompressed HDFS log as multipart field `file`. Return `202` with `analysis_id`, `status`, and `status_url`, plus a `Location` header. The local implementation completes processing before responding. |
| `GET /api/v1/analyses` | Implemented | Return saved analysis summaries in reverse creation order, with optional `limit` and `cursor`. |
| `GET /api/v1/analyses/{analysis_id}` | Implemented | Return `running`, `completed`, or `failed` with source metadata, frozen model provenance, and available diagnostics. |
| `GET /api/v1/analyses/{analysis_id}/sessions` | Implemented | List sessions with label and exact block filters, deterministic sorting, and cursor pagination. |
| `GET /api/v1/analyses/{analysis_id}/sessions/{session_id}` | Implemented | Return stored decisions, bounded template counts, severity counts, coverage, provenance, and multi-block evidence references. |
| `POST /api/v1/analyses/{analysis_id}/sessions/{session_id}/evidencecore` | Implemented | Run one bounded investigation. Return a typed result with a certificate summary after independent backend replay, or an explicit failure outcome. |
| `GET /api/v1/analyses/{analysis_id}/logs` | Implemented | List indexed evidence in source order with exact offsets and bounded raw-text previews. |
| `POST /api/v1/predict` | Implemented | Score one structured complete session synchronously and return `200`. Supports event payloads and aggregate payloads. |
| `GET /api/v1/evaluation` | Implemented | Return the primary detector's published metrics and the optional verified comparisons and pattern subgroups. |

Endpoints that require the active model return `503` with error code `model_unavailable` if the process is serving without a loaded model. An invalid or missing startup bundle prevents startup. Swagger UI lives at `/docs` and the OpenAPI document at `/openapi.json`. See the [backend guide](docs/backend.md) and [React integration guide](docs/investigation_api.md).

`model_version` and `bundle_id` identify the same immutable served model in Task 4.1. `experiment_id` links to the training candidate and `final_evaluation_id` links to the published evaluation. Feature schema identity is exposed as `feature_schema_id` and `feature_schema_version`. The bundle declares `score_calibrated: false` and the HTTP score kind is `anomaly_score`. `decision_rule: "score_gte"` applies the full-precision threshold inclusively.

The analysis list contains `items` and a nullable numeric `next_cursor`. Pass the returned cursor to retrieve older items. Analysis IDs are 32 lowercase hexadecimal characters. Invalid syntax returns `422` and a well-formed unknown ID returns `404`. The summary resource returns `200` for each stored lifecycle status. Investigation results require `completed` status and return `409` for running or failed analyses.

## Investigation

- Session list accepts `limit`, `cursor`, `label=all|normal|anomalous|unscorable`, exact `session_id`, `sort=score|event_count|observed_timestamp`, and `direction=asc|desc`. Defaults are all labels, score descending, and the configured page size. Null scores sort last in either direction. Ties use ascending block ID. Observed timestamp sorting uses the latest observed timestamp.
- Session detail accepts `template_limit` and `template_cursor`. It returns null score and label for unscorable blocks and null template `known` flags when the original feature schema is unavailable. Multi-block references show the first ten associated lines in source order. Use the logs endpoint with `session_id` and `exclusion_reason=multiple_blocks` for the rest.
- Logs accepts `limit`, `cursor`, `session_id`, exact one-based `record_id`, `template_id`, `severity`, `parse_status=parsed|failed`, `eligible=true|false`, and `exclusion_reason`. Filters combine with AND. Raw previews may be truncated independently of record eligibility. The API reports exact offset and length even for truncated previews.
- Session and evidence cursors are opaque strings tied to their analysis, filters and sort. Clear the cursor when those inputs change. Template cursors are tied to the analysis and session. A null cursor marks the final page. The raw byte budget may end a page before `limit`.

## EvidenceCore

Send uncompressed `application/json` with required fields `trust` (`trusted-local` or `whole-source-hash`) and `budget` (`standard` or `budgeted`). The body is limited to 1 KiB. The budgeted condition caps each phase at 8 KiB of logical source bytes, eight source read calls and sixteen selected records. The standard condition uses the offline limits. The route accepts one active investigation and shares processing resources with uploads.

HTTP `200` returns a discriminated `status`. `certified` includes source, model and numerical provenance, score and threshold with exact binary64 encodings, independently replayed proof, measured costs, and up to 24 selected record references with full counts and a truncation flag. Failure statuses are `integrity_failure`, `unsupported_input`, `unscorable`, `budget_exhausted`, `numerical_ambiguity` and `insufficient_evidence`. Typed failures contain a sanitized message and available execution measurements. Malformed requests, missing resources, incomplete analyses and busy workers use the standard error envelope. See [response fields and examples](docs/investigation_api.md#evidencecore).

## Structured prediction

Send JSON and assert `complete: true`. Schema `"1"` accepts the original ordered event representation with offset-bearing timestamps, severity, component, raw message, and an optional caller evidence ID. Schema `"2"` accepts eligible-event totals, canonical template and severity frequencies, timestamp bounds, and explicit parser and normalization versions. Both run through the frozen bundle. See [request and response examples](docs/investigation_api.md#structured-prediction).

Offset-bearing timestamps are converted to UTC before comparisons and aggregation. Schema `"2"` also accepts two naive timestamps and preserves their source wall time. It rejects a mixed pair. The response returns the score, exact threshold, label, model and schema identities, unknown-template coverage, score semantics, and limitations. It creates no upload or evidence records.

Larger scores mean more anomalous. A score at or above the threshold yields `anomalous`, with lower scores yielding `normal`. All current scores are uncalibrated. Compare scores only within the same bundle.

## Evaluation

`GET /api/v1/evaluation` exposes published validation and test performance, class support, confusion counts, and methodology limitations. Startup loads optional comparisons from the release whose evaluation identity is pinned by the active bundle. `comparisons_status` is `available`, `unavailable`, or `invalid`. The last two return null comparisons and retain the primary metrics. Undefined subgroup metrics are null. Benchmark metrics are separate from upload diagnostics. EvidenceCore exposes signed contributions for an original uploaded session.

## Limits and errors

The default upload limit is 25 MiB plus a 64 KiB multipart allowance, with physical-line, block, association, and storage limits. Structured JSON defaults to 1 MiB and 5,000 eligible events. Raw preview defaults are 1 KiB per record and 64 KiB per page. See the [analysis storage guide](docs/analysis_storage.md) and [investigation limits](docs/investigation_api.md#limits-and-errors).

API route errors use an envelope such as `{"error":{"code":"invalid_session","message":"Session must be complete","details":[]}}`. `details` is an array of field errors when available.

| Status | Typical case |
| --- | --- |
| `400` | Malformed JSON or multipart body. |
| `404` | Analysis or session ID is unknown. |
| `405` | HTTP method is unsupported for the route. |
| `409` | Investigation requires a completed analysis. |
| `413` | Byte or event limit exceeded. |
| `415` | Unsupported media or file format. |
| `422` | Invalid field, unsupported payload schema, incomplete session, or inconsistent block membership. |
| `429` | Upload processing slots are busy or EvidenceCore and upload processing contend for the same resources. |
| `500` | Unexpected service failure or inconsistent evidence. |
| `503` | A compatible model or its evaluation is unavailable for a route that requires it. |
| `507` | Available storage, retention count, or SQLite index budget is exhausted. |
