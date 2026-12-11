# Offline baseline training

Task 3.1 compares four Set A candidates on the complete approved training and validation partitions for each evaluation protocol. Chronological evaluation is primary. Stratified evaluation is a separate secondary benchmark. The comparison tables report validation performance. Training diagnostics are recorded in each candidate report. Task 3.3A froze the validation-selected detectors and references in the [final evaluation plan](final_evaluation_plan.md). The authorized [final test reports](final_evaluation.md) are separate artifacts.

## Verification and fitting

The training loader reuses the existing session eligibility, source checksum, and split-verification paths. It verifies the database and current raw files once per invocation, reconstructs each approved split in disposable SQLite, and verifies its stable identity and membership CSV hash. It checks the ordered, training-observed vocabulary and schema against the selected configuration. The feature report, manifest identity, split references, and all declared feature file hashes must agree.

Only train and validation have numerical arrays loaded. Their float32 CSR structure, dimensions, canonical ordering, finite stored values, and content hashes are checked. Targets are binary uint8. Each block ID and target is checked in canonical order against the verified membership and SQLite label. Test-linked files undergo a byte-level checksum check. Neither test features nor test labels enter the model or evaluation interfaces. The split verifier still recomputes the existing split's integrity statistics, including holdout coverage.

Candidates run sequentially and reuse sparse matrices within the protocol. The vocabularies, scalers, class weighting, and model fits use training rows. Block IDs, targets, and recurrence flags stay outside the predictors. Training metrics are in-sample diagnostics and use the decision rule chosen on validation. No resampling is performed.

## Candidates

| Identifier | Fit and score |
| --- | --- |
| `dummy_normal` | No learned parameters. Its default always predicts Normal. Constant score 0 provides a ranking reference. |
| `statistical_rarity` | Fit exact Set A pattern frequencies on normal training sessions. Higher score indicates a less frequent normal training pattern. |
| `logistic_unweighted` | Fit sparse scaling and a regularized classifier on all training rows with `class_weight=None`. |
| `logistic_balanced` | Use the same pipeline with `class_weight="balanced"`. Each class weight is `N / (2 * n_class)` using training labels. |

For rarity, let (N) be the count of normal training sessions and (c(x)) the count with exactly the same sparse event-count vector as (x), including the unknown count. The score is `-log((c(x) + 1) / (N + 1))`. Unseen patterns have `c(x) = 0` and receive the maximum score. Canonical CSR row keys use the full little-endian uint64 column indices and count bytes. Each pair of arrays has equal length determined by the key length. The dictionary compares full keys for equality and serializes the fitted entries in key order. This is a rarity heuristic. Its scores have no probability calibration or interpretation as a normalized distribution over patterns.

The split recurrence diagnostic represents exact pre-vocabulary template/count maps among **all** training sessions. The rarity model compares fitted **Set A** vectors among **normal** training sessions. At validation time multiple previously unseen template IDs can contribute to the same unknown-count column.

Both Logistic Regression candidates use `StandardScaler(copy=True, with_mean=False, with_std=True)`, preserving CSR input, followed by `LogisticRegression(penalty="l2", solver="liblinear", C=1.0, max_iter=1000, random_state=42, tol=1e-4, fit_intercept=True, intercept_scaling=1, dual=False, warm_start=False, n_jobs=None, verbose=0)` with the class-weight setting above. The exact scikit-learn 1.7.2 parameter record also contains the library defaults `l1_ratio=None` and `multi_class="deprecated"`. The scorer finds the probability column by class label `1`. Calibration has not been established. A convergence warning fails the candidate before publication.

All estimators implement `fit(X_train, y_train)`, `score_anomaly(X)`, and `predict(X, threshold)`. Scores are finite and one-dimensional, with higher meaning more anomalous. The report distinguishes a decision score, statistical rarity, and classifier probability. Thresholds and score magnitudes belong to each candidate's own score space.

## Metrics and thresholds

Anomaly `1` is the positive class. **Average Precision (AP)** is the primary ranking metric. AP weights precision at distinct score cutoffs by the corresponding increase in recall. Trapezoidal PR-AUC integrates the interpolated precision-recall curve and is a separate metric. Anomaly prevalence is the no-skill AP reference. ROC-AUC is also recorded. Precision, recall, F1, false-positive rate, specificity, balanced accuracy, accuracy, and TP, TN, FP, FN come from the decision rule. Zero-denominator precision and F1 are 0. Recall is unavailable without anomalies. Specificity and false-positive rate are unavailable without normals. AP, ROC-AUC, and balanced accuracy are unavailable when either class is absent. Unavailable values are JSON `null`.

An inclusive decision predicts Anomaly when `score >= threshold`. The selection routine sorts validation scores in descending order in `O(N log N)` and computes cumulative counts once. Each group of equal scores enters together. The policy maximizes validation anomaly F1, then precision, then the threshold. Exact integer cross-products resolve F1 and precision ties. The minimum score admits all rows, and JSON `null` represents the separate all-normal decision, above every finite threshold. The dummy always uses that decision. Logistic Regression also reports the default decision at 0.5. Threshold choice leaves AP and ROC-AUC unchanged.

