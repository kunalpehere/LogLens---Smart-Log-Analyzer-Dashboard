"""Synthetic coverage of the FIX database maintenance and inspection boundary."""
from contextlib import closing
import csv
from io import BytesIO, StringIO
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from database import _ensure_schema
from log_analyzer.cli import cli
from log_analyzer.fix_reports import (
    build_fix_findings_export_report,
    build_fix_messages_export_report,
    build_fix_sequence_report,
    build_fix_session_report,
)
from log_analyzer.fix_report_renderers import render_fix_report
from log_analyzer.storage import Store, _SCHEMA, _FIX_SCHEMA
from log_analyzer.streams import SourceInput


FIXTURE = Path(__file__).parent / "fixtures" / "fix44_session.log"
FIELDS = ("new_seq_no", "gap_fill_flag", "ref_seq_num", "ref_tag_id", "ref_msg_type", "session_reject_reason")
REJECT = "8=FIX.4.4|9=0|35=3|34=1|49=ALPHA|56=BETA|45=7|371=34|372=D|373=5|58=synthetic|10=000"
RESET = "8=FIX.4.4|9=0|35=4|34=1|49=ALPHA|56=BETA|36=8|123=N|10=000"


def import_capture(path, raw=None):
    store = Store(path)
    source = SourceInput.file(FIXTURE) if raw is None else SourceInput.upload(BytesIO(raw), "synthetic.fix")
    result = store.import_fix_sources([source])
    return store, result.source_ids[0]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def invoke(path, *args):
    return cli(["fix", *args, "--database", str(path)])


def make_v2(path, current):
    """Stage data using the original v2 tables and their original column set."""
    with closing(sqlite3.connect(path)) as old, current.connection() as fresh:
        _ensure_schema(old)
        old.executescript(_SCHEMA + _FIX_SCHEMA)
        old.execute("INSERT INTO schema_migrations VALUES (1,'synthetic-v1'), (2,'synthetic-v2')")
        old.execute("PRAGMA user_version=2")
        for table in ("analysis_runs", "source_revisions", "fix_messages", "fix_issues"):
            names = [row[1] for row in old.execute(f"PRAGMA table_info({table})")]
            columns = ",".join(names)
            parameters = ",".join("?" for _ in names)
            old.executemany(f"INSERT INTO {table}({columns}) VALUES ({parameters})",
                            fresh.execute(f"SELECT {columns} FROM {table}"))
        old.commit()


