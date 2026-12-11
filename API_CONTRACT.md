# REST API contract

The local API provides readiness, model metadata, multipart analysis, and saved summaries.

| Method and path | Status | Behaviour |
| --- | --- | --- |
| `GET /api/v1/health` | Implemented | Return `200` with `status: "ready"`, `app_version`, `model_ready: true`, and `bundle_id`. |
| `GET /api/v1/model` | Implemented | Return `200` with the active model and feature identities, score semantics, frozen threshold, evaluation summaries, and limitations. |
| `POST /api/v1/analyses` | Implemented | Accept one uncompressed HDFS log as multipart field `file`. Return `202` with `analysis_id`, `status`, and `status_url`, plus a `Location` header. The local implementation completes processing before responding. |
| `GET /api/v1/analyses` | Implemented | Return saved analysis summaries in reverse creation order, with optional `limit` and `cursor`. |
| `GET /api/v1/analyses/{analysis_id}` | Implemented | Return `running`, `completed`, or `failed` with source metadata, frozen model provenance, and available diagnostics. |
| `GET /api/v1/analyses/{id}/sessions` | Planned | Return a paginated session list with optional label filter and score sorting. Include an eligibility status for excluded sessions. |
| `GET /api/v1/analyses/{id}/logs` | Planned | Return paginated raw records with source line numbers and optional session filter. |
| `GET /api/v1/analyses/{id}/sessions/{session_id}` | Planned | Return session details, score and decision when eligible, local attributions, and raw evidence references. |
| `POST /api/v1/predict` | Planned | Score one structured complete session synchronously and return `200`. |
| `GET /api/v1/evaluation` | Planned | Return a published evaluation and global explanation summary linked to the active model version and split protocol. |

Readiness, metadata, and upload return `503` with error code `model_unavailable` if the process is serving without a loaded model. An invalid or missing startup bundle prevents startup. Swagger UI lives at `/docs` and the OpenAPI document at `/openapi.json`. See the [backend guide](docs/backend.md) for response examples and configuration.

`model_version` and `bundle_id` identify the same immutable served model in Task 4.1. `experiment_id` links to the training candidate and `final_evaluation_id` links to the published evaluation. Feature schema identity is exposed as `feature_schema_id` and `feature_schema_version`. The bundle declares `score_calibrated: false` and the HTTP score kind is `anomaly_score`. `decision_rule: "score_gte"` applies the full-precision threshold inclusively.

The analysis list contains `items` and a nullable `next_cursor`. Pass the returned cursor to retrieve older items. Analysis IDs are 32 lowercase hexadecimal characters. Invalid syntax returns `422` and a well-formed unknown ID returns `404`. The summary resource returns `200` for each stored lifecycle status. Diagnostics are available on completion and describe the input and model outputs. Planned investigation detail endpoints may return `409` when requested results are unavailable.

## Planned structured prediction

Example request for payload schema `1`. All shown fields are required except `evidence_id`. Timestamps are RFC 3339 with an explicit offset. The caller supplies ordered events for one block, including message text before normalization, and asserts session completeness. Every event must belong exclusively to the supplied `session_id`. Repeated or out-of-order events must follow the same validation rules as the raw upload pipeline.

Before implementing structured prediction, canonicalize offset-bearing timestamps to UTC before ordering or aggregation. Raw HDFS timestamps retain their source wall time and unspecified timezone. The upload path includes multi-block evidence in associated blocks' observed timestamp bounds and uses single-block records for predictive aggregates.

```json
{
  "schema_version": "1",
  "session_id": "blk_123",
  "complete": true,
  "events": [
    {
      "timestamp": "2008-11-09T20:35:25Z",
      "level": "INFO",
      "component": "dfs.DataNode",
      "message": "Receiving block blk_123",
      "evidence_id": "source-42"
    }
  ]
}
```

Illustrative response values show the JSON shape. A successful response includes all listed fields.

```json
{
  "schema_version": "1",
  "session_id": "blk_123",
  "model_version": "example-model",
  "feature_schema_version": "1",
  "score": 0.73,
  "score_kind": "anomaly_score",
  "threshold": 0.65,
  "label": "anomalous"
}
```

Scores and thresholds are finite numbers in the active model's score space. Larger values mean more anomalous and a score at or above the threshold yields `anomalous`, otherwise `normal`. `anomaly_score` has a model-specific scale. A `calibrated_probability` kind requires validated calibration and a scale of [0, 1]. Clients should compare scores within one model version.

`/api/v1` identifies the HTTP contract. `schema_version` identifies the structured prediction payload. `feature_schema_version` identifies the feature definitions and column order. `model_version` identifies immutable model, fitted preprocessing, score semantics, and threshold. An unsupported payload schema receives `422`. A model bundle with incompatible feature metadata is unavailable for scoring.

## Limits and errors

The default local upload limit is 25 MiB plus a separate 64 KiB multipart allowance, with physical-line, block, association, and storage limits. The planned structured request limit is 1 MiB and 5,000 events. Full HDFS dataset processing belongs to the offline pipeline. See the [analysis storage and limits guide](docs/analysis_storage.md).

API route errors use an envelope such as `{"error":{"code":"invalid_session","message":"Session must be complete","details":[]}}`. `details` is an array of field errors when available.

| Status | Typical case |
| --- | --- |
| `400` | Malformed JSON or multipart body. |
| `404` | Analysis or session ID is unknown. |
| `405` | HTTP method is unsupported for the route. |
| `409` | Requested analysis results are unavailable during processing. |
| `413` | Byte or event limit exceeded. |
| `415` | Unsupported media or file format. |
| `422` | Invalid field, unsupported payload schema, incomplete session, or inconsistent block membership. |
| `429` | All upload processing slots are busy. |
| `500` | Unexpected service failure with a generic client message. |
| `503` | A compatible model or its evaluation is unavailable for a route that requires it. |
| `507` | Available storage, retention count, or SQLite index budget is exhausted. |
