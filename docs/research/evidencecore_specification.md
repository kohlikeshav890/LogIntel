# EvidenceCore mathematical and systems specification

Private design · Task 6.1 · 12 December 2026 · proposed witness format v1

**Research question.** For a completed upload, how much original log data must an investigator fetch to substantiate its stored session label under deletion of any unverified eligible occurrences? The full count vector and frozen model already give the numerical prediction with zero raw reads. A witness answers a different question about particular source records. An empty witness, an unhelpfully large witness and a failed verification are all meaningful results.

## Observed implementation

The existing [progress record](../../PROGRESS.md) reports 11,175,629 processed HDFS records, 575,061 labelled block sessions, 34 validation experiments and eight frozen final test comparisons. These are historical project measurements. Task 6.1 inspected the released identities and serving code, and used synthetic count rows for its numerical checks.

| Surface inspected | Consequence for this design |
| --- | --- |
| `src/logintel/ingestion/parser.py`, `templates.py`, `sessions.py` | The indexed iterator consumes bytes, counts physical lines from 1 and offsets from 0, handles LF, CRLF, unterminated final lines and drained oversized lines. Strict UTF-8 and header parsing precede normalization. The version, component and normalized message form a NUL-separated SHA-256 template key. Ordered distinct block IDs are extracted before normalization. Repeating one block ID on one line contributes once. |
| `features/schema.py`, `extraction.py`, `matrix.py` | A validated aggregate has positive integral counts, eligible total at most $2^{24}$, severity and template totals equal to the event total, and valid timestamps. Set A emits sorted unique CSR columns and implicit zeros. All unfamiliar IDs accumulate in the **same** final column. Different unknown names remain distinct in the template table. |
| `model_bundle.py`, `training/estimators.py` | The expected-ID loader verifies manifest identity, runtime, file checksums, schema, fitted classes, scales and parameter sidecar before returning the checked model. Joblib input must already be trusted. The scoring path transforms CSR and selects the `predict_proba` column whose class is 1. |
| `api/analysis_pipeline.py`, `analysis_store.py` | The staged source is hashed on copy and again on indexing. The completed catalog entry is published last. Index v1 stores `source_identity`, `events`, `event_blocks`, `sessions`, `session_templates` and `templates`. A line's ID is its physical line number within that analysis. Multi-block associations update observed bounds but never predictive counts. Stored predictions use batches of up to 128. |
| `api/evidence.py`, `investigation.py`, `investigation_routes.py` | `open_evidence_index` binds a read-only database to the completed catalog. `EvidenceIndex.open_source` checks the opened handle's size and mtime at entry and exit. `read_range` verifies neighboring spans and may read a preceding LF or a trailing byte for a prefix. `verify_source` separately hashes the entire file. HTTP log previews and paginated template rows are incomplete inputs to a verifier. |
| `frontend/src/pages/Session.tsx`, `features/investigation/EvidenceCorePlan.tsx`, typed API and investigation tests | Session detail already receives scoped analysis and block IDs, the stored label and coverage warnings. The planned panel can consume a future typed result. The existing raw explorer can show source context. The browser cannot establish byte identity from decoded previews. |

Implementation references and existing fixture coverage are in the [bundle guide](../model_bundle.md), [storage guide](../analysis_storage.md), [investigation API guide](../investigation_api.md) and [UI guide](../frontend.md). Tests inspected include exact-threshold equality in `test_model_bundle.py`, corruption and recovery in `test_analysis_api.py`, and filters, full and truncated reads, associations, and prediction parity in `test_investigation_api.py`. These tests cover prerequisites. EvidenceCore tests are future work.

### Frozen numerical identity, read from the four-file local bundle

