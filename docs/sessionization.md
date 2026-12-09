# HDFS block sessionization

The sessionization CLI builds a versioned SQLite database and JSON diagnostics from the already verified LogHub HDFS v1 inputs. The shared `logintel.ingestion.sessions.SessionAggregate` can also aggregate eligible records from a bounded input in memory.

## Session definition

A session comprises all successfully parsed events in the source scope with exactly one distinct block ID. Blocks may be interleaved across the full log. Repeated mentions of the same block within an event count once. The audit separately counts records with no block ID, records with multiple distinct IDs, and parser failures by category. Both positive and negative block IDs preserve their exact spelling. Every severity accepted by the shared parser contributes to a severity count.

For each block, timestamp bounds use the true minimum and maximum, and line-number bounds use the minimum and maximum physical source line numbers. Observed duration is calculated as the timestamp difference. Single-event sessions have duration zero, and a multi-event session can share one timestamp. Neither observed duration nor the final event establishes the outcome of a block operation. The line bounds bracket interleaved evidence. To retrieve all exact events for a block, a future consumer can scan the source with the shared parser.

## SQLite schema version 1

| Table | Contents |
| --- | --- |
| `sessions` | One row per `block_id` with timezone-naive ISO timestamp bounds, line bounds, and total event count |
| `event_templates` | Canonical `template_id`, component, normalized text, and normalization version |
| `session_event_counts` | Positive counts keyed by `(block_id, template_id)`, with foreign keys to the session and template |
| `session_severity_counts` | Positive counts keyed by `(block_id, level)`, with a foreign key to the session |
| `labels` | Exact `block_id` and original `Normal` or `Anomaly` ground truth, including IDs without an observed session |
| `metadata` | JSON values for build status and time, source identities, parser and schema versions, configuration, and coverage |

SQLite 3.37 or newer is required for strict tables. The primary keys support block lookup and visiting sparse counts for each block. These tables use `WITHOUT ROWID` and omit secondary indexes during ingestion. Template conflicts are rejected within a batch and across database transactions. Labels are streamed after aggregation through the validated CSV header, block ID, and label conventions from acquisition. Invalid rows, duplicate IDs, and conflicting labels fail the build. A left join measures label coverage without dropping sessions or filling in missing ground truth.

## Building and verifying

The CLI resolves both source paths from the existing verified manifest and checks their sizes and SHA-256 digests. A full run hashes raw bytes as they pass through the shared parser. A bounded run verifies the complete raw file in a streaming pass and records the scanned prefix digest separately. The CSV is hashed on the same open file used for streaming label validation. Source paths, sizes, digests, and parser versions are recorded in the database and report.

`--batch-size` defaults to 50,000 physical lines. A batch collects only block bounds, sparse counts, and canonical template mappings for its own records. It flushes parameterized UPSERTs in one transaction and clears its in-memory aggregates. The final short batch also flushes. SQLite uses a 32 MiB page-cache target, file-backed temporary storage, rollback journaling, full synchronization, and foreign-key enforcement. The build checks free space before staging. Peak memory depends on batch cardinality and SQLite working data, with no in-memory registry of all blocks or block-template combinations.

Source and consistency checks run on the staged database. Both outputs must use new paths. The CLI stages them in their destination directories and publishes the database after the report. A build that fails or is interrupted during processing does not publish a database. A hard stop may leave staging files or a report without its database. A usable artifact is the database and matching report together.

```powershell
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
$sessionDir = Join-Path $data 'HDFS_v1\sessionization'
.\.venv\Scripts\python.exe -m logintel.ingestion.sessionize --data-dir $data --max-lines 100000
.\.venv\Scripts\python.exe -m logintel.ingestion.sessionize --data-dir $data
.\.venv\Scripts\python.exe -m logintel.ingestion.sessionize --data-dir $data --inspect (Join-Path $sessionDir 'sessions_v1_full.sqlite3')
```

A sample uses a separate default name. Rebuilds require fresh output paths. `--inspect` reopens the database read-only, compares its SHA-256 and metadata with its report and the current manifest identities, and recalculates the database checks and statistics. Add `--verify-sources` to stream and verify the current raw log and label SHA-256 digests as a separate check. Byte-identical relocations can use a compatible manifest at the new data root. Provide `--report` if the report has a custom path. `verified_partial` means the source prefix was audited and may contain incomplete histories. `verified_complete` refers to the full source scope, which may still omit activity outside the capture window. The [split eligibility gate](splitting.md) requires current-source verification.

