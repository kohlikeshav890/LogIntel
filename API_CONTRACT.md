# Draft REST API contract

Every route in this document is proposed. Task 1.1 provides package installation and identity only.

| Method and path | Proposed behaviour |
| --- | --- |
| `GET /api/v1/health` | Return service status and model readiness. |
| `GET /api/v1/model` | Return the active model version, feature schema, score kind, threshold, and training provenance. |
| `POST /api/v1/analyses` | Accept one raw HDFS log as multipart field `file`. Return `202` with an analysis ID and a status URL. |
| `GET /api/v1/analyses/{id}` | Return `queued`, `running`, `completed`, or `failed` with available coverage, model version, and failure details. |
| `GET /api/v1/analyses/{id}/sessions` | Return a paginated session list with optional label filter and score sorting. Include an eligibility status for excluded sessions. |
| `GET /api/v1/analyses/{id}/logs` | Return paginated raw records with source line numbers and optional session filter. |
| `GET /api/v1/analyses/{id}/sessions/{session_id}` | Return session details, score and decision when eligible, local attributions, and raw evidence references. |
| `POST /api/v1/predict` | Score one structured complete session synchronously and return `200`. |
| `GET /api/v1/evaluation` | Return a published evaluation and global explanation summary linked to the active model version and split protocol. |

Draft list responses contain `items` and a nullable `next_cursor`. Detail endpoints return `409` while an analysis is pending if the requested results are unavailable. A failed analysis is represented in the status resource.

## Structured prediction

Example request for payload schema `1`. All shown fields are required except `evidence_id`. Timestamps are RFC 3339 with an explicit offset. The caller supplies ordered events for one block, including message text before normalization, and asserts session completeness. Every event must belong exclusively to the supplied `session_id`. Repeated or out-of-order events must follow the same validation rules as the raw upload pipeline.

Before implementation, resolve the mixed-offset timestamp audit finding by canonicalizing these timestamp instants to UTC before ordering or aggregation. Raw HDFS timestamps retain their source wall time and unspecified timezone. The raw upload path must also retain multi-block evidence and account for the affected temporal bounds in eligibility checks.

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

Provisional local limits are one UTF-8 text file up to 50 MiB per analysis, with archives unsupported, and 1 MiB and 5,000 events per structured request. The upload path will enforce the byte limit while streaming. Full HDFS dataset processing belongs to the offline pipeline. Revisit these limits after profiling.

Non-success responses use an envelope such as `{"error":{"code":"invalid_session","message":"Session must be complete","details":[]}}`. `details` is an array of field errors when available.

| Status | Typical case |
| --- | --- |
| `400` | Malformed JSON or multipart body. |
| `404` | Analysis or session ID is unknown. |
| `409` | Requested analysis results are unavailable during processing. |
| `413` | Byte or event limit exceeded. |
| `415` | Unsupported media or file format. |
| `422` | Invalid field, unsupported payload schema, incomplete session, or inconsistent block membership. |
| `500` | Unexpected service failure with a generic client message. |
| `503` | A compatible model or its evaluation is unavailable for a route that requires it. |
