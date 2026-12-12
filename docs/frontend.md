# LogIntel React workspace

The local workspace provides HDFS upload, saved analysis and block investigation, indexed evidence, the verified offline benchmark, model inspection, and structured prediction.

## Install and run

Use Node.js 22.13 or newer in the Node 22 line, or Node.js 24 or later. Verification used Node.js **24.14.1**, npm **11.11.0**, and the repository's Python **3.12.14** environment. Start the API from the repository root in PowerShell with the trusted primary bundle under the configured data root. [Backend and model setup](backend.md)

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[backend]'
$env:LOGINTEL_DATA_DIR = Join-Path $env:LOCALAPPDATA 'LogIntel\data'
.\.venv\Scripts\python.exe -m logintel.api
```

In a second PowerShell terminal, from the repository root, install from the lockfile and start Vite.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open [http://localhost:5173](http://localhost:5173). Vite binds to `localhost` on port `5173` with a strict port. This exact origin is already allowed by the backend. Preview uses the same origin after a production build. If using another origin or port, set `LOGINTEL_CORS_ORIGINS` to an explicit allowlist and restart the backend. The trusted model bundle is sufficient for serving the overview benchmark. The HDFS dataset is needed only to reproduce the training-trace example below.

| Frontend environment variable | Default | Purpose |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000/api/v1` | API base, including the version prefix. A same-origin path is supported when the host forwards API requests. |
| `VITE_MAX_UPLOAD_BYTES` | `26214400` | Client limit in bytes. Set it to the same value as `LOGINTEL_MAX_UPLOAD_BYTES` if the backend uses a different limit. |

Set overrides in `frontend/.env.local` using `frontend/.env.example` and restart Vite. Vite embeds these values in builds, so use public configuration values. A local static host for `dist` needs to serve `index.html` for client-side routes. `npm.cmd run preview` provides that behavior for local verification.

## Architecture and routes

| Route | Implemented behavior |
| --- | --- |
| `/` | Backend and model readiness, HDFS entry point, up to five recent uploads, and the verified chronological held-out HDFS benchmark. |
| `/analyses` | Saved results in catalog order, with cursor-based loading and persisted session and source fields. |
| `/analyses/new` | Pick or drop one uncompressed HDFS text log, validate practical constraints, upload it, and open its summary. |
| `/analyses/:analysisId` | Saved status, source size, timestamps, processing duration, model provenance, predictions, and coverage. |
| `/investigate` | Choose a completed upload from the saved analysis catalog. |
| `/analyses/:analysisId/sessions` | Server-filtered block list with stored decisions, counts, warnings, and cursor pagination. |
| `/analyses/:analysisId/sessions/:sessionId` | Exact score and threshold, session coverage, severity and template frequencies, provenance, and evidence links. |
| `/analyses/:analysisId/logs` | Indexed HDFS record previews, including analysis-wide, block-specific, and template-specific views. |
| `/evaluation` | Published primary validation and test metrics, confusion matrix, separate protocol comparisons and pattern subgroups when available. |
| `/model` | Active model metadata, exact scoring rules, limitations, and copyable artifact identities. |
| `/predict` | Explicit structured prediction submission using event or aggregate JSON. |
| Other paths | Page unavailable with a route back to overview. |

The app shell owns the responsive navigation and service badges. `src/api` contains TypeScript types maintained alongside the FastAPI schemas, runtime checks for expected JSON, fixed user-facing error messages, and shared query options. TanStack Query caches GET results for 15 seconds, refetches stale data on normal navigation or window focus, and passes abort signals to reads. The history forwards the server cursor directly. The mutation sends one multipart `file` and lets the browser set the boundary. The request stays open until the backend returns HTTP 202 with `status: completed` and the analysis ID. The client invalidates recent and history queries, then opens the returned ID. A failed or interrupted request links to history because the response can be lost after the backend saves a result. There is no scheduled polling, retry for uploads, or progress estimate. [API integration details](investigation_api.md)

The UI uses Tailwind CSS, shared components, dark navy surfaces, blue actions, teal successful states, coral anomaly states, and amber coverage states. Tables scroll within their own region on narrow screens. Recharts renders session and physical-record composition, with text counts alongside both charts. A physical record contributes to exactly one of eligible events, parse failures, no-block records, or multi-block records. A multi-block evidence association can link several blocks without adding predictive events. Unknown templates are a coverage diagnostic for eligible events. Session output follows the stored decisions, and the anomaly proportion uses scored blocks as its denominator. The interface shows uncalibrated score semantics and distinguishes uploaded predictions from the held-out benchmark. [Counting semantics](analysis_storage.md)

## Session and evidence investigation

Open **Investigate sessions** on a completed analysis, or use **Investigate** in the sidebar to select an upload. Filter by all sessions, predicted anomalies, predicted normal, unscorable, or exact block ID. Sort by score, eligible event count, or last observed timestamp in either direction. The backend orders tied values by ascending block ID and places null scores last. Use **Next page** and **First page** or browser Back. Applying filters resets pagination. The browser URL carries applied filters and opaque cursors, so a saved view can be reopened against the same analysis.

