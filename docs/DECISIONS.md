# Technical decisions

## Approved architecture

- **Integrated Option A:** preserve General Log Analysis and add FIX Investigation as a separate mode in the same application.
- Keep current text/JSONL contracts and generic `Event`/`ParseIssue` semantics.
- Use separate FIX data contracts; do not assign a synthetic severity to FIX messages.
- Store FIX data in the existing SQLite database, linked to existing analysis runs and source revisions.
- Use an additive transactional schema migration; preserve legacy tables and rows.

Phase headings preserve the sequence of decisions. The current workflows are described in the [architecture](ARCHITECTURE.md) and [FIX contract](FIX_INVESTIGATION.md).

## Phase 1 decisions

- FIX 4.4 only (`8=FIX.4.4`), one message per physical line.
- Accept SOH wire framing and pipe-delimited synthetic/readable samples. Pipe samples are not wire-level FIX messages.
- Preserve tag order, repeated values, unknown tags, raw decoded message text, and source line references.
- Require unique framing tags 8, 9, 35, and 10. Keep explorable messages with incomplete fields. Ordinary sequence progression requires a unique valid tag 34 and a valid endpoint pair.
- Validate BodyLength and CheckSum only for SOH framing. Do not make wire-validity claims for pipe samples.
- Preserve FIX timestamps as raw strings; normalization is deferred until format/timezone policy is explicitly supported.
- Use schema version 3 and separate FIX message, issue, and session-analysis tables.
- Include `fix44-v1` in revision options. Active general and FIX source revisions cannot share a run ID.

## Phase 2 session decisions

- Session identity uses source revision, FIX version, and two unique, nonempty and distinct endpoint IDs. Session grouping uses their unordered pair and direction uses their ordered pair. Partial evidence has no assigned direction. Same endpoint pairs reused by multiple connections inside one capture remain indistinguishable.
- Sequence analysis follows one source's physical line order, with independent state per direction. Independent source line numbers do not define cross-file chronology.
- Sequence gaps and repeated numbers are observations. A unique PossDupFlag of `Y` and a unique parseable OrigSendingTime support a possible retransmission. Preserve the raw values for review.
- Gap Fill requires MsgSeqNum to equal known expected state and NewSeqNo to advance. Reset mode applies when GapFillFlag is absent or uniquely `N` and ignores incoming MsgSeqNum. NewSeqNo must advance the expected value or establish an initial baseline. Repeated GapFillFlag values are ambiguous and leave state unchanged, including when all values are identical.
- Use `fix-session-v2` for Phase 3.9B.1 derived analysis. Preserve source revisions and imported rows. Interpret previously persisted sequence eligibility at read time from the extracted endpoints and sequence number.
- Heartbeat interval observations require valid, nondecreasing SendingTime values across observed Heartbeats; no missed-heartbeat conclusion is made.
- Logon, Logout, and Reject are evidence observations, not proof of session establishment, transport close, or business outcome.
- Phase 2 introduced the session rules and dashboard. Phase 3 added the FIX CLI and reports.

## Phase 3.4 report data decisions

- Findings and messages remain scoped to one explicit source revision and one explicit session bucket. No implicit session selection or cross-source merge is allowed.
- Direction filters require both exact SenderCompID and TargetCompID. Explicit message IDs must all validate against the selected scope or the report build fails as a whole.
- Report pages use Store limits. Full raw message evidence is preserved; if it exceeds configured `max_line_chars`, report generation fails explicitly rather than truncating it.
- Findings reuse Phase 2 certainty and explanation. No severity classification or protocol-violation inference is added.
- Phase 3.4 introduced in-memory report data and terminal previews. Phase 3.5 added file formats and destination management, and Phase 3.6 added downloads.

## Phase 3.5 rendering decisions

- Keep renderers independent from report builders and CLI; the four report models share JSON, CSV, TXT, and safe file-writing APIs.
- JSON and TXT use UTF-8 without BOM and LF line endings. CSV uses UTF-8 without BOM and CRLF record endings. Formula-leading CSV strings receive a reversible apostrophe prefix and a `csv_escaped_fields` marker.
- CSV uses fixed report-specific columns, one summary row, and one data row per finding, observation, or message. Nested structures use deterministic compact JSON cells.
- Require explicit format and destination together. Require an existing output parent and a matching extension. Refuse overwrites and protect source, database, and project configuration paths.
- Render and size-check the complete UTF-8 output before staging, then atomically publish with a no-clobber hard link. Do not fall back to an in-place or overwrite-capable write.
- Phase 3.6 added the dashboard controls for these same formats.

