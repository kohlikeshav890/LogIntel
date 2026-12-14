# Independent EvidenceCore audit

**Task 7.2 · 14 December 2026 · Private · LogIntel revision `9b5ac36dc273535e214782c4d841129004039526`**

## 1. Executive summary

**Overall verdict — PASS WITH REQUIRED FIXES.** The bounded decision proof held for every accepted P1 receipt I checked. The application has reproducible gaps in numerical provenance, display consistency, serialization and worker accounting. Section 14 ranks them and gives the minimum corrective action.

| Decision | Verdict | Basis |
| --- | --- | --- |
| Local application correctness | **PASS WITH REQUIRED FIXES** | Mandatory backend replay works on the supported immutable inputs. An inconsistent summary can still be displayed as certified. A contribution-bearing engine result cannot be replayed as emitted. |
| P1 experiment as a record of this workload | **PASS WITH REQUIRED FIXES** | The inventory, measurements and gate arithmetic reproduce. Qualify first-open, integrity, oracle and timing claims and preserve the exact build limitations. |
| Prespecified technical improvement hypothesis | **FAIL** | Nine of fourteen gates passed under each policy. All five cost gates failed. Online joint never cost less to generate than B3 one-pass on any of the 256 sessions. |

The main explanation is measurable. In trusted-local generation, online joint cost **63,006** more units than B3 one-pass. Of this, **58,305** came from 897 additional calls and 897 additional guard bytes compared with fetching the very same joint witnesses in one pass. The remaining **4,701** came from the difference between the two one-pass sets. The span-cap implementation difference cannot explain the observed premium. B3 one-pass instead paid for 47,190 simulated score rows, with materially higher measured planning time. These observations support a limited latency trade-off, with no evidence for the proposed general efficiency gain.

## 2. Scope, authority and limitations

I read the project instructions, progress history, specification, architecture, API contract, roadmap, README, model and evaluation guides, EvidenceCore guides, results and the three research documents. I reviewed the ingestion, feature, training, API, verification, comparator, staged runner and reporting paths, React session and log views, client validation and relevant tests. I traced the Task 7.1A changes from `4afdf5b` to `c6c37ea` in all five shared modules (`bounds`, `evidence`, `oracle`, `planner` and `verifier`).

Source references below omit `src/logintel/` for Python packages. Frontend references omit `frontend/src/`. Line numbers refer to the audited revision. Private JSON files are compact single lines, so references use their field names. The private root is the supplied directory ending in `01a26f31-d6e9-7d93-a883-446b1d496720`. The inputs were `evidencecore-7.1a-freeze/`, `evidencecore-7.1b-results/execution-scope.json` and its `checkpoint-50176-21412506/`, the saved development and calibration records, inventories and P1 execution events.

| Authority | Independently recomputed identity |
| --- | --- |
| ML plan | `6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a` |
| Final evaluation | `91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a` |
| Primary bundle | `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017` |
| Set A schema | `60d3a71e6143e3da085515e0ef14f94500008ca0008685eba2ea504aac3cf190` |
| Benchmark manifest | `3400b8cfe6da063e1ac2fe94416271d95fab5a6d034a20a3f62015dfdbbee489` |
| Staged scope | `a5337190f243c8d2dd01b5d025bad92892791cac426d22cc6707f23c10de3e88` |

I hashed sorted compact ASCII JSON using the plan and schema without their own IDs, the evaluation's `schema_version, plan_id, files` and the other objects' `identity`. The plan links, published results JSON, four bundle files, 59 workload files including recorded source mtimes, 77 implementation entries, four protocol files and two runner files matched. The manifest records the earlier repository revision `4afdf5b`. Use its actual file digests and the following harness commit to identify the code. All four original-artifact snapshots agreed. I rechecked 305 lengths and mtimes and all 183 inventoried non-array hashes. The database digest comes from the pinned sessionization report. I checked mapped source ranges and training rows without rescanning the entire historical log or database. Absolute source line ordinals between sampled offsets rely on the original scan.

The working receipt database was never opened. The recorded 204 pending P2 receipts and zero P3 receipts are taken solely from the task and completeness record. No P2 outcomes, validation/test numerical matrices, new benchmark runs, changes to methods, fits of project models or threshold changes were involved. The existing tests use their own small synthetic models. Audit calculations used separate Python code over saved evidence. New fault probes used disposable inputs. I did not repeat the previous live browser exercise or establish cross-platform equivalence.

**ML boundary.** Vocabulary membership is restricted to train (`features/matrix.py:21–34`). The supervised fit and validation sweep are separate (`training/data.py:68–114`, `training/experiment.py:182–214`, `training/thresholds.py:33–65`). Equal-score groups use inclusive decisions and integer tie comparisons. The release selects on validation and uses the frozen test policy (`training/selection.py:113–167`, `training/final_evaluate.py:108–170,194–224,268–296`). I found no new test-driven fit or tuning path in this review. The published chronological 1,671 TP, 113,338 TN, 0 FP and 9 FN concern the 115,018 retained test sessions. Boundary exclusions, high recurrence, small unseen strata and cross-protocol overlap restrict interpretation (`docs/final_evaluation.md:31–49,79–89`). P1 used chronological **classifier training** members held out from retrieval development by the documented rules. It contributes no independent classifier accuracy evidence.

## 3. Mathematical correctness

Let `E` be the distinct eligible physical occurrences for this block in this upload. Each contributes to exactly one of 85 columns. Let `n` count all members and `r` count only selected, verified IDs. For any integer vector `r ≤ x ≤ n`, keep the selected lines and any `x_i − r_i` of the remaining `n_i − r_i` lines in column `i`. This constructs every point of the box. Conversely every permitted deletion produces such a point. Equal template strings on different lines remain separate occurrences. Repeated block tokens on one line count once. The shared unknown column preserves this construction. The zero row is an internal deletion completion. A genuinely zero-eligible original session is unscorable.

Write `T_i(k)` for the actual sparse float32 scaler output and `a_i(k) = w_i T_i(k)`. No centering, positive finite scales, exact input integers and monotone rounded multiplication make each transformed count nondecreasing on this profile. Coefficient sign determines which endpoint minimizes each term. Since all choices can occur together, the exact real-model extrema are `b + Σ min(a_i(r_i),a_i(n_i))` and the corresponding sum of maxima. The exact binary products are dyadic rationals. Outward conversion checks the rounded value against the rational and steps toward the exterior if necessary. A zero coefficient changes neither bound, while the coordinate still contributes completion multiplicity.

