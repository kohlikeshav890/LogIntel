# Project specification

**LogIntel — Explainable Machine Learning-Based System Log Anomaly Detection and Investigation Platform**

Keshav Kohli (`kohlikeshav890`) · VIT Vellore · B.Tech Information Technology, Semester 6 · MVP target 15 December 2026.

## Problem and goals

Raw HDFS logs interleave events from many blocks. Investigators need a way to reconstruct block activity, prioritize unusual sessions, and find the log records that support a model's prediction. LogIntel will provide that workflow as a standalone AIOps research application and measure its performance on labelled HDFS sessions.

## Mandatory MVP

- Read HDFS logs, deterministically parse headers and normalize variables, assemble complete block sessions, and report coverage.
- Provide an offline training and evaluation workflow with comparable baselines, feature sets, documented splits, and reproducible artifacts.
- Score incoming data with versioned model bundles and the same preprocessing used for training.
- Provide local feature attributions, a global explanation, and records linked to supporting raw log lines. Interpret attributions as contributions to model scores.
- Serve the investigation and structured prediction workflows through a versioned REST API. Provide a React interface for upload, session triage, log drill-down, model information, and evaluation.

## Desirable and optional features

- Desirable after the core workflow passes its gates: SQLite persistence, Docker packaging, and GitHub Actions validation.
- Optional extensions: analysis export and richer session comparisons. Future Sentinel integration uses the versioned API. Kafka, Spark, distributed ingestion, stream processing, and incident correlation belong to Sentinel. Deep learning is outside this MVP.

## Dataset and methodology

Use LogHub HDFS v1 under the publisher's academic and research-use terms. See the [data notes](data/README.md) for attribution, archive integrity metadata, and published statistics.

- Use one complete HDFS block session per sample. Determine session membership and temporal extent before splitting. Count and retain multi-block records for evidence and coverage while excluding them consistently from predictive features. Count malformed records and exclude them from features. Preserve unlabelled complete sessions for inference and exclude them from labelled evaluation. Flag and exclude known incomplete sessions from scoring and experiments. Document how boundaries, rejected records, and uncertain completeness affect coverage, since a partial input may hide earlier or later block activity.
- Use a primary chronological split targeting 60% training, 20% validation, and 20% test. Exclude sessions spanning a boundary and report actual counts, dates, class balance, and exclusions. Use a seeded, stratified block-disjoint 60/20/20 split as the secondary protocol and report it independently.
- Fit the template vocabulary, numeric transforms, class weights, and models on training data only. Map unseen templates to an explicit unknown bucket. Use validation for threshold tuning and model selection. Freeze decisions before measuring test performance.
- Compare a statistical baseline, Logistic Regression, normal-only Isolation Forest, Random Forest, and XGBoost. Compare event counts with an enhanced behavioural feature set using timing, severity, and session activity summaries.
- Report precision, recall, F1, Average Precision, false positive rate, confusion matrices, training time, and inference latency. Document the positive class, hardware, latency measurement scope, seeds, dataset checksum, feature schema, and split provenance.

## Constraints and completion

Develop on Windows 11 with an Intel i5-12450HX, 12 GB RAM, and an RTX 2050 with 4 GB VRAM. Prefer Python 3.11 and CPU execution. Paid APIs and cloud infrastructure are unnecessary.

The MVP is complete when a local demo can ingest a representative log, score eligible block sessions, and trace predictions to log evidence through the UI and REST API. The training workflow must reproduce the documented feature schema, split manifests, and evaluation report from verified inputs. Integration checks must cover the end-to-end path and compare training and serving feature output for equivalent sessions.
