# Task 3.3B · Final held-out evaluation

The only authorized benchmark comparisons are the eight entries frozen in plan `6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a`. Chronological is primary. The stratified benchmark is secondary. Within each protocol, model selection and threshold tuning used validation. Test evaluation uses the original fitted model and inclusive, full-precision decision threshold. The dummy uses an explicit always-normal policy.

## Verification and reproducibility

The evaluator requires explicit authorization and the pinned plan ID. The pre-test gate confirms ancestry of committed Task 3.3A checkpoint `f3f9ddf2e51826422939863a1473eaf5bb94c5f9`, checks the 34-candidate inventory and split and schema identities, and verifies saved validation decisions for the eight frozen comparisons. Inspection uses the existing holdout-isolated path in the order recorded by the plan. Model selection remains frozen during inspection.

The test loader opens the checked session database read-only and queries source labels by approved test block ID. It verifies the exact sorted unique membership, CSR dimensions and contents, binary targets, and pinned row-aligned pre-vocabulary recurrence flags. The flags inherit their meaning from prior recertification. Their hashes bind the same flags to the approved ordered rows, and their counts reconcile with the split manifest. One test population's target, row, and pattern sidecars serve all its candidates. Each candidate stores full-precision score and decision arrays, with pickle disabled.

The final evaluation JSON contains validation and test metrics, actual class support and prevalence, descriptive test-minus-validation changes, and seen and unseen subgroup metrics at the original operating points. Average Precision is the recall-step average of precision. Trapezoidal PR-AUC is a separate measure. Test anomaly prevalence is the no-skill AP reference. Undefined subgroup metrics remain unavailable under the existing metric policy.

```powershell
$python = '.\.venv\Scripts\python.exe'
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
$id = '6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a'
$evaluation = Join-Path $data 'HDFS_v1\evaluations\task-3.3b'
& $python -m logintel.training.final_evaluate --expected-plan-id $id --inspect $evaluation
# Explicitly authorized reproduction uses a fresh external destination
& $python -m logintel.training.final_evaluate --data-dir $data --expected-plan-id $id --authorize-final-test --output (Join-Path $data 'HDFS_v1\evaluations\task-3.3b-reproduction')
```

The evaluator stages output and reopens it before publication. Content identity covers the plan and all result files. Run timings, revision of the executing sources, and timestamps are recorded separately.

## Measured results · 11 December 2026

Evaluation ID `91003d8a80edac22753043001c1f9927b538446ddf56654c23216a5bd414647a`. The eight candidates published in 29.940 s through validation of the staged results. The directory contains 14,387,549 bytes.

### chronological_v1

115,018 sessions, 113,338 normal and 1,680 anomalous. No-skill AP 0.014606. Confusion counts use TP / TN / FP / FN.

| Candidate | Validation AP / F1 | Test AP / F1 | ROC-AUC | Precision | Recall | FPR | Specificity | Balanced accuracy | Accuracy | TP / TN / FP / FN |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Balanced Logistic Regression A | 1.000000 / 1.000000 | 0.998948 / 0.997314 | 0.999981 | 1.000000 | 0.994643 | 0.000000 | 1.000000 | 0.997321 | 0.999922 | 1,671 / 113,338 / 0 / 9 |
| Always-normal dummy A | 0.023930 / 0.000000 | 0.014606 / 0.000000 | 0.500000 | 0.000000 | 0.000000 | 0.000000 | 1.000000 | 0.500000 | 0.985394 | 0 / 113,338 / 0 / 1,680 |
| Statistical rarity A | 0.830727 / 0.907538 | 0.796586 / 0.886778 | 0.998107 | 0.796586 | 1.000000 | 0.003785 | 0.996215 | 0.998107 | 0.996270 | 1,680 / 112,909 / 429 / 0 |
| Unweighted Logistic Regression A | 0.999054 / 0.999181 | 0.998363 / 0.997015 | 0.999385 | 1.000000 | 0.994048 | 0.000000 | 1.000000 | 0.997024 | 0.999913 | 1,670 / 113,338 / 0 / 10 |

| Candidate | Test − validation AP | ΔF1 | ΔPrecision | ΔRecall | ΔFPR | Model scoring s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Balanced Logistic Regression A | -0.00105193 | -0.00268577 | +0.00000000 | -0.00535714 | +0.00000000 | 0.036276 |
| Always-normal dummy A | -0.00932388 | +0.00000000 | +0.00000000 | +0.00000000 | +0.00000000 | 0.002086 |
| Statistical rarity A | -0.03414134 | -0.02076055 | -0.03414134 | +0.00000000 | -0.00121055 | 0.426864 |
| Unweighted Logistic Regression A | -0.00069043 | -0.00216607 | +0.00000000 | -0.00431572 | +0.00000000 | 0.038626 |

