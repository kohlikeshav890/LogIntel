# MVP roadmap · 9–15 December 2026

P0 gates define the minimum working workflow. P1 work follows the day's P0 checks.

| Date | P0 implementation | Verification gate | P1 if time permits |
| --- | --- | --- | --- |
| 9 Dec | Task 1.1 repository foundation. Next, Task 1.2 dataset acquisition and integrity verification. | Install the foundation, run smoke test and lint, and confirm ignore rules. In Task 1.2, confirm archive MD5 and inventory expected files before parsing. | Record workstation and dataset provenance. |
| 10 Dec | Parse and normalize HDFS records. Assemble block sessions and record coverage and evidence. | Fixtures cover malformed, multi-block, missing label, and incomplete inputs. Spot-check parsed records and session counts. | Measure streaming throughput. |
| 11 Dec | Build split manifests, train-fitted feature pipelines, and initial statistical and logistic baselines. | Verify block disjointness, chronological exclusions, unknown templates, training-only fit, and complete validation coverage. | Profile disk and peak memory. |
| 12 Dec | Tasks 3.2 and 3.2R compare and audit candidates. Task 3.3A freezes the plan. Task 3.3B evaluates the authorized held-out comparisons and verifies the primary bundle. | Verify exact decisions, approved memberships, test metrics, and bundle parity under the frozen schema. | Add precision-recall plots and error slices. |
| 13 Dec | Tasks 4.1–4.3 deliver verified model loading, persistent uploads, investigation, structured prediction, and evaluation APIs. | Check standalone model loading, persisted upload results, exact evidence mapping, and structured prediction parity on loopback. | Reserve EvidenceCore for prior-art review, mathematical verification, and measured retrieval research. |
| 14 Dec | Task 5.1 delivers the React overview, upload, analysis history, and summary. Task 5.2 adds session investigation, the evidence explorer, the model evaluation dashboard, model inspection, and structured prediction. | Verify uploads, session drill-down, indexed previews, benchmark comparisons, and structured prediction parity in the browser. | Refine chart readability and accessibility. |
| 15 Dec | Verify and document the local MVP demo. | Re-run the workflow from setup through UI and API. Record limitations, measured performance, and outstanding issues. | Add Docker or CI once the demo gate passes. |

Tasks 4.1–4.3 and 5.1–5.2 are complete. Task 6.1 closed on 12 December with a private [prior-art review](docs/research/evidencecore_prior_art.md), [mathematical and retrieval specification](docs/research/evidencecore_specification.md), and [benchmark protocol](docs/research/evidencecore_benchmark_plan.md). The proposed contribution is a replayable raw-record witness for a stored decision under bounded deletions. Its practical retrieval advantage and patentability are unresolved.

| Research gate | Status | Deliverable and acceptance |
| --- | --- | --- |
| 6.2 · Bounds, planner and verifier | **Complete · 13 December** | [Offline verification](docs/evidencecore.md) passed the frozen-model gate for both nonempty partial witnesses, exact byte replay, index-only, bounded full fallback, threshold behavior and corruption. |
| 6.3 · FastAPI and React | **Complete · 13 December** | [Local session investigation](docs/evidencecore.md#task-63-browser-verification) exercised both partial labels, strict index-only, bounded full fallback, and budget and integrity failures. |
| 7.1A · Benchmark harness and workload freeze | **Frozen · 13 December** | [Implementation guide](docs/evidencecore_benchmark.md). Verified enrollment, aggregate reconciliation, private manifest and development-only smoke. |
| 7.1B · Comparative benchmark execution | **P1 complete · P2 and P3 pending** | [Primary results](docs/evidencecore_benchmark_results.md) cover all 256 sessions under both trust policies. Correctness and coverage passed. The required acquisition and replay-inclusive cost improvements failed. |
| 7.2 · Independent audit and documentation | **Complete · 14 December · Required fixes** | The [private audit](docs/audits/final_independent_audit.md) reconciled P1 and reproduced nine passes and five failures per policy. Correctness and documentation work remains before final sign-off. |
| 7.3 · Audit remediation and release correctness | **Verified · 14 December** | The [remediation report](docs/audits/final_remediation.md) records all ten dispositions, the corrected runtime and UI checks, the real-bundle smoke and the pinned historical reproduction procedure. Independent verification and final project review remain. |