| Quantity | Verified value |
| --- | --- |
| Bundle | `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017` |
| Evaluation plan / final evaluation | `6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a` / `91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a` |
| Feature schema / parameter file SHA-256 | `60d3a71e6143e3da085515e0ef14f94500008ca0008685eba2ea504aac3cf190` / `2cd8f01f89208dc74b1a6b5b17abc2b3dc0417342368c5f8bf68634adc953247` |
| Fit and mapping | Chronological training, Set A, 84 known + 1 unknown, balanced L2 Logistic Regression, liblinear, C=1, Normal=0, Anomaly=1. |
| Decision | Uncalibrated positive-class score `>= 0.9978576646369541`. Binary64 threshold `0x1.fee733275b788p-1`. |
| Fitted state | Intercept `1.1332213815849694`. Coefficients range from `-4.491259574001488` to `5.405531668552303`, with 45 positive, 39 negative and one zero. Float64 scales range from `0.0019142376348954845` to `3.158079617927475`. Column 84 (zero-based) has scale 1 and coefficient 0. |
| Numerical stack | CPython 3.12.14, NumPy 2.2.6, SciPy 1.15.3, scikit-learn 1.7.2, Joblib 1.5.2, threadpoolctl 3.6.0. Sparse input and scaler output are float32. Intercept, coefficients and scale array are float64. |

