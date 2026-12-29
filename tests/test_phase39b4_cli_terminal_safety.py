"""Exercise the FIX CLI terminal boundary with real redirected Python streams."""

from contextlib import closing
from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from log_analyzer.cli import cli
from log_analyzer.fix_cli import _terminal_print
from log_analyzer.storage import Store
from log_analyzer.streams import SourceInput


ROOT = Path(__file__).resolve().parents[1]
ENCODINGS = ("utf-8", "cp1252", "ascii", "cp437")
EVIDENCE = "café 東京 → 😀"
SOURCE_LABEL = "synthetic café 東京\u202e.fix"
REPORTS = {
    "session": "fix_session_summary",
    "sequence": "fix_sequence_investigation",
    "findings": "fix_findings_export",
    "messages": "fix_messages_export",
}
FROZEN_CLI = """
from datetime import datetime
from log_analyzer.cli import cli
from log_analyzer import fix_reports

class FrozenDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 1, 12, tzinfo=tz)

fix_reports.datetime = FrozenDateTime
raise SystemExit(cli())
"""


def synthetic_messages():
    body = "\x01".join(("35=U", "34=1", "49=CLIENT", "56=VENUE", f"58={EVIDENCE}",
                        "9001=\x1b[31m", r"9001=\x1b[31m",
                        "9002=\x1b]0;sample\x07\x00\b\t\x7f\x85\x9b\u202e\u2067\u2028\u2029")) + "\x01"
    frame = f"8=FIX.4.4\x019={len(body.encode('utf-8'))}\x01{body}"
    soh = f"{frame}10={sum(frame.encode('utf-8')) % 256:03d}\x01"
    pipe = "8=FIX.4.4|9=0|35=0|34=3|49=CLIENT|56=VENUE|58=pipe sample|10=000"
    return soh, pipe


def create_capture(database, *, analyze=True):
    store = Store(database)
    raw = ("\n".join(synthetic_messages()) + "\n").encode("utf-8")
    source, = store.import_fix_sources([SourceInput.upload(BytesIO(raw), SOURCE_LABEL)]).source_ids
    if analyze:
        store.analyze_fix_source(source)
    return store, source


def invoke(encoding, *arguments, stdout=subprocess.PIPE, frozen=False):
    entry = ["-c", FROZEN_CLI] if frozen else ["-m", "log_analyzer"]
    result = subprocess.run([sys.executable, "-B", *entry, *map(str, arguments)],
                            cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": f"{encoding}:strict"},
                            stdout=stdout, stderr=subprocess.PIPE, timeout=30)
    return (result.returncode, (result.stdout or b"").decode(encoding),
            result.stderr.decode(encoding))


def fix(encoding, database, *arguments, **options):
    return invoke(encoding, "fix", *arguments, "--database", database, **options)


def database_files(database):
    return {path.name: path.read_bytes() for path in database.parent.glob(f"{database.name}*")
            if path.is_file()}


def assert_safe_output(text):
    for line in text.replace("\r\n", "\n").split("\n"):
        assert not any(ord(char) < 32 or 127 <= ord(char) < 160 for char in line), repr(line)
        assert not any(char in line for char in "\u2028\u2029\u202e\u2067"), repr(line)


@pytest.mark.parametrize("encoding", ENCODINGS)
def test_command_matrix(encoding, tmp_path):
    database = tmp_path / "café 東京.db"
    store, source = create_capture(database)
    session, = store.page_fix_sessions(source)
    first, second = store.page_fix_messages([source])
    assert (first["raw_message"], second["raw_message"]) == synthetic_messages()
    before = database_files(database)
    session_args = ("--source", source, "--session", session["session_key"])
    arrow = "→" if encoding == "utf-8" else r"\u2192"
    two_way = "↔" if encoding == "utf-8" else r"\u2194"
    for args, expected in [
        (("sources",), source),
        (("sessions", "--source", source), f"CLIENT {two_way} VENUE"),
        (("investigate", *session_args), f"CLIENT {arrow} VENUE"),
        (("findings", "--source", source), f"CLIENT {arrow} VENUE"),
        (("message", "--source", source, "--message-id", second["id"]), "58=pipe sample"),
        *((("report", category, *session_args), f"Report: {name} schema 1")
          for category, name in REPORTS.items()),
    ]:
        code, output, errors = fix(encoding, database, *args)
        assert (code, errors) == (0, ""), (args[0], output, errors)
        assert expected in output
        assert_safe_output(output)
        if args[0] == "sources":
            assert r"\u202e.fix" in output
        if args[0] == "report":
            assert "No report file was written." in output or "No export file was written." in output
            assert f"CLIENT {arrow} VENUE" in output

    code, output, errors = fix(encoding, database, "message", "--source", source,
                               "--message-id", first["id"])
    assert (code, errors) == (0, ""), output
    accent = r"caf\xe9" if encoding == "ascii" else "café"
    encoded_evidence = EVIDENCE if encoding == "utf-8" else rf"{accent} \u6771\u4eac \u2192 \U0001f600"
    assert "  58=" + encoded_evidence in output
    lines = output.replace("\r\n", "\n").split("\n")
    assert lines.index(r"  9001=\x1b[31m") + 1 == lines.index(r"  9001=\\x1b[31m")
    assert r"  9002=\x1b]0;sample\x07\x00\x08\t\x7f\x85\x9b\u202e\u2067\u2028\u2029" in lines
    assert any(line.startswith(r"8=FIX.4.4\x019=") and line.endswith(r"\x01") for line in lines)
    assert_safe_output(output)
    assert database_files(database) == before
    row = store.fix_message(source, first["id"])
    assert row["raw_message"] == synthetic_messages()[0]
    assert [(key, value) for key, value in row["tags"] if key == "9001"] == [
        ("9001", "\x1b[31m"), ("9001", r"\x1b[31m"),
    ]


