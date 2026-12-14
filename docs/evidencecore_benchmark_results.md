# EvidenceCore comparative execution

Private Task 7.1B report. The comparison evaluates evidence retrieval on reconstructed chronological classifier-training captures held out from retrieval-policy development. The measurements concern the preservation of the stored prediction.

## Frozen authority and execution order

The original manifest `3400b8cfe6da063e1ac2fe94416271d95fab5a6d034a20a3f62015dfdbbee489` passed canonical identity, all 59 workload files, all 77 implementation files, and the research protocol hash checks after repository commit `c6c37ea`. Enrollment, exclusion and capture identity checks agreed on 256 sessions, 67 known exclusions and 16 captures. The bundle `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017` and numerical runtime matched the freeze. The deployed threshold remained `0.9978576646369541`.

Execution scope `a5337190f243c8d2dd01b5d025bad92892791cac426d22cc6707f23c10de3e88` was published before reserved execution. It binds the staged execution and aggregation code outside the original frozen package. It retains every request ID, method, model, policy, cap, pass and seed. It splits each stage into eight deterministic waves, each containing one complete original capture per historical training label. Each wave runs every scheduled pass before the next wave. A first-open worker is fresh per method, condition and wave. This ordering differs prospectively from processing each pass across the full capture population. The first wave uses `normal-01` and `anomaly-01`.

| Stage | Budget and objective | Original scheduled requests |
| --- | --- | ---: |
| P1 | Standard, β=64, both trust profiles | 50,176 |
| P2 | Constrained, β=64, both trust profiles | 50,176 |
| P3 | Both budgets and trust profiles, β=0 and β=4,096 | 200,704 |
| Total | All stages | 301,056 |

## Development-based feasibility

The 952-request smoke accumulated 56.36 seconds in generation and 46.35 seconds in replay. End-to-end request time summed to 102.85 seconds. The entire smoke, including its additional diagnostics, took 151.40 seconds. Method-and-policy median latencies ranged from 61.42 to 119.80 ms. Method-and-policy p95 latencies ranged from 118.00 to 428.53 ms. The private scope contains all 28 distributions.

A bounded development-only calibration independently timed 47 existing accepted-witness audits. It also measured 136 compressed receipt writes in a disposable SQLite database. Means were 44.75 ms per certificate audit, 0.25 ms for packing and 3.26 ms for the SQLite commit. The stored scope records the model-readiness timing, startup and reporting allowances, and a coarse oracle estimate.

| Scope | Timed-request projection | Total planning projection | Receipt database projection |
| --- | ---: | ---: | ---: |
| First P1 wave | 11.3 min | 20.0 min | 24 MB |
| P1 | 1.51 h | 2.29 h | 193 MB |
| All stages | 9.03 h | 13.51 h | 1.16 GB |

These projections extrapolate from development cases. They include separate estimates for reference audits, serialization, commits, fresh worker startup, synthetic diagnostics, oracle work and reporting. Physical disk I/O, network traffic and SQLite VFS reads remain unmeasured.

## Execution and preservation

P1 completed **50,176 of 50,176 requests** across all 256 enrolled sessions and both trust policies. Each policy contributed 3,584 first-open, 3,584 warm-up and 17,920 measured warm requests. The two execution intervals totaled **3 h 12 min 50 s**. The request timers summed to 4,085.87 s for generation, 3,242.09 s for independent replay and 7,336.88 s end to end. The wall clock also included process startup, independent completion audits and receipt commits. First-open remained an application-level condition with uncontrolled OS caches.

| Stage | Completed | Status |
| --- | ---: | --- |
| P1 | 50,176 / 50,176 | Complete |
| P2 | 204 / 50,176 | Pending. The operator stopped the already-started stage and preserved the early receipts without analyzing their outcomes. |
| P3 | 0 / 200,704 | Pending. |

