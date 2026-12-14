# Investigation API and React handoff

The default base URL is `http://127.0.0.1:8000/api/v1`. The FastAPI schemas are available at [Swagger UI](http://127.0.0.1:8000/docs) and [OpenAPI JSON](http://127.0.0.1:8000/openapi.json). The server allows the configured frontend origins, with `http://localhost:5173` as the default.

| Method | Path relative to the API base | Request | Main response |
| --- | --- | --- | --- |
| GET | `/health` | None | Ready version and bundle ID. |
| GET | `/model` | None | Frozen schema, threshold, labels, and model metadata. |
| POST | `/analyses` | Multipart `file` | HTTP 202 with completed analysis ID, status URL, and `Location`. |
| GET | `/analyses` | `limit`, numeric `cursor` | Saved summaries in reverse insertion order. |
| GET | `/analyses/{analysis_id}` | None | Lifecycle `running`, `completed`, or `failed`. Diagnostics and prediction counts are populated on completion. |
| GET | `/analyses/{analysis_id}/sessions` | Session filters and sort | Cursor page of persisted predictions, timestamps, counts, and warnings. |
| GET | `/analyses/{analysis_id}/sessions/{session_id}` | `template_limit`, `template_cursor` | Session detail with its stored score, source and model provenance, template counts and multi-block references. |
| POST | `/analyses/{analysis_id}/sessions/{session_id}/evidencecore` | JSON `trust` and `budget` | Verified certificate summary or typed investigation outcome. |
| GET | `/analyses/{analysis_id}/logs` | Evidence filters | Source-ordered cursor page of indexed records and bounded raw-text previews. |
| POST | `/predict` | Versioned JSON | One structured prediction using the active frozen model. |
| GET | `/evaluation` | None | Published benchmark metrics and optional comparisons. |

## Frontend flow

Upload a browser `FormData` file and allow the browser to generate the multipart boundary. Keep the upload view pending until the request returns. Load the returned `status_url` against the server origin. The status URL already includes the API prefix. Use the analysis ID in session and log routes and link a session detail to logs filtered by its `session_id`. Render `raw_text_preview` as text. Display benchmark data from `/evaluation` independently of upload predictions.

Use `next_cursor` to continue a list, and replace it after each page. Analysis list cursors are numeric. Session, session-template, and evidence cursors are strings scoped to the analysis and their filter and sort context. Keep the selected filters and sort while using a cursor. Changing the page size is allowed. There is no cursor on the final page. Completed analyses are immutable through this API, so equivalent queries return the same order across restarts.

## Query parameters and fields

| Route | Parameters | Default and ordering |
| --- | --- | --- |
| Sessions | `label=all|normal|anomalous|unscorable`, exact `session_id`, `sort=score|event_count|observed_timestamp`, `direction=asc|desc`, `limit`, `cursor` | Score descending by default. Observed timestamp means the latest observed timestamp. Null scores sort last, and ties use ascending block ID. |
| Session detail | `template_limit`, `template_cursor` | Templates ordered by canonical ID. Each page returns `next_template_cursor`. Multi-block evidence shows up to ten associated lines. |
| Raw logs | Exact `session_id` and `record_id`, canonical `template_id`, exact `severity`, `parse_status=parsed|failed`, `eligible=true|false`, `exclusion_reason`, `limit`, `cursor` | Records ordered by physical line ascending. Filters combine with AND. |

`exclusion_reason` accepts `no_block`, `multiple_blocks`, `empty_record`, `malformed_header`, `invalid_timestamp`, `decoding_error`, and `record_too_long`. Filter multi-block evidence with the selected block ID and `exclusion_reason=multiple_blocks`. The session detail's `excluded_evidence_count` counts associated excluded records. A failed parse has no reliable block association and appears in the analysis-wide log list.

An unscorable block has null `score`, `label`, and eligible timestamp bounds. The session detail reports the observed duration between indexed endpoints. Uploads can omit parts of a block's history, and HDFS timestamps carry no inferred offsets. Each template has `known: true|false` when its original schema is loaded. A historical analysis with a different unavailable schema returns `known: null`. Component and normalized descriptions are previewed up to 256 and 512 characters, with `description_truncated` indicating truncation.

Evidence has a one-based `record_id` equal to its physical line number, a zero-based `byte_offset`, and an exact original `raw_length` that includes any line ending. Failed parses have null timestamp, severity and template. Eligible lines have null exclusion reason. Association previews include up to 100 block IDs of at most 128 characters each, with the full association count and a truncation flag. IDs used as session filters or path values accept up to 128 characters. The local database retains the full association set.

Previews decode a source-byte prefix as UTF-8 with replacement characters for incomplete or invalid sequences. CRLF and LF are preserved in the decoded text. `preview_bytes` counts original source bytes, and `preview_truncated` applies to the byte prefix. Any replacement characters and JSON escaping can change the wire size. A page opens the pinned evidence index and its source once. Each range is checked against the file length, original modification time, neighboring indexed offsets, and physical boundaries. The SHA-256 checked at ingestion binds the source to its index. Direct reads rely on trusted local write control, with a whole-source verification helper available for deliberate integrity checks. `retrieval` counts records, logical bytes read, and Python read calls, including boundary probes. OS caching and buffered reads affect physical I/O.

## EvidenceCore

POST to the completed session's `evidencecore` action with an uncompressed `application/json` body of up to 1,024 bytes. FastAPI counts actual streamed bytes before parsing. Both fields are required and extra keys are rejected.

```json
{"trust":"whole-source-hash","budget":"budgeted"}
```

The allowlist is `trusted-local` or `whole-source-hash` for `trust` and `standard` or `budgeted` for `budget`. Standard uses the offline profile. Budgeted applies 8 KiB, eight source reads and sixteen selected records per generation or replay phase. Whole-source hashing is charged to each phase. One investigation can run at a time, with mutual exclusion between EvidenceCore and active uploads. If a request is cancelled, the worker retains its slot and storage until it finishes. Shutdown drains those workers before closing the store.

HTTP 200 uses a discriminated `status` and echoes `analysis_id`, `session_id`, `trust` and `budget`. Responses carry `Cache-Control: no-store`.

The current summary requires evaluator `canonical-single-csr/2`. The client checks certified results against the submitted configuration and loaded session, including the inclusive anomaly threshold and strict normal threshold. An inconsistent response displays a sanitized error and can be retried with the existing generate action. Changing the configuration clears the displayed result. The backend establishes the proof by replaying the full witness.

| Certified response field | Meaning |
| --- | --- |
| `witness_id`, `binding` | Canonical offline semantic identity, source SHA-256 and byte length, bundle and feature schema IDs, and pinned numerical evaluator and runtime. |
| `prediction` | Original score and threshold as decimal JSON numbers and exact hexadecimal encodings, predicted class, and exact full-row parity. |
| `evidence` | `index_only`, `partial` or `full`, true eligible/selected/omitted counts and selected bytes, and up to 24 references in source order. Each reference includes line, offset, length, raw SHA-256, template and column. `references_truncated` indicates additional selected references. |
| `proof` | Exact real-product reference logit endpoints, verified deployed-score interval in decimal and hex, method, number of admitted completions, and verified independent backend replay. |
| `execution` | Generation and replay may each include actual logical bytes, read calls, hashing bytes and calls, scorer rows and elapsed nanoseconds. Combined bytes, planning/total time and a nullable fallback reason describe the run. A fallback reason on a failed outcome means the fallback path was attempted, which may stop at preflight. |
| `contributions` | Up to six positive and six negative fitted products for the original row, with known-template descriptions and counts. Includes the unknown column, intercept, the rounded display of the exact-product reconstruction, the actual deployed logit and their exact-product distance and parity. This attribution is separate from the certificate. |

`integrity_failure`, `unsupported_input`, `unscorable`, `budget_exhausted`, `numerical_ambiguity` and `insufficient_evidence` return a sanitized message and available execution measurements. A successful outcome requires actual backend replay. An unstarted phase or unmeasured time is null. The HTTP summary exposes at most 24 selected references and the CLI provides the complete private witness. A reference can open `/logs?session_id=blk_6301&record_id=1` for the exact decoded preview.

Route-level errors use the existing envelope. Missing analysis or session returns 404, incomplete analysis 409, oversized body 413, unsupported request media 415, invalid fields 422 and busy resources 429. A corrupted trusted index or source produces the typed integrity failure when identified by EvidenceCore. See the [trust model, proof scope, and local reproduction](evidencecore.md).

## Structured prediction

Schema `"1"` accepts ordered HDFS events with an explicit UTC offset on every timestamp. Offsets can differ, and order is checked after conversion to UTC. Repeated events count separately. Every event must refer exclusively to the submitted block. The optional caller `evidence_id` creates no stored evidence. Parser and normalization versions default to the supported HDFS versions in this schema.

```json
{
  "schema_version": "1",
  "session_id": "blk_123",
  "complete": true,
  "events": [{
    "timestamp": "2008-11-09T20:35:25Z",
    "level": "INFO",
    "component": "dfs.DataNode",
    "message": "Receiving block blk_123"
  }]
}
```

Schema `"2"` accepts the equivalent counts and explicit versions. It accepts either two naive times or two offset-bearing times. Naive times keep the source wall clock. Aware times convert to UTC before verifying order and elapsed duration. Template and severity entries are unique, counts are JSON integers, and both totals equal the positive eligible count. A zero entry contributes nothing. Either list accepts up to 5,000 entries. Invalid counts, incompatible versions, or incomplete sessions return HTTP 422. Use the API's eligible timestamp bounds when constructing an aggregate from session detail.

This request reproduced the stored anomalous decision in the real smoke test.

```json
{
  "schema_version": "2",
  "session_id": "blk_-3048100091565287612",
  "complete": true,
  "parser_version": "hdfs-header-v1",
  "normalization_version": "hdfs-regex-v1",
  "first_timestamp": "2008-11-09T20:39:58",
  "last_timestamp": "2008-11-09T20:40:02",
  "eligible_event_count": 4,
  "template_counts": [
    {"template_id": "66cb06703502f7a20a5b753be34391c52ef96cd200eddceb31dc22078122467a", "count": 2},
    {"template_id": "985e1b3ec27397a4ee95be4bfbeba6874814f6ba54c55a040664d209de60ce93", "count": 1},
    {"template_id": "bf5113a2db88629032f5d59da80a1604628e131ea8fccf831e18e59ea9d88af2", "count": 1}
  ],
  "severity_counts": [{"severity": "INFO", "count": 4}]
}
```

Scores are uncalibrated, with higher values indicating greater model evidence for the anomaly class. Apply the exact inclusive threshold supplied by the response. Use rounding for display only. Unknown-template events use the bundle's unknown column and have their own coverage fields.

## Limits and errors

| Setting | Default |
| --- | --- |
| `LOGINTEL_DEFAULT_PAGE_SIZE` / `LOGINTEL_MAX_PAGE_SIZE` | 20 / 100 records. |
| `LOGINTEL_MAX_EVIDENCE_PREVIEW_BYTES` | 1,024 original bytes per record. |
| `LOGINTEL_MAX_EVIDENCE_PAGE_BYTES` | 65,536 original preview bytes per page. A page can end early at the byte cap. |
| `LOGINTEL_MAX_PREDICTION_BYTES` | 1,048,576 JSON bytes. The application counts actual received bytes before FastAPI buffers the body. |
| `LOGINTEL_MAX_PREDICTION_EVENTS` | 5,000 eligible events. Schema 1 also has a 5,000-entry cap. |
| `LOGINTEL_EVALUATION_PATH` | `HDFS_v1/evaluations/task-3.3b` under the external data directory. Absolute local overrides are supported. |

```json
{
  "error": {
    "code": "invalid_cursor",
    "message": "Use a cursor returned for this analysis, filter, and sort",
    "details": []
  }
}
```

Handle 400 for malformed JSON or multipart, 404 for missing analyses or sessions, 409 for unfinished or failed investigation, 413 for size and resource caps, 415 for unsupported content, 422 for invalid fields or cursors, 429 for busy upload slots, and 507 for storage limits. Evidence integrity failures return 500 with `evidence_unavailable`. Use the message for the client and the code for programmatic handling.

The optional evaluation release is checked at startup against the bundle's evaluation ID and plan ID. The API verifies the manifest identity and the size and SHA-256 of the comparison JSON it reads. The eight approved candidates and their seen and unseen pattern metrics come from this published metadata. Score arrays, feature matrices and original HDFS files are unnecessary. An absent release returns `comparisons_status: "unavailable"`, and an invalid release returns `"invalid"`. Both preserve the primary metrics and set comparisons to null.

## Local verification

Start the API with the pinned bundle and an external analysis root. These commands use the project virtual environment.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -e '.[backend-test,advanced]'
$env:LOGINTEL_DATA_DIR = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
& $python -m logintel.api
```

From another terminal, upload a small HDFS sample and follow its status URL.

```powershell
$server = 'http://127.0.0.1:8000'
$upload = curl.exe --silent --show-error --fail-with-body -F "file=@sample.log" "$server/api/v1/analyses" | ConvertFrom-Json
$analysis = "$server$($upload.status_url)"
$page = Invoke-RestMethod "$analysis/sessions?limit=2&label=anomalous"
$block = $page.items[0].session_id
Invoke-RestMethod "$analysis/sessions/$block"
Invoke-RestMethod "$analysis/logs?session_id=$block"
Invoke-RestMethod "$server/api/v1/evaluation"
```

### Observed responses on 11 December 2026

The verification rebuilt the same read-only 69-record training trace sample used in Task 4.2. All six selected blocks were in the approved chronological training membership. The separately uploaded six-record synthetic log included multi-block, unknown, no-block, malformed and oversized records.

The first score-sorted page returned these two items, with a cursor for the remainder.

```json
{
  "items": [
    {"analysis_id":"56d37b81b3a74d879f779739231f4ff5","session_id":"blk_-3048100091565287612","first_observed_timestamp":"2008-11-09T20:39:58","last_observed_timestamp":"2008-11-09T20:40:02","eligible_event_count":4,"distinct_template_count":3,"unknown_template_event_count":0,"score":0.9999999054946282,"label":"anomalous","status":"scorable","warnings":["uncertain_completeness"]},
    {"analysis_id":"56d37b81b3a74d879f779739231f4ff5","session_id":"blk_-5447417104355795463","first_observed_timestamp":"2008-11-09T20:39:43","last_observed_timestamp":"2008-11-09T20:39:48","eligible_event_count":4,"distinct_template_count":3,"unknown_template_event_count":0,"score":0.9999999054946282,"label":"anomalous","status":"scorable","warnings":["uncertain_completeness"]}
  ],
  "next_cursor": "46d89eb19aa08c3e93ebf40b72f75bed51c55dc8cfa398ea83ffe56e10a0226b.2"
}
```

The detailed responses returned the following persisted values. Both had source SHA-256 `fb4c0d213604cd4abb7cdeb830301e4cff2d772022bb21add26608fbb1684f92`, no exclusions, `next_template_cursor: null`, and the completeness warning. All listed templates were known, and the prediction responses matched these scores and decisions exactly at threshold `0.9978576646369541`.

| Session detail | Observed bounds | Duration | Counts | Score and label |
| --- | --- | ---: | --- | --- |
| `blk_-3048100091565287612` | 20:39:58 to 20:40:02 | 4 s | 4 INFO, 3 templates, 0 unknown | `0.9999999054946282` anomalous |
| `blk_-1817820928454947202` | 21:30:22 to 21:38:11 | 469 s | 19 INFO, 7 templates, 0 unknown | `0.0002634572447285221` normal |

Observed structured response for the anomalous block

```json
{
  "schema_version": "2",
  "session_id": "blk_-3048100091565287612",
  "score": 0.9999999054946282,
  "threshold": 0.9978576646369541,
  "label": "anomalous",
  "model_version": "48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017",
  "bundle_id": "48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017",
  "feature_schema_id": "60d3a71e6143e3da085515e0ef14f94500008ca0008685eba2ea504aac3cf190",
  "feature_schema_version": 1,
  "parser_version": "hdfs-header-v1",
  "normalization_version": "hdfs-regex-v1",
  "decision_rule": "score_gte",
  "score_kind": "anomaly_score",
  "score_orientation": "higher_is_more_anomalous",
  "score_calibrated": false,
  "eligible_event_count": 4,
  "unknown_template_event_count": 0,
  "unknown_template_count": 0,
  "unknown_template_event_proportion": 0.0,
  "limitations": [
    "Session completeness is asserted by the caller. Scores are uncalibrated.",
    "The benchmark covers complete observed HDFS sessions."
  ]
}
```

The synthetic first log-page response contained this complete record.

```json
{
  "associated_block_ids": ["blk_901"],
  "association_count": 1,
  "associations_truncated": false,
  "record_id": 1,
  "line_number": 1,
  "byte_offset": 0,
  "raw_length": 55,
  "parse_status": "parsed",
  "timestamp": "2008-11-10T00:00:01",
  "severity": "WARN",
  "template": {
    "template_id": "a4eacaf46f72e4163f3810d48604e13c2ea23f3fb1d577b770d5e3627fc87347",
    "component": "dfs.Smoke",
    "normalized_template": "café <BLOCK> <BLOCK>",
    "description_truncated": false
  },
  "eligible": true,
  "exclusion_reason": null,
  "raw_text_preview": "081110 000001 1 WARN dfs.Smoke: café blk_901 blk_901\r\n",
  "preview_bytes": 55,
  "preview_truncated": false
}
```

The page reported one record read, 55 logical bytes read, and one read call. The synthetic multi-block line linked `blk_901` and `blk_902`, and the latter remained unscorable. The 65,550-byte synthetic oversized record returned a 1,024-byte truncated preview.

The evaluation response reported ID `91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a` and `comparisons_status: "available"` with eight comparisons and two pattern subgroups per comparison. The primary chronological results matched the verified bundle.

| Partition | Normal / anomaly support | Average Precision | ROC-AUC | Precision | Recall | F1 | FPR | TP / TN / FP / FN |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Validation | 49,843 / 1,222 | 0.9999999999999999 | 1.0 | 1.0 | 1.0 | 1.0 | 0.0 | 1,222 / 49,843 / 0 / 0 |
| Test | 113,338 / 1,680 | 0.9989480686754402 | 0.9999806205458767 | 1.0 | 0.9946428571428572 | 0.9973142345568488 | 0.0 | 1,671 / 113,338 / 0 / 9 |

| Loopback request | Observed elapsed time |
| --- | ---: |
| Analysis summary | 17.817 ms |
| First session page / anomaly filter | 40.981 / 52.461 ms |
| Normal / anomalous session detail | 25.137 / 21.471 ms |
| Training session evidence, normal / anomalous | 51.880 / 26.078 ms |
| Structured prediction, normal / anomalous | 24.861 / 7.217 ms |
| Evaluation | 5.773 ms |

These are single-request measurements on small inputs. Health, model metadata, uploads, list, summary, sessions, logs, prediction, evaluation, Swagger and OpenAPI all responded successfully. The same investigation responses remained readable after restart. The service also started from a four-file bundle-only data root and served identical primary metrics with comparison status unavailable. Internal exact-byte reads matched all 75 indexed lines. All 310 original benchmark and model files retained their SHA-256 checksums.