@pytest.mark.parametrize("encoding", ENCODINGS)
def test_diagnostics_help_and_explicit_writes(encoding, tmp_path):
    database = tmp_path / "café 東京.db"
    store, source = create_capture(database, analyze=False)
    for command in (("--help",), ("fix", "--help"), ("fix", "message", "--help")):
        code, output, errors = invoke(encoding, *command)
        assert (code, errors) == (0, "")
        assert "usage:" in output and "\n" in output
    invalid = "--unrecognized=東京\u202e\x1b[31m"
    code, output, errors = fix(encoding, database, "sources", invalid)
    assert (code, output) == (2, "")
    assert "usage:" in errors and "unrecognized arguments" in errors and r"\u202e\x1b[31m" in errors
    assert_safe_output(errors)

    missing = tmp_path / "missing 東京.db"
    future = tmp_path / "future.db"
    with closing(sqlite3.connect(future)) as conn, conn:
        conn.execute("PRAGMA user_version=99")
    before = database_files(database)
    for path, args, expected_code, diagnostic in [
        (missing, ("sources",), 1, "database file was not found"),
        (future, ("sources",), 2, "future schema version"),
        (database, ("sessions", "--source", source), 2, "No completed FIX analysis"),
        (database, ("sessions", "--source", "unknown"), 2, "Unknown source revision"),
        (database, ("message", "--source", source, "--message-id", 999), 2, "message ID was not found"),
    ]:
        code, output, errors = fix(encoding, path, *args)
        assert (code, errors) == (expected_code, ""), (args, output, errors)
        assert diagnostic in output
        assert_safe_output(output)
    assert not missing.exists()
    assert database_files(database) == before

    code, output, errors = fix(encoding, database, "upgrade")
    assert (code, errors) == (0, ""), output
    assert "Schema v3 -> v3" in output
    assert ("東京" if encoding == "utf-8" else r"\u6771\u4eac") in output
    code, output, errors = fix(encoding, database, "refresh", "--source", source)
    assert (code, errors) == (0, ""), output
    assert "Rebuilt FIX analysis" in output and "fix-session-v2" in output
    assert store.fix_investigation(source)["status"] == "complete"
    before = database_files(database)
    code, output, errors = fix(encoding, database, "investigate", "--source", source, "--session", "unknown")
    assert (code, errors) == (2, "") and "session key was not found" in output
    assert database_files(database) == before
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute("UPDATE fix_investigations SET status='stale' WHERE source_id=?", (source,))
    before = database_files(database)
    code, output, errors = fix(encoding, database, "sessions", "--source", source)
    assert (code, errors) == (2, "") and "analysis is stale" in output
    assert database_files(database) == before


@pytest.mark.parametrize("category", REPORTS)
def test_report_bytes_independent_of_redirected_stdout(category, tmp_path):
    database = tmp_path / "reports.db"
    store, source = create_capture(database)
    session, = store.page_fix_sessions(source)
    args = ("report", category, "--source", source, "--session", session["session_key"])
    before = database_files(database)
    for report_format in ("json", "csv", "txt"):
        comparable = []
        for encoding in ("utf-8", "cp1252"):
            destination = tmp_path / f"café 東京 {category}-{encoding}.{report_format}"
            code, output, errors = fix(encoding, database, *args, "--format", report_format,
                                       "--output", destination, frozen=True)
            assert (code, errors) == (0, ""), output
            assert f"Wrote {report_format.upper()} FIX report" in output and "UTF-8 bytes" in output
            assert ("東京" if encoding == "utf-8" else r"\u6771\u4eac") in output
            comparable.append(destination.read_bytes())
        utf8, cp1252 = comparable
        assert utf8 == cp1252
        payload = utf8.decode("utf-8")
        if category == "messages" and report_format == "json":
            rows = json.loads(payload)["messages"]
            assert tuple(row["original_raw_message"] for row in rows) == synthetic_messages()
        failure = fix("cp1252", database, *args, "--format", report_format, "--output", destination)
        assert failure[0] == 1 and "refusing to overwrite" in failure[1] and "Wrote" not in failure[1]
        assert destination.read_bytes() == cp1252
    assert database_files(database) == before
    assert not list(tmp_path.glob(".fix-report-*.tmp"))


