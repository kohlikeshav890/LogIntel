# HDFS upload analysis and evidence storage

The local API accepts an uncompressed HDFS text log and classifies observed eligible block events with the already-loaded primary model. The original source, per-record evidence index, and analysis summary persist across server restarts.

## Run and upload

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -e '.[backend-test,advanced]'
$env:LOGINTEL_DATA_DIR = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
& $python -m logintel.api
```

From a second PowerShell session, assign the path to a small supported log.

```powershell
$sample = 'C:\path\to\hdfs-sample.log'
$base = 'http://127.0.0.1:8000'
$analysis = curl.exe --silent --show-error --fail-with-body -F "file=@$sample" "$base/api/v1/analyses" | ConvertFrom-Json
Invoke-RestMethod "$base$($analysis.status_url)"
Invoke-RestMethod "$base/api/v1/analyses?limit=20"
```

`POST /api/v1/analyses` accepts exactly one multipart file named `file`. The server responds with HTTP 202, an `analysis_id`, `status: "completed"`, and a relative `status_url` also sent in the `Location` header. The local request remains open through processing and commit. GET requests can run while an upload is processing. List results use reverse catalog insertion order and return a cursor for older records.

## Configuration

The defaults target a single local Windows laptop. Adjust limits through the trusted server environment. Byte values are integer counts.

| Variable | Default | Reason |
| --- | --- | --- |
| `LOGINTEL_ANALYSIS_STORAGE_DIR` | `analyses` under `LOGINTEL_DATA_DIR` | External catalog and per-analysis files. An absolute directory is also supported. Keep it outside the repository, OneDrive, and frozen artifacts. |
| `LOGINTEL_MAX_UPLOAD_BYTES` | 26,214,400 (25 MiB) | Bounds stored raw bytes per upload. |
| `LOGINTEL_MAX_RECORD_BYTES` | 65,536 (64 KiB) | Bounds physical line payload parsing. LF and CRLF do not consume this payload allowance. Longer lines remain indexed as excluded evidence. |
| `LOGINTEL_MAX_PHYSICAL_LINES` | 150,000 | Caps indexed physical records, including rejected lines. |
| `LOGINTEL_MAX_SESSIONS` | 20,000 | Caps distinct observed block IDs and in-memory block aggregates. |
| `LOGINTEL_MAX_EVIDENCE_ASSOCIATIONS` | 300,000 | Caps relationships, including multi-block fan-out. |
| `LOGINTEL_MAX_CONCURRENT_ANALYSES` | 1 | Bounds simultaneous multipart reads, spools, and analysis workers. The allowed range is 1 through 4. |
| `LOGINTEL_DEFAULT_PAGE_SIZE` | 20 | Keeps ordinary summary pages small. |
| `LOGINTEL_MAX_PAGE_SIZE` | 100 | Caps response size and rows read per page. |
| `LOGINTEL_MAX_INDEX_BYTES` | 100,663,296 (96 MiB) | Caps the SQLite database per analysis through its page count. Rollback journal and catalog bytes are separate. |
| `LOGINTEL_MIN_STORAGE_FREE_BYTES` | 134,217,728 (128 MiB) | Free space reserve on the storage and spool volumes, plus conservative per-job allowance for source, index, rollback journal, and multipart spool. |
| `LOGINTEL_MAX_STORED_ANALYSES` | 100 | Caps retained catalog entries, including failures. No automatic eviction. |

The full multipart request is capped at the file limit plus 64 KiB. The server checks a supplied Content-Length early, counts each ASGI body chunk before yielding it to the multipart parser, limits the boundary to 70 bytes, and caps total part header field/value bytes at 16 KiB. Starlette can buffer up to 1 MiB of a file in memory before spooling to the OS temporary directory. The original-byte copy independently counts bytes in 64 KiB chunks. A malformed request or interrupted receive closes the spool, and the upload slot is released. Uvicorn and the OS can already have buffered data before the application receives a chunk. The cap governs application acceptance and parsing.

Use an uncompressed HDFS text log with the existing six-digit date and time header. File names and declared file MIME types are display metadata. The server rejects archives, binary control bytes, empty files, and inputs with zero parseable HDFS headers. Mixed files can contain failed decoding or malformed physical lines alongside valid records. Those failed lines stay in the evidence index. A body, file, line-count, block-count, or association limit fails the upload with HTTP 413 instead of publishing partial results. A long individual line is a line-level exclusion with an exact evidence span. Busy slots return HTTP 429. Storage or retention limits return HTTP 507.

The server reserves a slot before multipart parsing and runs blocking file, SQLite, and model work in a worker thread. This is a synchronous upload workflow. A slow sender can hold a slot, and client timeouts must allow the whole analysis to finish. Processing may finish after a client disconnects following a complete upload. There is no durable queue or automatic retry. Use one running server per analysis root. Loopback is suitable for a trusted local user. Production access would require separate authentication, authorization, timeouts, and deployment-level resource limits.

## Lifecycle and SQLite layout

```text
analyses/
  .owner.sqlite3
  catalog.sqlite3
  <analysis_id>/
    source.log
    evidence.sqlite3