The deployed proof instead quantifies the frozen one-row score `F`. For anomaly it requires `min F ≥ τ`. For normal it requires `max F < τ`. A singleton must reproduce the full score exactly. This establishes label invariance alone. A partial witness need not preserve the original score, be unique or minimal, validate the historical label, explain incident causation, or cover additional, changed or missing historical events. See `docs/research/evidencecore_specification.md:36–82`, `explainability/bounds.py:111–157,160–201,219–252` and `explainability/verifier.py:105–130`.

## 4. Numerical verification

- The fitted binary classifier has classes 0 and 1, 84 known columns plus one unknown, 45 positive and 39 negative weights, and zero weight at column 84. The loader checks identity, trusted Joblib files, class order, fitted dimensions, scale positivity, parameter sidecar and runtime (`model_bundle.py:35–53,114–139`). `features/extraction.py:51–112` sorts and merges counts, omits zeros and constructs float32 CSR. The proof row uses the same builder. A synthetic sweep at 0, 1, 2, 128, 4,096, 65,536 and 150,000 across all columns matched the actual scaler and canonical sparsity. The installed scaler uses the reciprocal of each binary64 scale, in-place sparse multiplication and float32 storage. A double-precision slope substituted for the transform would be a different model.
- Original predictions are reconciled by hex score and decision before retrieval (`explainability/verifier.py:51–64`). Signed evidence uses fitted products of the original row and reports the exact-sum versus deployed-logit difference separately (`explainability/bounds.py:189–217`). The exporter's `1e-12` comparison is absent from the proof path. The finite absolute-product guard gives ample overflow headroom for this bundle.
- The threshold is **0.9978576646369541** (`0x1.fee733275b788p-1`). I reproduced the scalar counterexample. The predecessor `6.143714120384557` of the computed logit threshold already scores exactly at τ. The 87th predecessor first scored below τ. This concerns scalar conversion and establishes no attainable HDFS row at that logit. The logit approximation and rounded gain/cost ordering only affect search (`explainability/planner.py:64–112`). Neither an estimated margin nor a real corner authorizes success.
- The product of inclusive widths saturates before iteration. At most 256 completions are admitted per box and 4,096 scorer calls per phase, including parity. An unaffordable box yields no interval. Generation reserves a singleton row, simulation consumes the same generation allowance, and full fallback charges prior attempts plus missing guarded records. It checks prospective replay I/O and reconciles the full aggregate. Replay enforces its own numerical allowance. Exhaustion can prevent certification even for a mathematically sufficient subset (`explainability/limits.py:5–16,25–56`, `explainability/planner.py:115–217,267–301`).
- The measured profile matched `0ab13bdcd29f9f6cebbcc4d91f11152ddac8ddf7888230983a580c12bff493c2` on Windows x86-64, CPython 3.12.14, NumPy 2.2.6, SciPy 1.15.3 and scikit-learn 1.7.2. The profile checks runtime versions, detected dispatch, nearest mode, selected float32 underflow operations and thread pools (`explainability/bounds.py:38–108`). Generation records the current profile and replay compares it. The benchmark additionally compares its frozen runtime. The fingerprint misses the actual sigmoid provider (H1). Treat this as conditional finite verification on the measured implementation. Linux, alternative kernels, other batch shapes and future builds have no general parity guarantee.

## 5. Source integrity and witness replay

The upload pipeline hashes copied and indexed bytes, stages the source and index and publishes completion last (`api/analysis_store.py:92–110,215–246`, `api/analysis_pipeline.py:125–162,216–232`). A generated ID, local path checks and a matching completed catalog row bind each lookup. Each verifier opens a fresh read transaction with `BEGIN`, checks index version, the sole source identity and parser cap, then uses one source handle (`api/analysis_store.py:280–312`). The catalog read and SQLite snapshot are separate, and neither locks the source bytes.

`explainability/evidence.py:229–256,266–387` reconstructs target postings, observed time bounds, exclusions, eligible counts, severity and template tables, mapped unknown totals and line bounds without pagination. `api/evidence.py:43–58,69–91` checks the handle and path on exit, physical adjacency, predecessor LF, embedded LF and final delimiters. `explainability/evidence.py:437–543` validates complete slices including terminators, decodes and reparses the record, checks template description, block and column, and verifies expected digests before crediting the range. Gaps and excluded context receive no credit. Legacy mode trusts prior acceptance under an unknown historical cap. See also `ingestion/parser.py:78–155` and `ingestion/templates.py:8–28,43–54`.

**Probe results.** A disposable strict upload contained a positive CRLF record, a UTF-8 unknown with a duplicate block token, a multi-block record and a second unknown without a final terminator. Full replay selected lines 1, 2 and 4 with lengths 72, 55 and 45. Both unknowns mapped to 84. The other block was unscorable. A zero-call strict budget abstained. Rehashing the witness after changing its analysis, score, credit to a Boolean, bound, record digest or ceiling failed integrity. A changed runtime ID was unsupported. Editing only the untrusted execution dictionary left semantic verification intact. A changed stored score failed integrity with the normal allowance. With zero score rows the verifier exhausted its budget before observing that mismatch.

**Authority and failure semantics.** Strict mode rehashes the entire same handle in each phase before credit, with B0 staging until its fused hash succeeds. Local trust can admit a normalized-away pre-generation edit with restored size and mtime. An existing selected digest can detect it on later replay. Both modes require a correct immutable index and controlled files. A writer can change bytes between the hash and subsequent reads. A concurrent writer able to preserve metadata or a coordinated change to all trusted tables exceeds the guarantee. The owner lock excludes cooperating servers. It cannot attest to arbitrary writers. Endpoint min/max and local span checks do not prove global source-to-index completeness.

`explainability/witness.py:24–40,74–150` rejects duplicate keys, noncanonical numbers, duplicate or overlapping records, excessive nesting and malformed semantics. It hashes the canonical semantic object, so differing JSON whitespace or telemetry can represent the same witness. `explainability/verifier.py:86–133` verifies with no candidate selector, reopens the authorities and rebuilds the complete semantic object. An expected ID kept through a trusted channel pins a particular object. Unkeyed SHA-256 supplies no origin authentication. Replay shares parser, mapping, reconciliation and scorer with generation. The independent benchmark box audit uses another CSR construction and the same fitted scorer, with byte checks supplied by replay (`benchmark/methods.py:265–275`).

