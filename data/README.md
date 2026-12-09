# Local data

Use `data/raw/` for the original archive and extracted logs and labels, `data/interim/` for parsed or partitioned records, and `data/processed/` for model inputs and split manifests. These directories are local. Put small, explicitly maintained test fixtures in `tests/fixtures/`.

Task 1.2 will verify the publisher's archive MD5 before extraction and inventory the files and labels. This is the official [LogHub HDFS v1 archive](https://zenodo.org/records/8196385/files/HDFS_v1.zip?download=1). The [Zenodo record](https://zenodo.org/records/8196385) lists MD5 `76a24b4d9a6164d543fb275f89773260`.

Published counts are 11,175,629 raw log entries, 575,061 labelled block sessions, 558,223 normal sessions, and 16,838 anomalous sessions. Raw logs are approximately 1.47 GiB. Local integrity and counts remain to be verified.

Use the data under LogHub's academic and research-use terms. Cite the [LogHub paper](https://arxiv.org/abs/2008.06448) where applicable and credit the [LogHub repository](https://github.com/logpai/loghub).