| Candidate | Seen sessions / anomalies | Seen AP / F1 | Unseen sessions / anomalies | Unseen AP / F1 |
| --- | ---: | ---: | ---: | ---: |
| Balanced Logistic Regression A | 114,544 / 1,635 | 0.999874 / 0.998162 | 474 / 45 | 0.940890 / 0.965517 |
| Always-normal dummy A | 114,544 / 1,635 | 0.014274 / 0.000000 | 474 / 45 | 0.094937 / 0.000000 |
| Statistical rarity A | 114,544 / 1,635 | 1.000000 / 1.000000 | 474 / 45 | 0.094937 / 0.173410 |
| Unweighted Logistic Regression A | 114,544 / 1,635 | 0.999876 / 0.998162 | 474 / 45 | 0.920628 / 0.953488 |

### stratified_v1

115,011 sessions, 111,644 normal and 3,367 anomalous. No-skill AP 0.029275. Confusion counts use TP / TN / FP / FN.

| Candidate | Validation AP / F1 | Test AP / F1 | ROC-AUC | Precision | Recall | FPR | Specificity | Balanced accuracy | Accuracy | TP / TN / FP / FN |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Random Forest B | 0.999926 / 0.998663 | 0.999834 / 0.998218 | 0.999995 | 0.998218 | 0.998218 | 0.000054 | 0.999946 | 0.999082 | 0.999896 | 3,361 / 111,638 / 6 / 6 |
| Always-normal dummy A | 0.029284 / 0.000000 | 0.029275 / 0.000000 | 0.500000 | 0.000000 | 0.000000 | 0.000000 | 1.000000 | 0.500000 | 0.970725 | 0 / 111,644 / 0 / 3,367 |
| Statistical rarity A | 0.995613 / 0.987270 | 0.996292 / 0.989228 | 0.999938 | 0.996684 | 0.981883 | 0.000099 | 0.999901 | 0.990892 | 0.999374 | 3,306 / 111,633 / 11 / 61 |
| Unweighted Logistic Regression A | 0.997476 / 0.996138 | 0.997371 / 0.995244 | 0.999310 | 0.996132 | 0.994357 | 0.000116 | 0.999884 | 0.997120 | 0.999722 | 3,348 / 111,631 / 13 / 19 |

| Candidate | Test − validation AP | ΔF1 | ΔPrecision | ΔRecall | ΔFPR | Model scoring s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Random Forest B | -0.00009253 | -0.00044530 | -0.00089047 | -0.00000053 | +0.00002687 | 1.174783 |
| Always-normal dummy A | -0.00000819 | +0.00000000 | +0.00000000 | +0.00000000 | +0.00000000 | 0.001365 |
| Statistical rarity A | +0.00067902 | +0.00195828 | +0.00061243 | +0.00326065 | -0.00001791 | 0.365322 |
| Unweighted Logistic Regression A | -0.00010463 | -0.00089409 | -0.00059798 | -0.00118932 | +0.00001791 | 0.049690 |

| Candidate | Seen sessions / anomalies | Seen AP / F1 | Unseen sessions / anomalies | Unseen AP / F1 |
| --- | ---: | ---: | ---: | ---: |
| Random Forest B | 114,953 / 3,320 | 0.999888 / 0.998645 | 58 / 47 | 0.968815 / 0.967742 |
| Always-normal dummy A | 114,953 / 3,320 | 0.028881 / 0.000000 | 58 / 47 | 0.810345 / 0.000000 |
| Statistical rarity A | 114,953 / 3,320 | 0.999594 / 0.990728 | 58 / 47 | 0.810345 / 0.895238 |
| Unweighted Logistic Regression A | 114,953 / 3,320 | 0.997665 / 0.996234 | 58 / 47 | 0.993107 / 0.921348 |

### Primary detector diagnostics

The chronological detector had zero false positives and nine false negatives. Six misses had seen patterns and three had unseen patterns. Normal scores ranged from 2.014756066297468e-07 to 0.9976773664345092. Anomaly scores ranged from 0.8043129217873519 to 1.0. The unknown template column was zero across all 115,018 sessions and 1,766,551 events. Unseen patterns can be new combinations of known templates.

The chronological unseen subgroup had 45 anomalies among 474 sessions (9.49%). The stratified unseen subgroup had 47 anomalies among 58 sessions (81.03%). The high stratified unseen prevalence is also its no-skill AP reference. The comparison files retain complete subgroup metrics and full-precision scores.

An independent calculation grouped equal scores to reproduce AP and ROC-AUC, and reconstructed confusion counts and subgroup metrics for all eight results. The measured runtime used Python 3.12.14, NumPy 2.2.6, SciPy 1.15.3, scikit-learn 1.7.2, Joblib 1.5.2, threadpoolctl 3.6.0, and XGBoost 3.1.3 for audited configuration compatibility.

## Interpretation

The chronological protocol excluded 136,076 boundary-crossing sessions. Both protocols share HDFS v1. Of the chronological test blocks, 69,135 occur in stratified training and 22,944 occur in stratified validation. These are within-protocol tests over an overlapping source population. High pattern recurrence and small unfamiliar subgroups limit claims about novel behaviour. The publisher's description of handcrafted labels leaves label-rule circularity unresolved. The recorded classifier scores are uncalibrated. The benchmark concerns complete observed HDFS sessions. Early warning, other log formats, and application integration require separate verification. [LogHub HDFS v1](https://github.com/logpai/loghub/blob/master/HDFS/README.md#hdfs_v1)