Observed mismatches fail closed. The implementation returns the first encountered error, with final handle checks able to supersede it, and does not exhaustively diagnose competing failures. Unscorable or incompatible input can stop before hashing. Budget refusal is no assurance of integrity. The wire and warning exceptions are in M1 and M3.

## 6. Independent receipt audit

### Enrollment and reconstruction

I followed the preregistration in `docs/research/evidencecore_benchmark_plan.md:7–13` and independently parsed the approved chronological membership, joining labels only for its 272,902 training members. I recomputed SHA-256 of UTF-8 `ec-v1|<block_id>`, split on first byte 128, removed the frozen exclusions, sorted full digest and ID and checked ranks and groups. I matched the enrollment and exclusion CSVs to the manifest. The six demonstration IDs include three in the reserved half. The exclusion sources overlap, so I counted each ID once. No development-smoke block was enrolled. The retained records cannot prove that every historical human exposure was logged.

| Population | Historical normal | Historical anomaly | Total |
| --- | ---: | ---: | ---: |
| Development | 131,293 | 5,115 | 136,408 |
| Reserved before exclusions | 131,337 | 5,157 | 136,494 |
| Reserved eligible | 131,324 | 5,155 | 136,479 |
| Enrolled | 128 | 128 | 256 |

The 67 distinct exclusions split into 15 reserved, 14 development and 38 outside training. The first 128 eligible per class formed eight groups of 16 each. There were no shortfalls. All 128 historical normals scored normal. Fourteen historical anomalies scored normal and 114 scored anomalous. All 256 have an explicit score and uncertain history. The independent near-margin ranking from saved distances matched both lists of 16.

For every source-map entry I sought the original offset, checked the preceding LF and compared the exact length and bytes. All 4,619 positions and recorded original line numbers were unique and ordered within captures. I reparsed the compacted lines with the shared parser, checked indexed IDs, offsets, templates, severities, eligibility and timestamp bounds, and compared per-block totals and original line extrema with the training store. All reconciled. The 16 uploads total 653,601 source bytes and 2,637,824 index bytes. Recorded processing time sums to 1.567 s. The 256 sessions span 2–43 events and just 54 distinct count vectors. No unknown or excluded context occurred here. See `benchmark/workload.py:79–149,161–205,255–338`.

### Archive and schedule

I used SQLite URI `mode=ro&immutable=1` on `p1-receipts.sqlite3` only. `PRAGMA integrity_check` returned `ok`. The authority and scope tables matched the two pinned identities. These hashes matched `checksums.json`, `p1-completeness-audit.json` and the published entries as applicable.

| Object | SHA-256 |
| --- | --- |
| P1-only archive, 260,120,576 bytes | `b8476ca21ed994c08da95de34059ef66957471976f4c0a4a278321b6c5fa9654` |
| Ordered P1 payload | `f0143a1338973fa8d60af630e9e182be9137411695256942261c4820dd5b6c70` |
| `report.json` | `a78a531abc801db53747177b9302d16307685a2b4437286b40977ec21ececeb7` |
| `completed-request-ids.csv.gz` | `20dcea1cb7392cc096b811d62f16eade2573f333d6baa987a57b8a3a542dd46c` |

To reproduce the payload digest, order `results` by `job`. For each row feed the ASCII job ID, compressed summary and compressed evidence, each preceded by its own unsigned 8-byte big-endian length, to one SHA-256 stream. The report's `receipt_db` names the execution database at checkpoint time. The archive and later working database have different physical file identities. The verified P1 payload matches the retained audit. I did not independently compare the later mixed-stage file.

I rebuilt each request object using the frozen member, analysis, capture, prediction, exact original score, policy, method, pass, repeat, eligibility and first-access flag. Method order uses the manifest list shuffled with seed string `61|64|<trust>|standard|<pass>|<repeat>`. Hash each canonical request, then hash concatenated binary IDs per wave. All eight wave digests and all ordered CSV rows matched. The set equaled the database primary keys, with **50,176 distinct planned and completed, zero missing, extra or duplicated**. Each wave had 6,272. Per policy there were 3,584 first-process pass requests, 3,584 warm-ups and 17,920 measured warm requests. Only 224 per policy were tagged first access to an analysis. The staged wave order was disclosed prospectively (`benchmark/schedule.py:54–68,95–113`, `tools/evidencecore_7_1b.py:110–167,227–257`). The records support the declared schedule, without an independent timestamp trace of every process launch.

### Evidence and numerical cross-check

I decoded both zlib blobs in all rows and checked request hashes, redundant SQL fields, parity, audit and replay status. For each accepted result I recomputed the semantic digest, matched the source, model, profile and threshold, checked ordered unique records against the reparsed capture, and rebuilt the lower and upper vectors. I checked that generation and replay spans covered every required guarded record, planned and returned ranges agreed, repeated bytes matched overlap, the byte categories conserved totals, and read, record, planning and score limits held.

For each distinct admitted box I evaluated all inclusive tuples from the saved counts using an independent sidecar calculation. I rounded each count times the binary64 reciprocal to float32, accumulated nonzero products in increasing column order in binary64, added the intercept last and used installed SciPy `expit`. Separately I formed rational endpoints and rounded outwards. Caching identical inputs gave 134 distinct accepted boxes and 8,522 distinct score inputs including original and empty-refutation checks. Every saved endpoint, cardinality, original score and decision matched, including all 256 contrary completions for the empty set. This checks the saved outcome using different arithmetic code with the same sigmoid library. It cannot prove that a particular historical read occurred or certify every build.

| All seven passes, both policies | Count |
| --- | ---: |
| Accepted and recorded valid | 46,592 |
| Partial enumerated / full singleton | 22,722 / 23,870 |
| Insufficient evidence / numerical ambiguity | 910 / 2,674 |
| Invalid accepted, unsuccessful replay, integrity, unsupported, unscorable or budget failures in P1 | 0 |
| Stable method-policy-session cases / distinct witness IDs | 7,168 / 1,464 |

Every seven-pass case agreed on status, semantic ID or absence, mode, cost, fallback, selected count and generation rows. All 50,176 originals matched. Different methods can share an ID. The 46,592 acceptances repeat observations on the same 256 sessions.

**Separate controls.** The scope-bound development file matched its hash and calibration linkage. Its 952 unique requests yielded 880 valid, 42 insufficient, 2 ambiguous and 28 unscorable. Generation, replay and total request times summed to 56.360, 46.347 and 102.852 s within a 151.404 s smoke. The earlier smoke had the same outcome counts. Eight sensitivity probes certified, the strict budget probe stopped with zero calls and the development oracle returned 29 optima and four shortfalls. The P1 diagnostics table separately contained 868 synthetic cases (802 valid, 38 insufficient, 28 unscorable), 256 empty checks, 256 oracle entries and one 14-case integrity suite. All synthetic audit fields and IDs matched the report. All 14 submitted integrity replays failed. The pre-generation local mutation could still produce a fresh certificate. See M4 for the limited scope of this gate.

