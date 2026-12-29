# FIX investigation contract

## Supported workflow

Import FIX 4.4 captures in the LogLens dashboard and inspect them there or through the FIX CLI. Session summary, sequence investigation, findings export and message export are available as bounded terminal previews, explicit CLI report files or dashboard downloads. Both export paths support JSON, CSV and TXT. The report builders read bounded storage pages and preserve imported evidence.

## Input and preserved evidence

- FIX 4.4 only; tag 8 must be first and equal `FIX.4.4`.
- One message per physical line. SOH framing is supported; pipe is for readable synthetic samples and receives no wire-level framing claim.
- The decoded raw line, delimiter, ordered tag/value pairs, source label, and line span are preserved. Unknown/repeated tags are retained.
- Messages missing valid session identity fields remain explorable and are placed in an explicit partial/unassigned bucket.
- Parser issues retain category, explanation, raw evidence, and source line.
- Additional extracted session fields include 36 NewSeqNo, 123 GapFillFlag, 45 RefSeqNum, 371 RefTagID, 372 RefMsgType, and 373 SessionRejectReason.

## Session identity and ordering

An identified session key is a SHA-256 of source revision ID, BeginString, and the sorted SenderCompID/TargetCompID pair. A direction is the ordered sender-to-target pair. Findings from independent source revisions cannot merge. Without a connection identifier, separate simultaneous connections that reuse the same endpoint pair inside one capture cannot be distinguished; the dashboard labels the grouping as identified within the capture.

Session identity requires one nonempty value for each endpoint tag and two distinct endpoints. Partial evidence has no assigned direction. Reports and filters use exact endpoint pairs and preserve the raw tags. The existing message eligibility flag describes ordinary sequence progression and also requires a unique valid positive MsgSeqNum. A parsed message with valid endpoints and missing or repeated MsgSeqNum can still contribute session evidence. An invalid numeric MsgSeqNum that the parser rejects remains a source-linked parser issue in the unassigned bucket.

Each source is processed in physical line order. Sequence state is separate for each direction. No cross-file chronology is inferred from timestamps. The first valid MsgSeqNum establishes a baseline and creates no preceding-gap claim.

## Observation rules

