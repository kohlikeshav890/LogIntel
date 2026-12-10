# Shared HDFS feature engineering

Task 2.3B creates ordered, sparse inputs for models of complete observed block sessions. The session store provides counts and time bounds. The benchmark uses complete observed histories, so early anomaly warning, event order, and transitions are outside its scope. Task 3.1 reuses the published files for the [Set A training and validation benchmarks](training.md).

## Eligibility and training vocabulary

The feature CLI verifies the original raw files, the read-only session database, and the existing split artifacts. It regenerates and verifies split membership and statistics in scratch SQLite, using the same checks as split inspection. The source database and published split files stay in place. Chronological exclusions stay outside every matrix.

For each protocol, one query selects distinct template IDs from blocks assigned to `train`. It joins the canonical template registry to describe only those selected IDs. The full registry describes observed templates across the source. The fitted vocabulary contains the training-observed subset in lexicographic full SHA-256 order. Its final event column, `template:unknown`, sums event counts for all unseen IDs. Training counts for that column are zero. Models trained on this column have no training variation from which to learn the effects of unfamiliar events.

## Shared input and predictor order

`FeatureInput` carries only two frequency maps, the eligible event count, and timezone-naive timestamp bounds. Both SQLite and `SessionAggregate` adapt to this representation. `transform_session` and `transform_sessions` accept a loaded `FeatureSchema` and return CSR matrices. Tests independently aggregate raw interleaved logs and compare every resulting column with persisted features. Inference can load a schema in memory and transform a session without opening the training database.

Every count must be a positive integer. The two maps each reconcile to the event total. Counts up to `2**24` are supported so all integer counts remain exactly representable in float32. Invalid IDs, severities, timestamps, count sums, and negative durations fail validation. The underlying source timestamps retain their unknown timezone. Offset-bearing structured timestamps remain a future serving task.

| Configuration | Ordered columns |
| --- | --- |
| Set A | `template:<full_sha256>` in vocabulary order, then `template:unknown` |
| Set B | All Set A columns, then the six behavioural columns below |
| Set C | All Set B columns through `other_severity_count` |

| Behavioural column | Definition |
| --- | --- |
| `event_count` | Total eligible events in the block |
| `distinct_template_count` | Number of actual positive-count template IDs, counting each unseen ID separately |
| `warn_count` | Events with exact severity `WARN` |
| `warn_ratio` | `warn_count / event_count` |
| `other_severity_count` | Events with levels other than `INFO` and `WARN` |
| `observed_duration_seconds` | Latest minus earliest observed timestamp in seconds, including zero when equal |

Event counts stay raw. Some behavioural fields deliberately overlap with information in the template counts. Set C is the predeclared duration ablation for the chronological shift. Schema loading reconstructs the supported columns and checks exact order, names, contiguous indices, dimensions, versions, and identities. Only the columns above can enter predictors. Hashes identify count columns, and block IDs, absolute timestamps, labels, row order, network or process fields, and pattern flags remain outside `X`.

## Sparse storage and identity

Three ordered SQLite cursors stream session, template, and severity aggregates by block ID. Primitive buffers build one partition's Set B in CSR form. Sets A and C use sparse prefix selection. Stored values are float32 with sorted unique column indices and implicit zeros. Targets are binary uint8 with `Normal = 0` and `Anomaly = 1`. All partitions use lexicographic block-ID order. Build and inspection check per-session event conservation, row identities, targets, and configuration equivalence. Schema JSON is loaded as structured data, and numerical loaders disable pickle.

Each protocol directory contains a `feature_report.json` and one subdirectory for each requested configuration. A configuration contains `feature_schema.json`, `feature_manifest.json`, and three `X_*.npz` files. The `shared` directory contains three `rows_*.txt` files with one block ID per LF-terminated line, three `y_*.npy` files, and three `pattern_seen_*.npy` files. Manifest references are relative to the protocol directory. The pipeline stages both reports and values, verifies them by reopening, then publishes the protocol directory under a new name.

File SHA-256 checksums verify stored bytes. Semantic CSR digests hash a version and dtype prefix, two little-endian uint64 shape dimensions, then float32 data, signed int64 column indices, and signed int64 row offsets in existing canonical CSR order. Each array has a little-endian uint64 length. Stable IDs also cover the schema, split provenance, aligned target and pattern digests, and raw row-file digest. The binary-vector digest covers its version, uint8 dtype, length, and bytes. Container metadata, dates, runtime versions, and output locations are outside the stable IDs.

## Pattern recurrence and future experiments

`pattern_seen_*.npy` records whether the exact pre-vocabulary count map appeared among training blocks. It uses the split audit's interned canonical sorted template/count bytes, with equality checked on full bytes. Repeated patterns limit claims about performance on novel behaviour, even with disjoint block IDs. Keep pattern flags separate from predictors and use them for later evaluation slices. Any future learned scaling, imputation, class weighting, or resampling must use training data only.

## Reproduce and inspect

```powershell
$python = '.\.venv\Scripts\python.exe'
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
& $python -m pip install -e '.[dev,features]'
& $python -m logintel.features.feature_cli --data-dir $data --protocol both --configuration all
& $python -m logintel.features.feature_cli --data-dir $data --protocol both --inspect
```

Use `--database`, `--report`, or `--splits` to select existing inputs. Use `--output` with a fresh directory for regeneration. Inspection checks existing file bytes and recomputes canonical values one partition at a time without publishing a second matrix collection.

## Measured results · 9 December 2026