## 7. Recomputed benchmark metrics

For each stage of a request, sum `returned length + 64` per actual source read. Generation includes failed attempts, acquisition, dedicated hashes and fallback. Combined adds fresh replay. A fused scan contributes once. I verified counter stability before taking one warm representative per session. I used the median of five warm end-to-end durations per session, then median and nearest-rank p95 (sorted position 244 of 256) across sessions. No first-process or warm-up time entered these statistics. All 28 method-policy totals and latency pairs matched `report.json → conditions → methods`. The original aggregation is in `benchmark/reporting.py:19–129`. The calculations here did not call it.

Each row has 256 requests and 256 integrity-valid scorable sessions per policy, independently confirmed against the sources. All 13 acquisition methods verified 256/256 under both definitions. Metadata verified 0/256 and retained the costs of all 65 insufficient and 191 ambiguous outcomes per policy. No index-only success occurred. The remaining certifications after the partial count are full. Fallback counts represent attempts, all verified.

| Method | Partial / fallback | Local generation / combined | Local median / p95 ms | Strict generation / combined | Strict median / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Metadata | 0 / 0 | 0 / 0 | 38.82 / 57.01 | 10,474,000 / 10,474,000 | 40.51 / 64.35 |
| B0 scan | 0 / 0 | 10,474,000 / 11,197,135 | 99.49 / 132.16 | 10,474,000 / 21,671,135 | 96.97 / 131.02 |
| B1 context | 0 / 0 | 723,135 / 1,446,270 | 97.51 / 124.02 | 11,197,135 / 22,394,270 | 89.81 / 119.12 |
| B1 eligible | 0 / 0 | 723,135 / 1,446,270 | 91.63 / 121.22 | 11,197,135 / 22,394,270 | 92.20 / 119.41 |
| B2 K=1 | 64 / 192 | 725,613 / 1,430,101 | 92.39 / 121.66 | 11,199,613 / 22,378,101 | 91.59 / 121.98 |
| B2 K=3 | 26 / 191 | 780,588 / 1,499,231 | 94.48 / 124.57 | 11,254,588 / 22,447,231 | 101.32 / 129.83 |
| B2 K=5 | 11 / 181 | 744,766 / 1,455,407 | 86.81 / 126.64 | 11,218,766 / 22,403,407 | 88.84 / 126.14 |
| B3 online | 223 / 33 | 540,949 / 980,303 | 213.13 / 319.77 | 11,014,949 / 21,928,303 | 239.45 / 327.07 |
| B3 one-pass | 223 / 33 | 439,354 / 878,708 | 280.90 / 372.08 | 10,913,354 / 21,826,708 | 297.33 / 409.81 |
| B4 lowest bytes | 223 / 33 | 540,941 / 980,027 | 218.37 / 307.23 | 11,014,941 / 21,928,027 | 216.58 / 303.90 |
| B4 pair per line | 223 / 33 | 527,252 / 971,239 | 200.34 / 322.84 | 11,001,252 / 21,919,239 | 194.45 / 306.57 |
| Contribution-only pairs | 184 / 33 | 1,304,209 / 1,756,134 | 191.36 / 298.44 | 11,778,209 / 22,704,134 | 178.33 / 286.35 |
| Joint one-pass | 223 / 33 | 444,055 / 888,110 | 233.99 / 383.42 | 10,918,055 / 21,836,110 | 220.59 / 382.09 |
| Joint online | 223 / 33 | 502,360 / 946,415 | 176.20 / 295.46 | 10,976,360 / 21,894,415 | 167.41 / 279.56 |

The two P1 checkpoint intervals were 1,472.2392 and 10,098.0293 s, totaling **3 h 12 min 50.27 s** excluding the break (`execution-events.jsonl:1–3,4–13`). All recorded timers summed to 4,085.8695 s generation, 3,242.0917 s replay and 7,336.8799 s end to end. The latter includes some envelope work beyond the phase timers. About 4,233.39 s of total elapsed time lies outside those request timers. The runner also performs worker launches, environment checks, independent audits and commits. Their individual shares cannot be inferred from the residual.

## 8. Original success gates

The primary experiment is standard trusted-local, β=64. Strict is the corresponding standard-budget check. I applied `docs/research/evidencecore_benchmark_plan.md:48–52` and the frozen `success_gates` before comparing with `report.json → conditions → scope_gates`. Each comparison below has 256 jointly verified pairs and zero excluded. The results agree with the 14 published entries (`docs/evidencecore_benchmark_results.md:97–116`).

| Gate | Local | Strict | Independent basis |
| --- | --- | --- | --- |
| 1. Zero invalid acceptances | PASS | PASS | 23,296 valid per policy |
| 2. No successful in-scope integrity replay | PASS | PASS | All submitted mutated replays rejected in the shared suite, with the qualification in M4 |
| 3. Original score and label exact | PASS | PASS | 25,088/25,088 per policy |
| 4. Deterministic semantic identity | PASS | PASS | 3,584 stable cases per policy across seven passes |
| 5. Explicit result for every request | PASS | PASS | Complete request-set equality |
| 6. At least 95% coverage | PASS | PASS | 256/256 |
| 7. Match best adaptive coverage | PASS | PASS | All adaptive methods 100% |
| 8. Save 20% vs B3 one-pass | FAIL | FAIL | 14.34% and 0.58% more |
| 9. Save 20% vs B4 lowest bytes | FAIL | FAIL | Only 7.13% and 0.35% less |
| 10. Save 10% vs strongest remaining indexed control | FAIL | FAIL | Joint one-pass costs less by 58,305 units in each policy |
| 11. Improve combined cost | FAIL | FAIL | Worse than B3 one-pass and joint one-pass |
| 12. Warm median within 10% of best indexed cost comparator | PASS | PASS | Faster than B3 one-pass by 104.69605 and 129.91245 ms |
| 13. Save on empty-insufficient stratum | FAIL | FAIL | All 256 have a contrary completion, so the same adverse comparisons apply |
| 14. Replayed nonempty proper witness for each prediction | PASS | PASS | 142 normal, 81 anomalous |