- Ordinary sequence above the next expected value creates a `sequence_gap` observation and advances expected state. It is not proof of message loss.
- A previously observed MsgSeqNum creates a `repeated_sequence` observation. A unique PossDupFlag of `Y` and a unique OrigSendingTime parseable under the local timestamp rule support a possible retransmission. Missing, malformed or ambiguous values and PossDupFlag `N` supply no such combined support. Original values remain available in the evidence.
- An unseen lower sequence creates `out_of_order`, based on capture line order, and does not rewind the expected value.
- A Sequence Reset with GapFillFlag `Y` is accepted only when MsgSeqNum equals the known next expected sequence and NewSeqNo advances beyond it. It then sets the next expected value to NewSeqNo.
- Reset mode applies when GapFillFlag is absent or `N`. Incoming MsgSeqNum is ignored; a valid NewSeqNo must advance the known next expected value. If no baseline exists, a positive NewSeqNo establishes one.
- Repeated GapFillFlag values, including identical values, produce an invalid Reset observation and leave sequence state unchanged. The original ordered occurrences are retained. A Reset with an invalid flag rejected by the parser remains an evidence-linked parser issue.
- Invalid or unverifiable Sequence Reset messages leave state unchanged. These rules follow the FIX Session Layer Sequence Reset definitions and preserve evidence without asserting peer acceptance ([FIX Session Layer, June 2020](https://www.fixtrading.org/wp-content/uploads/download-manager-files/FIX_Session_Layer_June_2020.pdf)).
- Logon, Logout, Reject, and Heartbeat messages create observations, not proof of a completed transport lifecycle. Heartbeat intervals are included only for parseable and nondecreasing SendingTime values across observed Heartbeats. Missed heartbeats are not inferred.
- Parser issues and messages with incomplete identity are linked to source spans and remain unassigned when a trustworthy session/direction cannot be established.

## Storage and user flow

SQLite schema version 3 adds selected Sequence Reset/Reject fields and `fix_investigations`, `fix_sessions`, and `fix_findings`. Derived analysis is deterministic, versioned, cached by source revision, and atomically replaced. Findings reference message IDs, related message IDs, or parser issue IDs and retain source line numbers.

The active analysis rules are `fix-session-v2`. Report builders require completed analysis under those rules. Derived rows are rebuilt for one source revision when needed and completed current results are reused. Message reads derive eligibility from the extracted endpoints and sequence number, including for previously persisted rows. This interpretation requires no schema change or eligibility backfill.

Choose **FIX Investigation**, upload a `.fix`, `.log` or `.txt` capture, and select a session bucket. Filter the message explorer and findings by the available direction and type controls. Inspect the stored message ID, physical line, raw message and ordered tags. Sessions, messages and findings are paginated. The dashboard imports new captures. Use the FIX CLI to inspect captured revisions after import. Both share `.runtime-tmp/fix-investigations.db` under the checkout by default, or under the working directory for an installed package. CLI `--database` selects an existing store.

## FIX command line

Use the project environment's Python for these commands. Run `python -m log_analyzer fix --help` for the command list.

- `fix sources` — list source revision, source label, run ID, import status, active status, message count, and parser issue count.
- `fix sessions --source REVISION_ID` — list identified sessions and partial/unassigned evidence buckets, directions, and finding counts.
- `fix investigate --source REVISION_ID --session SESSION_KEY [--limit N]` — display session summary, first/last observed messages, finding counts, and a bounded findings preview.
- `fix findings --source REVISION_ID [--session SESSION_KEY] [--type FINDING_TYPE] [--limit N --offset N]` — page findings with evidence references and physical lines.
- `fix message --source REVISION_ID --message-id MESSAGE_ID` — show message fields, original ordered tags, parser warnings, and authoritative raw input. Related finding IDs are shown when completed current analysis exists.
- `fix report session --source REVISION_ID --session SESSION_KEY` — build and preview the session summary.
- `fix report sequence --source REVISION_ID --session SESSION_KEY [--sender-comp-id SENDER --target-comp-id TARGET] [--finding-type TYPE]` — build and preview the sequence investigation.
- `fix report findings --source REVISION_ID --session SESSION_KEY [--sender-comp-id SENDER --target-comp-id TARGET] [--finding-type TYPE] [--limit N --offset N]` — build a bounded in-memory findings export report.
- `fix report messages --source REVISION_ID --session SESSION_KEY [--sender-comp-id SENDER --target-comp-id TARGET] [--message-id ID ...] [--limit N --offset N]` — build a bounded in-memory message export report; explicit IDs are validated against source/session/direction.

Each report command also accepts `--format json|csv|txt --output PATH` to render and save one report. Omit both options to retain the terminal preview. The format is explicit and the extension must match it; existing destinations are never overwritten.

Use the exact source and session identifiers printed by `sources` and `sessions`. Inspection and report commands read one pinned SQLite snapshot in read-only mode on schema v3. Supply `--database PATH` after the final subcommand to select another existing database. A missing database is an error. Supported older schemas require an explicit upgrade. Newer or inconsistent schemas are rejected. `sources` and `message` can read imported evidence before analysis. `sessions`, `investigate`, `findings`, and all four report commands require completed `fix-session-v2` analysis. Report-file output writes only the requested artifact.

The commands with `--limit` use the Store preview size and maximum page size. In the standard CLI, the default is 100 rows and the inclusive range is 1–200. Noninteger or out-of-range values exit with code 2 before opening the database. Use zero-based `--offset` with sources, sessions, findings and paged findings or message exports. To page past the `investigate` findings preview, use `fix findings`.

### Terminal display

FIX terminal output uses the destination stream's encoding. Unicode characters that the stream can represent, including direction arrows, remain readable. Unsupported characters appear as visible escapes such as `\u2192` or `\U0001f600`. A stream without a usable encoding declaration defaults to UTF-8.

FIX evidence and diagnostics render embedded control characters visibly. SOH delimiters display as `\x01`, embedded newlines as `\n`, and literal backslashes as `\\`. For example, an actual ESC and the literal text `\x1b` display as `\x1b` and `\\x1b` respectively. Terminal line breaks and indentation generated by the CLI remain readable. Inline JSON fields keep standard JSON escape syntax. The terminal view is escaped for display. Stored evidence and explicit JSON, CSV and TXT files use their existing representations.

Usage errors remain on stderr and FIX operation diagnostics keep their existing output routing. An immediate stdout I/O failure produces a stderr diagnostic and exit code 1 when stderr is available. A completed database transaction or published report remains in effect if subsequent terminal output fails.

### Explicit database maintenance

~~~powershell
python -m log_analyzer fix upgrade --database DATABASE_PATH
python -m log_analyzer fix refresh --database DATABASE_PATH --source REVISION_ID
~~~

`upgrade` opens an existing database for supported schema changes and structured FIX metadata recovery. A previously upgraded v3 database can be repaired through the same command. It reports the prior and resulting schema versions, recovered fields and affected investigations. Affected completed investigations are marked stale. Run `refresh` for each affected source whose findings you need. `refresh` requires a current schema and one source revision. It reports whether it rebuilt or reused current analysis. The dashboard keeps its writable import and investigation workflow. See [storage](STORAGE.md#versioned-sqlite-migration-and-compatibility) for recovery and WAL behavior.

## Session summary report schema version 1

`build_fix_session_report(store, source_id, session_key)` returns a `FixSessionSummaryReport` dataclass. `to_dict()` returns the corresponding JSON-compatible structured object for later renderers. The report type is `fix_session_summary`; the schema version is `1`. Its top-level fields are `metadata`, `session`, `message_statistics`, `session_events`, `sequence_investigation`, `all_findings`, `investigation_warnings`, and `limitations`.

`metadata` contains UTC generation time, application version when available, source label/identifier, source revision, import run ID, session scope and key, and Phase 2 rules version. `session` records BeginString, canonical endpoint pair, directions, key, identification status, and ambiguity classification. Message statistics contain total, grouped message types and directions, parser issue and session-ineligible counts, and first/last messages in physical capture order.

Session event groups contain observed Logon, Logout, Heartbeat, Reject, and valid or invalid Sequence Reset findings. Their structured `details` retain available Logon parameters, Reject references/Text, heartbeat interval metadata, and reset fields. Missing optional values remain null. The sequence section groups gap, repeated, out-of-order, invalid/missing sequence, and reset findings. All gap observations are listed as unresolved because Phase 2 does not establish resolution; this is not a message-loss conclusion.

Every report finding retains finding ID/type/certainty/explanation, direction, source label and revision, physical source line, message/related-message/parser-issue IDs, expected/observed sequences, safe structured details, and a raw-evidence reference. Full raw messages are not copied into the summary; use `fix message` for message evidence. Warnings are added only for detected incomplete identities, missing optional event fields, unusable/out-of-order Heartbeat timestamps, parser/sequence validation findings, or unavailable version metadata. Limitations record the source-line ordering rule and, for identified sessions, inability to distinguish concurrent same-ID connections.

The builder requires a completed current Phase 2 analysis and reads messages/findings in bounded pages. It does not run analysis, change the schema, or modify stored raw messages. `fix report session --source REVISION_ID --session SESSION_KEY` prints a bounded terminal preview unless explicit format/output options are provided.

Example terminal preview (synthetic session):

```text
Report: fix_session_summary schema 1
Session: SESSION_KEY (identified_within_capture)
Endpoints: CLIENT ↔ VENUE
Directions: CLIENT → VENUE; VENUE → CLIENT
Messages: 17; parser issues: 0; ineligible: 1
Session events: Logon=1, Logout=1, Heartbeat=2, Reject=1, SequenceReset=4
Sequence observations: gaps=2, repeats=1, out-of-order=1, invalid/missing=3
No report file was written.
```

## Sequence investigation report schema version 1

`build_fix_sequence_report(store, source_id, session_key)` returns `FixSequenceInvestigationReport`; `to_dict()` returns a JSON-compatible structure. Its report type is `fix_sequence_investigation`, schema version `1`. Top-level fields are `metadata`, `session`, `directions_included`, `filters`, `statistics`, `sequence_gaps`, `repeated_sequences`, `out_of_order`, `invalid_or_missing_sequences`, `sequence_resets`, `all_observations`, and `empty_state_message`. It reuses the Phase 3.2 metadata/session identity dataclasses and current Phase 2 rules version.

Each sequence observation wraps the existing stored finding and carries the session key, sequence value, source/revision/line/message/issue references, raw-evidence reference, direction, and related-message IDs/lines. Gaps include a missing range only when the stored expected value is positive and the observed value is greater. Repeats preserve related message and source line plus PossDupFlag/OrigSendingTime when present; they are not labeled confirmed retransmissions. Out-of-order findings retain expected/observed context. Invalid/missing MsgSeqNum observations expose whether the parsed message was eligible for sequence analysis; parser issues without a stored message are marked ineligible.

Sequence Reset entries preserve stored mode, NewSeqNo, original expected/observed context, validation result, and state effect. `sequence_reset` is valid and applied only when Phase 2 stored `state_applied=true`; `invalid_sequence_reset` is invalid and not applied. The report does not reinterpret Reset semantics.

Statistics use unique stored finding identifiers as the total. Gap, repeated, and out-of-order counts are disjoint. Invalid/missing MsgSeqNum counts include only `invalid_sequence` and `missing_sequence`; valid/invalid Sequence Reset counts include `sequence_reset` and `invalid_sequence_reset`, so an invalid Reset is not counted again as invalid/missing MsgSeqNum. Direction and finding-type counts group the same unique observations after filters. Counts are derived from Phase 2 findings, not raw-message rescans.

The builder accepts both sender and target CompID filters together and validates that direction against the selected session. `finding_type` accepts only sequence finding types. It never combines source revisions. A valid selection with no matching sequence findings returns zero counts and an empty-state message. The CLI preview shows at most ten observations; the structured report retains all matching observations read in bounded pages. Full raw messages remain available through `fix message`.

```powershell
python -m log_analyzer fix report sequence --source SOURCE_REVISION_ID --session SESSION_KEY
python -m log_analyzer fix report sequence --source SOURCE_REVISION_ID --session SESSION_KEY --sender-comp-id CLIENT --target-comp-id VENUE --finding-type sequence_gap
```

Sequence gaps remain observations, not proof of message loss.

## Findings and message export data schema version 1

`build_fix_findings_export_report(store, source_id, session_key, *, sender_comp_id=None, target_comp_id=None, finding_type=None, limit=None, offset=0)` returns `FixFindingsExportReport`. `build_fix_messages_export_report(store, source_id, session_key, *, sender_comp_id=None, target_comp_id=None, message_ids=None, limit=None, offset=0)` returns `FixMessagesExportReport`. Both expose `to_dict()` and use report metadata with UTC generation time, application version when available, source label/revision, import run, selected session, and current Phase 2 rules version. Both require completed current Phase 2 analysis and reject unknown source/session selections.

Findings selection is one source revision and one required session bucket, optionally narrowed to an exact direction and exact stored finding type. Records reuse the existing `ReportFinding` identifier/type/certainty/explanation, direction, source/revision, physical source line, message/related message/parser issue IDs, expected/observed sequence values, structured details, and raw-evidence reference. No severity field is created and no finding meaning is reclassified. `total_matching_findings` describes the complete filtered selection; `exported_finding_count` describes the bounded page selected by `limit` and `offset`. Results are deterministic in source-line then finding-ID order.

Message selection is one source revision and one required session bucket, optionally narrowed to an exact direction. Callers may request bounded source-line pages or provide explicit message IDs. An explicit selection must contain at least one unique positive integer ID, all IDs must belong to the selected source/session/direction, and the request fails as a whole on any mismatch. The ID count may not exceed `limit`, and offset must be zero. Records preserve line span, session identity/status, direction, FIX fields, timestamps, ordered/repeated/unknown tag pairs, delimiter and complete original raw message.

No raw message evidence is truncated. If one stored raw message exceeds configured `max_line_chars`, the builder raises a clear error and does not return a partial report. Default page size follows Store preview limits and the maximum is `max_page_size`. Terminal previews display at most ten records, only bounded tag excerpts, and never print full raw messages. Empty selections and empty requested pages have distinct messages. The Phase 3.4 builders do not create files; optional rendering/writing is documented below.

## Rendering and file export version 1

`log_analyzer.fix_report_renderers` exports `render_fix_report_json(report)`, `render_fix_report_csv(report)`, `render_fix_report_txt(report)`, `render_fix_report(report, format)`, and `write_fix_report(report, output_path, format, *, protected_inputs=(), max_bytes=...)`. All four report categories share these functions; they do not depend on Streamlit.

JSON is deterministic sorted-key UTF-8 without a BOM, indented, and ends with LF. CSV has a category-specific stable header, one summary row, then one row per finding/sequence observation/message. Nested fields use compact deterministic JSON cells. CSV is UTF-8 without BOM and uses CRLF record endings. Cells beginning with spreadsheet formula characters are prefixed with one apostrophe and the column names are listed in `csv_escaped_fields`; remove exactly that prefix for listed cells to recover originals. TXT is UTF-8 plain text with no ANSI styling. Ordered tags use JSON pair arrays; the complete original raw message is represented as a reversible JSON string. Control characters are visibly escaped in all TXT labels/evidence strings.

The CLI requires `--format` and `--output` together. Output parents must already exist, output suffixes must match the format, and files are never overwritten. The destination cannot resolve to the imported source, SQLite database/sidecars, or protected project configuration/attribution files. After serialization, the complete UTF-8 payload is checked against Store `max_export_bytes`, 200 MiB by default. The writer stages it beside the destination and publishes it with an atomic no-clobber hard link. Temporary staging files are removed after success or failure. A filesystem without hard-link support cannot publish the report.

```powershell
python -m log_analyzer fix report session --source SOURCE_REVISION_ID --session SESSION_KEY --format json --output session.json
python -m log_analyzer fix report sequence --source SOURCE_REVISION_ID --session SESSION_KEY --format csv --output sequence.csv
python -m log_analyzer fix report findings --source SOURCE_REVISION_ID --session SESSION_KEY --format txt --output findings.txt
python -m log_analyzer fix report messages --source SOURCE_REVISION_ID --session SESSION_KEY --format json --output messages.json
```

## Dashboard report downloads

The FIX Investigation dashboard now offers four report tabs: session summary, sequence investigation, findings export, and message export. Each supports JSON, CSV, and TXT via the same `fix_reports` builders and `fix_report_renderers.render_fix_report()` used by the CLI. No dashboard-specific report construction or serialization is used.

The dashboard pages source revisions with completed analysis under the current rules and the sessions in the selected revision. Capture investigation also pages sessions and discovers message types and finding categories across the selected session. Evidence and reports respect active filters, including the exact selected direction. Findings and message report pages support a bounded limit and offset.

For an explicit message export, enter at least one positive ID. The dashboard accepts comma-separated decimal IDs and rejects blank, malformed, duplicate, or out-of-scope selections as a whole. A valid filtered or paged request can still return zero rows. Reports show both the total matching and included counts.

Reports generate only after the user presses **Generate**. Each generation reads current analysis and evidence from one pinned read-only SQLite snapshot, then closes it before serialization. The dashboard compares the resulting UTF-8 byte length to `max_download_bytes`, 5 MiB by default, before caching or offering the download. It accepts payloads at the limit and clears the ready state after rejecting a request. Because serialization happens first, the cap does not bound peak memory.

A ready report is tied to its request and analysis generation. Before publishing it, the dashboard checks that generation again on a fresh read. Rerunning the dashboard reuses a ready report for the same current generation and request. When the generation changes or becomes unavailable, a rerun withdraws the old ready report.

Streamlit download buttons receive UTF-8 bytes, `application/json`, `text/csv`, or `text/plain`, and safe filenames derived from source and session identifiers. Clicking an already rendered button serves the bytes from its last validated run without a rerun. An external rebuild can leave that earlier download visible while the browser is idle. Stored evidence and report schemas are preserved.

Phase 3.9C browser downloads and freshness verification retained locally in `verification_artifacts/phase_3_9c/acceptance.md`

## Validation limits

BodyLength and CheckSum are checked for SOH framing. The local workflow supports offline capture investigation. Live FIX connectivity, order execution, automated certification and full protocol compliance are outside scope. Times remain raw strings except for the narrowly validated UTC-shaped SendingTime used to calculate observed heartbeat intervals. Recovery and migration have synthetic verification coverage. Compatibility with arbitrary real historical stores remains unverified.
