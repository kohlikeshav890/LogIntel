# Leakage-safe HDFS dataset splits

Task 2.3A creates fixed memberships for the LogHub HDFS v1 benchmark from the existing full session store. The chronological protocol is the primary evaluation and the stratified block-disjoint protocol is a separate secondary evaluation.

## Eligibility and source integrity

Before generating or inspecting splits, the gate verifies the store SHA-256 against its report, reconciles metadata, compares the database schema and parser and normalization versions, and reruns SQLite and session invariants. It also independently streams the current `HDFS.log` and `anomaly_label.csv` and compares their SHA-256 values with the manifest and store provenance. Source identity follows the logical role, size, digest, and compatible dataset version. Machine-specific paths are retained as provenance, allowing byte-identical relocation. The session CLI exposes artifact inspection with `--inspect` and current-source hashing with `--inspect ... --verify-sources`.

The schema-1 benchmark accepts only `verified_complete` stores with the manifest's full physical-line count, raw byte count, and digest. Every block must have valid timezone-naive ISO second bounds in ascending order, a valid block ID, and a valid ground-truth label. Parser failures, no-block and multi-block exclusions, unmatched sessions, and unmatched labels must each be zero. A rejected record can hide temporal activity, so future quarantine policies require an explicit eligibility policy. A verified source prefix remains ineligible.

The cached acquisition check streams SHA-256 from the pinned, verified ZIP members and compares those values with the extracted files. ZIP validation rejects Windows device names consistently across hosts. The frozen parser and normalization versions are `hdfs-header-v1` and `hdfs-regex-v1`.

## Primary chronological split

Order all eligible session starts by `(first_timestamp, block_id)`. Select the values at one-based ranks `ceil(0.60 × N)` and `ceil(0.80 × N)` as `t1` and `t2`. The membership query uses timestamps alone after the cutoffs are fixed. All sessions with the same start timestamp follow the same boundary rules.

| Partition | Assignment |
| --- | --- |
| `train` | Ends strictly before `t1` |
| `validation` | Starts at or after `t1` and ends strictly before `t2` |
| `test` | Starts at or after `t2` |
| `excluded` | Starts before a cutoff and ends at or after it |

An excluded row records `crosses_t1`, `crosses_t2`, or `crosses_both`. Inclusive crossing totals for `t1` and `t2` each include sessions that cross both. Every eligible block appears once, including exclusions. End times in each retained partition must precede the earliest start in the next partition. Labels are joined after assignment to report class balance and verify that every retained partition has both classes. Insufficient class support fails verification without altering the cutoffs.

## Secondary stratified split

Within each ground-truth class, rank blocks by the SHA-256 digest of the decimal seed, class name, and exact block ID encoded as NUL-separated ASCII fields. Break digest ties by block ID. This seeded order is stable across database iteration orders and runtimes. The default seed is `42`.

For each class, take the integer floors of 60%, 20%, and 20%. Award the remaining places in descending fractional-remainder order with ties resolved in train, validation, test order. Assign contiguous ranks to the realized class allocations. All eligible blocks are assigned exactly once, and each partition must contain both classes. Session time ranges may overlap under this protocol.

## Artifacts and reproduction

Each protocol directory contains `membership.csv` and `split_manifest.json`. The CSV uses LF line endings, an ASCII header, and lexicographic block-ID order. Its columns are `block_id`, `partition`, and `exclusion_reason`. Labels remain in the source store. The manifest records the algorithm and eligibility policy, source and database identities, parameters, distributions, membership SHA-256, build time, and runtime versions. The stable split ID hashes canonical JSON containing the schema, protocol, algorithm version, content provenance, assignment parameters, and membership digest. Generation times and paths are outside the stable ID.

The builder uses staged files and checks output names before publication. Membership, canonical pattern storage, and statistics use disposable SQLite tables. Inspecting an artifact hashes its CSV, rechecks eligibility, regenerates its membership and diagnostics in scratch storage, and compares their hashes, stable identity, and statistics.

```powershell
$python = '.\.venv\Scripts\python.exe'
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
$splits = Join-Path $data 'HDFS_v1\splits'
& $python -m logintel.features.split_cli --data-dir $data --protocol both --seed 42
& $python -m logintel.features.split_cli --data-dir $data --inspect (Join-Path $splits 'chronological_v1') --inspect (Join-Path $splits 'stratified_v1')
```

Use `--output` with a fresh destination to regenerate files and `--database` or `--report` when using custom session artifact paths. Verification reuses the published session database read-only.

## Measured results · 9 December 2026

The existing full store admitted all 575,061 sessions, with 558,223 `Normal` and 16,838 `Anomaly` labels. Its 11,175,629 physical lines reconciled to included events with zero failures, exclusions, or unmatched labels and sessions. The first-100,000-line store was rejected for incomplete coverage.