def check_integrity(conn, version):
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA user_version").fetchone()[0] == version
    assert [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")] == list(range(1, version + 1))


def erase_metadata(conn, source, lines=None):
    query = f"UPDATE fix_messages SET {','.join(f'{name}=NULL' for name in FIELDS)} WHERE source_id=?"
    if lines is None:
        conn.execute(query, (source,))
    else:
        conn.executemany(query + " AND line_number=?", ((source, line) for line in lines))


def test_v2_migration_recovers_every_field_and_preserves_evidence(tmp_path):
    fresh, source = import_capture(tmp_path / "fresh.db", (REJECT + "\n" + RESET).encode())
    historical = tmp_path / "historical.db"
    make_v2(historical, fresh)
    with closing(sqlite3.connect(historical)) as conn:
        check_integrity(conn, 2)

    migrated = Store(historical)
    assert migrated.fix_source(source) == fresh.fix_source(source)
    assert migrated.page_fix_messages([source]) == fresh.page_fix_messages([source])
    _, reset = migrated.page_fix_messages([source])
    assert (reset["new_seq_no"], reset["gap_fill_flag"]) == (8, "N")
    for store in (fresh, migrated):
        store.analyze_fix_source(source)
        session, = store.page_fix_sessions(source)
        report = build_fix_session_report(store, source, session["session_key"])
        reject, = report.session_events.reject
        assert tuple(reject.details[key] for key in FIELDS[2:]) == (7, 34, "D", 5)
        assert "missing_optional_reject_fields" not in [warning.code for warning in report.investigation_warnings]
    with migrated.connection() as conn:
        check_integrity(conn, 3)
        assert [tuple(row) for row in conn.execute("SELECT version,applied_at FROM schema_migrations WHERE version < 3 ORDER BY version")] == [
            (1, "synthetic-v1"), (2, "synthetic-v2")]


def test_v3_repair_recovers_nulls_and_preserves_ambiguous_and_original_evidence(tmp_path):
    absent = "8=FIX.4.4|9=0|35=3|34=1|49=ALPHA|56=BETA|372=|10=000"
    repeated = REJECT.replace("|45=7|", "|45=7|45=7|").replace("|371=34|", "|371=34|371=55|")
    repeated_reset = RESET.replace("|36=8|", "|36=8|36=8|").replace("|123=N|", "|123=Y|123=N|")
    partial = REJECT.replace("49=ALPHA", "49=")
    lines = [REJECT, RESET, absent, repeated, repeated_reset, partial, REJECT, RESET, REJECT, REJECT]
    store, source = import_capture(tmp_path / "mixed.db", ("\n".join(lines) + "\n").encode())
    control_source, = store.import_fix_sources([SourceInput.upload(BytesIO(REJECT.encode()), "control.fix")]).source_ids
    # Simulate historical accepted rows with unsupported metadata or disagreeing evidence.
    with store.connection() as conn:
        erase_metadata(conn, source, lines=range(2, 11))
        for line, raw in ((7, REJECT.replace("371=34", "371=bad")), (8, RESET.replace("123=N", "123=X"))):
            pairs = [field.split("=", 1) for field in raw.split("|")]
            conn.execute("UPDATE fix_messages SET raw_message=?, tags_json=? WHERE source_id=? AND line_number=?",
                         (raw, json.dumps(pairs), source, line))
        conn.execute("UPDATE fix_messages SET raw_message=? WHERE source_id=? AND line_number=9",
                     (REJECT.replace("45=7", "45=99"), source))
        conn.execute("UPDATE fix_messages SET ref_seq_num=7 WHERE source_id=? AND line_number=10", (source,))
        conn.commit()

    before = store.page_fix_messages([source])
    control = store.fix_source(control_source)
    store.analyze_fix_source(source)
    store.analyze_fix_source(control_source)
    analysis_before = store.fix_investigation(source)
    finding_count = store.count_fix_findings(source)
    session = next(row for row in store.page_fix_sessions(source) if row["identity_status"] != "partial")
    session_key = session["session_key"]
    assert "missing_optional_reject_fields" in [warning.code for warning in build_fix_session_report(store, source, session_key).investigation_warnings]

    before_upgrade = digest(store.path)
    Store(store.path)
    assert digest(store.path) == before_upgrade
    result = Store(store.path, mode="upgrade").upgrade_result
    assert (result.previous_version, result.schema_version) == (3, 3)
    assert (result.repaired_messages, result.recovered_fields, result.stale_investigations, result.unrecoverable_messages) == (4, 11, 1, 3)
    assert store.count_fix_findings(source) == finding_count
    assert store.fix_investigation(source) == dict(analysis_before, status="stale")
    assert store.fix_investigation(control_source)["status"] == "complete"
    assert store.fix_source(control_source) == control
    assert store.fix_message(source, before[0]["id"]) == before[0]
    for builder in (build_fix_session_report, build_fix_sequence_report,
                    build_fix_findings_export_report, build_fix_messages_export_report):
        with pytest.raises(ValueError, match="stale after metadata recovery"):
            builder(store, source, session_key)

    after = store.page_fix_messages([source])
    assert [(row["id"], row["line_number"], row["source_id"], row["raw_message"], row["tags"], row["warnings"])
            for row in before] == [(row["id"], row["line_number"], row["source_id"], row["raw_message"], row["tags"], row["warnings"])
                                   for row in after]
    assert all(after[2][field] is None for field in FIELDS)
    assert (after[3]["ref_seq_num"], after[3]["ref_tag_id"], after[3]["ref_msg_type"], after[3]["session_reject_reason"]) == (None, None, "D", 5)
    assert (after[4]["new_seq_no"], after[4]["gap_fill_flag"]) == (None, None)
    assert after[5]["ref_seq_num"] == 7
    assert all(row[field] is None for row in after[6:9] for field in FIELDS)
    assert tuple(after[9][field] for field in FIELDS[2:]) == (7, 34, "D", 5)
    with store.connection() as conn:
        check_integrity(conn, 3)

    after_upgrade = digest(store.path)
    again = Store(store.path, mode="upgrade").upgrade_result
    assert (again.repaired_messages, again.recovered_fields, again.stale_investigations, again.unrecoverable_messages) == (0, 0, 0, 3)
    assert digest(store.path) == after_upgrade
    store.analyze_fix_source(source)
    findings = build_fix_findings_export_report(store, source, session_key, finding_type="reject")
    valid = next(item for item in findings.findings if item.physical_source_line == 10)
    assert tuple(valid.details[key] for key in FIELDS[2:]) == (7, 34, "D", 5)
    messages = build_fix_messages_export_report(store, source, session_key, message_ids=[after[9]["id"]])
    assert messages.messages[0].original_raw_message == REJECT
    assert messages.messages[0].ordered_tag_value_pairs == tuple(map(tuple, after[9]["tags"]))
    assert any(row.new_sequence_number == 8 for row in build_fix_sequence_report(store, source, session_key).sequence_resets)
    assert '"ref_seq_num": 7' in render_fix_report(findings, "json")
    assert any(json.loads(row["structured_json"]).get("details", {}).get("ref_seq_num") == 7
               for row in csv.DictReader(StringIO(render_fix_report(findings, "csv"))))
    assert '"ref_seq_num":7' in render_fix_report(findings, "txt")


@pytest.mark.parametrize("version", [2, 3])
def test_metadata_recovery_rolls_back_schema_and_rows(tmp_path, monkeypatch, version):
    current, source = import_capture(tmp_path / "current.db", REJECT.encode())
    path = tmp_path / "historical.db" if version == 2 else current.path
    if version == 2:
        make_v2(path, current)
    else:
        with current.connection() as conn:
            erase_metadata(conn, source)
            conn.commit()
        current.analyze_fix_source(source)
    original = digest(path)
    recover = Store._recover_fix_metadata

    def fail_after_writes(self, conn):
        assert recover(self, conn)[:2] == (1, 4)
        raise sqlite3.OperationalError("injected metadata failure")

    with monkeypatch.context() as patch:
        patch.setattr(Store, "_recover_fix_metadata", fail_after_writes)
        with pytest.raises(sqlite3.OperationalError, match="injected metadata failure"):
            Store(path) if version == 2 else Store(path, mode="upgrade")
    assert digest(path) == original
    with closing(sqlite3.connect(path)) as conn:
        check_integrity(conn, version)
    if version == 2:
        repaired = Store(path)
    else:
        Store(path, mode="upgrade")
        repaired = current
    assert repaired.page_fix_messages([source])[0]["ref_seq_num"] == 7


def test_sources_rejects_v2_without_migrating(tmp_path, capsys):
    fresh, _ = import_capture(tmp_path / "fresh.db", REJECT.encode())
    historical = tmp_path / "historical.db"
    make_v2(historical, fresh)
    original = digest(historical)
    assert invoke(historical, "sources") == 2
    assert "fix upgrade" in capsys.readouterr().out
    assert digest(historical) == original
    with closing(sqlite3.connect(historical)) as conn:
        check_integrity(conn, 2)


def persistent_snapshot(path):
    """Include database contents, history and any persistent journal files."""
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as conn:
        check_integrity(conn, 3)
        data = tuple(conn.iterdump())
    files = [path, Path(f"{path}-wal"), Path(f"{path}-journal")]
    return data, {file.name: digest(file) for file in files if file.is_file()}


def read_commands(source, session, message):
    scope = ("--source", source, "--session", session)
    return [
        ("sources",),
        ("message", "--source", source, "--message-id", str(message)),
        ("sessions", "--source", source),
        ("investigate", *scope),
        ("findings", *scope),
        *(("report", category, *scope) for category in ("session", "sequence", "findings", "messages")),
    ]


def test_all_current_inspection_commands_preserve_persistent_state(tmp_path, capsys):
    path = tmp_path / "capture # \u00e9vidence.db"
    store, source = import_capture(path)
    store.analyze_fix_source(source)
    session = store.page_fix_sessions(source)[0]["session_key"]
    message = store.page_fix_messages([source])[0]["id"]
    original = persistent_snapshot(path)
    for command in read_commands(source, session, message):
        assert invoke(path, *command) == 0, command
        assert persistent_snapshot(path) == original, command
    assert "No export file was written" in capsys.readouterr().out


@pytest.mark.parametrize("category", ["session", "sequence", "findings", "messages"])
def test_cli_report_files_leave_database_and_sidecars_unchanged(tmp_path, category):
    store, source = import_capture(tmp_path / "report.db")
    store.analyze_fix_source(source)
    session = store.page_fix_sessions(source)[0]["session_key"]
    original = persistent_snapshot(store.path)
    for fmt in ("json", "csv", "txt"):
        output = tmp_path / f"{category}.{fmt}"
        command = ("report", category, "--source", source, "--session", session, "--format", fmt, "--output", str(output))
        assert invoke(store.path, *command) == 0
        assert output.stat().st_size > 0
        assert persistent_snapshot(store.path) == original
        assert invoke(store.path, *command) == 1
        assert persistent_snapshot(store.path) == original
    protected_output = Path(f"{store.path}-wal")
    assert invoke(store.path, "report", category, "--source", source, "--session", session,
                  "--format", "json", "--output", str(protected_output)) == 2
    assert not protected_output.exists()
    assert persistent_snapshot(store.path) == original


@pytest.mark.parametrize("state, explanation", [
    ("missing", "No completed FIX analysis"),
    ("old-rules", "older rules version"),
    ("repaired", "stale after metadata recovery"),
])
def test_missing_or_stale_analysis_leaves_evidence_accessible_and_creates_no_reports(tmp_path, capsys, state, explanation):
    store, source = import_capture(tmp_path / "stale.db")
    expected_session = "unassigned"
    if state != "missing":
        store.analyze_fix_source(source)
        expected_session = store.page_fix_sessions(source)[0]["session_key"]
        with store.connection() as conn:
            column, value = ("status", "stale") if state == "repaired" else ("rules_version", "fix-session-v1")
            conn.execute(f"UPDATE fix_investigations SET {column}=? WHERE source_id=?", (value, source))
            conn.commit()
    messages = store.page_fix_messages([source])
    allow_sources, allow_message, *needs_analysis = read_commands(source, expected_session, messages[0]["id"])
    original = persistent_snapshot(store.path)
    assert invoke(store.path, *allow_sources) == 0
    assert invoke(store.path, *allow_message) == 0
    raw_output = capsys.readouterr().out
    assert messages[0]["raw_message"] in raw_output and "Finding IDs:" not in raw_output
    for command in needs_analysis:
        assert invoke(store.path, *command) == 2, command
        output = capsys.readouterr().out
        assert explanation in output and "fix refresh" in output
    destination = tmp_path / "failed.json"
    assert invoke(store.path, *needs_analysis[-1], "--format", "json", "--output", str(destination)) == 2
    assert not destination.exists()
    assert not list(tmp_path.glob(".fix-report-*"))
    assert persistent_snapshot(store.path) == original


def test_cli_upgrade_then_refresh_is_explicit_and_repeatable(tmp_path, capsys):
    fresh, source = import_capture(tmp_path / "fresh.db", REJECT.encode())
    path = tmp_path / "phase v2.db"
    make_v2(path, fresh)
    original = digest(path)
    assert invoke(path, "refresh", "--source", source) == 2
    assert "fix upgrade" in capsys.readouterr().out
    assert digest(path) == original
    assert invoke(path, "upgrade") == 0
    output = capsys.readouterr().out
    assert "Schema v2 -> v3" in output and "Recovered 4 field(s) in 1 message(s)" in output
    store = Store(path, mode="ro")
    assert store.fix_investigation(source) is None
    assert store.page_fix_messages([source]) == fresh.page_fix_messages([source])
    before_refresh = persistent_snapshot(path)
    assert invoke(path, "upgrade") == 0
    assert "Schema v3 -> v3" in capsys.readouterr().out
    assert persistent_snapshot(path) == before_refresh
    assert invoke(path, "refresh", "--source", "missing") == 2
    assert "Unknown source revision" in capsys.readouterr().out
    assert persistent_snapshot(path) == before_refresh
    assert invoke(path, "refresh", "--source", source) == 0
    assert "Rebuilt FIX analysis" in capsys.readouterr().out
    assert store.current_fix_investigation(source)["rules_version"] == "fix-session-v2"
    assert store.page_fix_messages([source]) == fresh.page_fix_messages([source])
    current = persistent_snapshot(path)
    assert invoke(path, "refresh", "--source", source) == 0
    assert "Reused FIX analysis" in capsys.readouterr().out
    assert persistent_snapshot(path) == current


def test_explicit_v3_repair_invalidates_existing_report_and_requires_refresh(tmp_path, capsys):
    store, source = import_capture(tmp_path / "repair.db", REJECT.encode())
    with store.connection() as conn:
        erase_metadata(conn, source)
        conn.commit()
    store.analyze_fix_source(source)
    session = store.page_fix_sessions(source)[0]["session_key"]
    original = persistent_snapshot(store.path)
    command = ("report", "session", "--source", source, "--session", session)
    assert invoke(store.path, *command) == 0
    assert "missing_optional_reject_fields" in capsys.readouterr().out
    assert persistent_snapshot(store.path) == original
    assert invoke(store.path, "upgrade") == 0
    output = capsys.readouterr().out
    assert "Schema v3 -> v3" in output and "Marked 1 investigation(s) stale" in output
    stale = persistent_snapshot(store.path)
    assert invoke(store.path, *command) == 2
    assert "stale after metadata recovery" in capsys.readouterr().out
    assert persistent_snapshot(store.path) == stale
    assert invoke(store.path, "refresh", "--source", source) == 0
    assert "Rebuilt FIX analysis" in capsys.readouterr().out
    assert invoke(store.path, *command) == 0
    assert "missing_optional_reject_fields" not in capsys.readouterr().out


def test_failed_explicit_refresh_rolls_back_staged_derived_changes(tmp_path, capsys):
    store, source = import_capture(tmp_path / "refresh.db")
    store.analyze_fix_source(source)
    with store.connection() as conn:
        conn.execute("UPDATE fix_investigations SET status='stale' WHERE source_id=?", (source,))
        conn.execute("""CREATE TRIGGER broken_refresh BEFORE INSERT ON fix_findings
                        BEGIN SELECT RAISE(ABORT, 'injected refresh failure'); END""")
        conn.commit()
    original = persistent_snapshot(store.path)
    assert invoke(store.path, "refresh", "--source", source) == 1
    assert "injected refresh failure" in capsys.readouterr().out
    assert persistent_snapshot(store.path) == original
    with store.connection() as conn:
        conn.execute("DROP TRIGGER broken_refresh")
    assert invoke(store.path, "refresh", "--source", source) == 0
    assert store.current_fix_investigation(source)["status"] == "complete"


def test_refuses_missing_nonproject_incomplete_and_future_database_paths(tmp_path, capsys):
    missing = tmp_path / "missing" / "missing.db"
    for command in (("sources",), ("upgrade",), ("refresh", "--source", "sample")):
        assert invoke(missing, *command) == 1
        assert "database file was not found" in capsys.readouterr().out
        assert not missing.parent.exists()
    unrelated = tmp_path / "unrelated.db"
    with closing(sqlite3.connect(unrelated)) as conn:
        conn.execute("CREATE TABLE unrelated_data(value)")
    invalid, _ = import_capture(tmp_path / "incomplete.db", REJECT.encode())
    future, _ = import_capture(tmp_path / "future.db", REJECT.encode())
    with invalid.connection() as conn:
        conn.execute("DROP TABLE fix_sessions")
    with future.connection() as conn:
        conn.execute("PRAGMA user_version=4")
    for path, explanation in [(unrelated, "supported legacy"), (invalid.path, "incomplete"), (future.path, "future schema")]:
        original = digest(path)
        for command in (("sources",), ("upgrade",), ("refresh", "--source", "sample")):
            assert invoke(path, *command) == 2
            assert explanation in capsys.readouterr().out
            assert digest(path) == original


@pytest.mark.parametrize("command, required", [
    (("upgrade",), "--database"),
    (("refresh", "--source", "sample"), "--database"),
    (("refresh", "--database", "missing.db"), "--source"),
])
def test_maintenance_commands_require_explicit_arguments(command, required, capsys):
    with pytest.raises(SystemExit) as error:
        cli(["fix", *command])
    assert error.value.code == 2
    assert required in capsys.readouterr().err


def test_read_only_connection_is_enforced_by_sqlite(tmp_path):
    store, source = import_capture(tmp_path / "enforced.db", REJECT.encode())
    original = persistent_snapshot(store.path)
    with Store(store.path, mode="ro").connection() as conn:
        conn.execute("PRAGMA query_only=OFF")
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("UPDATE source_revisions SET active=0 WHERE id=?", (source,))
    assert persistent_snapshot(store.path) == original


def test_read_only_subprocess_sees_uncheckpointed_wal_and_snapshot_stays_consistent(tmp_path):
    path = tmp_path / "live # \u00e9vidence.db"
    store = Store(path)
    with closing(sqlite3.connect(path)) as keeper:
        assert keeper.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        keeper.execute("PRAGMA wal_autocheckpoint=0")
        keeper.execute("BEGIN")
        assert keeper.execute("SELECT COUNT(*) FROM source_revisions").fetchone()[0] == 0
        main_before_import = digest(path)
        result = store.import_fix_sources([SourceInput.upload(BytesIO(REJECT.encode()), "synthetic.fix")])
        source, = result.source_ids
        store.analyze_fix_source(source)
        assert digest(path) == main_before_import
        assert Path(f"{path}-wal").stat().st_size > 0
        assert Path(f"{path}-shm").is_file()
        assert keeper.execute("SELECT COUNT(*) FROM source_revisions").fetchone()[0] == 0
        original = persistent_snapshot(path)
        run = subprocess.run([sys.executable, "-B", "-m", "log_analyzer", "fix", "sources", "--database", str(path)],
                             cwd=Path(__file__).resolve().parents[1], env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                             capture_output=True, check=True, encoding="utf-8")
        assert source in run.stdout
        assert persistent_snapshot(path) == original

        reader = Store(path, mode="ro")
        with reader.read_snapshot():
            assert len(reader.page_fix_sources()) == 1
            store.import_fix_sources([SourceInput.upload(BytesIO(RESET.encode()), "another.fix")])
            assert len(reader.page_fix_sources()) == 1
        assert len(reader.page_fix_sources()) == 2