The post-execution inventory matched all 305 original artifact paths, sizes and modification times, including 183 SHA-256 comparisons. Validation and test numerical matrices remained unopened. The original manifest passed inspection again after execution. The retrieval algorithms and model were unchanged. The existing regression suite passed 311 Python tests in 122.64 s and 34 frontend tests in 16.08 s at the first checkpoint. Ruff, pip check, Git diff checks and eight representative Git ignore checks passed.

## All P1 methods

Each method had 256 requested and integrity-valid scorable sessions per policy. The certified counts, selected-record summaries, witness modes and fallback counts were identical across policies. Table costs sum a stable warm request per session and charge all failures. The combined cost includes independent replay. The latency columns aggregate the per-session median over five warm repetitions. These are the median and nearest-rank p95 across sessions, in milliseconds.

| Method | Certified / 256 | Empty / partial / full | Selected mean / median | Fallback / 256 | Local generation / combined | Local median / p95 ms | Strict generation / combined | Strict median / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Metadata | 0 | 0 / 0 / 0 | 0 / 0 | 0 | 0 / 0 | 38.82 / 57.01 | 10,474,000 / 10,474,000 | 40.51 / 64.35 |
| B0 sequential scan | 256 | 0 / 0 / 256 | 18.04 / 19 | 0 | 10,474,000 / 11,197,135 | 99.49 / 132.16 | 10,474,000 / 21,671,135 | 96.97 / 131.02 |
| B1 all indexed context | 256 | 0 / 0 / 256 | 18.04 / 19 | 0 | 723,135 / 1,446,270 | 97.51 / 124.02 | 11,197,135 / 22,394,270 | 89.81 / 119.12 |
| B1 eligible only | 256 | 0 / 0 / 256 | 18.04 / 19 | 0 | 723,135 / 1,446,270 | 91.63 / 121.22 | 11,197,135 / 22,394,270 | 92.20 / 119.41 |
| B2 K=1 | 256 | 0 / 64 / 192 | 17.60 / 19 | 192 | 725,613 / 1,430,101 | 92.39 / 121.66 | 11,199,613 / 22,378,101 | 91.59 / 121.98 |
| B2 K=3 | 256 | 0 / 26 / 230 | 17.93 / 19 | 191 | 780,588 / 1,499,231 | 94.48 / 124.57 | 11,254,588 / 22,447,231 | 101.32 / 129.83 |
| B2 K=5 | 256 | 0 / 11 / 245 | 17.72 / 19 | 181 | 744,766 / 1,455,407 | 86.81 / 126.64 | 11,218,766 / 22,403,407 | 88.84 / 126.14 |
| B3 contribution online | 256 | 0 / 223 / 33 | 10.94 / 8 | 33 | 540,949 / 980,303 | 213.13 / 319.77 | 11,014,949 / 21,928,303 | 239.45 / 327.07 |
| B3 contribution one-pass | 256 | 0 / 223 / 33 | 10.94 / 8 | 33 | 439,354 / 878,708 | 280.90 / 372.08 | 10,913,354 / 21,826,708 | 297.33 / 409.81 |
| B4 lowest bytes | 256 | 0 / 223 / 33 | 10.96 / 8 | 33 | 540,941 / 980,027 | 218.37 / 307.23 | 11,014,941 / 21,928,027 | 216.58 / 303.90 |
| B4 pair per line | 256 | 0 / 223 / 33 | 11.14 / 9 | 33 | 527,252 / 971,239 | 200.34 / 322.84 | 11,001,252 / 21,919,239 | 194.45 / 306.57 |
| Joint contribution-only pairs | 256 | 0 / 184 / 72 | 11.34 / 8 | 33 | 1,304,209 / 1,756,134 | 191.36 / 298.44 | 11,778,209 / 22,704,134 | 178.33 / 286.35 |
| Joint one-pass | 256 | 0 / 223 / 33 | 11.11 / 9 | 33 | 444,055 / 888,110 | 233.99 / 383.42 | 10,918,055 / 21,836,110 | 220.59 / 382.09 |
| Joint online production | 256 | 0 / 223 / 33 | 11.11 / 9 | 33 | 502,360 / 946,415 | 176.20 / 295.46 | 10,976,360 / 21,894,415 | 167.41 / 279.56 |