The source registry contained 140 canonical templates. The chronological vocabulary contains **84** training-observed templates and the stratified vocabulary contains **104**. The chronological matrices include 438,985 blocks and the stratified matrices include 575,061. The approved class counts and row order are preserved across all configurations.

| Protocol | Set | Partition | Shape | Nonzeros | Density | Sparsity |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Chronological | A | Train | 272,902 × 85 | 2,198,283 | 9.4767% | 90.5233% |
| Chronological | A | Validation | 51,065 × 85 | 333,222 | 7.6770% | 92.3230% |
| Chronological | A | Test | 115,018 × 85 | 669,275 | 6.8457% | 93.1543% |
| Chronological | B | Train | 272,902 × 91 | 3,277,517 | 13.1977% | 86.8023% |
| Chronological | B | Validation | 51,065 × 91 | 486,548 | 10.4703% | 89.5297% |
| Chronological | B | Test | 115,018 × 91 | 1,014,681 | 9.6944% | 90.3056% |
| Chronological | C | Train | 272,902 × 90 | 3,006,425 | 12.2406% | 87.7594% |
| Chronological | C | Validation | 51,065 × 90 | 435,872 | 9.4840% | 90.5160% |
| Chronological | C | Test | 115,018 × 90 | 900,147 | 8.6957% | 91.3043% |
| Stratified | A | Train | 345,037 × 105 | 2,502,019 | 6.9061% | 93.0939% |
| Stratified | A | Validation | 115,013 × 105 | 834,099 | 6.9069% | 93.0931% |
| Stratified | A | Test | 115,011 × 105 | 834,598 | 6.9111% | 93.0889% |
| Stratified | B | Train | 345,037 × 111 | 3,696,870 | 9.6526% | 90.3474% |
| Stratified | B | Validation | 115,013 × 111 | 1,232,083 | 9.6509% | 90.3491% |
| Stratified | B | Test | 115,011 × 111 | 1,232,743 | 9.6563% | 90.3437% |
| Stratified | C | Train | 345,037 × 110 | 3,353,443 | 8.8355% | 91.1645% |
| Stratified | C | Validation | 115,013 × 110 | 1,117,621 | 8.8339% | 91.1661% |
| Stratified | C | Test | 115,011 × 110 | 1,118,254 | 8.8391% | 91.1609% |

| Protocol and partition | Eligible events | Unknown events | Sessions with unknown events | Unseen template IDs | Unknown event share | Normal / Anomaly |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Chronological train | 5,913,722 | 0 | 0 | 0 | 0% | 262,630 / 10,272 |
| Chronological validation | 891,681 | 7 | 3 | 5 | 0.000785% | 49,843 / 1,222 |
| Chronological test | 1,766,551 | 0 | 0 | 0 | 0% | 113,338 / 1,680 |
| Stratified train | 6,704,413 | 0 | 0 | 0 | 0% | 334,934 / 10,103 |
| Stratified validation | 2,235,220 | 26 | 10 | 19 | 0.001163% | 111,645 / 3,368 |
| Stratified test | 2,235,996 | 22 | 10 | 19 | 0.000984% | 111,644 / 3,367 |

In both protocols, training Set A had one all-zero and two zero-variance columns. The unknown bucket was all-zero and template `bf5113a2db88629032f5d59da80a1604628e131ea8fccf831e18e59ea9d88af2` was constant across training sessions. Sets B and C added the all-zero `other_severity_count`, bringing their totals to two all-zero and three zero-variance columns each. All columns remain in the schema.

Stored values, including implicit zeros, ranged from 0 to 203 in Set A, 0 to 54,025 in Set B, and 0 to 298 in Set C across the two protocols. The manifests record each column's range and constant-column diagnostics by partition. Pattern flags matched the approved overlap totals. They mark 50,803 chronological validation and 114,544 chronological test sessions, and 114,944 stratified validation and 114,953 stratified test sessions.

Generating both protocols took 165.696 seconds through staged readback and configuration manifest writes. This includes shared eligibility and pattern indexing, split verification, sparse construction, and compression. Protocol-specific work took 69.452 seconds for chronological and 59.878 seconds for stratified. The peak process working set was 252,542,976 bytes, measured by Windows `GetProcessMemoryInfo`. The chronological directory contains 18,125,347 bytes and the stratified directory contains 23,961,258 bytes, for 42,086,605 bytes total. Runtime versions were Python 3.12.14, NumPy 2.2.6, SciPy 1.15.3, and SQLite 3.53.1.

A separate read-only inspection took 136.309 seconds and reproduced all six artifact IDs and all 18 matrix content digests. An independent streaming comparison to the approved membership and original SQLite rows confirmed exact target alignment, row coverage, per-session event-count conservation, Set A and C projection equivalence, and pattern flags. The session database and both membership files retained their verified SHA-256 digests.

| Protocol | Set | Stable feature artifact ID |
| --- | --- | --- |
| Chronological | A | `dcd64e7feadfd73599027ca703aadc7256f3ad4a43e5904fc16627e40b05116a` |
| Chronological | B | `7e9c7962e029bb2863f008c788b4753948600930fc6a144c86ffb9f5a593d28c` |
| Chronological | C | `10b7f6b362b3a0fd4bb1ea834b00f462c732572924e2cda0bb5df8e99a07b530` |
| Stratified | A | `be95261cf58286356032f4d81f471e2e803f8c95e732e5110e9b057ce92739ae` |
| Stratified | B | `fdbd8385b12c17c0efd8df354983d1daafd753c983aa076ecf8d4e582a1df555` |
| Stratified | C | `a2db79f5824c9969eaa8aabaf41c421ba794bbb59919b96c0e093f27cb0b602a` |