## Phase 3.9B.2 database access decisions

- Recover only null v3 FIX metadata with a parser-validated value and matching raw and ordered evidence. Use the same recovery to upgrade v2 or repair an existing v3 database. Mark affected completed analysis stale without recomputing findings during repair.
- Open FIX CLI inspection and report generation through an SQLite read-only snapshot. Require an explicit database path for upgrade and refresh. Refresh requires one source revision and a current schema.

## Phase 3.9B.3 dashboard selection decisions

- Use stored message IDs for FIX Message Explorer options and format their labels from those same rows. Retain a selected ID only while it belongs to the current source revision, session, filters and page. Set the first current ID in Streamlit session state before rendering when the prior ID is unavailable. Clear selection and evidence for an empty result.
- Apply the same supported Streamlit state update to two confirmed selector mismatches. An unavailable FIX direction pair falls back to All directions. An unavailable General group falls back to the first group in the current page.
- Apply ERROR/CRITICAL inside the existing pinned General selection before ordering by selection position and applying the preview limit. Reuse the returned rows for the timeline and text summary and use the selection aggregate for the total error count.

## Phase 3.9B.4 FIX terminal decisions

- Render FIX CLI text at the stdout or stderr boundary. Keep trusted formatting and escape embedded control characters and literal backslashes in evidence and diagnostics. Use backslash escapes for characters outside the destination encoding.
- Keep report serialization and database access outside terminal rendering. Report files stay UTF-8 with their existing schemas and write protections. An output write failure remains a command failure and does not retry a database operation or report write.

## Phase 3.9B.5 FIX discovery and download decisions

- Use ordered SQL pages and counts for capture sessions, current report revisions, and distinct message and finding types. Session and source selectors store their full IDs. Direction selectors store endpoint pairs. A page or scope change that excludes the current identity uses a valid choice on the new page.
- Keep message and finding type discovery scoped to the selected source and session. Evidence and report queries intersect the active filters, including direction, and can return empty results.
- Apply the dashboard byte cap to serialized UTF-8 before keeping report bytes in session state. Evict ready state when the scope or request changes, the cap becomes smaller than the cached payload, or generation fails.
- An explicit message report needs at least one positive stored ID. Reject duplicates and out-of-scope IDs as a single invalid request. Keep ordinary filtered and paged empty results valid.

## Phase 3.9B.6A FIX report consistency decisions

- Write a source-specific generation UUID to the existing v3 `store_settings` table within each actual analysis rebuild transaction. Retain the identity when analysis is reused. For completed legacy rows, use the recorded analysis time until the next supported rebuild creates a token.
- Read the generation and every report input inside one pinned read-only SQLite snapshot. Close it before serialization. Read current analysis again before storing or displaying a new or cached ready payload. A change in generation or eligibility requires a new Generate action.
- Keep native browser downloads bound to the bytes published during the last validated dashboard run. External edits can become visible on a later rerun. An idle tab and clicking an existing download button do not trigger freshness checks.

## Phase 3.8E.1 FIX CLI limit decision

- Use the same `ResourceLimits` instance for the CLI's preview default, displayed and accepted `--limit` range, and read-only Store. Validate the range before opening the database. The standard CLI keeps its 100-row preview and 200-row maximum.

## Phase 3.7 acceptance decision

- Accept the verified Windows source checkout for local, offline investigation and private demonstrations with synthetic evidence. Reuse the Phase 3.9C browser evidence because the dashboard and report renderers match the checkout verified there. The latest automated baseline is Phase 3.8E.1.
- Close the approved local development roadmap. Current installed-wheel and hosted CI verification remain open. Public redistribution, publication and deployment remain unauthorized while upstream permission is unresolved. [Acceptance evidence and scope](RELEASE.md#phase-37-final-technical-acceptance)

## Phase 4.2A local branding decision

- Use **LogLens** with the subtitle **Log & FIX Investigation Dashboard**. Use **LogLens — Log Analysis & FIX Protocol Investigation Dashboard** on the resume. The proposed GitHub repository name is `loglens`.
- Keep the `log_analyzer` package, the `log-analyzer-local` distribution and the existing CLI entry points. Retain SQLite schema v3, `fix-session-v2`, report contracts and dependency constraints.
- Credit Swarananjali and Nandini for the original Log Analyzer Dashboard and preserve the attribution and provenance records. Upstream redistribution permission remains unresolved. The owner approved local branding only.

## Permanent scope boundary

No live connectivity, broker/exchange operations, orders, automated certification, full protocol compliance, cloud service, multi-user system, or AI predictions.