Select a block to inspect its exact score, decision, threshold, timestamps, frequencies, and provenance. HDFS observed timestamps preserve their source wall time. An unscorable block has no stored score or class. Template pages follow canonical ID order. The frequency chart shows up to six of the most frequent templates on the current page and the table retains every entry on that page. Frequencies measure eligible events. Template coverage and record exclusions are separate diagnostics.

**Raw evidence** opens the analysis-wide explorer. Session, template, and EvidenceCore links preload exact filters. The endpoint applies block ID, physical record ID, template ID, severity, parse status, predictive eligibility, and exclusion reason filters together. Records appear in physical source order with bounded UTF-8 previews. Copy copies the text preview. It may contain replacement characters or end before the original bytes do. Expand row details for byte offsets, normalized template and component, and associated blocks. Association displays and template descriptions can also be truncated. [Investigation contract and limits](investigation_api.md)

**EvidenceCore** opens the completed-analysis workflow. Open a session and choose a trust policy and a standard or budgeted investigation. Press **Generate EvidenceCore witness** to run the request. The controls show an indeterminate processing state and prevent simultaneous submissions. Session navigation and refresh clear the displayed witness. Certified results show the exact threshold, independently verified score interval and replay status, eligible/selected/omitted counts, links to selected lines, measured costs and signed contributions for the full original session. A failure state shows the outcome and available measurements. [EvidenceCore scope and browser reproduction](evidencecore.md#task-63-browser-verification)

## Model evaluation and prediction

**Evaluation** reads the published benchmark from the active bundle and optional verified comparison release. It displays validation and test metrics, a partition-selectable confusion matrix, and accuracy derived from correct decisions divided by the reported partition size. The comparison selector keeps chronological and stratified candidates on their own test populations. The pattern tables carry support and prevalence. Unseen exact event-count patterns can use known templates. Expand **Methodology and limitations** for training-only fitting, validation selection and frozen thresholds, within-protocol test evaluation, population overlap, recurrence, and label limitations. A bundle-only installation retains its primary validation and test results. [Final evaluation methodology](final_evaluation.md)

**Model inspector** reports the active detector's feature configuration, vocabulary, score orientation, calibration, frozen threshold, artifact IDs, and limitations. **Structured prediction** starts with a synthetic schema 1 event example. Edit the JSON and submit explicitly. Schema 1 uses ordered timestamps with offsets and single-block messages. Schema 2 needs parser and normalization versions from the model inspector, eligible timestamp bounds, canonical template counts, severity counts, and a caller assertion of completeness. Each count list must add up to the eligible event count. The result reports the exact score, frozen threshold, returned classification, unknown-template diagnostics, and bundle and feature-schema identity. The prediction request creates no saved analysis or evidence. [Structured request examples](investigation_api.md#structured-prediction)

## Installed frontend versions

| Role | Resolved versions |
| --- | --- |
| UI and routing | React and React DOM 19.3.1, React Router 7.18.7, Lucide React 0.577.0 |
| Query and charts | TanStack Query 5.108.7, Recharts 3.11.3 |
| Build and styles | Vite 8.4.2, Vite React plugin 6.3.1, Tailwind CSS and Tailwind Vite plugin 4.3.5 |
| Type checking | TypeScript 5.9.3, React types 19.3.3, React DOM types 19.3.0 |
| Lint | ESLint 10.16.0, `@eslint/js` 10.0.1, `typescript-eslint` 8.75.0, React Hooks plugin 7.1.1 |
| Tests | Vitest 4.1.12, React Testing Library 16.3.3, jest-dom 6.9.1, user-event 14.6.15, jsdom 28.1.0 |

## Checks and browser reproduction

From `frontend/`, run these commands.

```powershell
npm.cmd test
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
```

For an isolated browser check, use these PowerShell settings before starting the API.

```powershell
$env:LOGINTEL_ANALYSIS_STORAGE_DIR = Join-Path $env:TEMP ('logintel-ui-check-' + [guid]::NewGuid())
$env:LOGINTEL_DEFAULT_PAGE_SIZE = '2'
.\.venv\Scripts\python.exe -m logintel.api
```

Use the Task 4.2 training trace, or reproduce its selection using the [analysis storage guide](analysis_storage.md#local-verification-on-11-december-2026). Upload the 9,935-byte trace, then open **Investigate sessions** and filter to **Predicted anomalies**. Expect three anomalous sessions over two pages. Open a block and follow a template's **View records** link. The severity and full template frequencies should both sum to the eligible-event count. For schema 2 parity, submit the saved counts, parser and normalization versions, and eligible timestamp bounds for a known complete sample. Compare the exact score and decision with session detail. Check both evaluation protocols and the model inspector. Stop FastAPI and refresh to check the offline state. Start a second local run from a root with only the four trusted bundle files to check the comparison-unavailable state.

Browser screenshots, temporary profiles, fixture extracts, and the isolated verification catalog are private under the Codex visualization directory outside this checkout. `PROGRESS.md` records the observed verification results.

## Current scope

This is a loopback single-user workspace. The backend accepts HDFS text with separate limits for bytes, records, blocks, associations, and storage. A partial log can omit earlier or later events, even when all observed records are eligible. EvidenceCore covers independent deletions of observed eligible occurrences under the trusted-index and pinned-scorer assumptions. The panel uses decoded previews for exploration and reports independent replay performed by the local backend.
