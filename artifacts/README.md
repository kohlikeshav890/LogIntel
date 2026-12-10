# Generated model artifacts

Training candidates live under `<data-root>/HDFS_v1/experiments/<protocol-version>/feature_set_<a|b|c>/<model-id>/` by default, outside the repository and OneDrive. Each published candidate has `experiment.json`, an ordered feature schema, fitted state in `model.joblib` or native XGBoost `model.ubj`, and a row-aligned validation score, label, and ID collection. The report records stable configuration and experiment identities, an execution ID, source and feature provenance, metrics, timings, and file checksums.

Use `python -m logintel.training.train_cli --inspect <candidate-dir>` for read-only metadata and hash verification. Load Joblib files only when their origin is a trusted local experiment. Checksums validate the recorded bytes. The training outputs are candidate records. A separate serving format and verification gate are planned. Git tracks this guide and ignores generated artifact contents. See the [training guide](../docs/training.md).

Use `--compare <fresh-external-report-dir>` to publish a JSON comparison and Markdown summary derived from candidate validation arrays. The suite can resume by verifying existing candidate identities and file hashes before skipping them. See the [advanced experiment commands](../docs/model_experiments.md).