The frozen comparator list separates required B3 and B4 from the other indexed controls (`benchmark/reporting.py:7–16,178–214`). K=1 and K=5 sensitivity entries would not change the winner. B0 is outside this indexed latency comparison. It wins strict total cost among certifiers. Using a new comparator after unblinding would change the question.

## 9. Baseline fairness

The methods share the same original parity, eligibility, per-phase allowances, source interface, mandatory replay and deployment predicate. Standard caps are four times upload bytes plus 256 KiB, four times physical lines plus 256 calls, and at most the lesser of physical lines and 65,536 selected IDs. The constrained option permits 8 KiB, eight calls and sixteen records per phase. No constrained comparison was inferred. Planner caps are 2,048 associated postings and 64 rounds, range chunks 128 KiB, serialized witness 16 MiB. See `benchmark/methods.py:42–103,187–262` and `explainability/evidence.py:390–449`.

| Comparator | What the observed comparison measures |
| --- | --- |
| B0 | A counted buffered sequential parse checks target positions and staged counts. Strict hashes the scan before credit. Local omits generation hashing as the frozen deviation states. Both still pay indexed reconciliation and fresh indexed replay. This controls for scanning within an already indexed system (`benchmark/methods.py:106–177`). |
| B1 | Both variants optimize a fixed cover. The context variant validates excluded associations too. The P1 captures have no such context, hence identical costs. Their timing difference cannot establish a context effect. |
| B2 | Full class-oriented contribution divided by count ranks individual occurrences. K=1/3/5 yielded 64/65/75 direct verified successes. Some direct successes already selected every event. Fallback fetched missing records and charged earlier attempts. K=5 had the fastest certifying median in both policies despite 181 fallbacks (`benchmark/methods.py:180–184,208–219,243–261`). |
| B3 | Singletons use maximum exact class-directed marginal gain then cost and position. Both versions followed identical action lists on all 256 local sessions. One-pass simulates a stop, then validates the actual fetch and proves again. The simulation cap reserves work for that proof. Online charges incremental calls. |
| B4 | Lowest bytes orders helpful singles by size, calls, gain and position. The paired control ranks bytes and calls per line. Joint saved only 4.72% generation and 2.56% combined against that paired control locally. The registered B4 comparison remains the single-line control. |
| Joint and contribution-only pairs | The menu is singles plus consecutive helpful pairs within the span cap. Joint ranks capped favorable gain per incremental cost. The contribution control prioritizes gain, allowing expensive gaps. It incurred 817,838 gap and 86,560 repeated generation bytes locally. Its poor result does not establish joint superiority over the stronger one-pass controls. |
| Joint one-pass | Simulated and production joint actions agreed for all 256 local cases. The witnesses matched one for one in each policy. This gives a direct comparison of when the same selected lines were fetched, with the extra simulation work measured. |

**Coalescing check.** Greedy merging is in `explainability/evidence.py:68–82`. The deque-based minimum-cost cover is in `benchmark/methods.py:70–103`. B1, B2 and B3 one-pass use the optimized cover. The simulated joint acquisition and common replay use greedy merging. The non-production adapter also supplies the optimized cover to fallback (`benchmark/methods.py:203–207,249–252`). Production uses greedy fallback. This asymmetry can matter when a maximum span forces a choice of breaks.

Here the largest capture is 51,513 bytes, below 131,072. The shortest physical record is 95 bytes. One skipped record costs at least 94 extra guarded bytes to bridge, above β=64. Only adjacent selected lines should merge in an optimal fresh cover. I priced each saved local subset as the sum of raw selected lengths plus 64 per contiguous run plus one guard per run starting after line 1. This equaled every certifying replay cost and every B1, B3 one-pass and joint one-pass generation cost. No span-cap algorithm difference explains the principal source totals. Differences in coalescer CPU time have no dedicated timer. Online pair selection itself can deliberately span gaps.

**Small oracle.** I checked the stored solutions against all 812 occurrence masks for the 65 eligible sessions, testing the label on all supersets and pricing fresh runs. All matched the tie-broken optima, with no zero optimum. There were 39 two-line, 25 four-line and one eight-line session. All 65 were predicted anomalous, with just three count vectors. Their entire subset spaces already fit 256, so equality of capped and unrestricted optima is automatic here. B3 one-pass and joint one-pass matched all 65. Joint online matched 64 and cost 422 versus 357 once (ratio 1.1821). The other 191 lack optima. This is a variable acquisition lower bound under the frozen grouping convention, excluding mandatory hashing, replay and planner work. It says little about normal decisions or larger sessions (`explainability/oracle.py:31–92`, `benchmark/schedule.py:192–221`).

## 10. Why the cost hypothesis failed

Changes use `100 × (online joint / comparator − 1)` on totals. Byte and call differences are combined, signed joint minus comparator. The strict additions cancel in these absolute indexed comparisons.

| Comparator | Local generation / combined | Strict generation / combined | Combined bytes / calls | Local generation wins / ties / losses |
| --- | ---: | ---: | ---: | ---: |
| B3 one-pass | +14.34% / +7.71% | +0.58% / +0.31% | +12,859 / +857 | 0 / 65 / 191 |
| B4 lowest bytes | −7.13% / −3.43% | −0.35% / −0.15% | +11,956 / −712 | 190 / 64 / 2 |
| Joint one-pass | +13.13% / +6.57% | +0.53% / +0.27% | +897 / +897 | 0 / 65 / 191 |

Local online generation selected 2,845 lines totaling 386,536 bytes, with 1,776 guard bytes, zero gaps, 897 repeated bytes and 1,782 calls. Replay needed 387,415 bytes including 879 guards and 885 calls. The same selection in one pass removed `897 × (64 + 1) = 58,305` cost units, **92.54%** of the B3 generation gap. The remaining one-pass difference was `5,981 extra bytes − 20 × 64 = 4,701`. Replay pays this set difference again, so the combined premium is `58,305 + 2 × 4,701 = 67,707`. B3 one-pass selected 2,801 lines. The sets matched on 209 sessions. Against B4, fewer calls outweighed **more** bytes. The 33 joint fallbacks all recorded no helpful candidate with the box still over the numerical limit. Local joint acquisition and fallback contributed 423,490 and 78,870 units respectively.

Every indexed strict phase added 10,457,616 bytes in 256 calls, or 10,474,000 units. Strict online therefore returned 10,845,928 generation and 10,845,031 replay bytes. Its repeated counts after hashing include all additional fetches. Strict B0 combines generation acquisition and hashing, saving an entire separate pass over the evidence. Strict B0 beats B3 one-pass by 439,354 generation and 155,573 combined units. The fixed charge dilutes the percentage differences between indexed methods. It cannot explain the local disadvantage.

