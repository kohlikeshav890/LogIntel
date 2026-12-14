# EvidenceCore retrieval benchmark

Private implementation guide for Task 7.1A, 13 December 2026. The [benchmark protocol](research/evidencecore_benchmark_plan.md) and [mathematical specification](research/evidencecore_specification.md) govern the comparison. The Task 7.1A gate ends with a verified workload freeze. Task 7.1B requires separate approval.

## Workload

The harness uses the approved chronological classifier-training membership, read-only training aggregates, and the original HDFS source. It places each UTF-8 `ec-v1|<block_id>` SHA-256 digest in the development half at first byte 0–127 and in the reserved half at 128–255. It excludes identified development blocks before ordering the remaining reserved candidates by full digest and block ID.

| Membership | Historical normal | Historical anomaly | Total |
| --- | ---: | ---: | ---: |
| Development half | 131,293 | 5,115 | 136,408 |
| Reserved half before exclusions | 131,337 | 5,157 | 136,494 |
| Eligible reserved half | 131,324 | 5,155 | 136,479 |
| Enrolled | 128 | 128 | 256 |

The exclusion inventory includes 67 unique identities from the six-block training trace, retained raw-format samples and parser diagnostic excerpts, and other available development receipts. Fifteen are in the reserved half, 14 are in the development half, and 38 are outside approved training membership. Three of the six demonstration blocks hashed into the reserved half. The manifest's `workload.population.enrolled` and `workload.population.excluded` hold the exact ordered members and exclusions with recorded provenance.

One read-only binary source pass hashed all 1,577,982,906 bytes across 11,175,629 physical records. Candidate block tokens were checked with the serving parser. The preparation retained each valid, single-block occurrence in group order with its original raw bytes and physical delimiters. Exactly 11,171,010 source records had no enrolled token. No matching candidate was lost to parser rejection or multiple-block exclusion. Each retained line maps to its original physical line number, byte offset, and length.

The 16 uploads contain 653,601 source bytes and 4,619 eligible physical records. They contain eight groups of 16 members per historical class. Group overflow would split at the first differing digest-prefix bit and retain physical order. A singleton beyond the applicable upload or index limits would be recorded as a shortfall. All groups fit. Every enrolled original aggregate reconciled on event count, templates, severity, timestamps and source line bounds. The stored captures reconciled independently on their compacted line bounds and had exact frozen score and label parity.

| Historical label | Stored normal | Stored anomalous |
| --- | ---: | ---: |
| Normal | 128 | 0 |
| Anomaly | 14 | 114 |
| Total | 142 | 114 |

Filtering compacts source gaps and changes the physical layout. The resulting uploads are reconstructed classifier-training captures held out from retrieval-policy tuning. The near-margin stratum selects up to 16 sessions per stored label by absolute real-logit distance, then digest and ID. The empty-insufficient stratum requires an exact scored completion that contradicts the stored label. Unresolved empty boxes remain visible in reporting.

## Method and result implementation

`logintel.benchmark.workload` prepares the captures through the normal upload pipeline in an isolated catalog. `methods` implements the comparator adapters, the independent counted sequential scan, and the minimum-cost fixed-set cover. `fixtures` installs synthetic uploads and exercises integrity checks on disposable copies. `manifest` publishes and checks the freeze. `schedule` records and resumes per-request runs. `reporting` computes failure-inclusive gates, paired and class-specific comparisons, per-session warm latency quantiles, and capture sensitivity. `smoke` accepts synthetic fixtures and the development half of the approved historical training trace.

| Method IDs | Rule |
| --- | --- |
| `metadata` | Reproduce the exact stored prediction and attempt an actual empty witness. Strict policy still charges source hashing. |
| `b0-scan` | Sequential counted block reads and independent physical-line traversal, with parsing and strict hashing fused. Trusted-local uses the common local trust assumption. |
| `b1-full-context`, `b1-full-eligible` | Optimize a complete fixed-set cover with or without excluded associated context. Only eligible records enter the proof. |
| `b2-k3`, `b2-k1`, `b2-k5` | Fetch the class-oriented full contribution per occurrence top K in one coalesced pass. Record direct proof and replay separately from full fallback. |
| `b3-online`, `b3-one-pass` | Use marginal class-bound improvement for singleton selection. One-pass simulates the stopping set, then fetches its optimized cover. |
| `b4-lowest-bytes`, `b4-pair-per-line` | Rank helpful singletons by incremental bytes and calls, then gain and position. The neighboring-pair variant compares bytes and calls per selected line. |
| `joint-online`, `joint-contribution-pairs`, `joint-one-pass` | Use the production joint planner online, its pair-menu contribution-only control, and its simulated stopping-set counterpart. |
| Small oracle | Enumerate the subsets and actual fitted-scored completions for eligible sessions of at most 12 occurrences. Report the unrestricted optimum, the 256-completion-cap optimum, scored rows, and zero-optimum cases outside measured requests. |

All certificate methods use the existing verified-session binding, reconciled full score, guarded byte verification, exact deployed-score proof, semantic witness and fresh independent replay. Simulated counts guide selection. Certification uses counts rebuilt from checked source bytes. The independent audit enumerates every admitted row using a separate CSR construction outside the measured request. Failed reads and unsuccessful fallbacks contribute their measured acquisition costs.

