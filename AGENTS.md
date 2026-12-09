# LogIntel contributor instructions

- Read `PROGRESS.md`, `PROJECT_SPEC.md`, and the relevant architecture, roadmap, or API sections before implementation.
- Work within the active task and preserve existing changes. Keep planning documents accurate and stop at the requested verification gate.
- Keep the modular monolith CPU-first. Share preprocessing and feature code across training and inference. Keep Sentinel and its infrastructure external.
- Keep dataset files, generated artifacts, secrets, and local environments out of Git. Use small, maintained fixtures for tests.
- Keep fit operations within training partitions. Record real coverage and metrics with their provenance. Describe feature attributions as evidence for a prediction.
- Run the relevant pytest suites and Ruff before reporting completion. Record commands, actual outcomes, blockers, and the next task in `PROGRESS.md`.
