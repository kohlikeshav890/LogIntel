# Task 3.2 · Advanced validation experiments

The primary chronological benchmark and secondary stratified benchmark reuse the approved HDFS v1 feature artifacts. Both protocols draw from the same population, and partitions across protocols may overlap. The stratified results provide a separate benchmark within HDFS v1. All fitting, class weighting, and learned preprocessing are confined to the selected training partition. Thresholds and comparisons use its own validation set. All metrics in this guide are from training or validation. Task 3.3A froze the detectors and references in the [final evaluation plan](final_evaluation_plan.md). See the separate [Task 3.3B test report](final_evaluation.md).

The approved memberships share 10,332 blocks between the two validation sets. Another 30,396 chronological validation blocks belong to stratified training. These overlaps rule out treating the stratified benchmark as external validation or using it to revise decisions for the primary protocol.

## Fixed CPU candidate matrix

| Candidate | Feature sets | Fit and score policy |
| --- | --- | --- |
| Dummy and statistical rarity | A | Reuse the verified Task 3.1 artifacts. |
| Unweighted and balanced Logistic Regression | A, B, C | Reuse Set A. Fit both variants on Sets B and C using the original training-only sparse scaler and initialization. |
| Isolation Forest | A, B, C | Pass only normal training rows to the estimator. Negate `score_samples` so that larger scores indicate more anomalous sessions. |
| Random Forest | A, B, C | Fit on all training rows. Bootstrap class weighting uses each tree's own resampled training labels. Score the probability column for class 1. |
| XGBoost | A, B, C | Fit on all training rows. Derive `scale_pos_weight = train_normal / train_anomaly`. Score the probability column for class 1. |

Isolation Forest uses `n_estimators=100`, `max_samples=256`, `max_features=1.0`, `contamination="auto"`, `bootstrap=False`, `random_state=42`, and `n_jobs=2`. Each tree samples 256 from the normal fit input on the full benchmark. The anomaly score is a ranking score. The default operating point translates the estimator's strict rule to the first representable score above its negated offset, preserving the shared inclusive comparison. The model uses unscaled sparse features.

Random Forest uses `n_estimators=100`, `max_depth=16`, `min_samples_split=2`, `min_samples_leaf=1`, `max_features="sqrt"`, `class_weight="balanced_subsample"`, `bootstrap=True`, `random_state=42`, and `n_jobs=2` for tree construction. It uses unscaled sparse features. Score aggregation uses one worker to keep floating-point summation order and exact threshold decisions reproducible across reloads.

XGBoost uses `objective="binary:logistic"`, `tree_method="hist"`, `device="cpu"`, `n_estimators=150`, `max_depth=4`, `learning_rate=0.1`, `min_child_weight=1`, `subsample=0.8`, `colsample_bytree=0.8`, `reg_alpha=0`, `reg_lambda=1`, `random_state=42`, and `n_jobs=2`. Training uses a fixed tree count and no validation-driven stopping or tuning. Its own training-time subsampling is controlled by the declared `subsample` setting. Logistic Regression uses the [same parameters and sparse scaler as Task 3.1](training.md).

### XGBoost numeric zeros

