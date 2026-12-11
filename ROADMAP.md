# MVP roadmap · 9–15 December 2026

P0 gates define the minimum working workflow. P1 work follows the day's P0 checks.

| Date | P0 implementation | Verification gate | P1 if time permits |
| --- | --- | --- | --- |
| 9 Dec | Task 1.1 repository foundation. Next, Task 1.2 dataset acquisition and integrity verification. | Install the foundation, run smoke test and lint, and confirm ignore rules. In Task 1.2, confirm archive MD5 and inventory expected files before parsing. | Record workstation and dataset provenance. |
| 10 Dec | Parse and normalize HDFS records. Assemble block sessions and record coverage and evidence. | Fixtures cover malformed, multi-block, missing label, and incomplete inputs. Spot-check parsed records and session counts. | Measure streaming throughput. |
| 11 Dec | Build split manifests, train-fitted feature pipelines, and initial statistical and logistic baselines. | Verify block disjointness, chronological exclusions, unknown templates, training-only fit, and complete validation coverage. | Profile disk and peak memory. |
| 12 Dec | Tasks 3.2 and 3.2R compare and audit candidates. Task 3.3A freezes the plan. Task 3.3B evaluates the authorized held-out comparisons and verifies the primary bundle. | Verify exact decisions, approved memberships, test metrics, and bundle parity under the frozen schema. | Add precision-recall plots and error slices. |
| 13 Dec | Task 4.1 establishes FastAPI and trusted model loading. Task 4.2 adds log upload, session analysis, and evidence-ready storage. | Task 4.1 verifies startup against the pinned bundle, including standalone loading. Task 4.2 will compare offline and serving features and scores, and verify evidence mapping. | Reserve EvidenceCore for prior-art review, mathematical verification, and measured retrieval research. |
| 14 Dec | Build the React upload, triage, drill-down, and evaluation views. | Exercise a representative upload through prediction and evidence display. Check loading, empty, and error states. | Refine chart readability and accessibility. |
| 15 Dec | Verify and document the local MVP demo. | Re-run the workflow from setup through UI and API. Record limitations, measured performance, and outstanding issues. | Add Docker or CI once the demo gate passes. |

Tasks 4.1 and 4.2 are complete. Task 4.3 is the next implementation gate and covers session investigation, raw evidence, and structured prediction endpoints.
