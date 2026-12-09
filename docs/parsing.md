# HDFS raw log parsing

`logintel.ingestion.parser` implements `hdfs-header-v1`. `logintel.ingestion.templates` implements `hdfs-regex-v1`. `python -m logintel.ingestion.diagnostics` emits a JSON report with schema version `1`.

## Observed source format

Before implementation, 70 lines were inspected across seven bounded regions of the verified local `HDFS.log`, from the start through 99.99% of its byte length. The sample showed two six-digit fields (`YYMMDD HHMMSS`), a decimal field exposed as a process ID, an uppercase severity, a dot- and dollar-delimited Java component, a colon, and the message. Message examples included signed decimal block IDs such as `blk_-1608999687919862906` and `blk_6481709338698205320`, bare IPv4 endpoints and Java-style slash-prefixed endpoints, absolute paths with job or block identifiers, block sizes, and responder ordinals. The publisher provides a separate [HDFS format sample](https://github.com/logpai/loghub/blob/master/HDFS/HDFS_2k.log).

```text
081109 203518 143 INFO dfs.DataNode$DataXceiver: Receiving block blk_-1608999687919862906 src: /10.250.19.102:54106 dest: /10.250.19.102:50010
```

The header allows spaces and tabs between fields and around the component delimiter. It accepts up to ten decimal PID digits and Java-style component tokens with ASCII letters, digits, `_`, `.`, `$`, and `-`. Severity tokens begin with an ASCII letter and may also contain digits, underscores, and hyphens. The original level is retained. The audit counts levels outside `TRACE`, `DEBUG`, `INFO`, `WARN`, `ERROR`, and `FATAL` as unexpected. The two-digit year maps to 2000–2099 for this historical format. Python validates the date and clock fields together. The record date governs midnight transitions, and timestamps are timezone-naive because the source timezone is unspecified.

## Record and failure schema

`parse_line` accepts a string or bytes and returns a frozen, slotted `ParsedLogRecord` or `ParseFailure`. For a file scan, pair the line number with the source path or checksum in the report to locate the original evidence.

| Parsed record field | Type and meaning |
| --- | --- |
| `line_number` | `int`, one-based physical line number |
| `timestamp` | `datetime`, source wall-clock time |
| `process_id` | `int`, decimal header identifier |
| `level`, `component` | `str`, original severity and component |
| `message` | `str`, original content after the component delimiter and its spacing |
| `block_ids` | `tuple[str, ...]`, distinct original block IDs in first appearance order |
| `template`, `template_id` | `str`, normalized content and full hexadecimal SHA-256 identifier |
| `raw_line` | `str`, original decoded line excluding its LF or CRLF terminator |

Block extraction uses the original message. It accepts `blk_` followed by decimal digits with an optional minus sign. Word characters and hyphens at the edges invalidate partial matches, as does a dot followed by another digit at the end. Separators and punctuation allow IDs in paths and tokens such as `blk_123.meta`. Repeated references count once within a record. The parser retains successful records with zero, one, or multiple distinct IDs. Later sessionization will use the approved multi-block feature exclusion policy.

Each failure has a line number, category, preview of at most 240 characters, and truncation flag. The categories are `record_too_long`, `decoding_error`, `empty_record`, `malformed_header`, and `invalid_timestamp`. The parser checks length and strict UTF-8 decoding before interpreting the header. Invalid bytes are escaped in diagnostic previews. A physical line that contains part of a stack trace or another continuation is classified as `malformed_header` when it lacks a valid header. It is counted on its own line. Empty or whitespace-only lines receive their own category.

## Normalization and identifiers

1. Fold whitespace runs to single spaces and trim the edges of the template. Keep the original whitespace in the evidence fields.
2. Match tokens from left to right. Recognize IPv4 endpoints before paths at the same position so `/10.2.3.4:50010` becomes `/<IP>:<PORT>`. An IPv4 octet must be in `0`–`255`, and a recognized port in `0`–`65535` becomes `<PORT>`. Keep the optional leading slash, colons, and words such as `Transmitted` after a port.
3. Replace absolute POSIX path tokens with `<PATH>` and preserve adjacent punctuation such as the terminal period in `allocateBlock` messages. A path consumes its embedded variable substrings, including block IDs already extracted as evidence. Replace other valid block tokens with `<BLOCK>`.
4. Replace signed or unsigned integers immediately after `size`, `PacketResponder`, or `PacketResponder <BLOCK>` with `<NUM>`. These contexts represent numeric arguments observed in the log. Block size and responder order can encode activity differences, so keep those values available in the raw evidence. Preserve other numbers such as version and status codes.

Rule ordering preserves case, operation names, exception types, and words describing the outcome. SHA-256 hashes the UTF-8 encoding of the normalization version, component, and normalized message joined by NUL separators. The ID distinguishes components and excludes severity, which is separately available on each record. The rules are stateless and independent of corpus order or any fitted vocabulary. This gives training and inference the same templates immediately, with a small set of inspectable rules. An adaptive Drain parser would require state and a policy for fitting, freezing, and serving that state.

| Physical line | Original message | Template |
| ---: | --- | --- |
| 1 | `Receiving block blk_-1608999687919862906 src: /10.250.19.102:54106 dest: /10.250.19.102:50010` | `Receiving block <BLOCK> src: /<IP>:<PORT> dest: /<IP>:<PORT>` |
| 2 | `BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811092030_0001/job.jar. blk_-1608999687919862906` | `BLOCK* NameSystem.allocateBlock: <PATH>. <BLOCK>` |
| 5 | `PacketResponder 1 for block blk_-1608999687919862906 terminating` | `PacketResponder <NUM> for block <BLOCK> terminating` |
| 7 | `Received block blk_-1608999687919862906 of size 91178 from /10.250.10.6` | `Received block <BLOCK> of size <NUM> from /<IP>` |
| 25 | `10.250.14.224:50010:Transmitted block blk_-1608999687919862906 to /10.251.215.16:50010` | `<IP>:<PORT>:Transmitted block <BLOCK> to /<IP>:<PORT>` |
| 2082 | `Verification succeeded for blk_-9073992586687739851` | `Verification succeeded for <BLOCK>` |
| 6493 | `PacketResponder blk_-3102267849859399193 2 Exception java.io.EOFException` | `PacketResponder <BLOCK> <NUM> Exception java.io.EOFException` |

The POSIX path rule targets unquoted path tokens without spaces. IPv6, hostname endpoints, arbitrary numeric fields, and paths with spaces are outside the rules for this dataset. Unsupported parameters may retain high cardinality. Reports store bounded excerpts of original messages and should follow the same local storage policy as the logs.

## Streaming and audit

Call `parse_line` for individual inputs, `iter_log_file(Path(...))` for a local file, or `iter_records` for an open binary stream. Each file iterator yields one outcome per LF-delimited physical line, including CRLF and a final unterminated line. The length cap is configurable and defaults to 65,536 bytes excluding the terminator. The iterator drains an oversized physical line in at most 65,536-byte chunks before resuming at the next line. Consumers can process each outcome without retaining a collection of records.

The CLI scans only the raw log and reports progress every million physical lines. `--max-lines` limits parsed physical lines. The diagnostics use EOF to determine completeness even when the requested limit equals the actual line count. The report's SHA-256 covers precisely the consumed bytes, including failures and line endings. A complete manifest-backed scan compares both SHA-256 and physical-line count with the verified manifest. The report also records the manifest path and its own SHA-256 for provenance. The report is written to a new path under the configured data root unless `--output` supplies a different new path.

The audit stores up to 10,000 distinct full template IDs at once, with one extra insertion to detect overflow. When that cap is exceeded, it releases the set and reports cardinality as unavailable. The first 20 distinct IDs have example text clipped at 360 characters per field. The report stores the first three failure previews per category. Each severity or component distribution retains up to 256 keys with at most 128 characters each, with separate counts for unlisted records. An out-of-order count records a successful timestamp strictly earlier than the previous successful timestamp. The same bounded parser and normalizer will serve offline training and raw inference inputs.

## Measured coverage · 9 December 2026

The audit used the existing verified LogHub HDFS v1 raw log and manifest. It read 1,577,982,906 bytes in the complete scan and matched the manifest SHA-256, `0783096174d7832c618337f9609e06e04abd86ddd7089b3c12b407e63bfebc52`. The local scan used Python 3.12.14 and the 65,536-byte default record cap.

| Measure | First 100,000 lines | Full log |
| --- | ---: | ---: |
| Complete | No | Yes |
| Physical lines scanned | 100,000 | 11,175,629 |
| Successfully parsed | 100,000 | 11,175,629 |
| Failed | 0 | 0 |
| Parse coverage | 100% | 100% |
| No distinct block ID | 0 | 0 |
| One distinct block ID | 100,000 | 11,175,629 |
| Multiple distinct block IDs | 0 | 0 |
| Distinct template IDs | 20 | 140 |
| Out-of-order timestamps | 0 | 0 |
| Elapsed seconds | 3.248 | 313.757 |
| Lines per second | 30,789 | 35,619 |

All five failure categories were zero in both reports. The full scan had 10,812,836 `INFO` and 362,793 `WARN` records across nine components. Its source timestamps ran from `2008-11-09T20:35:18` through `2008-11-11T11:16:28`. Independent report checks reconciled physical lines, block categories, severity, and components. Peak memory was unmeasured. The bounded iterator and audit retention limits govern memory use.

The external `HDFS_v1` directory contains `parser_diagnostics_first_100000_final.json` and `parser_diagnostics_full.json`. These are parser coverage measurements. Template counts describe this audit, and a future vocabulary will be fitted on training sessions only.