## Reconciliation and statistics

- Scanned physical lines equal parsed records plus parser failures. Parsed records equal included single-block events plus the two excluded block-count categories.
- Included events equal the sum of `sessions.event_count`, the sum of template counts, and the sum of severity counts. Each session separately reconciles its two sparse count totals and its timestamp and line bounds.
- Observed sessions equal matched plus unmatched observed sessions. Labelled blocks equal matched sessions plus labels without an eligible session. Matched sessions reconcile to their two ground-truth classes, and the matched and unmatched event totals reconcile to included events.
- SQLite `integrity_check` and `foreign_key_check` must pass before verified metadata is recorded. Every stored canonical template ID must recompute under the current rules.

Statistics come from the database. Duration and event-count summaries use exact ordered histograms, a median that averages the two middle ranks for an even population, and nearest-rank percentiles. Elapsed time includes aggregation, source validation, label insertion, database checks, and final database hashing. On Windows the CLI reads `PeakWorkingSetSize` via `GetProcessMemoryInfo` for the build process. This is peak resident working set and excludes system file-cache memory outside the process. If the API is unavailable, the report uses `null`. On Windows, an independent check can track the build's Python process in Task Manager with the **Peak working set** column enabled.

## Measured coverage · 9 December 2026

Both builds used Python 3.12.14, SQLite 3.53.1, the existing verified LogHub HDFS v1 files, and 50,000 physical lines per batch. The raw-log and label SHA-256 values matched the acquisition manifest. All observed events contained one distinct block ID. No parse failures, multi-block exclusions, or no-block exclusions were observed.

| Measure | First 100,000 lines | Full log |
| --- | ---: | ---: |
| Build status | `verified_partial` | `verified_complete` |
| Included events | 100,000 | 11,175,629 |
| Distinct sessions | 7,940 | 575,061 |
| Distinct labelled blocks | 575,061 | 575,061 |
| Matched sessions | 7,940 | 575,061 |
| Observed sessions without labels | 0 | 0 |
| Labelled blocks without an observed session | 567,121 | 0 |
| Matched `Normal` sessions | 7,627 | 558,223 |
| Matched `Anomaly` sessions | 313 | 16,838 |
| Events in matched sessions | 100,000 | 11,175,629 |
| Events in unmatched sessions | 0 | 0 |
| Distinct canonical template IDs | 20 | 140 |
| Block-template count rows | 39,018 | 4,170,736 |
| Block-severity count rows | 7,940 | 709,301 |
| Single-event sessions | 14 | 0 |
| Zero-duration sessions | 157 | 2,683 |
| Batches | 2 | 224 |
| Elapsed seconds | 19.320 | 845.660 |
| Physical lines per second | 5,176 | 13,215 |
| Database bytes | 27,856,896 | 572,231,680 |
| Peak process working set bytes | 79,245,312 | 114,823,168 |

| Full-log statistic | Minimum | Mean | Median | P25 | P75 | P90 | P95 | P99 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Events per session | 2 | 19.434 | 19 | 19 | 20 | 25 | 28 | 33 | 298 |
| Observed duration in seconds | 0 | 16,789.471 | 7,229 | 1,144 | 33,680 | 48,159 | 50,815 | 53,186 | 54,025 |

The full store has 10,812,836 `INFO` and 362,793 `WARN` events. Source timestamps span `2008-11-09T20:35:18` to `2008-11-11T11:16:28`. All checks passed at build time and during read-only inspection, including every session's count and bounds checks. The database and report pairs are under the external `HDFS_v1/sessionization` directory. The full database SHA-256 is `951b191d83861c256690527b9e80dd9db5991579af90ab4c229817e438db58cd`.

## Consumption by future features

Later splitting can read timestamp bounds and labels by block ID and record membership before fitting any transforms. The sparse count tables are keyed by block, allowing a future feature stage to fetch each session's template and severity counts without loading the complete database. The event-template registry describes observed canonical identities across the source. The eventual vocabulary must be fitted on training sessions only. Raw records and event sequences remain in the source file, and transition counts are outside this schema.