## Candidate records and resource use

The default external directory is `HDFS_v1/experiments/<protocol-version>/feature_set_<a|b|c>/<model-id>/`. Each published directory contains:

- `experiment.json` records the versioned configuration, exact preprocessing and model parameters, source and feature identities, training and validation metrics, thresholds, dependency versions, fit and scoring timings, and companion-file hashes.
- `feature_schema.json` records the exact ordered inputs. `model.joblib` holds the fitted estimator, including the statistical frequency table or the Logistic Regression scaler and coefficients.
- `validation_scores.npy`, `validation_targets.npy`, and `validation_rows.txt` store aligned scores, targets and block IDs in validation order. NumPy persistence disables pickle.

Canonical JSON hashes identify the deterministic configuration and the feature-bound experiment. An execution UUID, timings, and runtime identify the individual run. The CLI refuses an existing destination. Each candidate is staged, reopened, checked for exact validation score and prediction parity, verified by checksum, then published as a directory. A failed fit or write leaves no published candidate for that fit. Use Joblib deserialization only for trusted, locally generated objects. Checksums verify bytes against the recorded hashes. These local artifacts capture candidates for research evaluation. Serving bundles have a separate future gate.

The run caps supported native numerical thread pools at one thread and records their observed limits. Windows peak process working set is measured by `GetProcessMemoryInfo` and includes source verification. Validation throughput divides partition rows by the time to score the whole batch. It measures offline scoring and excludes per-request serving overhead.

## Set A results · 10 December 2026

The runs used Windows 11 on the Intel Core i5-12450HX laptop with 12 GB RAM. Runtime versions were Python 3.12.14, NumPy 2.2.6, SciPy 1.15.3, scikit-learn 1.7.2, Joblib 1.5.2, and threadpoolctl 3.6.0.

| Protocol | Train rows | Train anomalies | Validation rows | Validation anomalies | No-skill AP |
| --- | ---: | ---: | ---: | ---: | ---: |
| `chronological_v1` | 272,902 | 10,272 | 51,065 | 1,222 | 0.023930 |
| `stratified_v1` | 345,037 | 10,103 | 115,013 | 3,368 | 0.029284 |

Thresholds are rounded for display. Candidate reports preserve full precision. Confusion counts use TP, TN, FP, FN order.

| Protocol | Candidate | Threshold | AP | ROC-AUC | F1 | Precision | Recall | FPR | Accuracy | TP / TN / FP / FN |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `chronological_v1` | `dummy_normal` | All normal | 0.023930 | 0.500000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.976070 | 0 / 49,843 / 0 / 1,222 |
| `chronological_v1` | `statistical_rarity` | 12.478505284 | 0.830727 | 0.997502 | 0.907538 | 0.830727 | 1.000000 | 0.004996 | 0.995124 | 1,222 / 49,594 / 249 / 0 |
| `chronological_v1` | `logistic_unweighted` | 0.945779101 | 0.999054 | 0.999177 | 0.999181 | 1.000000 | 0.998363 | 0.000000 | 0.999961 | 1,220 / 49,843 / 0 / 2 |
| `chronological_v1` | `logistic_balanced` | 0.997857665 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 1.000000 | 0.000000 | 1.000000 | 1,222 / 49,843 / 0 / 0 |
| `stratified_v1` | `dummy_normal` | All normal | 0.029284 | 0.500000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.970716 | 0 / 111,645 / 0 / 3,368 |
| `stratified_v1` | `statistical_rarity` | 12.721691762 | 0.995613 | 0.999928 | 0.987270 | 0.996071 | 0.978622 | 0.000116 | 0.999261 | 3,296 / 111,632 / 13 / 72 |
| `stratified_v1` | `logistic_unweighted` | 0.761112315 | 0.997476 | 0.999492 | 0.996138 | 0.996730 | 0.995546 | 0.000099 | 0.999774 | 3,353 / 111,634 / 11 / 15 |
| `stratified_v1` | `logistic_balanced` | 0.971088676 | 0.989756 | 0.999889 | 0.989105 | 0.981016 | 0.997328 | 0.000582 | 0.999357 | 3,359 / 111,580 / 65 / 9 |

### Logistic Regression at the default threshold

The rows below use 0.5. AP and ROC-AUC are shared with the tuned results above.

| Protocol | Candidate | F1 | Precision | Recall | FPR | Accuracy | TP / TN / FP / FN |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `chronological_v1` | `logistic_unweighted` | 0.906726 | 0.830497 | 0.998363 | 0.004996 | 0.995085 | 1,220 / 49,594 / 249 / 2 |
| `chronological_v1` | `logistic_balanced` | 0.900184 | 0.818486 | 1.000000 | 0.005437 | 0.994693 | 1,222 / 49,572 / 271 / 0 |
| `stratified_v1` | `logistic_unweighted` | 0.987789 | 0.979003 | 0.996734 | 0.000645 | 0.999278 | 3,357 / 111,573 / 72 / 11 |
| `stratified_v1` | `logistic_balanced` | 0.979924 | 0.960639 | 1.000000 | 0.001236 | 0.998800 | 3,368 / 111,507 / 138 / 0 |

