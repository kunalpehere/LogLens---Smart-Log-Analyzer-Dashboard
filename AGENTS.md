# Agent instructions

## Purpose and scope

This is a local Python 3.12 application for general log investigation and an additional FIX 4.4 investigation mode. Keep it offline and focused. Do not present the FIX parser as a full FIX engine or certification tool.

## Resume workflow

1. Read this file and `docs/PROJECT_STATUS.md`.
2. Read only the relevant parts of `docs/ARCHITECTURE.md`, `docs/STORAGE.md`, `docs/FIX_INVESTIGATION.md`, `docs/DECISIONS.md`, and `docs/IMPLEMENTATION_PLAN.md`.
3. Check the completed/pending phase list before inspecting code. Do not repeat the full audit or reimplement completed work unless changed code or the request requires it.
4. Inspect only files that the requested change depends on. Ask for clarification only when an unresolved decision blocks a correct implementation.

## Architecture and compatibility

- Keep general text/JSONL parsing, generic `Event`/`ParseIssue` meaning, dashboard, CLI, grouping, diagnostics, and exports working.
- FIX messages use FIX-specific contracts and storage; never assign them invented log severities.
- Use the existing SQLite database, `Store`, source fingerprints, source revisions, bounded streams, and transaction conventions. Schema changes must be additive and tested with temporary databases.
- Do not add dependencies without a demonstrated need. Preserve raw evidence, source spans, and malformed-input explanations.
- Keep implementation scoped to the requested phase. Dashboard/session diagnostics/full FIX CLI work are not part of Phase 1.

## Safety, privacy, and attribution

- Never reset or delete a user's database or stored data. Do not run migrations against personal databases without explicit authorization.
- Use synthetic FIX fixtures. Do not expose real identifiers, credentials, or sensitive log contents in reports or documentation.
- Preserve `docs/ATTRIBUTION.md` and `docs/UPSTREAM_PROVENANCE.json`; retain the inherited Swarananjali and Nandini credit. Do not claim license clearance or rewrite historical attribution.
- Do not commit, push, publish, deploy, or contact third parties unless explicitly authorized.

## Development and verification

- Runtime/development setup and supported Python version are in `README.md` and `docs/RELEASE.md`.
- Tests use pytest and temporary output under `.test-tmp/`; inspect that path before a run because pytest may clear it. Tests must not alter shipped logs, reports, or databases.
- Start with targeted tests, then run regression tests required by the change. Record exact commands and actual outcomes; historical results do not verify current code.
- Do not weaken or remove tests to obtain a pass. Avoid broad refactors and large source/test dumps.
- Store retained browser verification downloads under `verification_artifacts/browser_downloads/`. Use a dedicated download destination when automation supports it. If the browser uses its default Downloads directory, identify the exact files created by that verification and relocate only those files safely. Keep temporary databases and disposable test environments in isolated runtime directories. Obtain authorization before moving or deleting existing user files. Keep generated reports and sensitive evidence out of commits and publications.

## Documentation and handoff

- Update `docs/PROJECT_STATUS.md` and `CHANGELOG.md` after meaningful implementation work.
- Update architecture, storage, decisions, FIX rules, or validation documentation only when their verified facts change. Never mark plans as implemented or invent test/benchmark results.
- End each phase with: phase/status, files changed, completed features, decisions, tests/results, limitations, docs updated, remaining work, and exact next phase.
- Token efficiency must not replace necessary correctness, safety, privacy, or verification work.

## Out of scope

No live FIX connectivity, broker/exchange access, order execution, automated certification, full protocol compliance, AI prediction, cloud service, or multi-user architecture.
