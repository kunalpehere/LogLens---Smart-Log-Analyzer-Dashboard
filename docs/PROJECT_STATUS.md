# Project status

## Current phase

**Phase 4.3 — GitHub publication blocked.** The portfolio README and ignore rules were updated locally, and publication-facing verification notes use portable paths. GitHub reported the new public target as empty with its default branch configured as main. Upstream licensing and redistribution permission remain unresolved. Publication stopped before Git initialization, staging, commit, or push.

The standalone FIX toolkit roadmap is cancelled. Application code, test files, dependencies, attribution, provenance, and historical verification artifacts were preserved.

The local review found 115 candidates with `rg --files --hidden --no-require-git --no-ignore-parent --no-ignore-global`. The targeted content scan found no credential patterns or machine-specific paths in that set. A local Markdown renderer checked the README title, tables, and code blocks. All 95 local links in the candidate set resolved.

Using the verified Python 3.12 interpreter, seven `--help` invocations succeeded. The README's General example ran as `python -B main.py tests/fixtures/events.jsonl --format jsonl --naive-policy reject --export json --report-dir <temporary-report-directory> --database <temporary-db>`. It created the temporary SQLite database and a JSON export with three selected events. The accepted Phase 3.7 and 4.2A results remain the regression and browser evidence.

## Prior local acceptance

**Phase 4.2A — Local LogLens rebranding complete.** LogLens uses the subtitle **Log & FIX Investigation Dashboard**. Phase 3.7 remains the accepted local technical baseline with 651 passing regression tests, 17 resolved findings and 15 verified Chromium downloads. The owner accepted the Phase 4.1 audit. Upstream redistribution permission remains unresolved.

## Phase 4.2A verification

- Applied the brand to the Streamlit page title, main heading and subtitle, General and FIX CLI help, dashboard launcher, package description, README and active guides. Preserved the package and distribution names, CLI entry points, SQLite schema v3, `fix-session-v2`, report formats and schemas, resource limits and pinned dependencies.
- Compared five source help outputs with their pre-change versions, covering the main script, module entry point, FIX help, FIX report help and launcher. Options and syntax matched. Byte comparisons preserved the original logs, reports, attribution, upstream provenance and 42 historical verification files.
- The focused pytest run passed **96 tests in 40.79 seconds**, with zero failures or skips. Headless Chrome verified the LogLens browser title, visible dashboard heading and subtitle in both modes. Synthetic uploads yielded 9 General events and 18 FIX messages, 2 parse issues and 17 findings. The temporary browser and Streamlit processes exited and both listeners closed.
- Built the private wheel offline and installed it in a disposable environment that reused the existing pinned dependencies. Verified the wheel description and distribution name, three installed help commands, 10,048 General CLI events, 48 General dashboard events and loopback server startup. The installed check exercised FIX help. The synthetic FIX upload used the source checkout.

Verification used CPython 3.12.4. The commands below ran in disposable locations. `$ep` is the verified interpreter, `$scratch` is the temporary root and `$venvPython` is the disposable environment's interpreter. The source browser check used the local Streamlit server and a temporary Chrome profile.

```powershell
& $ep -B -m pytest -q -p no:cacheprovider --basetemp "$scratch\pytest" tests/test_dashboard.py tests/test_phase2_fix_dashboard.py tests/test_phase3_fix_cli.py tests/test_phase6_release.py
& $ep -B -m streamlit run dashboard.py --server.address=127.0.0.1 "--server.port=$port" --server.headless=true --browser.gatherUsageStats=false
& $ep -B -m build --wheel --no-isolation --outdir "$scratch\dist"
& $ep -B -m pip --python $venvPython install --no-index --no-deps --ignore-installed $wheel
& $venvPython -B $installedCheckScript
```

The full regression and browser matrix remain Phase 3.7 baseline evidence. A full installed FIX workflow, hosted CI for this checkout, arbitrary historical databases and screen-reader operation remain unverified. The proposed next phase is **4.2B — Upstream redistribution permission**, subject to owner approval. Git synchronization, repository rename and publication remain pending.

## Phase 3.7 final technical acceptance