### Time and work

Each timing below is the median across sessions of per-session five-warm medians, in ms. Source time sums timed read/parse phases on both sides. SQL time includes instrumented metadata and opens. Planning includes simulated scoring, while actual proof work is embedded in generation and replay. These independently aggregated, partly overlapping timers should never be added as a decomposition.

| Policy and method | End to end | Generation | Replay | Planning | Source phases | SQL / opens | Generation rows (simulated) / replay rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Local joint online | 176.20 | 95.10 | 75.99 | 6.35 | 1.52 | 11.15 | 38,655 (0) / 31,607 |
| Local B3 one-pass | 280.90 | 174.09 | 92.08 | 63.57 | 1.34 | 11.43 | 85,077 (47,190) / 37,239 |
| Local joint one-pass | 233.99 | 144.33 | 81.29 | 52.81 | 1.39 | 11.98 | 69,973 (37,718) / 31,607 |
| Local B3 online | 213.13 | 106.89 | 88.43 | 8.84 | 1.66 | 11.52 | 48,127 (0) / 37,239 |
| Strict joint online | 167.41 | 88.70 | 71.60 | 5.94 | 1.59 | 10.40 | 38,655 (0) / 31,607 |
| Strict B3 one-pass | 297.33 | 184.33 | 92.16 | 66.36 | 1.49 | 11.74 | 85,077 (47,190) / 37,239 |
| Strict joint one-pass | 220.59 | 136.21 | 76.33 | 49.71 | 1.41 | 11.65 | 69,973 (37,718) / 31,607 |

Joint online made 1,635 planning rounds including 1,602 successful choices, 730 of them pairs. B3 made 2,321 rounds. B3 one-pass used 37,887 **non-simulated** generation score rows, slightly fewer than joint online. Its extra generation work is concentrated in simulation. Joint's smaller replay boxes also saved 5,632 score rows. A dedicated strict hash across both phases took a median 0.172 ms for joint and 0.179 ms for B3 one-pass. Each local joint phase reported 3,869 instrumented statements, 9,833 returned rows and 1,388,303 compact JSON proxy bytes summed across sessions. These counters measure neither SQLite pages visited nor device traffic.

The **difference of medians** against B3 one-pass was −104.70 ms local and −129.91 ms strict. The **median of paired differences** was −48.26 and −74.43 ms, with joint faster on 202 and 227 sessions. Local paired medians were −87.15 ms for predicted normal and −4.21 ms for anomalous sessions. In the oracle-size stratum the local paired median was only −2.10 ms, versus −72.22 ms on the 191 larger sessions. These are descriptive breakdowns. B2 K=5 and B0 were both substantially faster overall than online joint.

| Stored prediction | Sessions / joint proper | Local combined joint / B3 one-pass | Strict combined joint / B3 one-pass |
| --- | ---: | ---: | ---: |
| Normal | 142 / 142 | 514,451 / 470,534 | 13,796,033 / 13,752,116 |
| Anomalous | 114 / 81 | 431,964 / 408,174 | 8,098,382 / 8,074,592 |

Removing one capture at a time preserved the three cost directions in both policies. Local generation versus B3 ranged from +14.13% to +14.66%, versus B4 from −7.39% to −6.90% and versus joint one-pass from +13.00% to +13.37%. This sensitivity check does not establish statistical independence.

**Interpretation.** Incremental acquisition loses opportunities to combine adjacent lines. Filtered uploads compact gaps, and the trusted postings make the stopping set predictable. These facts explain the observed advantage of a fresh cover. They do not quantify what unfiltered layouts would do. The measured timing and row counts are consistent with extra simulation and numerical work dominating the small differences in source phase time. The timers do not identify a causal millisecond cost per proof row. Strict always followed local within a pass, method order was reused across waves, sessions share captures and OS cache, and CPU load was uncontrolled. A faster strict observation cannot establish a benefit from hashing. I found no accounting or coalescer defect that reverses the cost result. Physical disk, network, browser latency, constrained budgets and alternative objectives remain outside P1.

## 11. Application integration

The lifespan loads one verified bundle and owns the analysis root. Normal shutdown clears state and closes the owner connection. Upload and investigation check each other's capacity and acquire without an intervening await. The investigation route uses a single slot and runs blocking work on a thread (`api/main.py:29–75`, `api/analysis_routes.py:98–123`, `api/evidencecore_routes.py:168–187`). Contention tests cover ordinary 429 behavior. Direct server-task cancellation is a distinct case (M2).

The typed POST allows two policies and two budgets. It checks both declared and streamed bytes against 1 KiB, rejects encoded media and extra fields, returns no-store and exposes sanitized failures. The projection limits references to 24 and contributions to six per sign, plus the unknown bucket (`api/request_body.py:14–41`, `api/evidencecore_schemas.py:20–35,60–86,107–150`). A completed analysis and existing block are required. A witness ID alone cannot pass the route. Both verification flags must be verified after `seal_and_replay` (`api/evidencecore_routes.py:121–165`, `explainability/planner.py:242–264`). The HTTP result is an ephemeral summary. The CLI is the full witness interface.

React scopes its mutation by analysis and block, prevents duplicate submits, disables retries and labels the returned configuration. It handles the three success modes and six failure states. It uses round-trip decimal display and hex details, discloses controlled storage, unknown history, uncalibrated scores and the trusted ceiling, and distinguishes the original-row signed products from the proof. Selected links carry analysis, block and physical line. Previews can be truncated and are later reads, with no fresh digest comparison against the selected witness. They have no independent proof authority. See `pages/Session.tsx:71–109`, `components/Inspection.tsx:26–32`, `features/investigation/EvidenceCorePanel.tsx:68–86,89–161,165–225`, `pages/Evidence.tsx:60–79` and `api/investigation.py:151–203` on the backend.

No cross-analysis backend acceptance, unsupported root-cause claim or general speed claim was found. The UI test for delayed navigation works. Consistency within the same analysis and session remains insufficient (H2).

## 12. Technical claim assessment

The prior-art matrix (`docs/research/evidencecore_prior_art.md:7–11,17–29,35–48`) is useful for testing technical distinctions. Its language, family, jurisdiction, bibliographic and abstract-only limits remain. I spot-checked public sources already identified there.

