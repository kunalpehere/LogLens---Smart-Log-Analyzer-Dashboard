# LogLens — Smart Log Analyzer Dashboard

LogLens is a local dashboard and command-line tool for investigating application logs and FIX 4.4 captures. It preserves source evidence so you can move from a summary to the original log entry or FIX message.

## General Log Analysis

- Parse text and JSON Lines logs, normalize timestamps to UTC, and surface malformed input.
- Filter by time, severity, and message text. Explore timelines, recurring error groups, and the evidence behind each group.
- Review configurable error-count and error-rate diagnostics. Browse retained source revisions and export a selection as text, CSV, or JSON.

## FIX 4.4 Investigation

- Import captures with one message per physical line. Inspect source-scoped sessions, ordered tags, raw messages, and parser issues.
- Track each direction separately and review sequence gaps, repeated sequence numbers, possible retransmissions, and Sequence Reset observations.
- Generate session summaries, sequence investigations, findings reports, and message exports in JSON, CSV, or TXT. The dashboard and CLI use shared report builders and renderers.

## Technology and architecture

| Component | Role |
| --- | --- |
| Python 3.12 | Shared parsers, bounded ingestion, diagnostics, FIX investigation, reporting, and CLI |
| Streamlit 1.66.0 and Plotly 7.1.0 | Local dashboard, evidence browser, and charts |
| SQLite | Source revisions, events, FIX messages, and analysis results |
| pytest and Streamlit AppTest | Regression and dashboard verification |

The dashboard and CLI use the same processing and storage modules. LogLens runs offline after installation. [Architecture and operating boundaries](docs/ARCHITECTURE.md)

## Install and run

From the directory containing `pyproject.toml`, use CPython 3.12 and run these PowerShell commands.

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run dashboard.py --server.address 127.0.0.1
```

Open the local URL printed by Streamlit. In **General Log Analysis**, choose text or JSON Lines and use the bundled samples or upload a file. In **FIX Investigation**, upload a UTF-8 capture, select a session, then inspect messages and findings. The upload cap is 50 MiB. [General usage](docs/USAGE.md) · [FIX investigation guide](docs/FIX_INVESTIGATION.md)

## CLI and reports

Analyze a synthetic JSON Lines fixture and write the database and exports under the local runtime directory.

```powershell
$python = '.\.venv\Scripts\python.exe'
New-Item -ItemType Directory -Force .runtime-tmp\demo | Out-Null
& $python main.py --help
& $python main.py tests/fixtures/events.jsonl --format jsonl --naive-policy reject --export json --report-dir .runtime-tmp/demo --database .runtime-tmp/demo/general.db
```

To inspect FIX captures from the CLI, first import a capture in the dashboard. The CLI uses the same store by default. Replace the example IDs with the values printed by the preceding commands.

```powershell
& $python -m log_analyzer fix sources
& $python -m log_analyzer fix sessions --source SOURCE_ID
& $python -m log_analyzer fix investigate --source SOURCE_ID --session SESSION_KEY
& $python -m log_analyzer fix findings --source SOURCE_ID --session SESSION_KEY --limit 50
& $python -m log_analyzer fix message --source SOURCE_ID --message-id MESSAGE_ID
& $python -m log_analyzer fix report session --source SOURCE_ID --session SESSION_KEY --format json --output .runtime-tmp/demo/session.json
```

The FIX report subcommands are `session`, `sequence`, `findings`, and `messages`. Omit `--format` and `--output` together for a bounded terminal preview. The `--output` parent must exist, and FIX exports refuse existing destinations. FIX inspection reads an existing schema v3 database. The `upgrade` and `refresh` commands perform explicit database writes. [FIX CLI and report options](docs/FIX_INVESTIGATION.md#fix-command-line) · [Installed CLI entry points](docs/RELEASE.md#build-and-installed-wheel-verification)

## Testing and verification

| Accepted check | Result |
| --- | --- |
| Phase 3.7 technical acceptance | 651 regression tests passed, 17 confirmed findings resolved, and 15 Chromium downloads verified against the report renderers |
| Phase 4.2A local branding verification | 96 focused tests passed. Chrome verified both modes with synthetic uploads. An isolated wheel passed the installed General workflow, CLI help, and server startup checks. |

To run a focused check, install the development requirements and run the parser and analysis tests.

```powershell
& $python -m pip install -r requirements-dev.txt
& $python -m pytest tests/test_parser.py tests/test_analysis.py
```

[Technical acceptance](docs/RELEASE.md#phase-37-final-technical-acceptance) · [Focused and installed verification](docs/PROJECT_STATUS.md#phase-42a-verification)

## Limitations

- Sequence gaps describe observations in capture order. They do not establish message loss. Separate connections that reuse the same endpoint IDs within one capture cannot be distinguished without a connection identifier.
- LogLens supports offline investigations. Live FIX connectivity, order execution, automated certification, and full FIX protocol compliance are outside its scope.
- Retained history uses disk space. FIX download byte limits are applied after serialization, and an idle browser can retain the previously generated report until the next rerun.
- Hosted CI for this checkout, the full installed FIX workflow, arbitrary historical databases, and screen-reader operation remain unverified. [Acceptance boundaries](docs/RELEASE.md#acceptance-boundaries)

## Acknowledgements

LogLens extends the original Log Analyzer Dashboard. Thank you to **Swarananjali** and **Nandini** for the original project concept, dashboard, sample logs, and reference reports. Later local development, with coding-agent assistance, added FIX investigation, evidence-linked diagnostics, reporting, CLI improvements, and regression tests. [Identified upstream repository](https://github.com/anjali03102005/Log_Analyzer_Dashboard) · [Attribution](docs/ATTRIBUTION.md) · [Upstream provenance](docs/UPSTREAM_PROVENANCE.json)

Upstream licensing and redistribution permission remain unresolved.