All acquisition methods verified 100% on both denominators. Metadata verified 0% on both denominators and produced 65 insufficient-evidence and 191 numerical-ambiguity cases per policy. Across all passes and policies, 46,592 certificates passed independent audit, including 22,722 partial enumerated boxes and 23,870 full singleton witnesses. There were 910 insufficient-evidence and 2,674 numerical-ambiguity receipts. Budget exhaustion, unsupported input, unscorable sessions, integrity failures and failed replays each occurred zero times in P1. Direct fixed-K successes were 64, 65 and 75 for K=1, K=3 and K=5. The fallback-inclusive count was 256 for each. Their fallback rates were 75.00%, 74.61% and 70.70%. Every triggered fallback in the table verified.

## Comparators and strata

**B3 one-pass had the lowest indexed generation and combined cost under both trust policies.** B0 had the lowest cost among all certifying methods under strict trust, where its generation scan also supplied the required source hash. B2 K=5 had the fastest warm median among certifying methods under both policies. Online joint reduced warm median latency versus the cheapest indexed control and required higher acquisition cost.

| Online joint compared with | Local generation / combined change | Strict generation / combined change | Combined bytes / calls difference | Median latency difference local / strict |
| --- | ---: | ---: | ---: | ---: |
| B3 one-pass | +14.34% / +7.71% | +0.58% / +0.31% | +12,859 / +857 | −104.70 / −129.91 ms |
| B4 lowest bytes | −7.13% / −3.43% | −0.35% / −0.15% | +11,956 / −712 | −42.17 / −49.17 ms |
| Joint one-pass, strongest other indexed control | +13.13% / +6.57% | +0.53% / +0.27% | +897 / +897 | −57.79 / −53.18 ms |

All three comparisons were at matched coverage and included all 256 jointly verified pairs. No pairs were excluded. Removing each of the 16 captures in turn preserved all three cost directions in both policies. Local generation cost relative to B3 one-pass stayed 14.13% to 14.66% higher. Local generation savings relative to B4 stayed 6.90% to 7.39%. The private report retains all paired quantiles and leave-one-capture-out computations.

| Stored-label stratum | Sessions / online proper witnesses | Local combined online joint / B3 one-pass | Strict combined online joint / B3 one-pass |
| --- | ---: | ---: | ---: |
| Normal | 142 / 142 | 514,451 / 470,534 | 13,796,033 / 13,752,116 |
| Anomalous | 114 / 81 | 431,964 / 408,174 | 8,098,382 / 8,074,592 |
| Empty witness independently refuted | 256 / 223 | 946,415 / 878,708 | 21,894,415 / 21,826,708 |

All 256 sessions had a scored completion refuting the empty witness. The primary cost comparisons therefore apply to that prespecified stratum in full. The private report also contains the near-margin strata and separate per-label method results.

## Resource and audit details

Trusted-local online joint acquired 386,536 unique evidence bytes. It returned 388,312 generation bytes over 1,782 calls and 387,415 replay bytes over 885 calls. Generation and replay guard bytes were 1,776 and 879, gap bytes were zero in both phases, and repeated bytes were 897 and zero. It scored 38,655 generation and 31,607 replay proof rows and took 1,635 planning rounds. B3 one-pass used 85,077 generation rows, including 47,190 simulated rows, and 37,239 replay rows. Online joint's instrumented SQLite work per phase included 3,869 statements, 9,833 returned rows and a 1,388,303-byte metadata payload proxy. Those fields measure query work.