The chronological ranks were 345,037 and 460,049. The corresponding cutoffs were `2008-11-11T04:17:26` and `2008-11-11T07:42:33`. The split retained 438,985 blocks (76.337%). Of 136,076 exclusions, 70,651 crossed the first boundary only, 63,954 crossed the second only, and 1,471 crossed both. Inclusive crossing counts were 72,122 and 65,425. The time extrema and class counts reproduced the independent audit. Training's last event was at `2008-11-11T04:17:25` and validation started at `2008-11-11T04:17:26`. Validation's last event was at `2008-11-11T07:42:29` and test started at `2008-11-11T07:42:33`.

| Protocol | Partition | Sessions | Normal | Anomaly | Anomaly rate |
| --- | --- | ---: | ---: | ---: | ---: |
| Chronological | Train | 272,902 | 262,630 | 10,272 | 3.764% |
| Chronological | Validation | 51,065 | 49,843 | 1,222 | 2.393% |
| Chronological | Test | 115,018 | 113,338 | 1,680 | 1.461% |
| Chronological | Excluded | 136,076 | 132,412 | 3,664 | 2.693% |
| Stratified, seed 42 | Train | 345,037 | 334,934 | 10,103 | 2.928% |
| Stratified, seed 42 | Validation | 115,013 | 111,645 | 3,368 | 2.928% |
| Stratified, seed 42 | Test | 115,011 | 111,644 | 3,367 | 2.928% |

Stratification retained the full population. Its partitions represent 60.00007%, 20.00014%, and 19.99979% of eligible blocks. Each spans nearly the entire captured time range. The chronological holdouts have shorter durations, fewer events per block, and lower anomaly prevalence than the chronological training set. In particular, median duration falls from 34,385 seconds in training to 56 seconds in test.

| Protocol and partition | Events mean / median / P95 | Duration mean / median / P95 (seconds) |
| --- | ---: | ---: |
| Chronological train | 21.67 / 21 / 31 | 28,964.73 / 34,385 / 52,365 |
| Chronological validation | 17.46 / 19 / 19 | 1,670.98 / 1,478 / 3,857 |
| Chronological test | 15.36 / 13 / 19 | 988.10 / 56 / 4,220 |
| Chronological excluded | 19.13 / 19 / 20 | 11,401.42 / 8,509.5 / 23,365 |
| Stratified train | 19.43 / 19 / 28 | 16,787.77 / 7,226 / 50,821 |
| Stratified validation | 19.43 / 19 / 28 | 16,774.56 / 7,231 / 50,800 |
| Stratified test | 19.44 / 19 / 28 | 16,809.48 / 7,237 / 50,806 |

| Protocol and holdout | Sessions seen in training | Unseen sessions | Seen rate | Unique patterns seen / total |
| --- | ---: | ---: | ---: | ---: |
| Chronological validation | 50,803 | 262 | 99.487% | 26 / 39 |
| Chronological test | 114,544 | 474 | 99.588% | 31 / 56 |
| Stratified validation | 114,944 | 69 | 99.940% | 269 / 330 |
| Stratified test | 114,953 | 58 | 99.950% | 281 / 335 |

Training contained 495 unique patterns in the chronological protocol and 496 in the stratified protocol. Building both protocols took 129.335 seconds through membership hashing, with peak process working set 150,126,592 bytes (143.2 MiB) measured using Windows `GetProcessMemoryInfo`. The shared eligibility and pattern indexing steps took 36.684 and 19.163 seconds. Chronological generation took 50.313 seconds and stratified generation took 23.079 seconds.

| Protocol | Stable split ID | Membership SHA-256 |
| --- | --- | --- |
| `chronological_v1` | `19935dac750d5d41d4735f8e93a8b335ddccb34883101276d33cbc22f0cef774` | `8575752ad130913c647a48080c21e3633facbfdd0b6b62d24e863b0a7bc8f043` |
| `stratified_v1` | `e560efcbcfcee5b6ab24b19a24b9d163b857101c8f5d5d4e9bd97a785374a1ca` | `3918ff24fc77ef5767133bcc86bc48b8f34ed2a60afcd8fb7de8c172ce1c4090` |

## Repeated patterns and remaining work

The pattern audit interns exact canonical bytes representing sorted `(template_id, event_count)` pairs in SQLite. It reports validation and test sessions with patterns seen in training, along with separate unique-pattern counts. Repetition shows how much the fixed representations recur across distinct blocks. It can make results on this historical workload optimistic when transferred to other logs. Keep both protocols separate, and leave membership fixed when interpreting these diagnostics. Global patterns and class counts serve audit reporting. The later vocabulary and transforms must fit on the training partition alone.

Feature Set C implements the predeclared duration ablation. Future model experiments can compare it with enhanced Set B on the same fixed memberships. This can measure sensitivity to the duration shift across chronological partitions. See the [feature definitions](feature_engineering.md).

Future serving must canonicalize offset-bearing API timestamps before ordering or aggregating them, while preserving the unknown timezone of raw HDFS timestamps. Future upload handling must retain multi-block evidence and account for how it affects session temporal bounds. Both items are deferred from the offline benchmark.

Local verification uses Python 3.12.14, SQLite 3.53.1, and a virtual environment backed by the Codex-bundled interpreter. Establish and verify a standalone Python installation before final delivery.
