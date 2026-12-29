# Local change record

## Phase 4.3 — GitHub publication preparation

- Prepared the portfolio README, tightened ignore rules for captures and generated files, and redacted machine-specific paths in publication-facing notes.
- Verified the new GitHub target was empty. Publication remains blocked while upstream redistribution permission is unresolved. [Project status](docs/PROJECT_STATUS.md#current-phase)

## Phase 4.2A — Local LogLens rebranding

- Applied the LogLens name and **Log & FIX Investigation Dashboard** subtitle to the dashboard and README. Updated CLI and launcher help, the package description and active guides.
- Credited Swarananjali and Nandini for the original Log Analyzer Dashboard and documented the later LogLens enhancements. Upstream redistribution permission remains unresolved. [Local verification](docs/PROJECT_STATUS.md#phase-42a-verification)

## Phase 3.7 — Final technical release acceptance

- Closed the approved local development roadmap with documented limitations. The latest 651-test regression, earlier 15-download browser acceptance and resolution evidence for all 17 findings were reconciled with the current checkout.
- Accepted the Windows source checkout for local investigation and private demonstration. Public redistribution, publication and deployment remain unauthorized. [Final technical acceptance](docs/RELEASE.md#phase-37-final-technical-acceptance)

## Phase 3.8E.1 — CLI limit contract alignment

- Aligned FIX CLI help and validation with the Store limits for the six commands that accept `--limit`. Standard requests default to 100 rows and accept 1–200. Invalid limits exit with code 2 before opening SQLite.
- Added 54 boundary, configured-limit and read-only snapshot cases. The focused suite passed 179 tests and the full suite passed 651, with zero failures or skips and no reported pytest warnings. [Verification](docs/PROJECT_STATUS.md#phase-38e1-verification)

## Phase 3.8E — Documentation closeout

- Resolved REV-11. Current setup, FIX inspection and maintenance, CLI file outputs, dashboard downloads, storage versions and limitations now agree across the guides.
- Verified command help and a synthetic CLI preview/export walkthrough. Recorded the separate mismatch between advertised and effective FIX CLI pagination limits. No application, test or dependency changes.
- Recorded the owner-accepted Phase 3.9C baseline of 597 passing tests and 15 verified browser downloads. Phase 3.7 remains pending owner approval. [Closeout and accepted evidence](docs/PROJECT_STATUS.md#phase-38e-documentation-closeout)

## Phase 3.9B.6A — Report Snapshot Consistency and Cache Freshness

- INT-01 ties ready FIX downloads to the committed analysis generation. The dashboard rechecks eligibility before offering new or cached bytes.
- INT-02 builds all dashboard FIX reports inside pinned read-only SQLite snapshots. An analysis rebuild during construction or serialization invalidates publication of the superseded result.
- Added regression coverage for same-clock rebuilds, stale and unavailable analysis, controlled interleavings, and snapshot cleanup.
- Chromium verified cache invalidation and reuse. Combined checks passed 117 tests. The full suite passed 597 in 272.76 seconds with zero failures, skips or reported warnings.

## Phase 3.9B.5 — FIX Discovery, Export Limits and Validation

- REV-06 discovers message types and finding categories across the selected FIX session and pages capture sessions and eligible report revisions with stable identities.
- REV-07 enforces the dashboard download cap on serialized UTF-8 before caching or offering a report.
- REV-08 rejects blank, malformed, duplicate and out-of-scope explicit message IDs as a single invalid request. Ordinary page and filter results can be empty.
- Added 18 regression cases and verified later-page evidence and report selection in Chromium. The full suite passed 588 in 610.55 seconds with zero failures, zero skips and no reported warnings.

## Phase 3.9B.4 — CLI Reliability and Terminal Safety

- REV-04 uses one encoding-aware writer for FIX CLI inspection, previews, diagnostics, maintenance messages and export confirmations.
- Embedded terminal controls and literal backslashes in FIX evidence are displayed with visible escapes. Stored evidence, read-only inspection and UTF-8 report files retain their existing contracts.
- Verified redirected Windows subprocesses in UTF-8, CP1252, ASCII and CP437. Added 17 regression cases covering commands, diagnostics, terminal controls, output failures and report-file parity.
- Combined checks passed 184 tests. The full suite passed 570 in 568.22 seconds with zero failures, zero skips and no reported warnings.

## Phase 3.9B.3 — Dashboard Functional Correctness

- AUD-09 aligns the FIX Message Explorer label, message ID, line, raw evidence and ordered tags through filter, page and capture changes.
- AUD-09A resets an unavailable FIX direction after a session change. AUD-09B keeps the General Inspect group label aligned with original evidence after changing page size.
- REV-03 applies the error severity predicate before bounding the General timeline preview and reports the shown count and total separately.
- Added seven regression cases. Combined checks passed 196 tests. The full suite passed 553 in 122.75 seconds with zero failures, zero skips and no reported warnings. Chromium verified the corrected workflows at three viewports.

## Phase 3.9B.2 — Database Migration and CLI Read-only Safety

- REV-02 recovers the six optional v3 FIX fields during v2 migration and explicit v3 repair. It retains original evidence and marks affected completed analysis stale.
- REV-05 gives FIX inspection and report generation a read-only SQLite snapshot. Explicit upgrade and source-scoped refresh require an existing database path.
- Verified synthetic migration and repair rollback, idempotency, and live WAL visibility. Added 22 regression cases. Combined checks passed 213 tests. The full suite passed 546 tests in 66.80 seconds with zero failures, zero skips and no reported warnings.
- SQLite schema v3, FIX rules `fix-session-v2`, report schemas, dependencies and historical artifacts were preserved. Real historical databases were outside verification.

## Phase 3.9B.1 — FIX Investigation Correctness

- REV-01 preserves sequence state and evidence for conflicting and duplicate-identical GapFillFlag values.
- REV-09 separates partial identity, exact directional identity and ordinary sequence eligibility. Stored flags from earlier parses are interpreted at read time without rewriting evidence.
- REV-10 qualifies repeated-sequence evidence. A unique PossDupFlag of Y and a usable unique OrigSendingTime support a possible retransmission.
- Bumped derived analysis to `fix-session-v2`. The review fixture retained 18 messages, 2 issues, 2 buckets and 17 findings.
- Added 26 regression cases. Combined checks passed 186 tests. One full suite passed 524 tests in 249.14 seconds with zero failures, zero skips and no reported warnings. The database and report schemas and dependency set were preserved.

## 2026-12-27 — Phase 3.8C frontend polish and accessibility

- Made General source headings compact, disambiguated duplicate filenames, bounded long display labels, and kept the original source path in expanded details.
- Corrected singular/plural FIX session message and issue counts.
- Added filtered, bounded text/table alternatives for General severity, per-source counts, and UTC error timeline charts, including a clear no-error timeline state.
- Focused dashboard/diagnostic tests: 92 passed. Full suite: 498 passed, 0 failed, 0 skipped; no warnings; 52.34 seconds.
- Browser-checked both modes at five viewports, keyboard operation of key controls, and synthetic General/FIX workflows. No browser-console warnings/errors or page-width overflow. Sampled main/sidebar text ratios were 18.11:1 and 14.22:1; native focus ring measured 2.21:1 against the main dark background. Screen-reader behavior remains unverified.
- No analysis, parser, database, report, export, CLI, or dependency changes. Phase 3.7 and broader Phase 3.8 remain open; Phase 3.8D/E were not started.

## 2026-12-27 — Phase 3.8B FIX Investigation usability improvements

- Replaced raw diagnostic dictionaries in the primary views with labeled General diagnostics and FIX finding-summary tables, retaining technical details in advanced expanders.
- Added clear FIX finding and message-type labels, evidence-based explanations, and neutral handling for unknown/custom codes.
- Reworded FIX report guidance and dashboard errors for user-facing clarity without changing report builders or schemas.
- Added dashboard regression coverage for summaries, unknown values, message-type filtering, and report errors. Focused tests: 78 passed; full suite: 491 passed, 0 failed, 0 skipped, no warnings.
- Browser-verified both modes with synthetic data at five viewport sizes; checked General empty search and downloaded a FIX session-summary JSON report. No page-width overflow or browser-console warnings/errors were observed.
- No parser, database schema, dependency, CLI, or report-schema changes. Phase 3.7 and broader Phase 3.8 remain open.

## 2026-12-27 — Phase 3.8A responsive layout corrections

- Arranged General Log Analysis summary metrics as two rows of three and FIX Investigation summary metrics as two rows of two; kept the existing counts and added concise explanations to metric help text.
- Made Streamlit's automatic sidebar state explicit and added a narrow-screen collapse hint. The initial mobile view collapses the sidebar, but manually expanding it still overlays most content at phone widths.
- Browser-checked both modes at 1440×900, 1280×720, 768×1024, 390×844, and 360×800 in an isolated runtime on port 8502. The pre-existing port 8501 app was left untouched.
- Focused dashboard set: 32 passed; exact FIX metric check: 1 passed; final full suite: 481 passed, 0 failed, 0 skipped; no warnings. See `docs/PROJECT_STATUS.md` for the responsive matrix and limitation.
- No database schema, parser, dependency, or report changes. Phase 3.7 and broader Phase 3.8 remain open.

## FIX Phase 3.6 — Streamlit dashboard downloads

- Added FIX dashboard download tabs for session summary, sequence investigation, findings export, and message export in JSON/CSV/TXT.
- Reused existing builders and shared renderers; explicit Generate actions produce in-memory payloads cached by full selection/format to avoid duplicate report builds on unrelated reruns.
- Added bounded direction/type/offset and message-page/explicit-ID controls, total/included counts, safe filenames, and correct MIME types.
- Focused new/existing FIX dashboard tests: 17 passed. Full suite: 481 passed, 0 failed, 0 skipped; no warnings.
- No schema/dependency changes. Phase 3.7 was not started.

## FIX Phase 3.5 — JSON, CSV, and TXT rendering

- Added reusable deterministic JSON, CSV, and TXT renderers for all four FIX report categories and a safe local report writer.
- Added `--format {json,csv,txt} --output PATH` to all four FIX report commands while preserving previews when omitted.
- CSV uses fixed report-specific schemas, JSON nested cells, UTF-8 without BOM, CRLF rows, and reversible spreadsheet formula guards. JSON/TXT use UTF-8 without BOM.
- Output paths require existing parents and matching extensions, refuse overwrite, protect source/database/project files, enforce the byte cap, and publish staged output atomically without clobbering.
- Focused renderer/Phase 3.4 tests: 29 passed; Phase 3.1–3.5 regressions: 98 passed; full suite: 465 passed, 0 failed, 0 skipped; no warnings.
- Phase 3.6 dashboard integration is pending; Phase 3.7 was not started.

## FIX Phase 3.4 — findings and message export data

- Added reusable, versioned in-memory findings and message report models/builders.
- Added source/session-scoped selection, exact optional direction/type filters, explicit validated message IDs, bounded pages, total/exported counts, and empty states.
- Preserved Phase 2 finding meaning/evidence and complete ordered FIX tags, repeats, unknown tags, and raw message evidence. Oversize raw messages fail explicitly at configured `max_line_chars`.
- Added `fix report findings` and `fix report messages` bounded previews; no export files or schema/dependency changes.
- Focused Phase 3.4/FIX regressions: 74 passed. Full suite: 441 passed, 0 failed, 0 skipped; no warnings. CLI help checks passed.
- Phases 3.5–3.7 were not started.

## FIX Phase 3.3 — sequence investigation reports

- Added a versioned in-memory sequence report and `fix report sequence` bounded CLI preview, reusing completed Phase 2 findings.
- Added gap, repeat, out-of-order, invalid/missing sequence, and valid/invalid reset observations, exact direction/type filters, evidence references, and unique-finding statistics.
- Focused report/CLI tests: 20 passed. Full suite: 436 passed, 0 failed, 0 skipped; no warnings.
- No database schema, dependency, or report-file changes.

These are implementation milestones, not published releases. No Git tags, public package, hosted deployment, or release permission is implied.

## FIX Phase 3.2 — session summary report

- Added a version 1 in-memory structured session report with source/run metadata, session/message statistics, event and sequence summaries, warnings, limitations, and evidence references.
- Added the `fix report session` terminal preview. The builder uses bounded existing storage APIs and does not persist report files or mutate imported evidence.
- Added report structure, aggregation, optional fields, evidence, empty bucket, pure-generation, Windows terminal encoding, and CLI tests. Focused report/CLI tests: 15 passed; full suite: 431 passed.

## FIX Phase 3.1 — CLI foundation

- Extended the existing CLI with bounded FIX source/session listings, session investigation, finding pages, and original message/tag inspection.
- Reused the Phase 2 investigation engine and added small bounded Store lookups; general CLI behavior remains covered by regression tests.
- Shared a persistent FIX-only database between the dashboard and CLI by default, with an alternate existing database option.
- Added CLI help, empty/error-state, selection, evidence, and compatibility tests. Full suite: 422 passed.

## FIX Phase 2 — session investigation and dashboard

- Added schema version 3 for extracted Sequence Reset/Reject fields and cached session-analysis findings.
- Added source-revision-scoped session grouping, direction-specific source-line sequence observations, guarded Gap Fill/Reset handling, lifecycle/heartbeat/Reject observations, and evidence references.
- Added a separate bounded FIX Investigation dashboard mode while retaining General Log Analysis.
- Added synthetic sequence/reset, evidence, migration/rollback, filtering, and dashboard tests. The full suite passed 416 tests; see `docs/PROJECT_STATUS.md`.

## FIX Phase 1 — parser and storage foundation

- Added a separate FIX 4.4 parser with SOH and pipe input, ordered tags, selected fields, message labels, warnings, and structured malformed-input issues.
- Added SOH-only BodyLength and CheckSum validation; pipe samples are not treated as wire framing.
- Added additive SQLite schema version 2 with `fix_messages` and `fix_issues`, bounded transactional imports, revision reuse, run-mode separation, and paginated reads.
- Added synthetic parser/storage/migration tests and agent/project planning documentation.
- FIX session diagnostics, dashboard, and full CLI integration remain future work.
- Focused parser/storage/general workflow validation passed (74 tests). Full suite: 384 passed, 4 skipped, 1 failed because Plotly is not installed.

## 0.6.0 — Phase 6, 2026-10-15

- Added Python 3.12 private packaging, console entry points and bundled sample inputs.
- Added dependency constraints, isolated installation/build/wheel checks and CI configuration.
- Preserved source defaults; installed outputs use the working directory rather than site-packages.
- Added architecture, attribution, provenance and release validation records.
- Made benchmark reruns refuse existing evidence instead of overwriting fixture inputs.

## Phase 5 — 2026-10-15

Added UTC bucket/count/rate diagnostics, evidence-linked alerts, ranked recurrences, tentative hypotheses, rule-based production status, CLI controls and opt-in exit 3. Streamed export schema is 3; SQLite schema remains 1.

## Phase 4 — 2026-10-15

Added bounded ingestion/resource limits, revision-backed transactional SQLite persistence, fingerprint reuse, exact SQL selection/grouping, bounded pages and streamed exports. Recorded Python-allocation measurements with explicit native/RSS limits.

## Phase 3 — 2026-10-15

Added UTC/severity/literal-text filters, conservative recurring signatures, representative/member evidence and consistent selected text/CSV/JSON exports.

## Phase 2 — 2026-10-15

Added typed shared events, JSON Lines, UTC timestamp policy, bounded supported Python tracebacks and original source evidence.

## Phases 0–1 — 2026-10-15

Audited the inherited implementation; corrected parsing/accounting/status and failed-input behavior; guarded side effects; added report/database path safety, transactional issue snapshots and automated regressions.

Inherited authors and unresolved release rights are recorded in [docs/ATTRIBUTION.md](docs/ATTRIBUTION.md). Detailed commands and measured results are in [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md).

