# LogIntel React workspace

The local workspace provides an overview of the verified detector and its offline benchmark, a single-file HDFS upload, saved analysis history, and summaries of predicted sessions and physical-record coverage.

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
| Other paths | Page unavailable with a route back to overview. |

The app shell owns the responsive navigation and service badges. `src/api` contains TypeScript types maintained alongside the FastAPI schemas, runtime checks for expected JSON, fixed user-facing error messages, and shared query options. TanStack Query caches GET results for 15 seconds, refetches stale data on normal navigation or window focus, and passes abort signals to reads. The history forwards the server cursor directly. The mutation sends one multipart `file` and lets the browser set the boundary. The request stays open until the backend returns HTTP 202 with `status: completed` and the analysis ID. The client invalidates recent and history queries, then opens the returned ID. A failed or interrupted request links to history because the response can be lost after the backend saves a result. There is no scheduled polling, retry for uploads, or progress estimate. [API integration details](investigation_api.md)

The UI uses Tailwind CSS, shared components, dark navy surfaces, blue actions, teal successful states, coral anomaly states, and amber coverage states. Tables scroll within their own region on narrow screens. Recharts renders session and physical-record composition, with text counts alongside both charts. A physical record contributes to exactly one of eligible events, parse failures, no-block records, or multi-block records. A multi-block evidence association can link several blocks without adding predictive events. Unknown templates are a coverage diagnostic for eligible events. Session output follows the stored decisions, and the anomaly proportion uses scored blocks as its denominator. The interface shows uncalibrated score semantics and distinguishes uploaded predictions from the held-out benchmark. [Counting semantics](analysis_storage.md)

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

Run the API against the verified bundle and start Vite. For an isolated check, set `LOGINTEL_ANALYSIS_STORAGE_DIR` to a new directory outside the repository, OneDrive, and frozen artifacts before starting the API. Set `LOGINTEL_DEFAULT_PAGE_SIZE=1` to exercise cursor pagination with two saved uploads. Use the Task 4.2 training trace, or reproduce it using the selection described in the [analysis storage guide](analysis_storage.md#local-verification-on-11-december-2026). In the browser, choose the 9,935-byte HDFS trace, start analysis, and verify 69 eligible records and six scored blocks with three normal and three anomalous predictions. Refresh the summary, find the upload in history, and open it again. With Vite still running, stop the API and refresh overview to verify the offline badge and retry action. Restart against the same storage directory and open the saved summary again.

Browser screenshots, temporary profiles, fixture extracts, and the isolated verification catalog are private under the Codex visualization directory outside this checkout. `PROGRESS.md` records the observed verification results.

## Current scope

This is a loopback single-user workspace. The backend accepts HDFS text with separate limits for bytes, records, blocks, associations, and storage. A partial log can omit earlier or later events, even when all observed records are eligible. The frontend has aggregate predictions and coverage. Detailed session investigation, raw evidence, the full model evaluation dashboard, and structured prediction UI remain future routes. EvidenceCore has a planned navigation entry. Its future view needs an implemented retrieval service with signed contributions, selected evidence, omitted contribution bounds, decision-sufficiency and certificate verification data, and measured retrieval comparisons.