| Claim category | Assessment after P1 |
| --- | --- |
| Established techniques | Linear sufficient reasons already quantify over unassigned features ([Marques-Silva et al.](https://proceedings.neurips.cc/paper_files/paper/2020/file/eccd2a86bae4728b38627162ba297828-Paper.pdf)). Cost-constrained robust explanations also have precedent ([La Malfa et al.](https://www.ijcai.org/proceedings/2021/0366.pdf)). The matrix also covers deletion robustness, threshold evaluation and authenticated retrieval. |
| Existing systems overlap | Joint reads across bounded gaps appear in [US20150081967A1](https://patents.google.com/patent/US20150081967A1/en#claims). Template-based log interpretation appears in [US20240311221A1](https://patents.google.com/patent/US20240311221A1/en#claims). A visualization, index, coalescer or gain heuristic alone makes a weak distinction. |
| Implemented work | A specific integration of occurrence-backed lower counts, guarded bytes, exact fitted-score enumeration, fallback, independent local replay and phase receipts. It supports a concrete engineering demonstration. |
| Experimentally supported | Conditional decision preservation on these captures, proper witnesses for both predictions and a reproducible resource comparison. The proof is about a prediction under deletions. |
| Failed or unsupported | The registered cost advantage failed. General latency leadership, optimal online retrieval, physical I/O reductions, causal explanations, classifier improvements and authenticated index completeness remain unsupported. |
| Exploratory | Lower warm latency against a strong one-pass indexed comparator merits a separate question because simulation and row counts move substantially. The observed effect depends on session size and label, and faster full-evidence controls exist. |
| Inventive step | Unresolved. The experiment supplies no evidence that combining these elements achieved the proposed cost effect. The matrix and this audit establish no legal conclusion, filing recommendation, exclusivity or Indian patentability. |

Any future confirmatory efficiency or latency claim requires a **fresh, prospectively frozen retrieval workload** with declared layouts, trust policies, comparison set, endpoints and timing controls before outcomes are inspected. P1 is already revealed. Do not tune on it or treat a follow-up on the same captures as independent confirmation.

## 13. Regression verification

One existing suite run, with no application or test edits. Commands used the project virtual environment and existing frontend installation.

| Command | Actual outcome |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest --tb=short` | 311 passed in 235.42 s |
| `.\.venv\Scripts\python.exe -m ruff check .` | All checks passed |
| `.\.venv\Scripts\python.exe -m pip check` | No broken requirements |
| `npm.cmd test` in `frontend/` | 34 passed across four files in 36.97 s |
| `npm.cmd run typecheck` and `npm.cmd run lint` in `frontend/` | TypeScript and ESLint exited 0 |
| `npm.cmd run build` in `frontend/` | Vite 8.4.2 built 2,399 modules in 3.19 s |
| `git diff --check` and a separate whitespace check of the new audit | Passed |

Useful coverage includes `tests/unit/test_evidencecore.py:82–173,181–229,234–332,349–432`, `tests/unit/test_evidencecore_api.py:60–145,147–256`, `tests/unit/test_evidencecore_benchmark.py:79–182,219–285` and `frontend/src/test/evidencecore.test.tsx:46–167`. Ordinary regression success did not expose the following cases.

## 14. Severity-ranked findings

**CRITICAL — none demonstrated** within the supported model, trust assumptions and saved workload. I found no accepted contrary completion, forged semantic claim, credited corrupt selected record or error reversing the P1 conclusion. An invalid UI presentation and an invalid mathematical certificate have distinct failure paths.

### HIGH

**H1 — The runtime fingerprint omits the installed sigmoid implementation.** `explainability/bounds.py:18–23,38–54,80–101` hashes `scipy.special._ufuncs`. In this environment `scipy/special/_ufuncs.pyx:14353` re-exports `expit` from `_special_ufuncs`. The fitted binary path reaches it via `sklearn/linear_model/_logistic.py:1459–1462` and `_base.py:383–391`. I checked that `sklearn.linear_model._base.expit is scipy.special._special_ufuncs.expit` and that the latter module is absent from `manifest.json → identity.runtime.build.implementation`. Its current Windows binary hashes to `d9119d96b085734dbf1ee3b8ae192cbdae866c029d9427cf98aa89f5716ba3c0`.

A same-version change at the sigmoid provider can escape the claimed build identity. Exact recomputation still detects changes that alter stored parity or asserted extrema. No such discrepancy occurred in P1. **Minimum action** is to fingerprint the actual executing provider and verify coverage of the fitted scoring path under a versioned profile. Retain the old profile for historical interpretation. **Evaluation** requires fresh boundary and replay tests for the new profile. Historical P1 arithmetic stands with this qualification. A new profile cannot retroactively attest to the old binary.

**H2 — React renders internally contradictory certificates.** `api/client.ts:123–161,270–272` checks shapes and literal flags. `features/investigation/EvidenceCorePanel.tsx:89–104,125–143,165–175,189–214` only matches returned analysis and session IDs before rendering. `pages/Session.tsx:92–109` passes no stored decision or binding for comparison. Reproduce with the passing test at `frontend/src/test/evidencecore.test.tsx:24–31,104–115`. It changes the label to normal and score to 0.05 but retains the anomalous score hex and interval [0.9997726026663402, 1], entirely above threshold. The normal verified panel renders. The base fixture claims five eligible events and two selected, with one reference and no truncation, against four eligible events in `frontend/src/test/investigationFixtures.ts:4–17`.

A mismatched response can show an invalid assurance even though the audited backend did not produce one. Changing policy or budget also leaves the previous result visible, albeit labeled with its previous settings. **Minimum action** is to bind display to submitted options and current analysis, session, source, model, score, label and threshold. Reject contradictory interval, hex, count, reference and replay fields. Clear or distinctly mark a previous configuration. Correct the fixtures and make contradictions negative tests. **P1 impact** is none. **Evaluation** requires frontend contract and one integrated UI/API regression, with no retrieval rerun.

### MEDIUM

**M1 — The full contribution-bearing object fails its own replay parser.** `explainability/planner.py:242–259,297–299` verifies the candidate before inserting `execution.attribution`. `explainability/bounds.py:203–217` supplies floats and `explainability/witness.py:43–49,131–150` rejects floats anywhere. On the four-record disposable upload, generate once with and once without `include_contributions=True`, then call `verify` on each canonical result with its expected ID. Both reported verified with the same ID. The attributed one returned `integrity_failure` for JSON numbers. The default CLI object replayed. **Impact** is loss of full-object round-trip fidelity, without a false label proof. The HTTP summary was never a full witness. P1 did not request attribution. **Minimum action** is to keep display attribution outside the replay envelope or encode its values canonically and test the final emitted bytes. **Evaluation** requires both round trips and malformed-number tests only.

**M2 — Server-task cancellation can release capacity before worker completion.** `api/evidencecore_routes.py:175–187` releases in the awaiting task's `finally`. `api/analysis_routes.py:98–123` follows the same ownership pattern. I substituted a disposable event-blocked investigation worker, invoked the route as an asyncio task and cancelled it after worker entry. The limiter changed from one borrowed token to zero while the worker's completion event was still unset. I then released and drained the worker. This demonstrates direct server cancellation. Ordinary browser navigation need not cancel the server task.

The one-active-worker and upload exclusion promises can lapse, even though the numerical lock still serializes parts of scoring. **Minimum action** is to retain capacity through actual worker termination, including cancellation and shutdown. **P1 impact** is none for the offline runner. **Evaluation** requires event-controlled cancellation, mutual exclusion and teardown regressions.

**M3 — Reconciled warnings can silently disappear.** `api/analysis_pipeline.py:185–205` derives warnings from the upload. `explainability/evidence.py:361–387` checks only their shape and copies them into the semantic full prediction. In a disposable index I replaced the target warning array with `[]`. Fresh strict generation and replay succeeded despite known unknown events, excluded multi-block context and uncertain completeness. The retained original witness failed replay after the change. This is an index consistency gap under metadata corruption, outside the immutable-index premise. It did not change selected bytes or the truth of the count-box proof. All inspected P1 local warm witnesses had the expected uncertainty warning. **Minimum action** is to reconcile required warnings with known session facts for the supported index version. **Evaluation** requires a synthetic warning-loss test. P1 needs no new execution.

**M4 — The integrity gate is a pooled fixture result.** `benchmark/fixtures.py:149–199` uses the B1 eligible-only method and assigns strict trust only to the strict restored-mtime case. `tools/evidencecore_7_1b_report.py:92–117,150–153,187–203` feeds that same array into both condition tables. Counting `report.json → integrity[*].trust` gives 13 local cases and one strict. Two local cases exercise the same normalized-away mutation and both fresh generation and retained-object replay. All 14 submitted replays failed as expected. **Impact** is weaker evidence for policy-specific and planner-specific corruption claims. Gate 2 passes the declared suite, with no basis for saying that every fault ran independently in both policies or through production joint. **Minimum action** is to state the scope wherever the gate is quoted and test both policies through the production path before any stronger claim. **Evaluation** requires only bounded fault regressions for that claim. Preserve the original P1 gate unchanged.

**M5 — Incidental record counts overlap the final witness.** `explainability/evidence.py:185–198,466–483,499–505` adds currently uncredited predecessor IDs and intervening lines to sets without removing later selections. `benchmark/reporting.py:36–43` carries these forward. Reproduce by intersecting each local warm repeat-1 generation range with captured physical spans, then removing all final selected IDs and counting distinct lines per request. Online joint reported 1,237 intersections versus 879 outside the final witness. B3 online reported 1,504 versus 899. Contribution-only pairs reported 5,798 fully covered incidental records versus 5,233 outside the witness. The published counters describe incidental access during acquisition and cannot be treated as a disjoint count of extra records (`docs/research/evidencecore_benchmark_plan.md:42–45`). **Minimum action** is to distinguish at-read incidental encounters from unique final nonselected records. **Evaluation** can use saved spans. The byte, call, repeated-read and gate totals are unaffected.

### LOW

**L1 — First-process pass counts overstate first analysis opens if read literally.** `benchmark/schedule.py:60–68` sets a separate first-access flag. `tools/evidencecore_7_1b.py:206–214,240–253` starts one worker per method, policy and wave. `docs/evidencecore_benchmark_results.md:9,34` calls all 3,584 requests per policy first-open. Group the archive by pass and flag. Only 224 were first analysis accesses per policy, 3,360 were later accesses in those processes, and there were 112 fresh workers per policy. The staged report lacks separate first-open distributions. **Minimum action** is to label the pass and subset separately and derive any first-access statistics from the flags. **Evaluation** uses existing receipts. Warm gates are unaffected.

**L2 — The setup example cannot reproduce the verified application as written.** `README.md:11–26,104–111` starts with Python 3.11 and `.[dev,training]`. `model_bundle.py:114–124` requires exact Python 3.12.14 here. `tests/unit/test_evidencecore_api.py:8–10` imports HTTPX2 and FastAPI, provided by different extras (`pyproject.toml:11–25`, `docs/backend.md:7–25,135`). A clean environment following just the opening commands lacks the full test dependencies, and installing backend later cannot correct the interpreter mismatch. **Minimum action** is to distinguish lightweight installation from the pinned demo/test setup using `.[dev,backend-test,advanced]`. **Evaluation** requires a clean setup smoke before portability claims. P1 is unaffected.

**L3 — Returned SQL rows hide a whole-index scan.** `explainability/evidence.py:165–180,294–296` queries both line extrema at once. On the disposable SQLite index, `EXPLAIN QUERY PLAN SELECT min(line_number), max(line_number) FROM events` reported a covering-index scan despite one returned row. This is repeated for generation and replay. The SQL proxy is correctly labeled as returned rows. The small source-call budget does not bound index visits or elapsed time. **Minimum action** is to disclose this when describing bounded work. **Evaluation** requires no P1 rerun. Scaling remains unmeasured.

## 15. Minimum required work

1. Before final technical sign-off, close the numerical provider gap and reject inconsistent or stale certified displays. Add regressions demonstrating the failures above.
2. Preserve the final witness round trip, keep worker capacity until completion and reconcile mandatory warnings. Verify on isolated fixtures including the existing application path.
3. Qualify policy coverage, incidental counts, first accesses and index work in the private account. Correct the demo setup instructions and check the pinned environment. Preserve frozen artifacts, code identities and historical gate decisions.

These actions do not require retraining, a threshold change, planner changes or a new performance run to interpret P1. Any changed implementation needs its own evidence before inheriting measured performance or making wider guarantees.

## 16. Final recommendation

**PASS WITH REQUIRED FIXES** for the bounded local investigation feature and the private P1 account. **FAIL** for the proposed comparative cost improvement. Keep the verified engineering demonstration conditional on its trusted index, source and numerical build. Withhold the efficiency claim. The next gate is the focused correctness and documentation work above, followed by the local MVP check. P2 and P3 remain stopped.