An absent CSR value is a genuine zero in LogIntel. The XGBoost tree booster interprets absent sparse entries as missing. The adapter therefore materializes one ordered matrix at the estimator boundary as C-contiguous dense float32. The missing-value convention is NaN, and the feature loader and estimator interface reject nonfinite input. Scoring reuses the same conversion in batches of at most 32,768 rows. Per-candidate reports record the full training adapter's allocation and each scoring phase's largest dense batch. The persisted feature files stay sparse. [XGBoost documentation on sparse and dense inputs](https://xgboost.readthedocs.io/en/release_3.1.0/faq.html)

## Evaluation and comparable artifacts

The shared threshold procedure maximizes validation anomaly F1, then precision, then the threshold. AP is the primary ranking metric. The comparison computes AP and ROC-AUC from the original scores and the other metrics from the selected threshold. It also includes the defined default decisions. Classifiers use the shared inclusive probability threshold 0.5 for their reference decision. Classifier probabilities have unverified calibration.

Candidate artifacts bind protocol, split membership, feature identity, ordered schema, exact estimator parameters, fit population, and score semantics to the execution. Isolation Forest and Random Forest use trusted local Joblib serialization. XGBoost uses native UBJSON with companion schema and run metadata, including the training-derived weight. Candidates are staged and checked for exact validation score and decision parity before publication.

The suite verifies the original artifacts, holds one protocol and feature configuration's matrices at a time, and fits candidates sequentially. Numerical BLAS pools are limited to one thread. Tree estimators have a two-worker setting for fit, and the run records observed OpenMP limits. Fit times include estimator-boundary conversions. Scoring throughput refers to whole-validation offline scoring.

Comparison verifies the Task 3.1 and Task 3.2 candidate checksums, schema bindings, validation row IDs and targets, threshold selection, and reconstructed validation metrics. Pre-vocabulary pattern flags are checked against the split's training-pattern index in validation row order and used exclusively for subgroup reporting. Subgroups use the original full-validation threshold. With a single class, AP, ROC-AUC, and balanced accuracy are unavailable. Empty subgroups have no defined performance metrics.

## Reproduce and inspect

```powershell
$python = '.\.venv\Scripts\python.exe'
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
$experiments = Join-Path $data 'HDFS_v1\experiments'
$comparison = Join-Path $data 'HDFS_v1\comparisons\task-3.2-reproduction'
& $python -m pip install -e '.[dev,advanced]'
& $python -m pip check
& $python -m logintel.training.train_cli --help
& $python -m logintel.training.train_cli --data-dir $data --protocol both --suite task3.2
& $python -m logintel.training.train_cli --data-dir $data --output $experiments --compare $comparison
& $python -m logintel.training.train_cli --inspect (Join-Path $experiments 'chronological_v1\feature_set_b\xgboost')
```

Repeat the suite command to resume. An existing candidate is skipped following checksum, schema, provenance, and configuration verification. To rerun an individual fit, use `--protocol chronological --configuration B --model xgboost --output <fresh-external-root>`. To reproduce all 26 in a fresh location, supply a fresh `--output` to the suite and then use that output for comparison with `--baseline-root $experiments`. Comparison writes `task_3_2_comparison.json` and `task_3_2_comparison.md` and returns nonzero if an expected row is failed or incomplete. Pass a captured suite JSON using `--run-report` to include measured execution details and recorded failure reasons in the comparison.

## Measured validation results

All 26 new experiments completed, with eight verified Task 3.1 results reused in the comparison. The chronological training and validation partitions contain 272,902 and 51,065 sessions, with 10,272 and 1,222 anomalies. The corresponding stratified partitions contain 345,037 and 115,013 sessions, with 10,103 and 3,368 anomalies.

Each cell shows AP / F1 at the validation-selected threshold. The dummy uses its fixed all-normal decision. The complete external comparison includes operating-point metrics, ROC-AUC, confusion matrices, defaults, all subgroup scores, and per-candidate resource measurements.

### Chronological

| Candidate | Set A | Set B | Set C |
| --- | ---: | ---: | ---: |
| Dummy | 0.023930 / 0.000000 | — | — |
| Rarity | 0.830727 / 0.907538 | — | — |
| Logistic unweighted | 0.999054 / 0.999181 | 0.999054 / 0.999181 | 0.999054 / 0.999181 |
| Logistic balanced | 1.000000 / 1.000000 | 0.999851 / 0.999591 | 0.999851 / 0.999591 |
| Isolation Forest | 0.076262 / 0.163688 | 0.454648 / 0.639241 | 0.082280 / 0.175915 |
| Random Forest | 0.999853 / 0.999181 | 0.999860 / 0.999591 | 0.999861 / 0.999591 |
| XGBoost | 0.999700 / 0.998772 | 0.999209 / 0.994290 | 0.998774 / 0.994290 |

### Stratified

| Candidate | Set A | Set B | Set C |
| --- | ---: | ---: | ---: |
| Dummy | 0.029284 / 0.000000 | — | — |
| Rarity | 0.995613 / 0.987270 | — | — |
| Logistic unweighted | 0.997476 / 0.996138 | 0.997570 / 0.995247 | 0.997295 / 0.995541 |
| Logistic balanced | 0.989756 / 0.989105 | 0.986716 / 0.988232 | 0.988188 / 0.988540 |
| Isolation Forest | 0.065329 / 0.110327 | 0.119528 / 0.230130 | 0.120684 / 0.226242 |
| Random Forest | 0.999679 / 0.998813 | 0.999926 / 0.998663 | 0.999910 / 0.999110 |
| XGBoost | 0.999904 / 0.996595 | 0.999897 / 0.997628 | 0.999916 / 0.998220 |

### Feature ablation

Changes are signed absolute differences in AP / F1, in metric units.

| Candidate | Chronological B − A | Chronological C − B | Stratified B − A | Stratified C − B |
| --- | ---: | ---: | ---: | ---: |
| Logistic unweighted | +0.000000 / +0.000000 | +0.000000 / +0.000000 | +0.000093 / -0.000891 | -0.000274 / +0.000294 |
| Logistic balanced | -0.000149 / -0.000409 | +0.000000 / +0.000000 | -0.003040 / -0.000873 | +0.001472 / +0.000308 |
| Isolation Forest | +0.378386 / +0.475553 | -0.372369 / -0.463326 | +0.054199 / +0.119803 | +0.001157 / -0.003888 |
| Random Forest | +0.000007 / +0.000410 | +0.000001 / +0.000000 | +0.000247 / -0.000150 | -0.000016 / +0.000446 |
| XGBoost | -0.000491 / -0.004482 | -0.000435 / +0.000000 | -0.000008 / +0.001033 | +0.000020 / +0.000591 |

The largest primary ablation was Isolation Forest. Set B increased AP by 0.378386 and F1 by 0.475553 over Set A. Removing duration in Set C reduced those metrics by 0.372369 and 0.463326. The supervised models showed smaller primary feature-set changes. On the secondary benchmark, the normal-only rarity baseline reached AP 0.995613, above balanced Logistic Regression on each feature set. The secondary metric differences describe that protocol only.

| Class-weight change | Set A ΔAP / ΔF1 | Set B ΔAP / ΔF1 | Set C ΔAP / ΔF1 |
| --- | ---: | ---: | ---: |
| Chronological, balanced minus unweighted | +0.000946 / +0.000819 | +0.000798 / +0.000410 | +0.000798 / +0.000410 |
| Stratified, balanced minus unweighted | -0.007720 / -0.007033 | -0.010854 / -0.007015 | -0.009108 / -0.007001 |

### Pattern recurrence and score separation

| Protocol | Seen rows | Seen anomalies | Unseen rows | Unseen anomalies |
| --- | ---: | ---: | ---: | ---: |
| Chronological | 50,803 | 1,209 | 262 | 13 |
| Stratified | 114,944 | 3,312 | 69 | 56 |

| Protocol | Candidate and set | Seen AP / F1 | Unseen AP / F1 |
| --- | --- | ---: | ---: |
| Chronological | Logistic balanced A | 1.000000 / 1.000000 | 1.000000 / 1.000000 |
| Chronological | Isolation Forest B | 0.460658 / 0.643237 | 0.114135 / 0.222222 |
| Chronological | Random Forest C | 1.000000 / 1.000000 | 0.926894 / 0.960000 |
| Stratified | Rarity A | 0.999521 / 0.989011 | 0.811594 / 0.896000 |
| Stratified | Random Forest B | 0.999937 / 0.998943 | 0.999092 / 0.981818 |
| Stratified | XGBoost C | 0.999925 / 0.998643 | 0.998120 / 0.972477 |

The full reports cover both subgroups for every candidate. Anomaly prevalence on the unseen stratified subset is 0.811594, which is also the no-skill AP reference for that subset. The high prevalence and small support constrain comparisons across subgroups.

The chronological Set A balanced Logistic Regression had maximum normal validation score 0.997677366435 and minimum anomaly score 0.997857664637. The margin was 0.000180298202. The exact scores and per-class minima, medians, and maxima are recorded in the JSON.

### Execution and storage

The 26-fit suite took 546.033 s, including source verification and candidate publication, with a 561,020,928-byte peak process working set (535.0 MiB). The 26 new candidate directories occupy 79,643,167 bytes, of which 6,000,339 bytes are model state. Including Task 3.1, all 34 candidates occupy 102,304,459 bytes. Fit and scoring timings are laptop wall-clock measurements.

| New candidate family | Fit range (s) | Train score range (s) | Validation score range (s) | Validation rows/s |
| --- | ---: | ---: | ---: | ---: |
| Logistic unweighted | 4.352–12.699 | 0.157–0.211 | 0.027–0.071 | 1,110,836–1,921,658 |
| Logistic balanced | 8.512–11.231 | 0.148–0.209 | 0.024–0.068 | 1,679,387–2,108,529 |
| Isolation Forest | 1.434–2.572 | 2.272–3.540 | 0.255–1.070 | 107,476–200,519 |
| Random Forest | 20.924–37.572 | 2.143–3.425 | 0.337–1.111 | 103,519–156,330 |
| XGBoost | 4.309–12.408 | 0.653–1.313 | 0.104–0.453 | 253,764–492,591 |

On Windows 11 the reused environment ran Python 3.12.14, NumPy 2.2.6, SciPy 1.15.3, scikit-learn 1.7.2, Joblib 1.5.2, threadpoolctl 3.6.0, and XGBoost 3.1.3. The two observed OpenBLAS pools used one thread. The tree loop set the observed OpenMP pool to two threads.

Isolation Forest fitted 262,630 chronological normal rows and 334,934 stratified normal rows, drawing 256 per tree in every run. XGBoost used training-only positive weights of 25.5675623053 and 33.1519350688 respectively. Its measured fit conversion used 92,786,680–153,196,428 bytes. Its largest scoring batch used 14,548,992 bytes on stratified Set B.

The saved run inventory verified 120 original files before and after training, including the archive, raw data, labels, session store, approved memberships, features, and the eight Task 3.1 candidate directories. The comparison reports live under the external `HDFS_v1/comparisons/task-3.2` directory.

## Interpretation limits

The chronological Set A balanced Logistic Regression validation result from Task 3.1 is benchmark-specific. Its within-validation score separation is descriptive. The approved benchmark uses completed block sessions, and repeated behaviour is common even with disjoint block IDs. Rare unseen subgroups provide limited support for claims about novel patterns. Task 3.2R independently reproduced the results and required fixes to strict holdout access, threshold precision, and candidate checks. Earlier Markdown thresholds were rounded for display. Use original candidate JSON or the [frozen plan](final_evaluation_plan.md) for decisions.