```

The catalog assigns a generated analysis ID and an insertion sequence. It records the display filename, lifecycle status, UTC lifecycle timestamps, source hash and size, internal relative source location, parser and model identities, full-precision threshold, diagnostics, timings, and warnings. Filenames supplied by clients never select the storage path.

An analysis is recorded as `running` before source staging. The original bytes are copied and hashed, then reparsed into a staged evidence database in a transaction. The service renames both staged files and marks the catalog row `completed` last. Only completed rows are eligible for evidence retrieval. Rejected inputs are cleaned and removed from the catalog. An operational failure retains a `failed` summary with a sanitized failure code and removes its partial results. On the next startup, the exclusive SQLite owner lock prevents concurrent recovery. Startup converts interrupted running rows to failed and removes only their known staged or published artifact names. An unrelated file in an analysis directory keeps that directory in place.

The per-analysis evidence database stores one event per physical line. Each row includes its zero-based byte offset, exact raw length including any line terminator, parse status, timestamp, severity, template link, eligibility, and exclusion. The template table holds component and normalized template. The event-to-block table keeps every distinct association and supports indexed lookup by block. The session table records observed bounds, eligible bounds and counts, severity counts, unknown events, warnings, and nullable scores and decisions. The session-template table stores per-block template counts and indexes the reverse mapping. The analysis ID selects the database, and the evidence identity row binds it to the original source SHA-256, parser and normalization versions, model bundle, feature schema, and threshold.

## Eligibility and evidence reads

A valid event with one distinct block contributes once, including when the same ID appears repeatedly. Multi-block events update every associated block's observed temporal bounds and remain evidence. They contribute nothing to predictive aggregates. No-block and malformed records remain evidence without contributing. Blocks established solely through multi-block evidence are unscorable. Observed HDFS timestamps remain timezone-naive. Sessions with eligible records use the shared `SessionAggregate` and frozen schema-bound inference in batches of up to 128, with unknown templates mapped to the original unknown column. The stored decision uses `score >= threshold` at full precision.

Scores apply to observed eligible events. An uploaded log can omit earlier or later events from a block's history, and the benchmark used complete observed HDFS sessions. The analysis reports predicted counts and the scored-session anomaly proportion. It has no ground-truth labels or benchmark performance metrics. Unknown templates change feature coverage and do not independently trigger anomaly decisions.

`AnalysisStore.read_evidence(analysis_id, line_number)` checks the completed catalog entry, trusted paths, index version and identity, neighboring offsets, original file size and modification time, and physical record bounds. It seeks directly to the byte range. UTF-8 multibyte characters, LF, CRLF, a final line without a newline, and drained oversized lines retain their original bytes. A single read is bounded by the stored source size. The service verifies the whole-source SHA-256 during indexing. `verify_source` performs an explicit full verification when needed. Direct record retrieval relies on trusted write control for the storage root and does not hash the source on every read. Keep the index and source together when backing up an analysis.

Task 4.3 exposes session investigation and indexed raw-text previews. The preview handler uses the same internal range reader as exact-byte retrieval and limits the bytes allocated for each record. The HTTP contract reports the original offset and length alongside decoded text. The stored identities, byte ranges and session-template counts remain available to a future EvidenceCore investigation service. Adaptive retrieval, omitted-contribution bounds, and decision certificates remain research work. A certificate would establish consistency with the frozen model decision. See the [investigation API guide](investigation_api.md).

## Local verification on 11 December 2026

The smoke check selected the first three normal and first three anomalous blocks by final eligible line and block ID from the approved chronological training membership, restricted to blocks with more than three eligible events. It copied the matching raw records in source order during a read-only scan of the original log and reconciled every block's count against the benchmark session store. The sample had three four-event blocks and three nineteen-event blocks. Sampling used training labels for representation only. The upload API classified the input without labels. A separate synthetic upload covered malformed, no-block, multi-block, unknown-template, multibyte, oversized, CRLF, and final unterminated records.

Observed `POST /api/v1/analyses` response for the training sample

```json
{
  "analysis_id": "d808968fb34945de97d1135ad040deb5",
  "status": "completed",
  "status_url": "/api/v1/analyses/d808968fb34945de97d1135ad040deb5"
}
```

The HTTP 202 response included the same value in `Location`. The training summary returned SHA-256 `fb4c0d213604cd4abb7cdeb830301e4cff2d772022bb21add26608fbb1684f92`, bundle `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017`, and threshold `0.9978576646369541`.

| Observed measure | Training sample | Synthetic edge sample |
| --- | ---: | ---: |
| Source bytes | 9,935 | 65,769 |
| Physical lines / eligible events | 69 / 69 | 6 / 2 |
| Observed / scored / unscorable blocks | 6 / 6 / 0 | 3 / 2 / 1 |
| Normal / anomalous predictions | 3 / 3 | 2 / 0 |
| Unknown-template events | 0 | 2 |
| No-block / multi-block / parse failures | 0 / 0 / 0 | 1 / 1 / 2 |
| Parse, aggregation and evidence writes | 29.808 ms | 87.857 ms |
| Schema-bound scoring | 3.665 ms | 1.414 ms |
| HTTP request through acknowledgement | 186.265 ms | 229.352 ms |
| Per-analysis evidence database | 65,536 bytes | 49,152 bytes |

SQLite 3.53.1 used 16,384 bytes for the shared catalog. The server's observed peak Windows working set through both uploads was 141,148,160 bytes. These are single-run measurements on small inputs. Repeat the check on representative larger captures before using the timings for capacity planning.

Health, model metadata, Swagger, OpenAPI, list, and summary requests returned HTTP 200 on loopback. The list and both summaries matched after a clean server restart. SQLite quick checks and foreign-key checks passed. Direct retrieval matched the original bytes for all 75 physical records, including the synthetic oversized record. All 310 files in the original benchmark and bundle inventory matched their before/after SHA-256 values. The smoke files and catalog used an isolated temporary data root.

## Tests

```powershell
& $python -m pytest tests/unit/test_analysis_api.py tests/unit/test_api.py tests/unit/test_model_bundle.py tests/unit/test_parser.py --tb=short
& $python -m pytest --tb=short
& $python -m ruff check .
& $python -m pip check
git diff --check
```