Under strict trust each certifying method hashed 10,457,616 bytes in 256 reads in each phase. Strict B0 fused its generation scan and hash, so those bytes were charged once. Online joint's resulting source totals were 10,845,928 generation bytes with 2,038 reads and 10,845,031 replay bytes with 1,141 reads. Its repeated bytes after initial hashing were 388,312 and 387,415. The private report and raw receipts give generation and replay counters, simulation work, source reads, contextual evidence, metadata work, fallback, storage overhead and amortized ingestion for every method and condition.

The post-run audit reconciled all 50,176 frozen request IDs and the seven-pass identities for 7,168 method-policy-session cases. It checked the recorded independent audit and replay status, semantic witness digest, frozen source and model bindings, original exact score, retrieved count vector, admitted completion count, score interval and phase cost of every accepted certificate. That was a receipt-only consistency and identity check. The independent source replay and full numerical enumeration were performed and recorded during P1.

The oracle returned exact optima on 65 sessions and logged 191 size shortfalls. The unrestricted and online-cap optima agreed for all 65. Online joint attained the optimum on 64 and exceeded it by 65 cost units on one, for a maximum cost ratio of 1.182. B3 one-pass and joint one-pass attained the oracle optimum on all 65. The 868 frozen synthetic requests produced 802 independently audited certificates, 38 insufficient-evidence and 28 unscorable outcomes. The constructed scattered-versus-adjacent case had the same cost for the four principal adaptive methods. Those synthetic results are separate from the primary capture measurements. All 14 integrity checks behaved as expected. The pre-generation normalized-away edit in trusted-local mode remained an out-of-trust case, and strict hashing rejected it.

## Original primary gates

| Gate | Trusted-local | Strict standard-budget check | Evidence |
| --- | --- | --- | --- |
| Zero invalid accepted witnesses | PASS | PASS | Zero across 46,592 audited P1 certificates |
| Zero successful replays following in-scope integrity failures | PASS | PASS | All declared in-scope integrity replays rejected |
| Exact original score and decision parity | PASS | PASS | 50,176 of 50,176 original scores and decisions matched |
| Deterministic semantic witness IDs | PASS | PASS | Seven passes agreed for all 7,168 method-policy-session cases |
| Explicit outcomes for every request | PASS | PASS | Complete P1 inventory verified |
| At least 95% verified coverage | PASS | PASS | Joint verified 256 of 256 under each policy |
| Coverage at least that of strongest adaptive control | PASS | PASS | All adaptive methods verified 256 of 256 |
| At least 20% lower acquisition cost than B3 one-pass | FAIL | FAIL | Joint cost 14.34% more locally and 0.58% more strictly |
| At least 20% lower acquisition cost than B4 | FAIL | FAIL | Joint saved 7.13% locally and 0.35% strictly |
| At least 10% lower cost than strongest other indexed control | FAIL | FAIL | Joint cost 13.13% more locally and 0.53% more strictly than joint one-pass |
| Replay-inclusive costs improve | FAIL | FAIL | Joint cost more than B3 one-pass and joint one-pass in both policies |
| Warm median no more than 10% slower than the strongest cost comparator | PASS | PASS | Joint was 104.70 ms faster locally and 129.91 ms faster strictly than B3 one-pass |
| Savings persist where the empty witness is insufficient | FAIL | FAIL | All 256 sessions were in the stratum and the required cost advantage failed |
| Independently replayed proper witness for each predicted label | PASS | PASS | 142 normal and 81 anomalous proper witnesses per policy |

**The prespecified technical improvement claim failed.** Under the primary trusted-local condition, B3 one-pass offers the lowest measured indexed cost at full verified coverage, and online joint offers lower median latency than that cost comparator. Under strict standard-budget trust, full scan and fused hashing produced the lowest cost among certifying methods. Inference is limited to the frozen reconstructed captures and the measured configurations. The constrained-budget experiment and cost-weight sensitivity are pending.

## Private artifacts and future commands

