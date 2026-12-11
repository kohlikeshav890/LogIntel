# Primary model bundle

The frozen primary deployment candidate is chronological balanced Logistic Regression Set A. The bundle contains the exact original trusted Joblib pipeline, the canonical ordered feature schema with training vocabulary and template descriptions, and fitted linear parameters. Its manifest binds the candidate and evaluation identities, class mapping, parser and normalization semantics through the schema, and the full precision threshold `0.9978576646369541`. The secondary Random Forest remains a research benchmark.

Load only a trusted locally generated bundle with its expected bundle ID. The manifest pins the Python and numerical dependency versions and hashes of the model, schema, and fitted linear parameters. A checksum establishes byte identity. Joblib deserialization requires trusted input independently of the checksum. The loader takes only the bundle directory and expected ID.

```python
from logintel.model_bundle import load_model_bundle

bundle = load_model_bundle(bundle_directory, expected_id=published_bundle_id)
prediction = bundle.predict(session_aggregate)
```

The public interface accepts complete `SessionAggregate` values. It verifies parser and normalization versions, block and line bounds, valid event and severity counts, count reconciliation, and ordered session timestamps. The shared extractor maps unfamiliar template IDs to the frozen unknown column and produces float32 CSR in schema order. The original scaler and estimator score that representation. Results include the anomaly score, inclusive frozen decision, and bundle and schema IDs. Model scoring is available independently of the dataset or session store. The score is an uncalibrated classifier output.

## Signed logit reconstruction

The bundle includes the fitted scaler's scale, coefficients in schema order, and intercept. For the positive class, compute `intercept + sum(coefficient_i * transformed_feature_i)` using the actual sparse float32 output of `StandardScaler.transform`. The exporter checks the signed reconstruction with absolute and relative tolerances of `1e-12` for binary64 accumulation order. It also checks exact complete validation and test score and decision parity, and one-row scoring on representative and threshold-nearest inputs. The latency probe times the model on one already prepared CSR row, including the scaler. It excludes aggregate extraction and application or HTTP overhead.

Published bundle ID `48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017`. Export and verification took 12.811 s. The bundle contains 61,475 bytes, including 2,270 bytes of fitted Joblib state.

Exact score and decision parity passed on 51,065 validation rows and 115,018 approved test rows. The maximum absolute signed-logit reconstruction error was 0 on validation and 0 on test. The model-only latency measurement used 20 warm-ups and 250 samples on one prepared CSR row. Median was 469.50 microseconds and p95 was 853.89 microseconds.

## Export and inspect

```powershell
$python = '.\.venv\Scripts\python.exe'
$data = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
$id = '6ed3cdb210da003e723624187ab69c59c218fd51f9e3657d71b21f5a3136cd3a'
$evaluation = Join-Path $data 'HDFS_v1\evaluations\task-3.3b'
$publishedBundleId = '48b0ee91acbeaed7acf3702a8f082d9a15408bf52e857e54d1b78fa11ec61017'
$bundle = Join-Path $data 'HDFS_v1\model_bundles\logintel_primary_v1'
& $python -m logintel.training.export_bundle --inspect $bundle --expected-bundle-id $publishedBundleId
# For an authorized parity reproduction, pass a fresh output directory
& $python -m logintel.training.export_bundle --data-dir $data --evaluation $evaluation --expected-plan-id $id --authorize-final-test --output (Join-Path $data 'HDFS_v1\model_bundles\logintel_primary_v1_reproduction')
```

## Upcoming integration and research

The Task 4.1 backend loads this bundle once per FastAPI lifespan and serves readiness and model metadata. Upload processing, mixed-offset timestamp canonicalization, and multi-block evidence and temporal bounds remain serving-stage work. EvidenceCore is a proposed research module for decision-certified adaptive retrieval of raw-log evidence. It requires prior-art investigation, mathematical verification, and measured reductions in retrieval I/O or processing cost. Byte offsets, adaptive retrieval, omitted-contribution bounds, certificates, and benchmarking are future work. Novelty and patent eligibility remain unestablished. See the [backend guide](backend.md).
