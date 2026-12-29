from contextlib import contextmanager
from io import BytesIO
import sqlite3

import pytest

from database import _ensure_schema
from log_analyzer.storage import ImportFailure, Store, _SCHEMA
from log_analyzer.streams import SourceInput


ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "fix44_pipe.log"


def memory_source(raw, name="sample.fix", identity=None):
    @contextmanager
    def opened():
        yield BytesIO(raw)
    return SourceInput(name, identity or name, opened)


def table_count(store, table):
    with store.connection() as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def make_v1_database(path):
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE log_entries (id INTEGER PRIMARY KEY, file TEXT, date TEXT, time TEXT, level TEXT, message TEXT)")
        _ensure_schema(conn)
        conn.execute("INSERT INTO log_entries(file,date,time,level,message) VALUES ('legacy.log','2026-10-15','12:00:00','ERROR','preserve me')")
        for statement in _SCHEMA.split(";"):
            if statement.strip():
                conn.execute(statement)
        conn.execute("INSERT INTO schema_migrations VALUES (1,'2026-10-15T00:00:00+00:00')")
        conn.execute("PRAGMA user_version=1")


def test_fix_import_persists_tags_raw_evidence_and_source_run(tmp_path):
    store = Store(tmp_path / "fix.db")
    imported = store.import_fix_sources([SourceInput.file(FIXTURE)])
    source = store.fix_source(imported.source_ids[0])
    messages = store.page_fix_messages(imported.source_ids, size=10)
    issues = store.page_fix_issues(imported.source_ids[0], size=10)
    assert source.run_id == imported.run_id
    assert source.stats["message_count"] == 2
    assert source.stats["malformed_count"] == 2
    assert len(messages) == 2
    assert messages[0]["msg_type_name"] == "Logon"
    assert messages[0]["tags"][:2] == [["8", "FIX.4.4"], ["9", "0"]]
    assert messages[0]["raw_message"].startswith("8=FIX.4.4|")
    assert len(issues) == 2
    assert issues[0]["category"] == "unsupported-version"
    assert table_count(store, "stored_events") == 0
    assert table_count(store, "fix_messages") == 2


def test_fix_import_reuses_unchanged_revision(tmp_path):
    store = Store(tmp_path / "fix.db")
    source = SourceInput.file(FIXTURE)
    first = store.import_fix_sources([source])
    second = store.import_fix_sources([source], run_id=first.run_id)
    assert second.reused == 1
    assert second.source_ids == first.source_ids
    assert table_count(store, "source_revisions") == 1
    assert table_count(store, "fix_messages") == 2


def test_fix_and_general_modes_cannot_share_active_run(tmp_path):
    store = Store(tmp_path / "fix.db")
    fix = store.import_fix_sources([SourceInput.file(FIXTURE)])
    general_source = memory_source(b"2026-10-15T12:00:00Z ERROR example\n", "sample.log")
    with pytest.raises(ImportFailure, match="cannot accept general-log"):
        store.import_sources([general_source], run_id=fix.run_id)
    general = store.import_sources([general_source])
    with pytest.raises(ImportFailure, match="cannot accept FIX"):
        store.import_fix_sources([SourceInput.file(FIXTURE)], run_id=general.run_id)
    assert table_count(store, "fix_messages") == 2
    assert table_count(store, "stored_events") == 1


def test_fix_transaction_rolls_back_all_records_on_storage_failure(tmp_path):
    store = Store(tmp_path / "fix.db")
    with store.connection() as conn:
        conn.execute("CREATE TRIGGER fail_fix BEFORE INSERT ON fix_messages BEGIN SELECT RAISE(ABORT, 'injected failure'); END")
    with pytest.raises(ImportFailure, match="injected failure"):
        store.import_fix_sources([SourceInput.file(FIXTURE)])
    assert table_count(store, "analysis_runs") == 0
    assert table_count(store, "source_revisions") == 0
    assert table_count(store, "fix_messages") == 0
    assert table_count(store, "fix_issues") == 0


def test_v1_migration_is_additive_and_general_log_still_works(tmp_path):
    path = tmp_path / "legacy.db"
    make_v1_database(path)
    store = Store(path)
    with store.connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 3
        assert conn.execute("SELECT message FROM log_entries").fetchone()[0] == "preserve me"
        assert conn.execute("SELECT COUNT(*) FROM fix_messages").fetchone()[0] == 0
    general = store.import_sources([memory_source(b"2026-10-15T12:00:00Z ERROR new\n", "new.log")])
    assert store.view(general.source_ids).event_count == 1
    with store.connection() as conn:
        assert conn.execute("SELECT message FROM log_entries ORDER BY id").fetchall()[-1][0] == "new"
        assert conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()[-1][0] == 3


def test_fix_source_read_failure_does_not_publish_partial_data(tmp_path):
    store = Store(tmp_path / "fix.db")
    existing = store.import_fix_sources([SourceInput.file(FIXTURE)])
    before = table_count(store, "fix_messages")
    missing = SourceInput.file(tmp_path / "missing.fix")
    with pytest.raises(ImportFailure, match="FileNotFoundError"):
        store.import_fix_sources([memory_source(b"8=FIX.4.4|9=0|35=A|10=000", "new.fix"), missing], run_id=existing.run_id)
    assert table_count(store, "fix_messages") == before
    assert store.run_sources(existing.run_id) == existing.source_ids