def test_report_destination_errors_and_file_redirection(tmp_path):
    database = tmp_path / "reports.db"
    store, source = create_capture(database)
    session, = store.page_fix_sessions(source)
    args = ("report", "messages", "--source", source, "--session", session["session_key"])
    missing_parent = tmp_path / "missing" / "東京.json"
    before = database_files(database)
    for options, reason in [
        (("--output", missing_parent), "must be provided together"),
        (("--output", missing_parent, "--format", "json"), "parent directory must already exist"),
        (("--output", tmp_path / "file.txt", "--format", "json"), "extension must match"),
        (("--output", database, "--format", "json"), "Output would overwrite input"),
    ]:
        code, output, errors = fix("cp1252", database, *args, *options)
        assert (code, errors) == (2, ""), output
        assert reason in output and "Wrote" not in output
    redirected = tmp_path / "redirected.txt"
    first = store.page_fix_messages([source], size=1)[0]
    with redirected.open("wb") as output:
        code, _, errors = fix("cp1252", database, "message", "--source", source,
                              "--message-id", first["id"], stdout=output)
    assert (code, errors) == (0, "")
    text = redirected.read_bytes().decode("cp1252")
    assert r"café \u6771\u4eac \u2192 \U0001f600" in text
    assert_safe_output(text)
    assert not missing_parent.parent.exists()
    assert database_files(database) == before


def test_terminal_rendering_preserves_line_structure_and_literal_escapes():
    stream = StringIO()
    _terminal_print("Header", stream=stream)
    _terminal_print("  a\r\nb\0\b\t\x1b[31m \u061c\u200e\u200f\u202d\u2066\u2069\u2028\u2029",
                    stream=stream)
    _terminal_print(r"  literal \n \x1b \u202e and café 東京", stream=stream)
    assert stream.getvalue().splitlines() == [
        "Header",
        r"  a\r\nb\x00\x08\t\x1b[31m \u061c\u200e\u200f\u202d\u2066\u2069\u2028\u2029",
        r"  literal \\n \\x1b \\u202e and café 東京",
    ]
    with TextIOWrapper(BytesIO(), encoding="ascii", errors="strict") as strict:
        _terminal_print("東京", stream=strict)
        strict.seek(0)
        assert strict.read() == r"\u6771\u4eac" + "\n"


def test_stored_diagnostic_stays_on_one_terminal_line(tmp_path):
    database = tmp_path / "diagnostics.db"
    store, source = create_capture(database)
    session, = store.page_fix_sessions(source)
    message = "diagnostic 東京\r\nnext\t\b\x00\x1b[31m\u202e literal " + r"\x1b"
    with closing(sqlite3.connect(database)) as conn, conn:
        updated = conn.execute("UPDATE fix_findings SET explanation=? WHERE source_id=? AND finding_type='sequence_gap'",
                               (message, source))
        assert updated.rowcount == 1
    expected = r"diagnostic \u6771\u4eac\r\nnext\t\x08\x00\x1b[31m\u202e literal \\x1b"
    scope = ("--source", source, "--session", session["session_key"])
    before = database_files(database)
    for args in (("investigate", *scope), ("findings", *scope),
                 ("report", "session", *scope), ("report", "findings", *scope)):
        code, output, errors = fix("cp1252", database, *args)
        assert (code, errors) == (0, ""), output
        assert any(expected in line for line in output.splitlines())
        assert_safe_output(output)
    assert database_files(database) == before


def test_terminal_io_failure_after_commit_does_not_repeat_refresh(tmp_path, monkeypatch, capsys):
    class BrokenStdout:
        encoding = "ascii"

        def write(self, value):
            raise BrokenPipeError("output closed 東京\r\n")

    database = tmp_path / "write.db"
    store, source = create_capture(database, analyze=False)
    original = Store.analyze_fix_source
    attempts = []

    def count_refresh(self, source_id):
        attempts.append(source_id)
        return original(self, source_id)

    monkeypatch.setattr(Store, "analyze_fix_source", count_refresh)
    with monkeypatch.context() as terminal:
        terminal.setattr(sys, "stdout", BrokenStdout())
        assert cli(["fix", "refresh", "--database", str(database), "--source", source]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err == "FIX terminal output failed: output closed 東京" + r"\r\n" + "\n"
    assert attempts == [source]
    assert store.current_fix_investigation(source)["status"] == "complete"


def test_closed_output_stream_reports_io_failure(tmp_path, monkeypatch, capsys):
    database = tmp_path / "missing.db"
    stdout = StringIO()
    stdout.close()
    with monkeypatch.context() as terminal:
        terminal.setattr(sys, "stdout", stdout)
        assert cli(["fix", "sources", "--database", str(database)]) == 1
    assert "FIX terminal output failed:" in capsys.readouterr().err
    assert not database.exists()