### Fit, runtime, and storage

| Protocol | Candidate | Anomalies used to fit | Fit status | Fit (s) | Train score (s) | Validation score (s) | Validation rows/s | Candidate bytes |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `chronological_v1` | `dummy_normal` | 0 | no learned parameters | 0.002340 | 0.003001 | 0.000251 | 203,122,519 | 1,756,936 |
| `chronological_v1` | `statistical_rarity` | 0 | fitted | 0.673055 | 0.716804 | 0.096056 | 531,618 | 1,759,426 |
| `chronological_v1` | `logistic_unweighted` | 10,272 | converged in 16 iterations | 2.395063 | 0.068096 | 0.022472 | 2,272,414 | 1,760,337 |
| `chronological_v1` | `logistic_balanced` | 10,272 | converged in 31 iterations | 8.670003 | 0.152841 | 0.023293 | 2,192,261 | 1,760,324 |
| `stratified_v1` | `dummy_normal` | 0 | no learned parameters | 0.003244 | 0.004258 | 0.000746 | 154,234,946 | 3,903,598 |
| `stratified_v1` | `statistical_rarity` | 0 | fitted | 1.493401 | 1.480727 | 0.482324 | 238,456 | 3,906,122 |
| `stratified_v1` | `logistic_unweighted` | 10,103 | converged in 42 iterations | 10.500157 | 0.170040 | 0.065142 | 1,765,582 | 3,907,247 |
| `stratified_v1` | `logistic_balanced` | 10,103 | converged in 50 iterations | 15.483707 | 0.160343 | 0.053332 | 2,156,536 | 3,907,302 |

The training command took 205.873 s through verified publication. Peak process working set was 366,555,136 bytes (349.6 MiB). The eight candidate directories total 22,661,292 bytes (21.61 MiB), excluding the separate run summary. Both OpenBLAS pools and the OpenMP pool reported one thread. All four Logistic Regression fits converged.

| Protocol | Normal fit rows | Distinct normal patterns | Validation seen | Validation unseen | Seen share |
| --- | ---: | ---: | ---: | ---: | ---: |
| `chronological_v1` | 262,630 | 197 | 49,594 | 1,471 | 97.1194% |
| `stratified_v1` | 334,934 | 194 | 111,704 | 3,309 | 97.1229% |

Balanced class weights for Normal and Anomaly were `0.519556` and `13.283781` for chronological, and `0.515082` and `17.075968` for stratified. The unweighted model used 1.0 for each class.

The external `HDFS_v1/experiments/task_3_1_run.json` records the eight experiment IDs and the before-and-after SHA-256 check over 56 original files. Full reports include exact metrics, fitted parameters, and split and feature identities. AP and thresholds are reported independently for the [approved splits](splitting.md) and [verified Set A artifacts](feature_engineering.md).

## Reproduce and inspect

```powershell
$python = '.\.venv\Scripts\python.exe'
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
$hdfs = Join-Path $data 'HDFS_v1'
& $python -m pip install -e '.[dev,training]'
& $python -m logintel.training.train_cli --help
& $python -m logintel.training.train_cli --data-dir $data --protocol both --configuration A --model all
$candidate = Join-Path $hdfs 'experiments\chronological_v1\feature_set_a\logistic_unweighted'
& $python -m logintel.training.train_cli --inspect $candidate
& $python -m pytest
& $python -m ruff check .
& $python -m pip check
git diff --check
```

Use a fresh external `--output` directory to reproduce a completed run. `--protocol` also accepts either protocol on its own. Dummy and rarity comparisons use Set A. `--inspect` accepts repeatable candidate directories and verifies files without loading Python objects. See the [Task 3.2 extensions](model_experiments.md) for Sets B and C and additional candidate families.

Recalculate the validation confusion matrix, AP, and ROC-AUC directly from a candidate's saved arrays and threshold.

```powershell
@'
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.metrics import confusion_matrix, precision_recall_curve, roc_auc_score

candidate = Path(sys.argv[1])
report = json.loads((candidate / "experiment.json").read_text(encoding="utf-8"))
y = np.load(candidate / "validation_targets.npy", allow_pickle=False)
scores = np.load(candidate / "validation_scores.npy", allow_pickle=False)
threshold = report["decision_threshold"]
predicted = np.zeros_like(y) if threshold is None else scores >= threshold
precision, recall, _ = precision_recall_curve(y, scores)
print(confusion_matrix(y, predicted, labels=[0, 1]))
print("AP", np.sum(-np.diff(recall) * precision[:-1]), "ROC-AUC", roc_auc_score(y, scores))
'@ | & $python - $candidate
```

## Limitations

The benchmark uses complete block-session histories. Early warning requires a separate prefix-based evaluation. High behavioural-pattern recurrence, even with disjoint block IDs, limits claims about novel behaviour or transfer to other workloads. The unknown-count column has no training variation. Thresholds can benefit from tuning on validation and therefore need independent evaluation after future choices are frozen. The [Task 3.2 comparison](model_experiments.md) extends these baseline results.
