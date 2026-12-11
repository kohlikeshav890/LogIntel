# Task 3.3A · Frozen final evaluation plan

Task 3.2R returned **pass with required fixes** for audited commit `634f534c96f8b148f4ba6f765fb0a575896f7c42`. The accepted run inventories cover 34 original candidates. The audit found no confirmed fitted-data leakage or corrupt candidate. Task 3.3A froze a validation-selected detector and three fixed references per protocol. The separately authorized [Task 3.3B evaluation](final_evaluation.md) used the original plan and candidate artifacts.

| Item | Frozen value |
| --- | --- |
| Plan schema | 1 |
| Plan ID | `6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a` |
| External directory | `<data-root>/HDFS_v1/evaluations/task-3.3a/` |
| Implementation | Audited Git HEAD with uncommitted Task 3.3A changes. The plan records a digest of Python sources and dependency configuration. |
| Session database SHA-256 | `951b191d83861c256690527b9e80dd9db5991579af90ab4c229817e438db58cd` |

## Holdout-isolated selection

The older training and comparison entry points can recertify the source through SQLite. Their full-store checks historically processed test-derived aggregates, labels, and pattern diagnostics. The final-plan command has a separate read-only verification path. It opens no SQLite connection. It parses approved membership IDs, verifies pinned metadata, streams file hashes, and decodes numerical inputs only for validation. It reconciles validation row IDs against membership and verifies saved targets and scores against audited sidecars. It loads validation matrices only to check score and decision parity for the frozen comparisons.

The checked-in SHA-256 values pin the two trusted local run ledgers. These ledgers bind candidate report bytes and the checksums for approved feature and split metadata. Each verified candidate must also match the full declared model and preprocessing configuration, the expected source database and split, its feature artifact, and the exact feature schema. The plan records each configuration, experiment, execution, report, and model identity and uses data-root-relative paths. Hashes establish byte continuity with the previously recertified artifacts. Semantic correctness depends on that prior recertification and the validation checks here.

## Prospective selection and decisions

Rank independently by validation Average Precision in each protocol. Consecutive values in descending AP order within eight binary64 epsilons of each other (absolute difference at most `1.7763568394002505e-15`) form a near-tie group. Within such a group, recompute AP as an exact rational sum of precision times recall increments, grouping equal scores. For equal exact AP, prefer fewer feature columns, then the lexicographically earlier model ID, then the earlier feature configuration. This tie rule was adopted before final test scoring. Chronological balanced Logistic Regression B and C both have exact AP `1824175/1824446`. C ranks ahead of B with 90 columns versus 91.

The decision `score >= threshold` uses the original binary64 threshold read from each verified candidate JSON. New comparison Markdown uses round-trip representations for selected and default thresholds. Earlier Markdown snapshots have display-only nine-decimal thresholds. The dummy uses an explicit `always_normal` policy. The original fitted artifacts stay fixed. Where a detector also serves as a reference, its experiment is evaluated once.

| Protocol | Role | Candidate | Frozen decision |
| --- | --- | --- | --- |
| Chronological · primary | Principal detector | Balanced Logistic Regression A | `score >= 0.9978576646369541` |
| Chronological · primary | Reference | Always-normal dummy A | Always normal |
| Chronological · primary | Reference | Statistical rarity A | `score >= 12.478505284150014` |
| Chronological · primary | Reference | Unweighted Logistic Regression A | `score >= 0.9457791009773131` |
| Stratified · secondary | Principal detector | Random Forest B | `score >= 0.6899574860014994` |
| Stratified · secondary | Reference | Always-normal dummy A | Always normal |
| Stratified · secondary | Reference | Statistical rarity A | `score >= 12.72169176213023` |
| Stratified · secondary | Reference | Unweighted Logistic Regression A | `score >= 0.761112315418393` |

The planned test report will use AP, ROC-AUC, accuracy, precision, recall, F1, FPR, specificity, balanced accuracy, TP, TN, FP, FN, and population and class support. Seen and unseen subgroups use the existing pre-vocabulary training-pattern flags and original operating points. Undefined subgroup metrics remain unavailable. The plan freezes these comparisons and leaves the other candidates as validation-only results.

## Interpretation and serving gates

- Both protocols share the HDFS v1 population. **69,135** chronological test blocks occur in stratified training, and **22,944** occur in stratified validation. Within-protocol separation does not establish global holdout independence.
- Chronological assignment excluded **136,076** sessions. High behavioural-pattern recurrence limits novelty claims. Perfect chronological validation performance is benchmark-specific. The saved balanced Logistic Regression A threshold equals the minimum anomaly score. Increasing it by one binary64 step loses one validation anomaly.
- The publisher describes handcrafted rules for labelling benchmark logs. The published details are insufficient to rule out circularity between those rules and logged behaviour. [LogHub HDFS v1 dataset documentation](https://github.com/logpai/loghub/blob/master/HDFS/README.md#hdfs_v1)
- Scores remain uncalibrated. The benchmark evaluates complete observed sessions. Early warning requires a prefix-based evaluation.
- Public inference must use the bound feature schema and the shared session transformer, with count and range validation before the numerical estimator interface. Keep the deferred mixed-offset timestamp canonicalization and multi-block evidence and temporal-bound requirements.

## Reproduce or inspect

```powershell
$python = '.\.venv\Scripts\python.exe'
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
$expected = '6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a'
& $python -m logintel.training.final_plan --data-dir $data --inspect (Join-Path $data 'HDFS_v1\evaluations\task-3.3a') --expected-id $expected
& $python -m logintel.training.final_plan --data-dir $data --output (Join-Path $data 'HDFS_v1\evaluations\task-3.3a-reproduction')
```

Generation writes JSON and Markdown in a staged directory and refuses an existing destination. Inspection verifies the published plan ID, canonical content, Markdown, and decision parity against the pinned ledgers and validation artifacts. A new implementation revision or environment can change the ID of a newly generated plan.