Each result database row binds a schedule request, a compact metrics receipt, and a private evidence or failure document. `report.json` separates trust, budget, objective, synthetic fixtures, and integrity results. Per-phase fields include returned bytes and calls, seeks, failed and repeated reads, guard and gap bytes, incidental and context records, hash work, selected evidence, numerical work, and status. SQL payload size describes instrumented returned metadata. Catalog and index binding open time is recorded separately. SQLite VFS reads, physical disk I/O, device power state, and network traffic are unmeasured. The freeze recorded Windows 11 x86-64, 12 logical CPUs, the Balanced power scheme, and the pinned, single-threaded numerical profile.

The acquisition objective uses alpha 1 and primary beta 64, with beta 0 and 4,096 sensitivities. Each phase has the 128 KiB span cap, 2,048 adaptive postings, 64 rounds, 256 completions per box, and 4,096 scored rows per invocation, with the 16 MiB witness and 65,536-entry representation bounds. The standard per-phase limits are four times the upload bytes plus 256 KiB, four times the physical lines plus 256 calls, and records up to the physical-line and representation bounds. The budgeted per-phase limits are 8 KiB, eight calls, and 16 credited records.

Production joint planning and common replay retain the existing greedy span-capped coalescer. The fixed-set baselines and one-pass contribution control optimize the capped cover. Both policies charge their actual source and replay work. The oracle prices a fresh variable acquisition cover, with whole-source hashing and replay overhead outside that lower bound. A first-open worker is fresh per method, objective, trust policy, and budget. Only its first investigation of each analysis is tagged as that analysis's first open. Manifest verification can warm OS caches. First-open timings describe the application path under uncontrolled OS cache state.

## Run the private commands

The frozen P1 manifest belongs to the historical implementation. For its exact checkout, byte verification and compatible runtime, use the [historical reproduction procedure](audits/final_remediation.md#historical-reproduction).

From the repository, set `$dataRoot` to the parent of the verified `HDFS_v1` installation and `$freeze` to a new private location outside the repository and OneDrive. The commands take local files only.

```powershell
.\.venv\Scripts\python.exe -m logintel.benchmark freeze --data-root $dataRoot --output $freeze
.\.venv\Scripts\python.exe -m logintel.benchmark inspect (Join-Path $freeze 'manifest.json') --expected-id $expectedId
.\.venv\Scripts\python.exe -m logintel.benchmark smoke --data-root $dataRoot --output $developmentDirectory --development-trace $approvedTrace
```

The published ID is `3400b8cfe6da063e1ac2fe94416271d95fab5a6d034a20a3f62015dfdbbee489`. Read-only inspection checked 59 workload files and 77 implementation files, plus the research protocol hashes. The canonical semantic manifest binds the 256 members, 16 analyses, complete comparator configuration, fixture identities and seeds, stored prediction and score distributions, timing schedule, and unchanged research gates. Publication uses a same-volume staging directory and an exclusive publication reservation.

After separate Task 7.1B approval, use a second private directory for the resumable receipt database and report. Running the same command again resumes the same manifest without repeating committed requests.

```powershell
.\.venv\Scripts\python.exe -m logintel.benchmark execute (Join-Path $freeze 'manifest.json') --expected-id '3400b8cfe6da063e1ac2fe94416271d95fab5a6d034a20a3f62015dfdbbee489' --data-root $dataRoot --results $results --authorize-reserved
```

The complete reserved schedule has 301,056 requests across 14 methods, three weights, both policies, both budgets and seven passes. It includes 43,008 first-open requests, 43,008 warm-up requests, and 215,040 timed warm requests across five repetitions. Method order is deterministically shuffled with seed 61. Request caches are fresh and the measured runs share no cross-method retrieval results. Synthetic and oracle diagnostics have their own receipts outside the reserved request count.

## Development verification

The development smoke finished in 151.40 seconds. It exercised 952 standard requests across 11 synthetic uploads and the approved three-block development trace, with both trust policies and all 14 methods. Independent audits passed for 880 certificates. The remaining requests produced 42 insufficient-evidence, two numerical-ambiguity, and 28 unscorable outcomes. Eight additional sensitivity probes replayed successfully, and the strict budget probe abstained before source I/O. The small oracle returned 29 optima and four explicit size shortfalls. Both predicted labels produced nonempty partial witnesses.

Fourteen integrity probes checked wrong schema or model, changed counts or scores, eligibility, invalid spans, foreign bindings, duplicate or aliased witness identities, and same-size restored-mtime changes. Every original or tampered certificate replay submitted after the mutation was rejected. A changed source before certificate generation still produced a fresh valid replay under trusted-local policy in the declared out-of-trust case. Strict hashing rejected the pre-generation edit. The synthetic fixture inventory also covers threshold equality and neighboring floats, known and unknown columns, both signs, empty witnesses, evidence-only and uncertain-completeness cases, long and malformed physical records, varied line endings and layouts, and interleaved context.

The captured enrollment and stored original scores are the reserved data inspected at this gate. The reserved comparative run produced no results during Task 7.1A.