- Reconciled the latest 651-test full regression and 179-test focused results with their recorded JUnit results. The earlier Chromium acceptance covers 15 downloaded reports, both modes across five viewports, and the 390 × 844 FIX upload. The 16 help invocations, 21 runnable FIX examples and 99 link checks belong to Phase 3.8E. [Consolidated evidence and the 17 findings](RELEASE.md#phase-37-final-technical-acceptance)
- The current implementation, fixtures and configuration matched all 94 compared files from the tested 3.8E.1 checkout. The only implementation and test differences from the 3.9C checkout are the accepted FIX CLI limit correction and its focused tests. The 15 retained browser downloads matched their recorded sizes and hashes. Phase 3.7 used the existing regression and browser results.
- Verified CPython 3.12.4 and SQLite 3.45.3 in the existing environment. The 68 constrained package versions matched their pins and `python -m pip check` reported no broken requirements. A current FIX CLI help check reported the expected 100-row default and 200-row maximum. No verification server was launched. The recorded verification process IDs and listeners were absent on recheck.
- This closeout updated six documentation files and checked 128 internal Markdown links. Project databases, original evidence, dependencies, attribution, upstream provenance, all 42 verification files and the original independent review were preserved. There is no blocker within the approved local scope. Real historical databases, the current installed wheel, hosted CI and screen-reader operation remain outside the recorded verification. Public redistribution, publication and deployment remain unauthorized. [Acceptance boundaries](RELEASE.md#acceptance-boundaries)

## Phase 3.8E.1 verification

- DOC-01 arose because the CLI used a 1,000-row parser limit while the standard Store capped pages at 200. Help, validation and the read-only Store now share the same `ResourceLimits` instance.
- The contract applies to `fix sources`, `fix sessions`, `fix investigate`, `fix findings`, `fix report findings` and `fix report messages`. The standard CLI defaults to 100 rows, accepts 1–200 and rejects out-of-range values with exit code 2 before opening SQLite. There is no new configuration surface.
- Focused verification passed **179 tests in 206.54 s**, with zero failures or skips and no reported pytest warnings. All six commands covered help, limits of −1, 0, 1, 199, 200, 201 and 1,000, and consistent failure diagnostics. A disposable non-default configuration verified a preview size of 2 and a cap of 201 through help, validation and the read-only Store. Out-of-range values opened no snapshot. The valid test requests left the disposable database unchanged.
- The single full regression run passed **651 tests in 468.55 s**, including 54 new regression cases, with zero failures or skips and no reported pytest warnings. SQLite schema v3, `fix-session-v2`, report schemas, resource budgets, dashboard code and dependencies were unchanged. All 42 prior verification artifact files, project database files, evidence, attribution, provenance and the original independent review matched their prior hashes. The browser acceptance matrix was not repeated.

Both pytest runs used CPython 3.12.4 from the verified `.r` environment and an isolated checkout with separate temporary output directories. `$ep` is the interpreter and `$external` is the disposable runtime root.

```powershell
& $ep -B -m pytest -q -p no:cacheprovider --basetemp "$external\focused" --junitxml "$external\focused.xml" `
  tests/test_phase3_fix_cli.py tests/test_phase39b2_fix_database.py `
  tests/test_phase39b4_cli_terminal_safety.py tests/test_phase1_fix_storage.py tests/test_phase4_storage.py `
  tests/test_phase3_fix_exports.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_renderers.py
& $ep -B -m pytest -q -p no:cacheprovider --basetemp "$external\full" --junitxml "$external\full.xml"
```

## Phase 3.8E documentation closeout

- Reconciled the Phase 3.9A REV-11 findings with the current CLI, dashboard and storage contracts. The documentation distinguishes terminal previews, explicit CLI files and browser downloads, and distinguishes read-only FIX inspection from explicit database maintenance. Phase 3.8D's functional discrepancies were addressed through the Phase 3.9 work. Its historical audit verdict is retained.
- In CPython 3.12.4, 16 help invocations completed successfully, covering General/module entry points, Streamlit run, the FIX command groups and all FIX subcommands. The current CLI parser accepted 21 runnable FIX examples. All 99 checked local Markdown links resolved. A synthetic session-summary walkthrough produced a preview without a file and a valid explicit JSON export without changing the disposable database bytes. Dashboard download verification comes from the accepted Phase 3.9C run. No regression suite, browser acceptance or installed-package build was repeated.
- **Historical DOC-01 reproduction.** Paged FIX help advertised up to 1,000 rows while the default Store enforced 200. On a disposable v3 database, `fix sources --database PATH --limit 200` exited 0, while `--limit 201` exited 2 with `Invalid FIX source page request`. [Phase 3.8E.1 correction](#phase-38e1-verification)
- Native sidebar overlay, internal scrolling, limited focus contrast, unverified screen-reader behavior, serialization memory and idle-browser freshness limits remain. Real historical database compatibility, a fresh installed-wheel check for the current revision, and hosted CI remain unverified. Public redistribution remains unauthorized while upstream licensing and permission are unresolved. [FIX contract](FIX_INVESTIGATION.md) · [Release setup and gates](RELEASE.md) · [Attribution](ATTRIBUTION.md)

## Phase 3.9C verification

- The single isolated regression run passed **597 tests in 349.19 s**, with zero failures, errors, skips or reported pytest warnings. The General fixture retained 9 events, 6 errors, 1 warning, 0 rejected lines and 1 source. The FIX fixture retained 18 messages, 2 issues, 2 buckets and 17 findings.
- Chromium completed all 15 native downloads. The General export and all four FIX report categories matched their shared renderers byte for byte in JSON, CSV and TXT. Invalid requests withheld ready downloads. A report exceeding the configured test byte cap was rejected, and the first browser rerun after a real repair and rebuild withdrew the stale report. Download inventory retained locally in `verification_artifacts/phase_3_9c/download-inventory.md`
- Both modes were checked at all five accepted viewports. The FIX fixture uploaded successfully at 390 × 844. No page-level horizontal overflow or browser console warnings or errors were observed in the settled views. The accepted native Streamlit sidebar, internal scrolling, focus contrast and idle-browser freshness limitations still apply.
- No new functional defect was confirmed. SQLite schema v3, FIX rules and report schemas were verified, and all 25 prior verification files matched their hashes. The application and tests were unchanged, the temporary server and launcher exited, and the listener on port 62421 was released. Acceptance report and commands retained locally in `verification_artifacts/phase_3_9c/acceptance.md`

## Phase 3.9B.6A verification

- INT-01 associates a ready FIX report with the request and the completed analysis generation used to build it. Each rebuild commits a new UUID in the existing v3 `store_settings` table alongside the derived rows. Analysis reuse retains the generation. Legacy current rows work without a backfill and acquire UUIDs on their next rebuild.
- INT-02 uses a pinned read-only SQLite snapshot for the generation, analysis metadata and report evidence. After the snapshot closes and serialization finishes, every new or cached candidate is checked against current committed analysis before it is offered. A changed or unavailable generation clears ready state. The existing byte cap and explicit-ID validation still apply.
- Three new regressions reproduced the pre-fix failures. Nine focused tests and 117 combined tests passed. A frozen-clock rebuild changed generation without advancing `analyzed_at`. A controlled rebuild between finding pages kept both rows in the original snapshot and withheld the superseded payload. The post-serialization rebuild test also withheld the payload. Connection closure was verified on success, oversize rejection and builder failure.
- The single full run passed **597 tests in 272.76 s**, with zero failures, skips or reported pytest warnings. Focused and combined runs took 6.95 s and 100.17 s respectively.
- Chromium withdrew the old JSON download on the first rerun after a real CLI repair and rebuild, kept the same report scope, and showed a regeneration message. The new report omitted the old missing-metadata warning. An unrelated rerun reused the new bytes. A format change removed the old ready button. The server and launcher exited and port 54056 was released. Chromium, concurrency and regression evidence retained locally in `verification_artifacts/phase_3_9b_6a/report-consistency.md`
- Dashboard and CLI JSON matched across all four FIX report categories apart from generation time. The FIX fixture retained 18 messages, 2 issues, 2 buckets and 17 findings. The General fixture retained 9 events, 6 errors, 1 warning, 0 rejected lines and 1 source. All 20 historical reports and previous verification evidence matched their recorded hashes.
- Freshness is checked at the end of generation and on reruns. An idle browser can retain its last rendered download control after external changes. Clicking that native control serves the previously published bytes without a rerun.

## Phase 3.9B.6 verification

- The integration run passed **46 tests in 126.04 s**, with zero failures, zero skips and no reported pytest warnings. It covered all 13 accepted corrections across FIX investigation, historical recovery and read-only access, dashboard selection and timeline, terminal encoding and safety, and discovery and export validation. The accepted 588-test full-suite result was reused.
- Dashboard and strict-CP1252 CLI outputs agreed for all four same-scope FIX JSON report categories after excluding only the generated timestamp. Message ID, source line, raw evidence, ordered tags, findings, and report metadata were preserved. The FIX fixture retained 18 messages, 2 issues, 2 buckets and 17 findings. The General fixture retained 9 events, 6 errors, 1 warning, 0 rejected lines and 1 source. Its filtered dashboard timeline and both exports agreed on three errors.
- **INT-01, Medium.** Chromium still offered the byte-identical old session summary after CLI metadata repair marked the selected revision stale and explicit refresh rebuilt it between dashboard reruns. The old report carried a missing Reject metadata warning absent from the current CLI report. Clicking Generate again produced the current report. The FIX dashboard's cache request keys omit the analysis generation. A dashboard rerun while the source was stale cleared the old ready state, and a refresh that reused the same analysis legitimately retained it.
- **INT-02, Medium.** A controlled repair and refresh between two finding-page reads yielded one dashboard-style session summary with one pre-rebuild Reject and one post-rebuild Reject. The same interleaving with the CLI's read-only snapshot on a WAL database kept both rows from the first generation. The dashboard invokes report builders with its writable Store, whose reads can open separate connections.
- No application or test changes were made. Proposed remediation is to bind each dashboard report build and cache entry to one checked analysis generation and one read-only SQLite snapshot. The isolated Chromium server and launcher exited, and port 52153 was released. The historical reports, prior Chromium evidence, dependency files, attribution and provenance were preserved. Reproductions, matrix and commands retained locally in `verification_artifacts/phase_3_9b_6/integration-verification.md`

## Phase 3.9B.5 verification

- REV-06 replaced first-evidence-page discovery with bounded SQL pages of distinct values and exact scoped counts. Capture sessions and eligible report source revisions use ordered pages and stable stored IDs. Source eligibility is applied before counting or paging. Message and finding type options are scoped to the source revision and session. Direction and type filters intersect when retrieving evidence and reports.
- REV-07 checks the serialized UTF-8 payload against `max_download_bytes` before caching or offering a download. A report at the exact cap is accepted. Oversize and failed requests show an error without ready state. Changing a report request discards the previous ready payload for that kind. The cap is checked after serialization, so it does not establish a peak-memory bound.
- REV-08 requires at least one positive stored message ID in explicit mode. The dashboard rejects blank or malformed input. The shared builder rejects empty collections, duplicates, out-of-range IDs and out-of-scope selections as a whole. An ordinary page beyond the matching rows can still produce a valid empty report.
- The original dashboard hid the type and finding first seen at record 201, limited capture selection to 100 of 101 sessions, and omitted a completed source at revision position 201. The browser verified the later evidence, session and source in the corrected app. It rejected a 363,578-byte JSON summary under a 16,384-byte test cap, rejected blank and mixed-scope explicit selections, and prepared a valid one-ID export. The temporary server exited and released port 58116. Chromium evidence retained locally in `verification_artifacts/phase_3_9b_5/browser_evidence/chromium-regression.md`
- Four expected pre-fix assertions failed in 18.12 s with 14 deselected. A pre-fix AppTest probe also accepted a 4,945-byte payload under a 64-byte limit and produced an empty ready export for blank IDs. The corrected focused run passed 18 tests in 18.01 s. The first combined run passed 190 and failed one in 232.08 s because an existing assertion expected the former Python parsing diagnostic. The targeted rerun passed in 23.06 s after updating that assertion to the specific dashboard validation message.
- The single full suite passed **588 tests in 610.55 s**, with zero failures, zero skips and no reported warnings. The run included the General dashboard and CLI, FIX read-only access, terminal encoding, and the 18 new regression cases.
- The existing FIX fixture retained 18 messages, 2 parser issues, 2 buckets and 17 findings, with original raw evidence, schema v3 and `fix-session-v2` preserved. The disposable browser store passed its SQLite integrity and foreign-key checks. All 20 historical reports matched the inventory hashes. Phase 3.9B.3 evidence, dependency manifests, attribution and provenance were preserved.

### Phase 3.9B.5 test commands

These ran in a disposable project copy. `$reviewPython` is the verified `.r\Scripts\python.exe`, and `$external` is the disposable parent directory. Each run used its own pytest temporary root and external bytecode configuration.

~~~powershell
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\before" tests/test_phase39b5_fix_discovery_exports.py -k 'late_message or session_101 or oversized_download or blank_and_invalid' --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\focused" --junitxml "$external\focused.xml" tests/test_phase39b5_fix_discovery_exports.py --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\combined" --junitxml "$external\combined.xml" tests/test_phase2_fix_dashboard.py tests/test_phase3_fix_dashboard_reports.py tests/test_phase3_fix_renderers.py tests/test_phase3_fix_cli.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_exports.py tests/test_phase39b1_fix_correctness.py tests/test_phase39b2_fix_database.py tests/test_phase39b3_dashboard_correctness.py 'tests/test_phase39b4_cli_terminal_safety.py::test_command_matrix[cp1252]' tests/test_phase39b4_cli_terminal_safety.py::test_terminal_io_failure_after_commit_does_not_repeat_refresh tests/test_phase3_dashboard.py tests/test_phase3_integration.py tests/test_phase4_storage.py
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\message-validation" --junitxml "$external\message-validation.xml" tests/test_phase3_fix_dashboard_reports.py::test_dashboard_explicit_message_ids_are_validated_as_one_selection --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\full" --junitxml "$external\full.xml"
~~~

## Phase 3.9B.4 verification

- REV-04 reproduced on strict CP1252 stdout. `sessions`, `investigate`, `findings` and `message` each returned exit 2 when an unrepresentable arrow was printed. The original session report preview returned 0. The new strict CP1252 regression also failed on a synthetic Unicode source label before the fix.
- A common FIX terminal writer uses the destination stream encoding and shows unsupported characters as visible escapes. A single-line renderer escapes embedded C0 and C1 controls, DEL, bidi formatting and Unicode line separators. It distinguishes literal backslashes from escaped controls and shows SOH as `\x01`. Application formatting and inline JSON syntax remain readable. Argument errors retain stderr and operational diagnostics retain their existing routing.
- Redirected Windows subprocesses passed the command and diagnostic matrix in UTF-8, CP1252, ASCII and CP437. Direct stream tests covered CR/LF, null, tabs, backspace, ANSI-style sequences, SOH, and literal escape-like values. A broken stdout after a refresh returned 1 and reported the I/O problem on stderr. The refresh committed once.
- Frozen-time comparisons of all four FIX report categories and all three file formats matched byte for byte under UTF-8 and CP1252 stdout. Output protections were exercised using disposable paths. The original FIX fixture retained 18 messages, two parser issues, two buckets and 17 findings. The complete bucket retained 17 messages and the partial bucket one message and two issues. Read-only reinspection matched the revision, message IDs, evidence, metadata, findings, analysis timestamp and database file hashes under all four encodings. The isolated store passed schema v3 integrity checks and retained `fix-session-v2`.
- The first focused run passed 16 tests and failed one in 322.02 s. The protected-path assertion expected different wording from the existing guard. The corrected test, including real file redirection, passed in 12.54 s. The four original Windows CP1252 failures were resolved.
- Combined verification passed 184 tests in 215.25 s. The single full suite passed **570** in **568.22 s**, including 17 new cases beyond the accepted baseline. Both runs had zero failures, zero skips and no reported warnings.
- Development and tests used disposable copies and databases. All 20 historical browser reports matched their recorded hashes. Dependencies, attribution and provenance matched the initial copy. Verification used redirected Windows subprocesses and direct stream tests. Native terminal emulators and encodings outside the four tested are outside the recorded verification.

### Phase 3.9B.4 test commands

Run from the disposable copy with the verified `.r\Scripts\python.exe` in `$reviewPython`. `$external` is the phase's temporary parent. The runs used an external bytecode cache prefix, disabled bytecode writes, and supplied a separate pytest temporary root per run. The original probe used `-B -m log_analyzer fix` with each of `sessions`, `investigate`, `findings`, `message`, and `report session`, the disposable `before.db`, and the appropriate imported source, session or message ID. Only the probe subprocesses received `PYTHONIOENCODING=cp1252:strict`.

~~~powershell
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\before-test" 'tests/test_phase39b4_cli_terminal_safety.py::test_command_matrix[cp1252]' --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\focused" --junitxml "$external\focused.xml" tests/test_phase39b4_cli_terminal_safety.py --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\focused-destination" tests/test_phase39b4_cli_terminal_safety.py::test_report_destination_errors_and_file_redirection --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\combined" --junitxml "$external\combined.xml" tests/test_phase3_fix_cli.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_exports.py tests/test_phase3_fix_renderers.py tests/test_phase3_fix_dashboard_reports.py tests/test_phase39b1_fix_correctness.py tests/test_phase39b2_fix_database.py tests/test_phase39b3_dashboard_correctness.py tests/test_phase3_integration.py tests/test_phase4_runtime.py tests/test_phase5_diagnostics.py
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\full" --junitxml "$external\full.xml"
~~~

## Phase 3.9B.3 verification

- AUD-09 replaced positional FIX Message Explorer options with stored message IDs from the current revision, session, filters and page. The selection retains an eligible ID and otherwise takes the first returned row. An empty result clears the selection and displays no message evidence. The label, ID, source line, raw message and ordered tags refer to the same row.
- Chromium reproduced a stale Logon label above raw type U before the fix. The corrected browser displayed line 3, type U, sequence 4 and ID 3 together after the same filter change. Pagination, direction and type changes, empty and restored results, a partial bucket, capture replacement and an unrelated report format change were verified.
- AUD-09A uses ordered endpoint pairs for FIX Direction. A session change that excludes the current pair resets the direction to All. AUD-09B uses the stable group key for General Inspect group so a page-size change replaces an unavailable group and aligns its label and original evidence. Chromium reproduced and confirmed both corrections. Capture replacement used the correct initial session in the observed workflow.
- REV-03 uses the active stored selection and applies the ERROR/CRITICAL predicate before the bounded timeline preview. The plot and text summary use the same retrieved rows. The caption separates preview count and cap from the total selected error count. Chromium verified 1 error after 25 INFO records, a genuine INFO-only empty state, 25 plotted errors of 30 selected, combined filters, and 6 points for the existing General fixture.
- Chromium checks used actual 1440×900, 768×1024 and 390×844 viewports. Affected selectors operated by keyboard, document width matched each viewport, and no console warnings or errors were recorded. Mobile capture upload automation timed out in this phase, so the synthetic capture was loaded at desktop width before verifying the mobile selector. Phase 3.9C later verified the mobile upload itself. Browser observations retained locally in `verification_artifacts/phase_3_9b_3/browser_evidence/chromium-regression.md`
- The focused regression added seven cases. Four expected assertions failed against the original implementation in 14.13 s, with three deselected. The corrected focused run passed **7** in **20.44 s**. Combined verification passed **196** in **88.57 s**. The single full suite passed **553** in **122.75 s**, with zero failures, zero skips and no reported warnings in the passing runs.
- The General fixture retained 9 events, 6 errors, 1 warning, zero rejected lines and one source. The FIX fixture retained 18 messages, 2 parse issues, 2 session buckets and 17 findings. The complete bucket retained 17 messages and the partial bucket retained one message and two issues. A read-only comparison of isolated run databases matched original FIX message IDs, raw evidence, ordered tags and findings. Schema v3 and rules `fix-session-v2` remain current.
- The 20 historical browser reports matched their inventory hashes. Dependency manifests, attribution, provenance and the existing synthetic fixtures matched the pre-fix copy. The checkout's runtime databases were excluded from testing. The three browser verification launches were stopped and their listener ports were released.

### Phase 3.9B.3 test commands

Run from the corresponding disposable project copy. `$reviewPython` points to the Python executable in the isolated review environment. `$external` is the phase's temporary root. `PYTHONDONTWRITEBYTECODE=1` and an external `PYTHONPYCACHEPREFIX` kept subprocess bytecode outside the checkout. The first command used the original implementation with the new tests.

~~~powershell
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\before-tests" tests/test_phase39b3_dashboard_correctness.py -k 'beyond_first or follows_message or inspect_group' --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\focused" tests/test_phase39b3_dashboard_correctness.py --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\combined" --junitxml "$external\combined.xml" tests/test_phase39b3_dashboard_correctness.py tests/test_dashboard.py tests/test_phase2_fix_dashboard.py tests/test_phase3_dashboard.py tests/test_phase3_fix_dashboard_reports.py tests/test_phase4_storage.py tests/test_phase4_exports.py tests/test_phase5_diagnostics.py tests/test_phase39b1_fix_correctness.py tests/test_phase39b2_fix_database.py
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\full" --junitxml "$external\full.xml"
~~~

## Phase 3.9B.2 verification

- REV-02 recovers the six optional v3 FIX fields from raw messages and matching ordered tags using the current parser. The v2 upgrade includes recovery in its migration transaction. Explicit upgrade also repairs recoverable nulls in previously upgraded v3 databases. Populated fields, ambiguous or absent values, and original imported evidence are preserved. Empty RefMsgType has no structured value on fresh parsing and recovery.
- REV-05 opens FIX CLI inspection and report generation read-only through an escaped SQLite URI and one read snapshot per command. Source listing and raw message inspection work without analysis. Sessions, investigations, findings and reports require completed current results. Missing files, unsupported schemas, and missing or stale analysis produce actionable errors. The SQLite access mode remains read-only during explicit report-file export.
- `fix upgrade --database DATABASE_PATH` migrates or repairs an existing project database. It reports schema and recovery counts and marks affected completed investigations stale. `fix refresh --database DATABASE_PATH --source SOURCE_REVISION_ID` rebuilds or reuses current analysis for that source. It requires a current schema. General storage and the FIX dashboard keep their existing writable workflows. SQLite schema remains v3 and investigation rules remain `fix-session-v2`.
- Disposable v2 and v3 tests passed integrity and foreign-key checks and preserved migration history, source revisions, message IDs, raw messages and ordered tags. Injected failures rolled back migration, repair and refresh. Repeat upgrade/recovery and reuse of current analysis preserved database bytes. The read-only Windows path checks included spaces, a Unicode character and `#`. A live WAL probe read committed uncheckpointed results and matched the main database, WAL and shared-memory hashes before and after export. SQLite locking and sidecar activity depend on database state and filesystem permissions.
- The accepted `fix44_session.log` snapshot matched all six compared sections, including raw evidence and findings. It retained 18 messages, 2 issues, 2 buckets and 17 findings. The identified session retained 17 messages, and the partial bucket retained one message and two issues.
- In the pre-fix run, the two expected regressions failed. The migration checkpoint passed 75 tests with one deselected in 3.59 s. The first CLI/storage checkpoint passed 95 and failed one in 12.33 s because the WAL fixture allowed a checkpoint before inspection. Pinning a fixture read transaction left committed data in WAL. The corrected WAL/provenance tests passed 2 in 0.99 s. The combined run passed **213** in **44.71 s** and the full regression passed **546** in **66.80 s**, with **0 failures, 0 skips and no reported warnings** in either final run. This phase added 22 regression cases.
- The verified interpreter ran the suite in an external copy with matching source imports, working directory and runtime root. Existing project and personal databases were excluded from the copy and were not opened for writes. The 20 historical browser reports matched their recorded hashes. Dependency manifests, attribution, provenance and the synthetic fixture matched the initial copy. No live server was started. Compatibility with real historical databases remains unverified.

### Phase 3.9B.2 test commands

The commands ran from the disposable project copy. `$reviewPython` was the verified `.r/Scripts/python.exe` and `$external` was the parent directory of that copy. Bytecode writes were disabled and the cache prefix was external.

~~~powershell
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\before" tests/test_phase39b2_fix_database.py --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\migration" tests/test_phase39b2_fix_database.py tests/test_phase1_fix_parser.py tests/test_phase1_fix_storage.py tests/test_phase3_fix_reports.py tests/test_phase4_storage.py -k 'not sources_rejects_v2'
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\cli-access" tests/test_phase39b2_fix_database.py tests/test_phase3_fix_cli.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_exports.py tests/test_phase3_fix_renderers.py tests/test_phase39b1_fix_correctness.py --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\wal" tests/test_phase39b2_fix_database.py::test_read_only_subprocess_sees_uncheckpointed_wal_and_snapshot_stays_consistent tests/test_phase39b2_fix_database.py::test_v3_repair_recovers_nulls_and_preserves_ambiguous_and_original_evidence --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\combined" --junitxml "$external\combined.xml" tests/test_phase39b2_fix_database.py tests/test_phase1_fix_parser.py tests/test_phase1_fix_storage.py tests/test_phase2_fix_investigation.py tests/test_phase2_fix_dashboard.py tests/test_phase3_fix_cli.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_exports.py tests/test_phase3_fix_renderers.py tests/test_phase3_fix_dashboard_reports.py tests/test_phase4_storage.py tests/test_phase4_runtime.py tests/test_phase3_integration.py tests/test_phase39b1_fix_correctness.py
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\full" --junitxml "$external\full.xml"
~~~

## Phase 3.9B.1 verification

- REV-01 rejects identical and conflicting repeated GapFillFlag values before they can advance expected sequence. The invalid Reset keeps its source message and ordered tag evidence. Valid Reset and Gap Fill controls and the opposite direction retain their expected behavior.
- REV-09 separates identity and ordinary sequence eligibility. Same, missing, empty and ambiguous endpoints remain unassigned. The dashboard, CLI and reports use exact direction pairs and keep raw endpoint evidence. Existing stored flags are interpreted from extracted fields at read time.
- REV-10 treats repeats as observations. A unique PossDupFlag of `Y` with a unique parseable OrigSendingTime supports a possible retransmission. Missing, invalid and ambiguous evidence is identified without changing sequence progression.
- `fix-session-v2` supersedes `fix-session-v1`. All four report builders refuse stale results. A deliberate analysis on a disposable stale store refreshed derived rows and reused the current result on the next call, with the original revision, message IDs and ordered evidence preserved.
- The synthetic `tests/fixtures/fix44_session.log` capture stayed at **18 messages, 2 parser issues, 2 buckets and 17 findings**. The identified session retained 17 messages. The partial bucket retained one message and two issues. The same two messages remained ineligible. Line 4 now states that PossDupFlag is missing. Line 18 explains the endpoint requirement and carries no assigned direction. Finding types and physical evidence stayed the same.
- The staged pre-fix selection produced five expected failures, and the replay of the malformed OrigSendingTime case failed on its wording assertion. Reset checks passed 46 tests. An intermediate run passed 124 and failed one existing assertion that expected `fix-session-v1`. The version assertion was updated and passed in the next focused run. The combined run passed **186** tests in **154.43 s**. The final partial-bucket dashboard check passed in **21.30 s**. The full suite passed **524** tests in **249.14 s**, with **0 failures, 0 skips and no reported warnings**. This phase added 26 regression cases.
- Tests ran from a disposable external copy with the verified project interpreter and matching source and working directory. Pytest roots and runtime data were outside the checkout. Earlier audit servers were stopped before implementation, and AppTest covered the dashboard without a live server. The database and report schemas, dependencies, attribution and provenance were preserved. No existing database was opened for writes. The eligibility correction needs no persistent backfill.

### Phase 3.9B.1 test commands

Run from the external project copy. `$reviewPython` is the verified `.r/Scripts/python.exe` and `$external` is the parent of the disposable project copy. The runs disabled bytecode writes. The wording, combined, presentation and full runs used an external `PYTHONPYCACHEPREFIX`.

~~~powershell
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\before" tests/test_phase39b1_fix_correctness.py -k 'conflicting or partial_session or bad-time'
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\before-repeat" 'tests/test_phase39b1_fix_correctness.py::test_repeated_sequence_wording_reflects_available_evidence[bad-time]' --tb=short
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\reset" tests/test_phase1_fix_parser.py tests/test_phase1_fix_storage.py tests/test_phase2_fix_investigation.py tests/test_phase39b1_fix_correctness.py -k 'not partial_session and not repeated_sequence_wording'
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\identity" tests/test_phase39b1_fix_correctness.py tests/test_phase1_fix_parser.py tests/test_phase1_fix_storage.py tests/test_phase2_fix_investigation.py tests/test_phase2_fix_dashboard.py tests/test_phase3_fix_cli.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_exports.py tests/test_phase3_fix_renderers.py tests/test_phase3_fix_dashboard_reports.py -k 'not repeated_sequence_wording'
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\wording" tests/test_phase39b1_fix_correctness.py tests/test_phase3_fix_sequence_reports.py tests/test_phase2_fix_investigation.py -k 'repeated_sequence or poss_dup or sequence_report_categories or partial_session'
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\combined" --junitxml "$external\combined.xml" tests/test_phase39b1_fix_correctness.py tests/test_phase1_fix_parser.py tests/test_phase1_fix_storage.py tests/test_phase2_fix_investigation.py tests/test_phase2_fix_dashboard.py tests/test_phase3_fix_cli.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_exports.py tests/test_phase3_fix_renderers.py tests/test_phase3_fix_dashboard_reports.py tests/test_phase3_integration.py tests/test_phase4_storage.py
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\presentation" tests/test_phase39b1_fix_correctness.py::test_dashboard_partial_bucket_shows_unassigned_direction
& $reviewPython -B -m pytest -q -p no:cacheprovider --basetemp "$external\full" --junitxml "$external\full.xml"
~~~

The wording, corrected version assertion and partial-session selection passed **13** tests in **5.83 s**. In the external copy, `& $reviewPython -B phase39b1_fixture_probe.py before` and `& $reviewPython -B phase39b1_fixture_probe.py after` recorded the two fixture snapshots. The comparison covered counts, session membership, ineligible lines, raw evidence, tag order and finding text.

## Earlier implementation and verification records

- General text/JSONL analysis remains available beside an explicit FIX Investigation mode.
- FIX parser/storage foundation is schema version 3, with additive session-analysis tables and extracted Sequence Reset / Reject fields.
- Session keys are scoped to one source revision and the unordered BeginString/SenderCompID/TargetCompID identity. Directional sequence state follows source line order; incomplete identities remain unassigned.
- Added evidence-linked sequence gap, repeated sequence, out-of-order, Sequence Reset, Logon, Logout, Reject, Heartbeat, malformed-sequence, and partial-identity observations. Findings distinguish observations from proven loss, retransmission, or transport state.
- Added bounded FIX session, message, and finding views with raw-message/tag evidence in the dashboard.
- Extended the existing `log-analyzer` CLI with `fix sources`, `fix sessions`, `fix investigate`, `fix findings`, and `fix message`; `python -m log_analyzer fix` uses the same command path.
- FIX inspection uses bounded `Store` queries and previously completed analysis. Current read-only inspection and explicit maintenance are described in the [FIX command contract](FIX_INVESTIGATION.md#fix-command-line).
- FIX dashboard and CLI now share a persistent FIX-only database at `.runtime-tmp/fix-investigations.db`; the CLI also accepts `--database` for another existing store.
- Added an in-memory, versioned `fix_session_summary` report model with source/run metadata, session identity, message-type/direction counts, first/last capture-order references, Logon/Logout/Heartbeat/Reject/Sequence Reset events, sequence findings, applicable warnings, and limitations.
- Report findings retain their IDs, types, explanations, directions, source/revision/line, related message IDs, sequence values, and raw-evidence references without embedding full raw messages.
- Added `fix report session --source REVISION_ID --session SESSION_KEY` as a bounded terminal preview. Report construction requires completed current Phase 2 analysis and does not persist artifacts or mutate imported evidence.
- Added the version 1 `fix_sequence_investigation` report with focused gap, repeated, out-of-order, invalid/missing sequence, and valid/invalid reset observations; filters support one session, an exact direction, and one finding type.
- Sequence report statistics count canonical finding IDs once. Invalid/missing MsgSeqNum counts exclude invalid Sequence Reset findings, which are counted only in the valid/invalid reset totals.
- Added `fix report sequence --source REVISION_ID --session SESSION_KEY` with direction/type filters and a bounded terminal preview; empty selections return a valid zero-count report.
- Added in-memory `FixFindingsExportReport` / `build_fix_findings_export_report()` and `FixMessagesExportReport` / `build_fix_messages_export_report()` APIs reusable by CLI or dashboard code.
- Findings reports preserve Phase 2 meaning, certainty, evidence references, physical lines, related message IDs, expected/observed values, and reset details without adding severity.
- Findings exports support required source/session, exact optional direction/type filters, bounded `limit`/`offset`, and total/exported counts.
- Message exports support required source/session, exact optional direction, bounded pages, and validated explicit message IDs. Records preserve full raw evidence, ordered/repeated/unknown tag/value pairs, source lines, session identity, direction, message fields, and timestamps.
- Raw message evidence is never silently truncated; a message beyond configured `max_line_chars` is rejected. Explicit IDs outside source/session/direction reject the selection.
- Added `fix report findings` and `fix report messages` bounded terminal previews that show evidence references and bounded tag excerpts, without dumping raw messages or creating files.
- Added `log_analyzer.fix_report_renderers` with reusable `render_fix_report_json()`, `render_fix_report_csv()`, `render_fix_report_txt()`, `render_fix_report()`, and `write_fix_report()` APIs for all four report categories.
- JSON uses deterministic sorted-key UTF-8 without BOM and a trailing LF. CSV uses fixed category-specific headers, a summary row plus record rows, deterministic compact JSON in nested cells, UTF-8 without BOM, and CRLF records. Formula-leading cells use the existing reversible apostrophe guard and `csv_escaped_fields` marker.
- TXT includes metadata, scope/filters, counts, evidence references, sequence reset context, and full message evidence as a reversible JSON string; control characters are visibly escaped and no ANSI styling is emitted.
- Added `--format json|csv|txt --output PATH` to each `fix report` category. Existing terminal previews remain the default when both are omitted. File output requires an existing parent, matching extension, stays local, refuses overwrite, validates source/database/config protected paths, stages complete bytes and publishes atomically without clobbering.
- Focused renderer and Phase 3.4 checks: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_renderers.py tests/test_phase3_fix_exports.py` — **29 passed**.
- Phase 3.1–3.5 regression command: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_renderers.py tests/test_phase3_fix_exports.py tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_cli.py tests/test_phase2_fix_investigation.py tests/test_phase1_fix_storage.py tests/test_phase1_fix_parser.py tests/test_phase3_integration.py tests/test_phase2_fix_dashboard.py` — **98 passed**.
- Full suite: `..\.r\Scripts\python.exe -m pytest -q` — **465 passed, 0 failed, 0 skipped**; no warnings were reported.
- Inspected generated JSON, CSV, and TXT files across all four report types in temporary test directories; files parsed/read successfully and preserved the checked evidence. No database schema or dependency changes.
- Added a dedicated FIX report download area with source-revision and paged session selectors plus session summary, sequence, findings, and message report tabs. All categories support JSON/CSV/TXT via the same Phase 3.5 renderers used by the CLI.
- Report builders run after a Generate action. Phase 3.6 introduced request-keyed payload reuse. Phase 3.9B.6A added the generation check for new and cached payloads. Native download buttons still use `on_click="ignore"`.
- Sequence, findings, and message tabs support exact direction filters; sequence/findings include type filters; findings include limit/offset; messages support bounded pages or explicit comma-separated IDs with all-or-nothing builder validation.
- Browser downloads use deterministic sanitized names with source/session IDs, correct JSON/CSV/TXT MIME types, and in-memory UTF-8 bytes. No report file is written to disk, and raw message evidence is included only in the downloaded message report.
- Dashboard tests across all four categories and three formats, plus existing FIX dashboard test: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_dashboard_reports.py tests/test_phase2_fix_dashboard.py` — **17 passed**.
- Full suite: `..\.r\Scripts\python.exe -m pytest -q` — **481 passed, 0 failed, 0 skipped**; no warnings were reported.
- No database schema or dependency changes. Phase 3.7 remains pending.
- Focused Phase 3.4 and Phase 3.1–3.3/FIX regression command: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_exports.py tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_cli.py tests/test_phase2_fix_investigation.py tests/test_phase1_fix_storage.py tests/test_phase1_fix_parser.py tests/test_phase3_integration.py tests/test_phase2_fix_dashboard.py` — **74 passed**.
- Full suite: `..\.r\Scripts\python.exe -m pytest -q` — **441 passed, 0 failed, 0 skipped**; no warnings were reported.
- Help for `fix report`, `fix report findings`, and `fix report messages` completed successfully. No lint/type-check configuration is present in `pyproject.toml`.
- Focused sequence/session report and CLI tests: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_cli.py` — **20 passed**.
- Full regression suite after Phase 3.3: `..\.r\Scripts\python.exe -m pytest -q` — **436 passed, 0 failed, 0 skipped**; no warnings were reported.
- Focused report and CLI tests: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_reports.py tests/test_phase3_fix_cli.py` — **15 passed**.
- Full regression suite after the Windows console preview check: `..\.r\Scripts\python.exe -m pytest -q` — **431 passed, 0 failed, 0 skipped**.
- No database schema or dependency changes were made for the report layer.
- Focused Phase 3.1 plus dashboard/storage/investigation/general CLI regressions: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_cli.py tests/test_phase2_fix_dashboard.py tests/test_phase1_fix_storage.py tests/test_phase2_fix_investigation.py tests/test_phase3_integration.py` — **35 passed**.
- Full regression suite: `..\.r\Scripts\python.exe -m pytest -q` — **422 passed, 0 failed, 0 skipped**.
- Focused Phase 1 and Phase 2 tests: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase1_fix_parser.py tests/test_phase1_fix_storage.py tests/test_phase2_fix_investigation.py tests/test_phase2_fix_dashboard.py` — **34 passed**.
- Post-correction FIX dashboard/investigation check: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase2_fix_dashboard.py tests/test_phase2_fix_investigation.py` — **8 passed**.
- Full regression suite: `..\.r\Scripts\python.exe -m pytest -q` — **416 passed, 0 failed, 0 skipped**.

## Phase 1.1 environment and closure

- Project environment: `..\.r`; CPython 3.12.4.
- Plotly 7.1.0 and Streamlit 1.66.0 match the project requirements; `pip check` reported no broken requirements.
- Previously failing dashboard test: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase5_diagnostics.py -k "dashboard_rules_export_agreement_and_cache_invalidation"` — **1 passed, 42 deselected**. The test resides in `tests/test_phase5_diagnostics.py`.
- Phase 1.1 full suite at closure: **408 passed, 0 failed, 0 skipped**.

## Session-analysis decisions and limitations

- Independent captures are never merged into one directional sequence stream. Same endpoint pairs reused for separate connections inside one capture cannot be distinguished without a connection identifier.
- A first observed sequence establishes a baseline. Sequence jumps are observations, not proof of loss; repeats are not confirmed retransmissions. No ordering is inferred across files.
- Gap Fill requires the current expected `MsgSeqNum` and an advancing `NewSeqNo`. Reset mode ignores incoming `MsgSeqNum` and requires `NewSeqNo` to advance. Invalid resets leave state unchanged.
- Heartbeat intervals are reported only between parseable, nondecreasing SendingTime values for observed Heartbeats. No missed-heartbeat conclusion is produced.
- FIX import remains a local capture workflow. Full FIX compliance, live connectivity, and disambiguation of concurrent same-ID connections are outside scope.
- The extracted project has no `.git` directory. Existing provenance details and release-rights limitations remain as recorded in `docs/ATTRIBUTION.md` and `docs/RELEASE.md`.

## Roadmap completion and remaining limits

Phase 3.7 closed the approved local technical roadmap. Phase 4.2A completed the subsequent owner-authorized local rebranding. Further work requires owner approval. Public redistribution remains unauthorized while upstream licensing and permission are unresolved.

## Phase 3.8A — responsive layout corrections

- AUD-01 resolved: General Log Analysis summaries render six metrics in two rows of three; FIX Investigation summaries render four metrics in two rows of two. Concise labels preserve the same values and expose short explanations through metric help text.
- AUD-02 partially resolved: explicitly selected Streamlit's supported `initial_sidebar_state="auto"` and added a narrow-screen collapse hint. At 390 px and 360 px, the sidebar starts collapsed and the main content uses the full viewport. If a user manually expands the native sidebar, it overlays most of the content; Streamlit 1.66 provides no supported app-level overlay/width control, and no custom CSS/JavaScript workaround was added.
- Focused dashboard regression set, run with the project interpreter and external temporary app/test data roots: `tests/test_dashboard.py`, `tests/test_phase2_fix_dashboard.py`, `tests/test_phase3_dashboard.py`, and `tests/test_phase3_fix_dashboard_reports.py` — **32 passed**. The tightened exact FIX metric assertion was then run separately — **1 passed**.
- Full suite, run with the project interpreter and external temporary app/test data roots: **481 passed, 0 failed, 0 skipped**; no warnings were reported.
- Browser verification used an isolated source copy and fresh external runtime at `http://localhost:8502`, with project sample logs and `tests/fixtures/fix44_session.log`. General and FIX summary labels were checked at 1440×900, 1280×720, 768×1024, 390×844, and 360×800. No content overflow was observed; for the 768-wide override the browser reported `innerWidth=769` and document width matched it. At mobile widths the metrics stack vertically and remain readable. The expanded-sidebar overlay limitation was confirmed.
- The 8502 app remains running with its data under `%TEMP%\log-analyzer-phase38a-54d0188504914c088d2ab198f5a64be3`. Port 8501 was occupied by a pre-existing app and was left untouched.
- No parser, schema, dependency, release, or unrelated feature changes. Phase 3.7 and broader Phase 3.8 remain open.

## Phase 3.8B — FIX Investigation usability improvements

- AUD-03 resolved: FIX finding categories and message types have human-readable labels and concise evidence-based explanations. Unknown/custom message types retain their raw code and receive a neutral label; unknown finding categories keep their stored evidence and use a neutral fallback.
- AUD-04 resolved: the primary General Log Analysis diagnostics and FIX finding summary use readable labeled tables. Complete technical dictionaries and row-level details remain available in named Advanced diagnostic details expanders; missing optional values display as “Not available”.
- AUD-05 resolved: removed Phase 2 implementation wording from the dashboard's report-builder failure message and updated report guidance to explain current-rule scope and explicit generation.
- AUD-06 resolved: added/updated regression coverage for table summaries, unknown fields/categories, FIX type labels and filtering, and user-facing report errors.
- Focused command (project interpreter; Phase 3.8B dashboard and diagnostic test files): **78 passed**. Full suite: **491 passed, 0 failed, 0 skipped**; no warnings were reported. The full suite completed in 115.40 seconds.
- Browser verification used the live project at `http://localhost:8504` with the synthetic `tests/fixtures/fix44_session.log` capture. The General mode empty search showed a clear no-matches state; its primary diagnostic summary displayed labels and values. FIX showed 18 messages, 2 parse issues, 2 session buckets, and 17 findings; human-readable categories, the selected finding's raw FIX evidence, and custom message-type filtering were inspected. Session summary generation reported readiness and the JSON browser download completed.
- Both modes were measured at 1440×900, 1280×800, 768×1024, 390×844, and 360×800. Document width matched viewport width at every size; the FIX summary table had no internal horizontal overflow. At 390px and 360px the sidebar was collapsed and the main view filled the viewport. Chromium reported 769×1025 for the requested 768×1024 override.
- Browser console showed no warnings or errors. Keyboard navigation and color contrast were not formally audited. The browser download saved the synthetic session report to the user's Downloads folder.
- The fresh Streamlit process (PID 24140) remains running on localhost:8504. Its isolated runtime is `%TEMP%\log-analyzer-phase38b-7d88dd437498434094e35054f78423c0`. Other running application instances were not stopped.
- No parser, database schema, dependency, CLI, or report-schema changes. Phase 3.7 and broader Phase 3.8 remain open.

## Phase 3.8C — frontend polish and accessibility

- AUD-07 resolved: source expander headings now use compact filenames. Duplicate basenames include path context and a stable disambiguating suffix when needed. Long display labels are bounded to 72 characters. The original source path is shown inside the expanded source details; source IDs, filtering, and evidence references still use the original identity.
- AUD-08 resolved: FIX session selectors and report-session selectors use singular/plural forms for message and issue counts, including zero, one, and many.
- General Log Analysis charts now have concise severity text, a bounded per-source errors/warnings table, and a bounded UTC timeline summary with totals and time range. Summaries use the current filtered selection. A selection with no errors gets an explicit no-points explanation; a zero-event selection retains the existing no-matches feedback and does not render stale charts. No chart was added to FIX Investigation because that view has no charts.
- Focused tests: **92 passed**, no warnings. The selection covered `tests/test_dashboard.py`, `tests/test_phase3_dashboard.py`, `tests/test_phase2_fix_dashboard.py`, `tests/test_phase3_fix_dashboard_reports.py`, and `tests/test_phase5_diagnostics.py` and ran through the project interpreter with isolated temporary pytest/runtime roots.
- Full regression: **498 passed, 0 failed, 0 skipped**, no warnings, **52.34 seconds**. Seven tests were added beyond the 491-test baseline.
- Browser verification used the fresh isolated app at `http://localhost:8505` and synthetic `tests/fixtures/investigation.log` and `tests/fixtures/fix44_session.log` captures. General severity summaries agreed with active data: the fixture showed its severity counts, an INFO-only selection showed `INFO: 1`, and the timeline explained the no-error state. A no-match filter showed zero metrics and explicit feedback. Source headings were compact and the full source path appeared after keyboard expansion.
- FIX browser checks showed 18 messages, 2 parse issues, 2 buckets, and 17 findings. The message-type filter worked with ArrowDown/Enter; Escape dismissed the menu without changing its selection. The main tabs and report tabs navigated with arrow keys, an advanced details expander opened with Enter, and Space activated Generate and exposed the sequence report download control. One-message singular wording was verified in AppTest.
- Both modes were inspected at 1440×900, 1280×720, 768×1024, 390×844, and 360×800. Document width matched browser width at each size; Chromium reported 769×1025 for the requested 768×1024 override. Source and summary text remained within the page. FIX report tabs use Streamlit's internal horizontal scroll at narrow widths; they do not widen the page. The native sidebar collapsed at 390px and 360px.
- Browser console had no warnings or errors. Sampled dark-theme normal text contrast measured **18.11:1** in the main view and **14.22:1** for sidebar text. The visible native Streamlit focus ring is a 3.2px red shadow at 50% opacity; measured contrast against the main background was **2.21:1**, below the 3:1 non-text target. This is framework-provided styling; no brittle CSS override or broad theme change was introduced. Screen-reader operation was not tested; accessibility-tree inspection is not a substitute.
- Fresh app **PID 25240** remains running at `http://localhost:8505`, bound to 127.0.0.1. Isolated project/runtime root: `%TEMP%\log-analyzer-phase38c-5d5f2e6c14eb481e971c1d1d9388cc45\project`; runtime databases are created only under its `.runtime-tmp`. Existing app instances and project runtime databases were not used or stopped.
- No parsing, analysis, schema, migration, report, export, CLI, or dependency changes. AUD-02's accepted sidebar limitation remains unchanged. Phase 3.7 and broader Phase 3.8 remain open; Phase 3.8D and Phase 3.8E were not started.