These measurements and gate decisions belong to the historical implementation. The first-process pass contained 3,584 requests per policy, of which 224 per policy carry the first-analysis-access flag. Gate 2 used one pooled B1 eligible-only fixture suite with 13 trusted-local cases and one strict case. Incidental-record counts describe access at acquisition time and can overlap the final selection. For exact historical source and runtime instructions, see the [Task 7.3 remediation](audits/final_remediation.md#historical-reproduction).

The normative scope and receipts remain under `evidencecore-7.1b-results/`. The P1 checkpoint at `checkpoint-50176-21412506/` includes the machine-readable report, the full request inventory, and checksums. The read-only receipt audit generated a P1-only SQLite archive and verified its ordered row payload against the working database. The working database was preserved in place with all 50,176 P1 receipts and the 204 early P2 receipts.

| P1 artifact | SHA-256 |
| --- | --- |
| `report.json` | `a78a531abc801db53747177b9302d16307685a2b4437286b40977ec21ececeb7` |
| `completed-request-ids.csv.gz` | `20dcea1cb7392cc096b811d62f16eade2573f333d6baa987a57b8a3a542dd46c` |
| `p1-receipts.sqlite3` | `b8476ca21ed994c08da95de34059ef66957471976f4c0a4a278321b6c5fa9654` |
| Working `receipts.sqlite3` at stop | `a54c5bb2aa64818ee6cc0f6da570bfbc77a5e59754a91432501295169a0668fc` |

The P1-only archive occupies 260,120,576 bytes. The working database at stop occupied 266,952,704 bytes. `p1-completeness-audit.json` records the archive's ordered payload checksum and the receipt consistency totals. The first-wave report is retained separately under `checkpoint-6272-736bc18a/`.

Run future commands from the pinned historical checkout with the pinned historical interpreter only when the respective pending stage is authorized. The commands below assume that interpreter is at `.\.venv\Scripts\python.exe`. Substitute its absolute path when reusing the original environment as documented in the remediation. The runner preserves frozen order and skips already committed request IDs.

### P2 standalone resume

```powershell
$private = 'C:\Users\LENOVO\.codex\visualizations\2026\12\13\01a26f31-d6e9-7d93-a883-446b1d496720'
.\.venv\Scripts\python.exe -m tools.evidencecore_7_1b execute `
  --manifest "$private\evidencecore-7.1a-freeze\manifest.json" `
  --data-root 'C:\Users\LENOVO\AppData\Local\LogIntel\data' `
  --results "$private\evidencecore-7.1b-results" `
  --scope-id 'a5337190f243c8d2dd01b5d025bad92892791cac426d22cc6707f23c10de3e88' `
  --authorize-reserved --through P2.08
```

### P3 standalone execution after P2

```powershell
$private = 'C:\Users\LENOVO\.codex\visualizations\2026\12\13\01a26f31-d6e9-7d93-a883-446b1d496720'
$receipts = "$private\evidencecore-7.1b-results\receipts.sqlite3"
$p2Count = & .\.venv\Scripts\python.exe -c "import sqlite3,sys; from pathlib import Path; p=Path(sys.argv[1]).resolve(); c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True); print(c.execute('SELECT count(*) FROM results WHERE beta=64 AND budget=?',('budgeted',)).fetchone()[0])" $receipts
if ($LASTEXITCODE -ne 0 -or $p2Count -ne '50176') { throw 'Finish P2 before starting P3.' }
.\.venv\Scripts\python.exe -m tools.evidencecore_7_1b execute `
  --manifest "$private\evidencecore-7.1a-freeze\manifest.json" `
  --data-root 'C:\Users\LENOVO\AppData\Local\LogIntel\data' `
  --results "$private\evidencecore-7.1b-results" `
  --scope-id 'a5337190f243c8d2dd01b5d025bad92892791cac426d22cc6707f23c10de3e88' `
  --authorize-reserved --through P3.08
```
