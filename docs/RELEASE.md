# Release setup and validation

This guide covers private local packaging and validation for LogLens. Public redistribution remains unauthorized while upstream licensing and permission are unresolved. Hosted CI for this checkout remains unverified. [Attribution and release rights](ATTRIBUTION.md)

## Phase 3.7 final technical acceptance

**Passed with documented limitations.** The approved development roadmap is complete. The Windows source checkout is ready for local, offline investigations and a private demonstration using synthetic evidence. All 17 confirmed findings have recorded resolutions. Public redistribution, publication and deployment remain unauthorized.

| Evidence | Recorded result |
| --- | --- |
| Phase 3.8E.1 automated regression, latest | 651 full-suite and 179 focused CLI/storage tests passed. Both runs had zero failures, skips or reported pytest warnings. [Regression and commands](PROJECT_STATUS.md#phase-38e1-verification) |
| Phase 3.9C browser acceptance, earlier | 15 native Chromium downloads matched the shared renderers byte for byte. Both modes were checked at five viewports, including a successful FIX upload at 390 × 844. That phase's separate automated run passed 597 tests. Browser matrix and results retained locally in `verification_artifacts/phase_3_9c/acceptance.md` · Download inventory retained locally in `verification_artifacts/phase_3_9c/download-inventory.md` |
| Phase 3.8E documentation closeout, earlier | 16 help invocations, 21 runnable FIX command examples and 99 local Markdown links passed. A disposable session report verified the terminal preview and explicit file paths. [Documentation closeout](PROJECT_STATUS.md#phase-38e-documentation-closeout) |
| Phase 3.7 consistency and environment checks | Implementation, fixtures and configuration match the latest regression checkout. Since browser acceptance, executable and test changes are limited to the FIX CLI limit correction and its tests. The dashboard and report renderers match the browser-tested checkout. All 15 retained download hashes and sizes matched. CPython 3.12.4 and SQLite 3.45.3 were confirmed, all 68 installed constrained versions matched, and `python -m pip check` found no broken requirements. |

This phase used the recorded runs and checked their applicability to the current source. No full regression or browser matrix was repeated. The verified environment has Streamlit 1.66.0 and Plotly 7.1.0. The source startup instructions use a loopback-bound Streamlit server. Current installed-wheel and hosted CI coverage remain unverified.

### Accepted capabilities

- General Log Analysis supports text and JSON Lines ingestion, filtering, recurring error groups, diagnostics, original evidence and JSON, CSV and TXT exports.
- FIX Investigation supports local FIX 4.4 capture import, source-scoped sessions, directional sequence observations, evidence-linked findings, physical line references and raw messages with ordered tags. The four FIX report categories are session summary, sequence investigation, findings and messages. The dashboard and CLI share the JSON, CSV and TXT renderers.
- FIX CLI inspection and report generation use pinned read-only SQLite snapshots. Explicit `fix upgrade` and `fix refresh` provide database maintenance. SQLite schema v3, `fix-session-v2` and FIX report schema 1 remain in effect.
- Dashboard FIX reports use a pinned snapshot and check the committed analysis generation before offering a payload. Ready state is checked again on dashboard reruns. Bounded queries, explicit-ID validation, export byte caps and staged file protections remain in effect. FIX CLI exports refuse overwrites. [Operating limits and storage](STORAGE.md) · [FIX report contract](FIX_INVESTIGATION.md)

### Confirmed findings and evidence

| Finding | Resolution and verification |
| --- | --- |
| REV-01 | Repeated GapFillFlag values leave sequence state unchanged. Covered by identical and conflicting flag cases and valid Reset controls. [FIX correctness](PROJECT_STATUS.md#phase-39b1-verification) |
| REV-02 | Transactional v2 migration and v3 repair recover six optional fields from matching raw and ordered evidence. Synthetic tests covered rollback, repeat repair and evidence preservation. [Migration verification](PROJECT_STATUS.md#phase-39b2-verification) |
| REV-03 | The General timeline applies the error filter before the preview limit. Chromium verified sparse errors, an empty timeline and distinct shown and total counts. [Dashboard correction](PROJECT_STATUS.md#phase-39b3-verification) |
| REV-04 | Encoding-safe FIX output renders controls visibly at the terminal boundary. Command and error paths passed UTF-8, CP1252, ASCII and CP437 checks. [Terminal verification](PROJECT_STATUS.md#phase-39b4-verification) |
| REV-05 | FIX inspection and report export use SQLite read-only snapshots. Tests covered committed WAL visibility, read-only enforcement and preservation of database and sidecar bytes. [Database access verification](PROJECT_STATUS.md#phase-39b2-verification) |
| REV-06 | FIX discovery reaches evidence and sessions beyond the first page. Chromium verified record 201, session 101 and source revision 201. [Discovery verification](PROJECT_STATUS.md#phase-39b5-verification) |
| REV-07 | Serialized FIX downloads are size-checked before becoming ready. Boundary tests and Chromium oversized-report rejection verified enforcement. [Download cap verification](PROJECT_STATUS.md#phase-39b5-verification) |
| REV-08 | Blank, malformed, duplicate and out-of-scope explicit IDs fail as a whole. Ordinary empty pages remain valid. Tests and Chromium verified rejection and ready-state handling. [Selection verification](PROJECT_STATUS.md#phase-39b5-verification) |
| REV-09 | Partial identity, exact direction and sequence eligibility use consistent interpretation. Synthetic checks covered ambiguous endpoints and preserved the underlying evidence. [FIX correctness](PROJECT_STATUS.md#phase-39b1-verification) |
| REV-10 | A unique PossDupFlag of Y and a unique usable OrigSendingTime support a possible retransmission. Tests exercised missing, malformed and ambiguous fields. [FIX correctness](PROJECT_STATUS.md#phase-39b1-verification) |
| REV-11 | Setup, terminal previews, file exports, browser downloads and database access documentation now agree with implementation. Help, examples, links and a disposable walkthrough verified the correction. [Documentation closeout](PROJECT_STATUS.md#phase-38e-documentation-closeout) |
| AUD-09 | The FIX message label and raw evidence use the same stored message ID. Chromium exercised filters, paging and empty or restored results. [Selector verification](PROJECT_STATUS.md#phase-39b3-verification) |
| AUD-09A | FIX direction resets to All when the selected pair becomes unavailable after a session change. Chromium confirmed the fallback. [Direction verification](PROJECT_STATUS.md#phase-39b3-verification) |
| AUD-09B | General Inspect group follows a stable key after page-size changes. Chromium confirmed that labels agree with evidence. [Group verification](PROJECT_STATUS.md#phase-39b3-verification) |
| INT-01 | Ready FIX report reuse is tied to the committed analysis generation. A same-clock rebuild changed generation and Chromium withdrew the stale download on rerun after a rebuild. Cache freshness evidence retained locally in `verification_artifacts/phase_3_9b_6a/report-consistency.md` |
| INT-02 | One pinned read-only snapshot covers report inputs, with a fresh generation check before publication. Controlled rebuilds during construction and serialization verified consistency and rejection of superseded bytes. Snapshot evidence retained locally in `verification_artifacts/phase_3_9b_6a/report-consistency.md` |
| DOC-01 | Help, argument validation and the Store use the same page limits. Tests covered all six FIX commands, boundary values and a non-default configuration. [CLI limit verification](PROJECT_STATUS.md#phase-38e1-verification) |

### Acceptance boundaries

- The application is for local, offline evidence investigation. Live FIX connectivity, order execution, automated certification and complete FIX protocol compliance are outside the approved scope. Sequence observations do not establish message loss.
- Streamlit's native narrow-screen sidebar can overlay content. Wide tabs, tables and evidence scroll within their containers. Prior checks measured native focus contrast at 2.21:1 against the main dark background. Screen-reader behavior and formal accessibility conformance remain unverified.
- FIX download byte limits apply after serialization and do not bound peak memory. Freshness is checked during generation, before publication and on dashboard reruns. A control in an idle tab can serve the last published bytes without click-time revalidation.
- Migration and repair coverage uses synthetic databases. Compatibility with real historical databases remains unverified. The historical installed-wheel check covered the earlier release-engineering baseline. The current wheel and hosted CI have no recorded acceptance run.
- Upstream licensing and redistribution permission remain unresolved. The original credits and provenance are preserved. [Attribution and release rights](ATTRIBUTION.md)

## Supported setup

The validated local platform is Windows 11 with CPython 3.12.4. Metadata supports Python 3.12 only (`>=3.12,<3.13`). Ubuntu with Python 3.12 is a configured CI target, not a locally verified platform. Other Python minors/platforms require their own dependency and behavior checks before expanding the support claim.

Run from the application directory containing `pyproject.toml`. A fresh validation uses a new environment in a short Windows path. The example uses `..\.r` as the environment and `..\.t` for temporary files.

```powershell
python -m venv ..\.r
New-Item -ItemType Directory -Force ..\.t | Out-Null
$env:TEMP = (Resolve-Path ..\.t).Path
$env:TMP = $env:TEMP
$env:PYTHONUTF8 = '1'
$releasePython = (Resolve-Path ..\.r\Scripts\python.exe).Path
& $releasePython -m pip install -r requirements-dev.txt
& $releasePython -m pip check
& $releasePython -m pytest
```

Do not create this environment over an existing nonempty environment when claiming a fresh install. Use another short directory for an independent repeat. The project has no runtime dependency on the original inherited environment.

`requirements.txt` pins Streamlit 1.66.0 and Plotly 7.1.0. `requirements-dev.txt` adds exact installer, backend, build, test, coverage, and advisory-audit versions. Both apply `requirements/constraints-py312.txt`, the full 68-distribution constraint set resolved in the clean environment. Runtime installation does not install the dev-only packages merely because their versions appear in constraints.

These are exact **version constraints**, not a hash-locked or vendored dependency supply chain. Index availability and compatible platform wheels are still required. The project does not promise indefinite reproducibility from an unavailable package index. For an offline check on the same Python/platform, download the constrained wheels first and install using `--no-index --find-links`.

The build backend is setuptools 83.0.0 with wheel 0.48.0. The first advisory audit identified a setuptools 82.0.1 issue; the backend and constraints were upgraded to the reported fixed version before the successful audit. No finding was ignored to obtain a passing result.

## Build and installed-wheel verification

```powershell
& $releasePython -m build --no-isolation --outdir .runtime-tmp/dist
& $releasePython -m pip install --no-deps .runtime-tmp/dist/log_analyzer_local-0.6.0-py3-none-any.whl
& $releasePython scripts/check_installed.py
```

`--no-isolation` uses the already constrained build tools. The default build produces a source archive and then a wheel from that archive. Use a short temporary directory on Windows to avoid nested build paths exceeding OS limits. Build output remains private local validation material; no upload command or publishing workflow is configured.

The historical Phase 6 wheel check verified site-packages imports, bundled samples, the installed General CLI baseline of 10,048 events, 543 errors and 1,487 warnings, and working-directory outputs. Streamlit AppTest verified 48 default dashboard events, and a separate loopback health check verified startup. Phase 4.2A built and installed the current wheel locally using the existing pinned dependencies. The check repeated the installed General smoke path and verified LogLens in the wheel description and installed help. A full installed FIX workflow and hosted CI for this checkout remain unverified. [Verification commands and results](PROJECT_STATUS.md#phase-42a-verification)

The second validation environment (`..\.w`) was installed offline from downloaded runtime wheels plus the private project wheel. It has no pytest, build, setuptools, pip-audit, or coverage dependency. This checks that installed runtime behavior does not rely on the development environment. Its exact inventory is saved alongside the development inventory.

After installation, run these commands from the activated environment:

```powershell
log-analyzer --help
log-analyzer-dashboard --port 8501
```

The launcher runs on `127.0.0.1`, sets a 50 MiB framework upload limit, and disables Streamlit usage telemetry. Source checkout commands include `python main.py` and `python -m streamlit run dashboard.py --server.address 127.0.0.1`. Installed wheels read bundled sample data and use working-directory outputs. Source checkouts keep application-relative defaults.

## Documentation walkthrough

Use synthetic fixtures and separate destinations:

```powershell
& $releasePython main.py tests/fixtures/events.jsonl --format jsonl --naive-policy reject --export json --report-dir .runtime-tmp/walkthrough-json --database .runtime-tmp/walkthrough-json.db
& $releasePython main.py tests/fixtures/investigation.log --bucket-seconds 60 --min-errors 3 --error-rate 0.5 --fail-on-alert --export json --report-dir .runtime-tmp/walkthrough-alert --database .runtime-tmp/walkthrough-alert.db
```

The expected exits are 0 and 3, respectively. Exit 3 signals a rule alert after successful output when `--fail-on-alert` is set. Use `--start`, `--end`, `--severity` and `--contains` as documented in the README. Keep walkthrough outputs separate from shipped samples. For FIX import, maintenance and reporting, use the [FIX investigation guide](FIX_INVESTIGATION.md).

Input encoding is UTF-8/UTF-8-BOM, outputs are UTF-8, timestamps normalize to UTC, and CSV prefix escaping is reversible as described in [INVESTIGATION.md](INVESTIGATION.md). Resource limits, source-quality precedence, persisted history growth, and per-file export atomicity are documented in [STORAGE.md](STORAGE.md). Diagnostics do not establish root cause, health, or statistical anomaly status.

## Regression, coverage, and advisory checks

```powershell
& $releasePython -m pytest --cov --cov-branch --cov-report=term-missing --cov-report=json:.runtime-tmp/coverage.json --junitxml=.runtime-tmp/tests.xml
& $releasePython -m pip_audit --disable-pip --no-deps --strict -r requirements/constraints-py312.txt --format json --output .runtime-tmp/audit.json --cache-dir .runtime-tmp/audit-cache
& $releasePython scripts/release_inventory.py --output .runtime-tmp/environment.json
```

The audit requests advisory data for the exact third-party constraints, including development/build tools. It does not audit local application source or establish release rights. A zero-finding result is time-specific and limited to that advisory database; it is not a security certification. Audit failures remain failures in CI. No blanket vulnerability exclusions are used.

Coverage measures the configured application modules with branch collection in the test process and covered AppTest threads. It does not imply complete browser interaction, all subprocess execution, or absence of defects. No percentage threshold was chosen merely to manufacture a passing badge. Actual totals and selected per-file results are saved in `PHASE6_VALIDATION.json` after validation.

## Phase 1.1 — dependency verification and test-suite closure

On 2026-12-27, the global CPython 3.12.4 interpreter had no Plotly and had Streamlit 1.44.1, below the project pin. Its `pip check` also reported unrelated conflicts among globally installed packages. A clean short-path virtual environment was created at `..\.r` and populated from the existing `requirements-dev.txt`; no dependency manifests were changed.

Verified in that environment:

- Python: CPython 3.12.4.
- Plotly: 7.1.0, matching `requirements.txt` and the constraint file.
- Streamlit: 1.66.0, matching `requirements.txt` and the constraint file.
- `python -m pip check`: no broken requirements.
- `..\.r\Scripts\python.exe -m pytest -q tests/test_phase5_diagnostics.py -k "dashboard_rules_export_agreement_and_cache_invalidation"`: **1 passed, 42 deselected**. The test is located in `tests/test_phase5_diagnostics.py`.
- `..\.r\Scripts\python.exe -m pytest`: **408 passed, 0 failed, 0 skipped**.

The missing-Plotly failure from the global environment is closed. These results apply to the pinned virtual environment above; they do not change the global interpreter or establish hosted CI results.

## Phase 2 — FIX session investigation and dashboard

On 2026-12-27, implemented source-revision-scoped session analysis and the separate FIX dashboard mode. Schema version 3 adds analysis tables and extracted Sequence Reset/Reject fields. No dependency files changed.

Verified with the existing project environment (`..\.r`, CPython 3.12.4):

- Focused parser/storage/investigation/dashboard command: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase1_fix_parser.py tests/test_phase1_fix_storage.py tests/test_phase2_fix_investigation.py tests/test_phase2_fix_dashboard.py` — **34 passed**.
- After the final partial-session filter correction: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase2_fix_dashboard.py tests/test_phase2_fix_investigation.py` — **8 passed**.
- Full regression command: `..\.r\Scripts\python.exe -m pytest -q` — **416 passed, 0 failed, 0 skipped**.

The full-suite run first caught a stale Phase 4 assertion expecting schema version 2; it was updated to expect the additive version 3 migration and the third migration record. The rerun passed. No pytest warning summary was emitted. Phase 2 verification is closed; Phase 3.1 results follow below.

## Phase 3.1 — FIX CLI foundation

On 2026-12-27, extended the existing `log-analyzer` CLI with a FIX command namespace and added `python -m log_analyzer`. The CLI reads previously imported captures through the existing Store and Phase 2 investigation engine. FIX source/session/message lookup methods return bounded results. The FIX dashboard and CLI share `.runtime-tmp/fix-investigations.db` by default; `--database` selects another existing store. No dependency manifests changed.

Commands:

```powershell
python -m log_analyzer fix sources
python -m log_analyzer fix sessions --source SOURCE_REVISION_ID
python -m log_analyzer fix investigate --source SOURCE_REVISION_ID --session SESSION_KEY
python -m log_analyzer fix findings --source SOURCE_REVISION_ID --session SESSION_KEY --limit 50
python -m log_analyzer fix message --source SOURCE_REVISION_ID --message-id MESSAGE_ID
```

Verified with the project environment (`..\.r`, CPython 3.12.4):

- Focused CLI and compatibility command: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_cli.py tests/test_phase2_fix_dashboard.py tests/test_phase1_fix_storage.py tests/test_phase2_fix_investigation.py tests/test_phase3_integration.py` — **35 passed**.
- Module help: `..\.r\Scripts\python.exe -m log_analyzer fix --help` and `..\.r\Scripts\python.exe -m log_analyzer --help` both completed successfully.
- Full regression: `..\.r\Scripts\python.exe -m pytest -q` — **422 passed, 0 failed, 0 skipped**.

Phase 3.1 introduced CLI inspection of captures imported in the dashboard. Phase 3.5 later added explicit TXT, CSV and JSON report output.

## Phase 3.2 — FIX session summary report

Added `log_analyzer.fix_reports.build_fix_session_report()`, returning the version 1 `FixSessionSummaryReport` dataclass. The builder uses the current Phase 2 rules and bounded Store pages. It does not start analysis, persist a report, change the database schema, or modify imported evidence. The CLI requires a completed current Phase 2 analysis and prints a bounded preview:

```powershell
python -m log_analyzer fix sessions --source SOURCE_REVISION_ID
python -m log_analyzer fix report session --source SOURCE_REVISION_ID --session SESSION_KEY
```


## Phase 3.3 — FIX sequence investigation report

Added `FixSequenceInvestigationReport` (schema version 1) to the existing `fix_reports.py` layer. It transforms persisted Phase 2 findings into gaps, repeats, out-of-order observations, invalid/missing MsgSeqNum observations, and valid/invalid Sequence Reset observations. Category and grouped counts use unique finding identifiers; invalid resets are counted only in reset totals. Direction and finding-type filters apply to one explicit source/session selection. The CLI syntax is:

```powershell
python -m log_analyzer fix report sequence --source SOURCE_REVISION_ID --session SESSION_KEY
python -m log_analyzer fix report sequence --source SOURCE_REVISION_ID --session SESSION_KEY --sender-comp-id CLIENT --target-comp-id VENUE --finding-type sequence_gap
```

Focused sequence/session report and CLI tests: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_cli.py` — **20 passed**. Full regression suite: `..\.r\Scripts\python.exe -m pytest -q` — **436 passed, 0 failed, 0 skipped**; no warnings were reported. Phase 3.3 verification is closed.

## Phase 3.4 — FIX findings and message export data

Added reusable schema version 1 in-memory findings/message report models and builders, plus bounded `fix report findings` and `fix report messages` previews. Findings retain existing Phase 2 meaning and evidence. Message records preserve ordered/repeated/unknown tags and complete raw evidence; over-limit raw messages are rejected. Direction/source/session filters are exact and explicit message IDs are validated against scope. No files are rendered or written; no database schema or dependency changes.

Focused Phase 3.4 and Phase 3.1–3.3/FIX regression command: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_exports.py tests/test_phase3_fix_sequence_reports.py tests/test_phase3_fix_reports.py tests/test_phase3_fix_cli.py tests/test_phase2_fix_investigation.py tests/test_phase1_fix_storage.py tests/test_phase1_fix_parser.py tests/test_phase3_integration.py tests/test_phase2_fix_dashboard.py` — **74 passed**. Full suite: `..\.r\Scripts\python.exe -m pytest -q` — **441 passed, 0 failed, 0 skipped**; no warnings. CLI help for the parent report command and both new subcommands passed. No configured lint/type-check command was present. Phases 3.5–3.7 were not started.

## Phase 3.5 — FIX report rendering and file export

Added reusable JSON, CSV, and TXT renderers for session summary, sequence investigation, findings export, and message export report models. `render_fix_report_json()`, `render_fix_report_csv()`, `render_fix_report_txt()`, and `render_fix_report()` return text; `write_fix_report()` writes complete UTF-8 output using a staged atomic no-clobber publish. CLI export requires both `--format` and `--output`, matching extensions, and an existing parent. It refuses overwrite and protects the selected source, database/sidecars, and project configuration/attribution files. No dashboard UI or schema/dependency change.

CSV has stable category-specific headers, a summary row and data rows, compact JSON cells for nested values, UTF-8 without BOM, and CRLF record separators. Formula-leading string values are reversibly prefixed and marked in `csv_escaped_fields`. JSON/TXT are UTF-8 without BOM; TXT uses visible control escapes and includes complete message evidence as a reversible JSON string.

Focused renderer and Phase 3.4 tests: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_renderers.py tests/test_phase3_fix_exports.py` — **29 passed**. Phase 3.1–3.5 regression command — **98 passed**. Full suite: `..\.r\Scripts\python.exe -m pytest -q` — **465 passed, 0 failed, 0 skipped**; no warnings. All report-category/format outputs were generated and inspected in test temporary directories. Phase 3.6 dashboard integration is pending; Phase 3.7 was not started.

## Phase 3.6 — FIX dashboard report downloads

Phase 3.6 added explicit Generate actions and request-keyed download reuse for the four FIX report categories in JSON, CSV and TXT. Phase 3.9B.6A later added pinned snapshots and generation eligibility. [Current dashboard report contract](FIX_INVESTIGATION.md#dashboard-report-downloads)

Focused dashboard integration and existing FIX dashboard tests: `..\.r\Scripts\python.exe -m pytest -q tests/test_phase3_fix_dashboard_reports.py tests/test_phase2_fix_dashboard.py` — **17 passed**. Full suite: `..\.r\Scripts\python.exe -m pytest -q` — **481 passed, 0 failed, 0 skipped**; no warnings.

Modern Streamlit's AppTest creates a local asyncio socket pair on Windows. In the restricted coding sandbox this stalls before the test-runner timeout unless loopback access is allowed. Final tests and installed-server checks were run with the required local access. The earlier sandbox-stalled checks were interrupted and are not counted as successful runs. This environment condition is separate from application behavior.

## Benchmark reproduction

```powershell
& $releasePython scripts/benchmark_storage.py --directory .runtime-tmp/benchmark-a --counts 2000 20000
& $releasePython scripts/benchmark_storage.py --directory .runtime-tmp/benchmark-b --counts 2000 20000
```

Use fresh directories. Existing source fixtures/databases are rejected without overwriting them. Inputs are deterministic, with distinct preserved error codes/signatures and labeled request IDs. Each result records source SHA-256, accepted/error/group counts, limits/options, byte sizes, elapsed time, peak traced Python allocations, query pages and insertion batches. Repeated runs must reproduce input hashes and semantic counts; timings, native allocation patterns and database page layouts are not promised byte-identical.

`PHASE6_BENCHMARK_A.json` and `PHASE6_BENCHMARK_B.json` record two local runs. As in Phase 4, the measured region covers import, SQL selection/grouping and bounded first pages. It excludes fixture creation/schema initialization, full exports, diagnostics and browser execution. Native SQLite/OS/browser RSS is not measured. No speedup relative to prior phases or constant-total-memory claim is made.

## CI location and remaining release gates

This checkout contains [`.github/workflows/release-validation.yml`](../.github/workflows/release-validation.yml). The workflow checks for the application at checkout root or in `Log_Analyzer_Dashboard-main/`. Hosted discovery depends on the workflow being under the repository root's `.github/workflows`. This checkout has no Git metadata to establish an eventual hosted layout.

The workflow tests Python 3.12 on Windows and Ubuntu, installs constrained dependencies, checks dependency consistency, runs regression/dashboard/coverage checks, builds private artifacts, verifies the installed wheel/server, audits advisories, and records a benchmark/inventory. It has read-only repository permissions, no credential persistence or publish/deploy job, and uploads only specified validation reports for seven days. Official action releases are pinned to inspected commit IDs recorded in `CI_ACTIONS.json`. A prepared workflow and YAML parsing do not prove a hosted run passed.

Phase 3.7 closed the approved local technical roadmap. Phase 4.2A verified local branding and the private wheel smoke path. Hosted CI for this checkout remains open. Public redistribution remains unauthorized until an applicable upstream license or written permission covers the intended publication.