All 85 scales and coefficients came through `load_model_bundle(directory, expected_id=...)`, which compares the fitted arrays to `linear_parameters.json`. Consumers must repeat that check and use the loaded arrays. For example, column 2 has weight 5.405531668552303 and scale 0.8627720016928342. Column 58 has weight −4.491259574001488 and scale 0.8513830153273213. See the [offline probes](evidencecore_benchmark_plan.md#offline-probes-performed-in-task-61) for the observed boundary behavior.

## Decision property and proof

Let $E$ be the distinct, eligible, single-block occurrences of this block in **this upload**. The trusted index supplies an exhaustive multiset, a map $f:E\to\{0,\ldots,84\}$, and counts $n_i=|f^{-1}(i)|$. A witness $S\subseteq E$ contains distinct verified original lines. Set $r_i=|S\cap f^{-1}(i)|$. Retain any multiset of occurrences $S\subseteq A\subseteq E$, with integer count vector $x$. The exact feature-space domain is

$$
D(r,n)=\{x\in\mathbb Z^{85}:0\le r_i\le x_i\le n_i\}.
$$

Each vector is attainable by taking any $x_i-r_i$ of the remaining $n_i-r_i$ occurrences at each coordinate. Distinct eligible lines map to exactly one coordinate. Repeated occurrences and multiple unknown identities therefore preserve the argument. Events are optional independently **for this deletion experiment**. Enforcing $\sum x_i=\sum n_i$ would collapse the box to $\{n\}$ and make every stored prediction trivially index-only. Correlated omissions, fixed-length prefixes, insertions, edits and future events define different questions.

Define $T_i(k)$ as the stored float32 output at coordinate $i$ when the actual fitted scaler transforms a canonical CSR row with integer count $k$. $T_i(0)=0$. With the inspected sparse scaler, `with_mean=False, with_std=True`, a positive float64 reciprocal is taken, multiplied into CSR data, and written back to float32. For supported integers and finite positive scales, multiplication by a positive constant and ordinary correctly rounded casts are nondecreasing. Plateaus are allowed. Use the actual transform to obtain the endpoints. Set $a_i(k)=w_i T_i(k)$, treating the two stored binary numbers as exact reals for this theorem. Define

$$
z(x)=b+\sum_i a_i(x_i),\qquad s(x)=1/(1+e^{-z(x)}),\qquad h=\log(\tau/(1-\tau)).
$$

**Box theorem.** Under the stated independence, eligibility, mapping, monotonicity, separability and finiteness assumptions, for $0<\tau<1$, the exact extrema are

$$
L=b+\sum_i\min(a_i(r_i),a_i(n_i)),\qquad
U=b+\sum_i\max(a_i(r_i),a_i(n_i)).
$$

For a positive coefficient the minimum is at $r_i$, for a negative coefficient at $n_i$, and for a zero coefficient either endpoint suffices. Choosing each minimizing coordinate simultaneously gives an attainable corner, as does choosing every maximizing coordinate. Every other termwise sum lies between these corners. The sigmoid is strictly increasing in real arithmetic. Therefore $L\ge h$ is necessary and sufficient for an all-anomalous box, and $U<h$ for an all-normal box. Otherwise the two corners witness opposite labels in the real model. As lines are verified, the box shrinks and an established invariant persists. Reading every eligible line yields a singleton.

At $r=0$, the mathematical box includes the zero vector. It is a valid input to the fitted feature-row scorer and is a conservative extension when deletions leave no events. The public aggregate API requires a positive event count. No actual zero-eligible block receives a prediction or certificate. If all completions already agree, a scorable session can receive an **index-only** result with zero records. For this bundle the zero row scores 0.7564329035899479, below threshold. Thus an empty witness for anomaly is impossible in this domain, while empty normal witnesses occur. Display their raw evidence count as zero.

| Question | Meaning of a successful partial witness |
| --- | --- |
| Does the original full score reproduce? | A separate parity check scores $n$ and compares the stored score and label. The partial witness generally admits many scores. |
| Can omitting unverified uploaded occurrences flip the label? | Every allowed completion retains the stored label, conditional on the trusted ceiling, verified lines and the stated arithmetic profile. This is the certificate's assertion. |
| Could other unseen events change the result? | Counts above $n$, events outside the upload, reordered sequence features, or changed templates fall outside the domain. The existing uncertain-completeness warning travels with the witness. |
| Was the predicted class correct? | Agreement with an HDFS ground-truth label requires a separate labelled evaluation. |
| Did these records cause an incident? | A contribution is evidence about the classifier. Interchangeable occurrences can yield different equally sufficient witnesses. Operational causality requires independent investigation. |

## Deployed arithmetic and a feasible verification profile

The installed scaler calls `inplace_column_scale(X, 1 / self.scale_)`. The classifier computes `safe_sparse_dot(X, coef_.T) + intercept_` then `expit` and selects class 1. The sum and intercept addition are rounded. Changing sparse layouts, summation order, promotion, fused operations, or sigmoid implementation may change a boundary decision. Saturation at 0 or 1 loses logit information. Never invert a saturated or rounded score. The historical export check used absolute and relative tolerance $10^{-12}$ for logit reconstruction and measured validation/test parity. That tolerance is unsuitable as a proof interval.

**MVP deployed certificate.** Bind the profile to the verified binary/runtime on the same CPU backend, round-to-nearest mode and the deterministic, sorted, duplicate-free, zero-elided, one-row CSR path. Save a build/platform fingerprint in addition to package versions. Define $F(x)$ by calling the pinned `LogisticAnomaly.score_anomaly` on that feature row. Reuse the schema mapping/CSR builder and score validation. Zero is permitted only at this internal feature-row layer. Require bitwise score parity for $F(n)$ and the existing stored full score and label before issuing a witness. This binds this particular original batched prediction to the reference evaluator. The quantified statement is about **this reference scorer** across the count box. There is no portability assumption about other builds or alternative batch kernels.

1. Use $L,U$ for planning. Exact dyadic products and sums of transformed endpoints can be computed with `Fraction.from_float(float(value))` for a reference implementation. When serialized as binary64 logits, round each extremum outwards (check the candidate float against the exact rational and move toward the exterior if needed). Tag these as *exact-product real-model* logit bounds. They do not enclose all deployed dot-product roundoff by themselves.
2. For partial certification calculate $P=\prod_i(n_i-r_i+1)$ with saturating integer arithmetic at the configured cap. If small, enumerate **every** count tuple, evaluating $F$ including its actual float32 transform, float64 operations and sigmoid. The attained minimum and maximum scores are a closed, conservative interval for this runtime. Store their exact binary64 encodings. Return certified only if the entire interval satisfies the stored class's inclusive or strict comparison. Exhaustion of the domain proves sufficiency by finite enumeration. No monotonicity assumption on the compiled sigmoid, tolerance, or distribution is required for this proof. A counterexample permits early rejection, but partially explored extrema cannot be presented as verified extrema.
3. For a larger domain the safe deployed score enclosure is initially $[0,1]$. Keep acquiring records within budget. An apparently clear real bound, testing only the two signed corners, or a single `nextafter` around their scores cannot authorize a certificate. If the partial search ends without resolving an apparently sufficient real bound, request full eligible evidence, reparse, rebuild the aggregate, and use the normal bundle and one-row paths. At $r=n$, bitwise parity and the singleton prove the restricted result. Label full fallback explicitly. If the budget cannot cover this, abstain and record both causes.
4. Reject invalid counts, overflow, nonfinite transforms, products, logits, scores or endpoints, inverted intervals and out-of-range probabilities. Require finite intermediate logits even if the sigmoid would hide overflow. A runtime/profile mismatch is unsupported. A stored parity or identity mismatch is an integrity failure. An unresolved finite boundary is numerical ambiguity. Neither condition becomes a positive answer through an arbitrary epsilon.

A future faster proof would need a bound on every allowed sparse dot-product implementation (including the intercept), outward endpoint arithmetic, and a justified score comparison for the installed sigmoid. For example, under an audited normal-range binary64 operation model a forward-error term proportional to $\gamma_k(|b|+\sum_i\max|a_i|)$, $\gamma_k=ku/(1-ku)$, can account for multiply/add rounding if $k$ bounds the actual roundings and $u=2^{-53}$. It still needs an enclosure for the score conversion or an independently justified monotone decision boundary. Cancellation changes the relevant absolute error. The MVP uses enumeration or full replay until those premises have been established.

## Physical retrieval and cost

A plan issues a sequence of half-open file reads $R$. A repeated byte counts on every read. With $\alpha>0$ in cost units per byte and $\beta\ge0$ in cost units per source read call,

$$
C(R)=\alpha\sum_{[a,b)\in R}(b-a)+\beta |R|.
$$

Count *actual* returned bytes and attempted operations on failure as well. Selected evidence bytes sum each distinct credited record's entire raw length once. Logical source bytes also include gaps, delimiter checks, rereads, full hashes and verification passes, classified by phase. SQLite work is additional and measured separately. One application-level read can hit a buffer or cause multiple device operations.

For a record at $[o,e)$, require $[\max(0,o-1),e)$ to verify its start, embedded LF rule and ending. A one-call read can include that guard. For sorted required ranges in a **fresh batch**, merging two across a gap of $g$ bytes costs $\alpha g$ and saves $\beta$. Merge if $\alpha g\le\beta$, subject to request/buffer limits. Union overlapping/touching spans first. Absent span caps, gap choices are independent for a fixed target set, hence this is its cheapest byte/call cover. This optimality is only for *executing a fixed set*. Joining ranges after earlier reads cannot undo the cost already incurred.

**Class-directed gain.** For a candidate batch of new verified lines whose per-column histogram is $q$, the increase of $L$ for an anomaly is $\sum_{w_i>0}[a_i(r_i+q_i)-a_i(r_i)]$. The reduction of $U$ for a normal is $\sum_{w_i<0}[a_i(r_i)-a_i(r_i+q_i)]$. Terms with the opposite sign are already at their adverse ceiling. Zero-coefficient lines cannot move either real bound. Score the batch by its transformed count change, including when two lines share a feature. Sorting by total feature attribution can repeatedly select an expensive occurrence or overvalue the last line needed to cross a boundary.

**Proposed CPU heuristic.** Load the session posting list once in source order using `event_blocks_session`. Store line, offset, length, feature index and eligibility, an 85-cell histogram and a selected-ID bit set. Keep only the explicitly selected, successfully verified IDs as credited evidence. Release each read buffer after checking its targets. Incidental records in a gap receive no credit. This bounded-memory executor may read a prior gap or guard again and charges it again. Baselines use the identical executor.

```text
bind completed analysis, source, index snapshot, parser policy, bundle and full score
reconcile metadata and validate scorable session
r = zeros(85)
repeat
    verify the current count box with the bounded numerical profile
    if a binding, byte or reconciliation check fails: return integrity_failure
    if all completions have the stored label:
        seal the candidate witness, close/check the snapshot, independently replay
        return certified only on successful replay, otherwise return the failure
    compute the current adverse real bound and distance to the target boundary
    form candidates: each remaining helpful line, and consecutive pairs of helpful
        lines in source order whose guarded ranges can be read as one allowed span
    discard candidates outside remaining limits or without positive bound gain
    rank by capped bound gain / incremental cost, then smaller cost, fewer lines,
        lower starting offset, then lexicographically smaller ordered line IDs
    if there is no ranked move or a planning cap is reached: try full fallback
    read the winning span, validate every selected slice, then credit all or none
    update r and counters, decrement limits
```

Use the distance $h-L$ for anomaly or $U-h$ for normal as the gain cap when positive. If zero or negative while enumeration has not proved the result, use uncapped gain. Strict normal equality still requires a strict improvement or a successful deployed-score check. An implementation can rank using deterministic binary64 estimates of real gains and a fixed comparison order on the pinned build. Those estimates never decide certification. Equal scores take the stated tie-breaks. A pair may win even if its members lose individually because it shares a read. A pair with excess gain can also fetch an unnecessary line. Uniform line lengths and scattered positions can make plain contribution ranking just as good.

Set explicit remaining limits on source bytes, calls, selected IDs, range buffer, planner rounds and total scored count rows. Use the [predeclared research defaults](evidencecore_benchmark_plan.md). A caller's hard budget applies to fallback too. Before a full fallback, price the guarded spans of all missing eligible lines under the same limits, including replay when the request promises replay. If affordable, collect them in source order, reconcile the rebuilt full aggregate and score, and mark `full`. If a bound appears conclusive but no proof is affordable, record `numerical_ambiguity` or `budget_exhausted` with the underlying cause. A discovered mixed-label box is `insufficient_evidence` if returned at a voluntary stop. A corrupt read stops immediately. Never route corruption through a less strict fallback. The proof uses selected eligible lines only. Investigators can still request excluded associated context through the existing explorer.

For $m$ target-associated postings, $d=85$, and $t\le m$ successful rounds, a rescan of singletons and adjacent pairs costs $O(tm)$ planner time after ordered metadata retrieval ($O(m\log m)$ if sorting is necessary). Each histogram change touches at most two columns. Cache per-column gains for one and two increments per round using the real scaler in schema order, or batch those endpoint evaluations in $O(d)$ space/time per round with a sparse diagonal layout. Recompute the two bounds in $O(d)$. Enumerating $P$ admissible rows costs $O(Pd)$ conservatively per check. With a per-request score-row budget $Q$, numerical work is $O(Qd)$ plus $O(td)$ endpoint work. Index lookups, source parsing and replay time are additional. Peak working storage is $O(m+d+B)$ with range buffer $B$ and streaming enumeration. A literal implementation can take quadratic selection time, read the entire session, and pay for extra gap bytes and replay. Enforce the round/posting caps before expensive candidate scans. Each accepted action credits at least one new ID. Otherwise terminate, abstain or use the bounded fallback.

**Small-session oracle.** For $m_e\le12$ eligible lines enumerate all $2^{m_e}$ witness subsets, including empty. Test the same decision predicate and compute the cheapest fresh guarded cover for each certified subset. Ties use fewer evidence bytes, fewer records, then line IDs. For capped ranges, a prefix dynamic program tries every last group of consecutive target spans fitting the cap, adding $\alpha\,\text{span length}+\beta$. Allow a bounded sequence of chunks for a single long mandatory span or restrict the oracle to inputs where each fits. Include the same guards, source binding and replay mode. Cache outcomes per count tuple, or precompute at most $2^{m_e}$ completion scores for this small oracle. A simple exhaustive subset/completion loop uses at most $O(3^{m_e}d+2^{m_e}m_e^2)$ time over occurrence keep/delete choices and DP. Streaming subsets and DP need $O(m_e+d+B)$ working space without a score cache. Oracle certification tests every completion for the small instance, even if the online scorer would hit its work cap. Record that gap separately from the selection cost. The oracle is a lower bound on a successful online plan's variable source acquisition cost under these assumptions. Account for constant verification overhead separately and compare like objectives.

## Integrity, compatibility and replay

**Authority.** Trust the local ingestion code, controlled immutable catalog, index, source directory and verified model runtime. A file digest in a certificate is a name for original bytes. It cannot authenticate an isolated line relative to that digest. An exclusive server ownership lock prevents two cooperating servers using the same root and does not protect against a writer with OS access. A self-hash can be recomputed by anyone.

1. Resolve the generated analysis ID via the existing store, require completed state and safe paths. Use a consistent read-only SQLite transaction and one source handle. Bind its file identity, size and recorded mtime through the operation. Compare the catalog and `source_identity` tuple, exact threshold bits, parser/normalizer, index version, original schema and bundle to the verified local authorities. Detect changes through final handle checks before success. If snapshot immutability cannot be assured, abstain.
2. Read the full, unpaginated `session_templates` and session row. Reconcile mapped counts and original template identities to a histogram over unique eligible session-associated postings, the stored eligible total, severity counts, distinct templates and unknown-event total. Verify ID/offset uniqueness, source bounds, ordered spans, block associations and eligibility flags. Reject any inconsistencies, including an eligible event linked to multiple blocks. Reconstruct the original valid `SessionAggregate` with stored eligible bounds and compare exact score/label via the verified bundle. Cost these metadata passes and lookups. This consistency check cannot detect a coordinated deletion from all trusted tables.
3. The v1 schema persists parser and normalization versions but omits the configurable `max_record_bytes`. For new analyses persist the actual value additively with the analysis, or bind it in trusted per-analysis provenance. Old analyses remain readable. For certifying an old analysis, accept a documented original setting or use a named **legacy accepted-record** mode under the trusted index: for a selected row already recorded as eligible, parse the full payload at its own byte length (bounded by the supported 1 MiB payload maximum). Original acceptance implies the old cap admitted that payload, and parsing an admitted line is cap-independent. This mode relies on the original eligibility decision and cannot audit excluded length failures. Rebuilding historical exclusions independently requires the original setting. Unknown parser semantics or an incompatible bundle yield `unsupported_input`.
4. Check IDs against the trusted postings, disallow duplicates, aliases of the same span, invalid offsets, zero/oversized lengths, and unexpected record associations. Within a coalesced buffer validate each complete slice against adjacent indexed rows and actual physical delimiters as `read_range` does, including the predecessor LF even if it requires another read. Check EOF, no embedded LF, exact length, strict decoding and raw SHA-256 including terminator. Reparse using the shared function, require precisely the target block, compare timestamp/severity, canonical template ID, component and normalization, and remap through the exact vocabulary. Rebuild $r$ from checked distinct lines and require $0\le r\le n$. Never credit malformed, no-block, multi-block, wrong-block, truncated or preview-only data. A mismatch invalidates the witness.
5. Default local mode trusts unchanged server-controlled bytes after the ingest-time whole-file hash. Size, mtime, structural checks and reparsing do not detect every same-size/same-mtime edit, such as a change of a normalized-away variable made *before* witness generation. A digest computed at generation can detect a subsequent change on replay if the original certificate is retained. Strict mode rehashes the entire **same open handle** against the trusted catalog digest before crediting any slice, with final stability checks and the same immutable-snapshot assumption. Charge the full scan on each independent verification. It still trusts the index for completeness. A trusted ingest-time per-record digest would enable cheaper checks against such mutations. Defer that additive option until measured. Merkle proofs and third-party trust are outside the MVP.
6. Replay with the expected analysis/session and policy from the caller, the trusted store, the pinned runtime and the supplied witness. Reject stale source/index/model/parser/run-profile bindings. Re-read and reparse every selected record, reconstruct both vectors and recompute the box result. Compare all asserted semantic fields and the canonical digest. A different internally valid sufficient subset is a different witness. Detect substitution against an **expected** witness ID kept by the caller or trusted catalog when that exact witness matters. Unkeyed hashes alone provide no origin authentication. Timing and I/O receipts describe a run. Replay measures its own costs.

## Certificate wire contract (proposed)

Use UTF-8 JSON, schema version 1, strict types and bounded array/string lengths. Unknown versions, duplicate keys or record IDs, NaN/Inf, negative counts, and malformed hex digests fail validation. Use lower-case SHA-256 digests, sorted keys, ASCII-escaped compact separators as in `features.schema.json_identity`. Use integers for counts and finite canonical Python `float.hex()` strings for binary endpoints, thresholds and scores. Verifier parses and re-encodes each value before hashing. Domain-separate the semantic hash by including its format/version in the hashed object. Keep the certificate and any telemetry private and store record references instead of duplicate raw log text.

| JSON path | Required representation and semantics |
| --- | --- |
| `semantic.format`, `algorithm_version`, `domain`, `numeric_profile` (inside `semantic`) | Bind witness and verification-rule versions, the independent-deletion box including the zero row, evaluation method, runtime/build/CPU fingerprint and numerical assumptions. Planner identity belongs in the execution receipt so two planners reaching the same witness can share its ID. |
| `semantic.binding` | Analysis and block IDs, source SHA-256 and length, index version, parser and normalization IDs, size-policy mode/value, schema version and ID, bundle ID, parameter digest, score kind, labels, exact threshold and inclusive decision rule. |
| `semantic.full`, `ceiling`, `verified` | Stored full score/label, eligible total, coverage warnings and required parity. Two integer arrays of exactly 85 counts in frozen schema order, with explicit zeros. |
| `semantic.records[]` | In ascending line order, store line ID, offset, raw length, SHA-256 of entire slice, original template ID and mapped feature index. Each entry identifies one proven eligible occurrence. Recompute session linkage. |
| `semantic.bounds` | Real-model outward logit endpoints with arithmetic tag. Deployed score interval, method (`enumerated`, `singleton` or `trivial`), number of completions evaluated when exhaustive. No asserted extrema from interrupted enumeration. |
| `semantic.result` | Status, `evidence_mode` (`index_only`, `partial`, `full`, or `none`), target label, trust policy, reason codes, completeness limitation. A scorable success requires exact replay. |
| `witness_id` | SHA-256 of canonical `semantic` only. For a non-certificate response use a typed result with nullable witness ID, partial diagnostic counts, and absent/unproven fields null. Never encode missing intervals as zero. |
| `execution` | Planner configuration, budgets, fallback trigger, scheduled and actual ranges, logical bytes/calls by phase, selected bytes, gap/context counts, duration, verifier outcome and timings. Outside the semantic hash. The same witness can have different executions. |

The JSON vocabulary below is expressed in CDDL. The success branch describes a verified witness. Other outcomes carry diagnostics and can omit fields whose values could not be established. The verifier enforces the cross-field checks above, including array order, ID formats, exact finite float encodings, valid mode/count combinations and the request's configured limits.

```cddl
response = success / failure
success = { witness_id: digest, semantic: witness, execution: receipt }
failure = { witness_id: null, status: failure-status, causes: [* tstr],
            ? diagnostic_counts: counts, execution: receipt }
failure-status = "insufficient_evidence" / "budget_exhausted" / "unscorable" /
                 "numerical_ambiguity" / "integrity_failure" / "unsupported_input"
witness = {
  format: "evidencecore/1", algorithm_version: "count-witness/1",
  domain: "uploaded-eligible-independent-deletions/1",
  numeric_profile: { evaluator: "canonical-single-csr/1", runtime_id: digest,
                     arithmetic: "f32-transform/f64-scorer", rounding: "nearest-even" },
  binding: { analysis_id: tstr, session_id: tstr, source_sha256: digest,
             source_bytes: uint, index_version: uint, parser_version: tstr,
             normalization_version: tstr, size_policy: "ingest-cap" / "legacy-accepted",
             max_record_bytes: uint / null, feature_schema_id: digest,
             feature_schema_version: uint, bundle_id: digest, parameter_sha256: digest,
             threshold: f64hex, rule: "score_gte", score_kind: "uncalibrated",
             classes: { normal: 0, anomaly: 1 } },
  full: { score: f64hex, label: label, eligible_count: uint, warnings: [* tstr] },
  ceiling: counts, verified: counts, records: [* record],
  bounds: { logit_method: "exact-products-outward-f64", logit: interval,
            score_method: "enumerated" / "singleton", score: interval,
            completions_evaluated: uint },
  result: { status: "certified", evidence_mode: "index_only" / "partial" / "full",
            target: label, trust: "trusted-local" / "whole-source-hash",
            scope: "observed-upload-only" }
}
record = { line: uint, offset: uint, length: uint, raw_sha256: digest,
           template_id: digest, column: 0..84 }
counts = [85*85 uint]
interval = [f64hex, f64hex]
f64hex = tstr
digest = tstr
label = "normal" / "anomalous"
receipt = { planner: tstr, limits: { * tstr => uint }, fallback_reason: tstr / null,
            selected_bytes: uint, incidental_records: uint,
            phases: [* { name: tstr, planned: [* span], actual: [* span],
                         logical_bytes: uint, read_calls: uint, elapsed_ns: uint }],
            verification: "verified" / "failed" / "incomplete" }
span = [uint, uint]
```

In a receipt a span is an offset and length. Count a failed zero-byte read as an operation. The independent verifier can return its own receipt. A failed response may additionally carry a tagged trivial score interval in diagnostics under a future minor version. The v1 success branch always carries a proved score interval. An expected witness ID authenticates *which previously retained object* is being checked only to the extent that the channel retaining the expected ID is trusted.

Use `certified` only after verification. Primary failure precedence is integrity failure, unsupported input/profile, unscorable, hard budget exhaustion, unresolved numerical ambiguity, then insufficient evidence. Return the underlying causes as well. No successful result may conceal an observed mismatch. A known-incomplete session explicitly excluded from scoring remains unscorable. An upload with a stored label and uncertain coverage can be verified only for its observed eligible records. A structured prediction without an uploaded source/index has no raw-source witness.

An independent verifier needs no planner. It reconstructs the cited records and checks the certificate's predicates, using its own budgets and trust policy. Replay ends with its own handle checks and a verification outcome. It does not recursively generate a new witness. In whole-source-hash mode even an index-only witness incurs the full hash on generation and replay. “Zero evidence bytes” describes its selected records. A budget-limited replay returns an incomplete verification outcome even if the producer asserted success. The [benchmark and delivery plan](evidencecore_benchmark_plan.md) defines acceptance for that implementation.

### Task 6.2 implementation limits

The offline v1 implementation adds hard representation limits of 16 MiB per witness, 65,536 selected record references, and 65,536 distinct reconciled template or severity keys. The selected-record cap is the smaller of the representation limit and the upload's physical line count. Very large sessions can therefore exhaust the representation budget even if the original I/O formula would permit full retrieval. The verifier treats the receipt as producer telemetry and measures its own execution. The benchmark gates and deployed-score proof domain remain as specified. See the [offline implementation guide](../evidencecore.md).
