# Implementation plan

Phase entries preserve their original verification records. [Project status](PROJECT_STATUS.md) tracks current behavior and the next approval.

**The approved local development roadmap is complete.** Phase 3.7 passed with documented limitations. Earlier entries retain the status and results recorded in each phase.

## Phase 4.1 — GitHub publication readiness audit

The owner accepted the read-only audit. Publication is blocked pending an applicable upstream license or written redistribution permission. The public GitHub repository contains an earlier upgraded snapshot. The local checkout has no Git history. Future synchronization requires separate owner approval.

## Phase 4.2A — Local LogLens rebranding

The approved local work applies the LogLens identity to the dashboard, CLI help, package description and active guides while retaining the existing technical identifiers and original credits. [Implementation and verification](PROJECT_STATUS.md#phase-42a-verification)

## Phase 1 — FIX parser, data model, and SQLite foundation

**Status: complete.**

- Parse one FIX 4.4 message per physical line with SOH or pipe delimiters.
- Preserve ordered tag/value pairs, raw message, and source line.
- Extract selected fields and map initial message type labels.
- Report malformed input and keep FIX records separate from generic events.
- Add an additive transactional schema migration and bounded `Store.import_fix_sources()` path.
- Associate FIX records with existing analysis runs and source revisions; prevent active general/FIX modes from sharing one run ID.
- Add parser, storage, migration, and general workflow regression tests.
- Phase 1 recorded focused acceptance in `PROJECT_STATUS.md`. Subsequent phases recorded full-suite passes.

## Phase 2 — Session investigation and dashboard

**Complete.**

- Implemented source-revision-scoped session identity and per-direction source-line ordering; cross-source ordering is not inferred.
- Implemented direction-aware sequence state, Gap Fill and Reset modes, and invalid-reset nonmutation.
- Added qualified gap, repeated-sequence, out-of-order, Logon, Logout, Reject, Heartbeat, parser-issue, and incomplete-identity findings with source/message evidence references.
- Added a dedicated FIX Investigation dashboard with session selection, bounded message/finding pages, raw tags and selected evidence.
- Added synthetic investigation, migration, rollback, filtering, and dashboard coverage. The full suite passed **416 tests**; see `PROJECT_STATUS.md` for commands and results.

## Phase 3.1 — FIX CLI foundation

**Complete.**

- Extended the existing `log-analyzer` entry point and enabled `python -m log_analyzer fix`.
- Added bounded source/session lists, explicit session investigation, paginated finding inspection, and individual message evidence inspection.
- Reused the Phase 2 analyzer and storage APIs; added bounded source/session/message lookup methods.
- Made the FIX dashboard and CLI share a persistent FIX-only store by default.
- Focused regression: **35 passed**. Full regression: **422 passed, 0 failed, 0 skipped**; see `PROJECT_STATUS.md` and `RELEASE.md`.

## Phase 3.2 — FIX reports and final validation

**Complete.**

- Added a version 1 structured report with source/run metadata, session identity, message statistics, lifecycle events, sequence observations, evidence references, applicable warnings, and limitations.
- Added a pure in-memory report builder that reads bounded pages and does not persist report artifacts or mutate imported evidence.
- Added `fix report session` with a bounded terminal preview. Phase 3.5 later added JSON, CSV and TXT rendering.
- Focused report/CLI validation: **15 passed**. Full regression suite: **431 passed, 0 failed, 0 skipped**; see `PROJECT_STATUS.md` and `RELEASE.md`.

## Phase 3.3 — FIX sequence investigation reports

**Closed.**

- Added a version 1 sequence report that reuses stored Phase 2 findings without recalculating sequence state.
- Added gap ranges, repeated-message/PossDup references, out-of-order context, invalid/missing sequence eligibility, and applied/rejected reset effects.
- Added disjoint category counts, unique finding totals, grouped direction/type counts, exact direction/type filtering, and an empty-report state.
- Added the `fix report sequence` terminal preview. Focused report/CLI validation: **20 passed**. Full regression suite: **436 passed, 0 failed, 0 skipped**; no warnings were reported.

## Phase 3.4 — FIX findings and message export data

**Closed.**

- Added reusable version 1 in-memory findings and message report models/builders in `fix_reports.py`.
- Findings preserve Phase 2 meaning/evidence; selection is source/session scoped with optional exact direction/type filters and bounded pages.
- Message records preserve full raw evidence, session/direction metadata, ordered/repeated/unknown tag pairs; explicit message IDs are validated against scope.
- Refuse a raw message beyond configured `max_line_chars`; never truncate message evidence.
- Added bounded `fix report findings` and `fix report messages` previews. No file rendering/downloads or schema changes.
- Focused Phase 3.4 plus Phase 3.1–3.3/FIX regressions: **74 passed**. Full suite: **441 passed, 0 failed, 0 skipped**; no warnings. CLI help checks passed.

## Phase 3.5 — JSON, CSV, and TXT rendering

**Closed.**

- Added independent deterministic renderers for the session summary, sequence investigation, findings export, and message export report models.
- JSON is UTF-8 without BOM, sorted-key, indented, and newline-terminated. CSV uses fixed schemas, a summary row plus observation/finding/message rows, JSON-encoded nested values, UTF-8 without BOM, CRLF rows, and reversible formula-cell markers. TXT is plain UTF-8 with safe visible control-character escapes and complete message evidence.
- Added `write_fix_report()` and `--format {json,csv,txt} --output PATH` to all four report commands. Existing previews remain unchanged when both are omitted.
- Output requires an existing parent and matching extension, refuses overwrite, protects source/database/config paths, applies the existing byte budget, stages complete output, and atomically publishes without replacing an existing destination.
- Focused renderer/Phase 3.4 tests: **29 passed**. Phase 3.1–3.5 regression set: **98 passed**. Full suite: **465 passed, 0 failed, 0 skipped**; no warnings.

## Phase 3.6 — FIX dashboard report integration

**Closed.**

- Added a dedicated report download area inside FIX Investigation with source revision selection, bounded paged session selection, and four report-category tabs.
- JSON, CSV, and TXT downloads reuse the existing report builders and `render_fix_report()`; no dashboard-specific serialization or temporary report files.
- Added direction/type filters, findings limit/offset, and bounded-page or explicit-ID message selection. Explicit IDs retain the builder's all-or-nothing scope validation.
- Generation requires an explicit button click. Payloads are cached by full request settings and unrelated reruns do not rebuild. Streamlit download buttons use correct MIME types and safe deterministic filenames.
- Focused dashboard integration and existing FIX dashboard tests: **17 passed**. Full suite: **481 passed, 0 failed, 0 skipped**; no warnings.

## Phase 3.8A — responsive layout corrections

**Complete with a documented native-sidebar limitation.**

- Resolved AUD-01 by keeping six General metrics in two rows of three and four FIX metrics in two rows of two. Concise labels and metric help text preserve the original values and meaning.
- Partially resolved AUD-02 with explicit Streamlit `initial_sidebar_state="auto"` and a sidebar collapse hint. Small-screen initial views collapse the sidebar; a manually expanded sidebar still overlays most of narrow content. No unsupported CSS/JavaScript workaround was introduced.
- Browser-checked both modes at 1440×900, 1280×720, 768×1024, 390×844, and 360×800. Metric labels remained visible; mobile metrics stack vertically. An isolated runtime was used; the pre-existing app on port 8501 was left untouched.
- Focused dashboard set: **32 passed**; tightened exact FIX metric test: **1 passed**. Full suite: **481 passed, 0 failed, 0 skipped**, no warnings. Detailed test/runtime notes are in `PROJECT_STATUS.md`.
- Phase 3.7 and broader Phase 3.8 remain open.

## Phase 3.8B — FIX Investigation usability improvements

**Complete.**

- Added human-readable labels and evidence-based summaries for FIX finding categories and message types, with neutral fallbacks that preserve unknown codes and stored evidence.
- Replaced raw diagnostic dictionaries in primary dashboard views with labeled, readable tables. Full technical details remain available in named advanced-detail expanders; optional missing values have a clear fallback.
- Reworded dashboard report guidance and builder errors for users, keeping the current analysis-rule scope explicit.
- Added focused regressions for General diagnostics, FIX summary counts and labels, unknown/custom types and categories, and dashboard report errors.
- Focused dashboard/diagnostic tests: **78 passed**. Full suite: **491 passed, 0 failed, 0 skipped**, no warnings.
- Browser-verified General and FIX views at 1440×900, 1280×800, 768×1024, 390×844, and 360×800. Both modes had no page-width overflow; the FIX summary table had no horizontal overflow. General empty search and a FIX session-summary JSON download were verified with synthetic data. Browser console had no warnings or errors.
- Phase 3.7 and broader Phase 3.8 remain open.

## Phase 3.8C — frontend polish and accessibility

**Complete with documented native-framework limitations.**

- Resolved AUD-07 with compact source headings, path-context disambiguation, a 72-character display bound, and the full original path inside source details. Internal source identity remains unchanged.
- Resolved AUD-08 with a shared count-label helper for FIX session and report-session selectors.
- Added filtered, bounded text/table alternatives for General severity, per-source error/warning, and UTC timeline charts. Added an explicit empty-timeline explanation.
- Focused tests: **92 passed**. Full regression: **498 passed, 0 failed, 0 skipped**, no warnings, 52.34 seconds.
- Browser-checked both modes at 1440×900, 1280×720, 768×1024 (Chromium actual 769×1025), 390×844, and 360×800. No document-width overflow; narrow FIX report tabs scroll internally. Browser console had no warnings/errors.
- Keyboard-checked mode selection, file upload, message-type filtering, tabs, advanced details, Generate, and report-download focus. Normal-text contrast measured 18.11:1 in the main view and 14.22:1 in the sidebar. The Streamlit focus ring measured 2.21:1 on the main dark background, below 3:1. No unsupported CSS workaround was added; screen-reader compatibility and formal WCAG conformance remain unverified.
- Phase 3.7 and broader Phase 3.8 remain open. Phase 3.8D/E were not started.

## Phase 3.9B.1 — FIX Investigation Correctness

**Complete.** Resolved REV-01, REV-09 and REV-10 using the existing parser, Store, investigation and report paths. The `fix-session-v2` rules reject ambiguous Reset flags and qualify possible retransmission evidence. Partial identity and ordinary sequence eligibility agree across consumers, including legacy eligibility flags interpreted at read time.

The synthetic fixture retained its 18 messages, 2 parser issues, 2 buckets and 17 findings. The combined run passed 186 tests and the full regression passed 524 tests with zero failures, zero skips and no reported warnings. See [project status](PROJECT_STATUS.md#phase-39b1-verification) for commands and findings.

## Phase 3.9B.2 — Database Migration and CLI Read-only Safety

**Complete with documented limitations.** REV-02 recovers recoverable v3 fields from parser-validated historical evidence. REV-05 separates read-only FIX CLI inspection and report export from explicit `upgrade` and `refresh` operations. Recovery and migration are transactional and keep schema v3, rules `fix-session-v2`, and the current report schemas.

Combined verification passed 213 tests. The full regression passed 546 tests with zero failures, zero skips and no reported warnings. Synthetic databases covered v2 migration, v3 repair, rollback, repeated operations and uncheckpointed WAL. Real historical database compatibility remains unverified. [Verification and commands](PROJECT_STATUS.md#phase-39b2-verification)

## Phase 3.9B.3 — Dashboard Functional Correctness

**Complete with documented limitations.** AUD-09 uses stored message IDs and a current-page fallback to synchronize the FIX explorer label and evidence. Chromium also confirmed the related direction and General group mismatches resolved by AUD-09A and AUD-09B. REV-03 applies the error predicate to the active selection before limiting the General timeline preview.

Seven new cases passed. The combined run passed 196 tests and the full run passed 553 with zero failures, zero skips and no reported warnings. Browser verification covered the affected workflows at three measured viewports. Phase 3.9C later completed the full responsive and download matrix. [Verification and commands](PROJECT_STATUS.md#phase-39b3-verification)

## Phase 3.9B.4 — CLI Reliability and Terminal Safety

**Complete with documented limitations.** REV-04 centralizes FIX terminal encoding and visibly renders embedded controls and unsupported characters. Read-only inspection, explicit database maintenance, and UTF-8 report-file contracts were preserved.

Redirected Windows subprocesses verified UTF-8, CP1252, ASCII and CP437. All four report categories produced identical JSON, CSV and TXT files under UTF-8 and CP1252 stdout in controlled comparisons. Combined checks passed 184 tests and the full suite passed 570 with zero failures, zero skips and no reported warnings. Native terminal sessions were outside the verification. [Verification and commands](PROJECT_STATUS.md#phase-39b4-verification)

## Phase 3.9B.5 — FIX Discovery, Export Limits and Validation

**Complete with documented limitations.** REV-06 covers full-scope type and finding discovery and navigation to later sessions and report revisions. REV-07 enforces the download cap before caching serialized bytes. REV-08 rejects empty and invalid explicit message selections as a whole.

Chromium verified record 201, session 101 and source revision 201, plus oversized rejection and explicit-ID state changes. The full suite passed 588 tests with zero failures, zero skips and no reported warnings. Phase 3.9C later completed responsive and download acceptance. [Verification and commands](PROJECT_STATUS.md#phase-39b5-verification)

## Phase 3.9B.6 — Integration and Cross-component Verification

**Historical verdict: remediation required.** All 13 previously accepted functional corrections passed targeted verification, including dashboard and CLI report parity for equivalent inputs. The phase confirmed two defects in FIX dashboard cache freshness and report snapshot consistency. Phase 3.9B.6A subsequently resolved both.

The phase ran 46 targeted tests and reused the accepted 588-test full-suite result. Historical integration findings and evidence retained locally in `verification_artifacts/phase_3_9b_6/integration-verification.md`

## Phase 3.9B.6A — Report Snapshot Consistency and Cache Freshness

**Complete with documented limitations.** INT-01 ties cached reports to the committed investigation generation. INT-02 reads and builds each report in one pinned read-only SQLite snapshot. A check against current analysis after serialization withholds superseded reports. Native download controls serve their last validated bytes until the dashboard reruns.

Chromium verified invalidation after a real repair and refresh, then reused the newly generated report on an unrelated rerun. Controlled SQLite interleavings and same-clock rebuild tests passed. The full suite passed 597 tests with zero failures, skips or reported warnings. Verification and commands retained locally in `verification_artifacts/phase_3_9b_6a/report-consistency.md`

## Phase 3.9C — Final Regression and Browser Acceptance

**Accepted and closed with documented limitations.** The isolated full suite passed 597 tests in 349.19 s. Chromium verified both analysis modes at all five viewports, successfully uploaded the FIX fixture at 390 × 844, and delivered 15 downloads with byte-for-byte renderer parity. Invalid selection, byte-cap and cache rebuild checks passed. The temporary listener was released, and the existing verification files were preserved. Acceptance report retained locally in `verification_artifacts/phase_3_9c/acceptance.md`

## Phase 3.8E — Documentation closeout

**Accepted and closed with documented limitations.** Resolved REV-11 by aligning setup, FIX CLI and dashboard report workflows, storage versions and release limitations with the implemented behavior. Checked CLI help and a disposable preview/file walkthrough, and reused the accepted browser verification. This phase identified DOC-01. [Closeout checks](PROJECT_STATUS.md#phase-38e-documentation-closeout)

## Phase 3.8E.1 — CLI limit contract alignment

**Complete.** Resolved DOC-01 across all six FIX commands that accept `--limit`. Help and validation share the Store's configured page limits, with a standard 100-row default and 200-row maximum. Focused verification passed 179 tests and the full suite passed 651. [Verification and commands](PROJECT_STATUS.md#phase-38e1-verification)

## Phase 3.7 — Final technical release acceptance

**Passed with documented limitations.** The accepted local source checkout is ready for investigation and private demonstrations using synthetic evidence. The latest regression passed 651 tests. The earlier 15-download Chromium matrix still applies because the later implementation change was confined to FIX CLI pagination. All 17 confirmed findings are resolved. Current installed-wheel and hosted CI evidence remain open. Public redistribution, publication and deployment remain unauthorized. [Technical acceptance and evidence](RELEASE.md#phase-37-final-technical-acceptance)

## Deferred and out of scope

Live FIX connections, trading/order execution, broker/exchange connectivity, automated certification, complete FIX compliance, all FIX versions/extensions, missed-heartbeat conclusions without explicit rules, AI prediction, cloud hosting, and multi-user architecture.
