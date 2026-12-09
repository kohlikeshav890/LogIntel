# Dataset card · LogHub HDFS v1

## Origin and intended use

HDFS v1 is the block-labelled Hadoop Distributed File System console log dataset associated with Xu et al.'s 2009 study and distributed through LogHub. The archive README describes benchmark workloads run in a private cloud and manual labels assigned using handcrafted rules. Use it for academic research on reconstructing block activity, benchmarking session-level anomaly detection, and investigating model evidence. Cite the [original HDFS paper](https://doi.org/10.1145/1629575.1629587), [LogHub paper](https://arxiv.org/abs/2008.06448), and [HDFS dataset documentation](https://github.com/logpai/loghub/tree/master/HDFS).

## Published reference statistics

| Measure | Published value |
| --- | ---: |
| ZIP size | Approximately 186.6 MB |
| Raw log size | Approximately 1.47 GiB |
| Raw log lines | 11,175,629 |
| Labelled block sessions | 575,061 |
| Normal sessions | 558,223 |
| Anomalous sessions | 16,838 |
| Anomaly share calculated from published counts | 2.93% |

The archive is pinned to Zenodo record 8196385 with MD5 `76a24b4d9a6164d543fb275f89773260`. See the [Zenodo record](https://zenodo.org/records/8196385) and [LogHub inventory](https://github.com/logpai/loghub).

## Local verification · 9 December 2026

| Measure | Observed value |
| --- | ---: |
| ZIP size | 186,645,559 bytes |
| `HDFS.log` size | 1,577,982,906 bytes |
| `preprocessed/anomaly_label.csv` size | 18,637,554 bytes |
| Raw log lines | 11,175,629 |
| Distinct labelled blocks | 575,061 |
| Normal | 558,223 |
| Anomaly | 16,838 |
| Anomaly share | 2.928037% |
| Invalid labels, invalid IDs, malformed rows | 0 each |
| Duplicate rows, duplicate block IDs, conflicting duplicate IDs | 0 each |

The archive MD5 matched the publisher's digest, and all four published counts matched. The CSV header was `BlockId,Label`. Each of the five sampled log records began with a six-digit date, six-digit time, numeric PID, log level, and component followed by a colon. The external manifest records both extracted SHA-256 hashes and the observed counts.

## Structure and labels

`HDFS.log` contains raw console records. `anomaly_label.csv` maps the `BlockId` column to `Label`. The expected values are case-sensitive `Normal` and `Anomaly`. Labels describe blocks across their logged activity. Individual messages may appear in either class across different blocks.

The ZIP has eight entries, including the `preprocessed/` directory, labels, publisher-generated templates, event traces, occurrence matrix, and packaged NumPy data. The archive README and all other original entries are preserved. Task 1.2 inspects the raw log and label CSV.

The manifest counts distinct syntactically valid block IDs and reports extra duplicate rows, distinct duplicate IDs, and IDs with conflicting valid labels. Class counts include valid label rows with valid IDs, and anomaly percentage uses valid label rows as its denominator. A duplicate, malformed row, invalid value, or discrepancy in a published count triggers a data-quality issue.

## Raw parser audit · 9 December 2026

Task 2.1 streamed the entire verified `HDFS.log`. All 11,175,629 physical lines parsed, each with one distinct block ID. The scan checksum matched the dataset manifest and all parser failure categories were zero. This measures raw log parsing coverage. The audit read the raw log and manifest. See the [parser schema, examples, and measured coverage](parsing.md).

## Block session audit · 9 December 2026

Task 2.2 independently verified the raw-log and label CSV checksums and aggregated all 11,175,629 eligible events into 575,061 observed block sessions. Every session matched a label, with 558,223 `Normal` and 16,838 `Anomaly` sessions. There were zero unmatched sessions and zero labels without an observed eligible session. The SQLite audit reconciled every session's template and severity counts. See the [storage schema and measured session distribution](sessionization.md).

## Limitations

With roughly 3% anomalous sessions, accuracy alone can obscure performance on the minority class. This is one historical HDFS workload and label set. Results support claims about the documented benchmark and split, with independent evidence required for modern deployments, other log sources, incident causes, and future time windows. Count and session-length patterns may help distinguish HDFS classes, which limits claims about sequential reasoning. See [Landauer, Skopik, and Wurzenberger's critical review](https://doi.org/10.1145/3660768).

## License and attribution

Curated by LOGPAI. Use is available for academic or research work under LogHub's terms. Retain the publisher's notice with copies. Reference the LogHub repository for use or distribution and cite the LogHub paper where applicable. See the [publisher's license notice](https://zenodo.org/records/8196385), [LogHub repository](https://github.com/logpai/loghub), and [LogHub paper](https://arxiv.org/abs/2008.06448).
