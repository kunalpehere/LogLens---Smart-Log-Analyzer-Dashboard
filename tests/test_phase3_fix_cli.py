from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pytest

from log_analyzer import fix_cli
from log_analyzer.cli import cli
from log_analyzer.limits import DEFAULT_LIMITS
from log_analyzer.storage import Store
from log_analyzer.streams import SourceInput


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/fix44_session.log"


def memory_source(raw: bytes, name: str, identity: str) -> SourceInput:
    @contextmanager
    def opened():
        yield BytesIO(raw)
    return SourceInput(name, identity, opened)


def imported_db(tmp_path, raw=None):
    database = tmp_path / "cli.db"
    store = Store(database)
    source = SourceInput.file(FIXTURE) if raw is None else memory_source(raw, "cli-synthetic.fix", "cli-synthetic")
    imported = store.import_fix_sources([source])
    store.analyze_fix_source(imported.source_ids[0])
    return database, imported.source_ids[0]


def invoke(database, *args):
    return cli(["fix", *args, "--database", str(database)])


def test_sources_lists_revision_run_status_and_empty_database(tmp_path, capsys):
    missing = tmp_path / "empty.db"
    assert invoke(missing, "sources") == 1
    assert "database file was not found" in capsys.readouterr().out
    assert not missing.exists()
    empty_store = tmp_path / "no-fix.db"
    Store(empty_store)
    assert invoke(empty_store, "sources") == 0
    assert "No FIX source revisions" in capsys.readouterr().out
    database, source_id = imported_db(tmp_path)
    assert invoke(database, "sources") == 0
    output = capsys.readouterr().out
    assert source_id in output and "cli.db" not in output
    assert "success" in output and "MESSAGES" in output


def test_session_list_and_invalid_source_are_clear(tmp_path, capsys):
    extra = b"8=FIX.4.4|9=0|35=U|34=1|49=ALPHA|56=BETA|10=000\n"
    database, source_id = imported_db(tmp_path, FIXTURE.read_bytes() + extra)
    assert invoke(database, "sessions", "--source", "missing") == 2
    assert "Unknown source revision" in capsys.readouterr().out
    assert invoke(database, "sessions", "--source", source_id) == 0
    output = capsys.readouterr().out
    assert "identified_within_capture" in output
    assert "CLIENT → VENUE" in output and "VENUE → CLIENT" in output
    assert "ALPHA ↔ BETA" in output
    assert "unassigned" in output


def test_session_investigation_reuses_all_phase2_finding_categories(tmp_path, capsys):
    database, source_id = imported_db(tmp_path)
    store = Store(database)
    session = next(row for row in store.page_fix_sessions(source_id, size=100)
                   if row["identity_status"] == "identified_within_capture")
    assert invoke(database, "investigate", "--source", source_id, "--session", session["session_key"]) == 0
    output = capsys.readouterr().out
    for kind in ("sequence_gap", "repeated_sequence", "out_of_order", "sequence_reset", "logon", "logout", "reject"):
        assert kind in output
    assert "First observed message" in output and "line" in output
    assert "Analysis: fix-session-v2" in output
    assert invoke(database, "investigate", "--source", source_id, "--session", "unknown-session") == 2
    assert "session key was not found" in capsys.readouterr().out


def test_findings_are_paged_and_traceable(tmp_path, capsys):
    database, source_id = imported_db(tmp_path)
    assert invoke(database, "findings", "--source", source_id, "--type", "sequence_gap", "--limit", "1") == 0
    output = capsys.readouterr().out
    assert "sequence_gap" in output and source_id in output and " | 3 | " in output
    assert "Showing 1 of" in output
    assert invoke(database, "findings", "--source", source_id, "--type", "not-a-finding") == 0
    assert "No matching findings" in capsys.readouterr().out


def test_message_inspection_preserves_order_repeats_unknown_tags_and_raw_evidence(tmp_path, capsys):
    raw = b"8=FIX.4.4|9=0|35=U|34=1|49=CLIENT|56=VENUE|55=A|55=B|9999=x|10=000\n"
    database, source_id = imported_db(tmp_path, raw)
    store = Store(database)
    message = store.page_fix_messages([source_id], size=1)[0]
    assert invoke(database, "message", "--source", source_id, "--message-id", str(message["id"])) == 0
    output = capsys.readouterr().out
    assert "55=A" in output and "55=B" in output and "9999=x" in output
    assert raw.decode().strip() in output
    assert output.index("55=A") < output.index("55=B") < output.index("9999=x")
    assert invoke(database, "message", "--source", source_id, "--message-id", "999999") == 2
    assert "message ID was not found" in capsys.readouterr().out


def test_empty_session_list_help_and_invalid_paging(tmp_path, capsys):
    database = tmp_path / "empty-import.db"
    imported = Store(database).import_fix_sources([memory_source(b"", "empty.fix", "empty")])
    source_id = imported.source_ids[0]
    assert invoke(database, "sessions", "--source", source_id) == 2
    assert "fix refresh" in capsys.readouterr().out
    assert invoke(database, "refresh", "--source", source_id) == 0
    assert invoke(database, "sessions", "--source", source_id) == 0
    assert "No FIX sessions" in capsys.readouterr().out
    with pytest.raises(SystemExit) as help_exit:
        cli(["fix", "--help"])
    assert help_exit.value.code == 0
    help_text = capsys.readouterr().out
    for command in ("sources", "sessions", "investigate", "findings", "message"):
        assert command in help_text
    with pytest.raises(SystemExit) as invalid:
        cli(["fix", "sources", "--limit", "0"])
    assert invalid.value.code == 2
    assert "--limit must be between" in capsys.readouterr().err


@pytest.fixture(scope="module")
def pagination_fixture(tmp_path_factory):
    database, source_id = imported_db(tmp_path_factory.mktemp("fix-limit"))
    sessions = Store(database, mode="ro").page_fix_sessions(source_id)
    session_key = next(row["session_key"] for row in sessions
                       if row["identity_status"] == "identified_within_capture")
    return database, source_id, session_key, database.read_bytes()


@pytest.fixture(params=[
    pytest.param(("sources",), id="sources"),
    pytest.param(("sessions", "--source", "{source}"), id="sessions"),
    pytest.param(("investigate", "--source", "{source}", "--session", "{session}"), id="investigate"),
    pytest.param(("findings", "--source", "{source}"), id="findings"),
    pytest.param(("report", "findings", "--source", "{source}", "--session", "{session}"), id="report-findings"),
    pytest.param(("report", "messages", "--source", "{source}", "--session", "{session}"), id="report-messages"),
])
def limit_command(request, pagination_fixture):
    database, source, session, original = pagination_fixture
    command = tuple(part.format(source=source, session=session) for part in request.param)
    return database, command, original


def test_limit_help_uses_store_default_and_maximum(limit_command, capsys):
    database, command, _ = limit_command
    with pytest.raises(SystemExit) as result:
        invoke(database, *command, "--help")
    assert result.value.code == 0
    output = capsys.readouterr()
    assert "default: 100; maximum: 200" in " ".join(output.out.split())
    assert not output.err


@pytest.mark.parametrize("limit, exit_code", [
    (1, 0), (0, 2), (-1, 2), (199, 0), (200, 0), (201, 2), (1000, 2),
])
def test_limit_boundaries_leave_database_unchanged(limit_command, limit, exit_code, capsys):
    database, command, original = limit_command
    if exit_code == 0:
        assert invoke(database, *command, "--limit", str(limit)) == 0
        output = capsys.readouterr()
        assert output.out and not output.err
    else:
        with pytest.raises(SystemExit) as result:
            invoke(database, *command, "--limit", str(limit))
        assert result.value.code == 2
        output = capsys.readouterr()
        assert "--limit must be between 1 and 200" in output.err and not output.out
    assert database.read_bytes() == original
    assert list(database.parent.iterdir()) == [database]


def test_configured_limit_applies_to_help_validation_and_read_only_store(limit_command, capsys, monkeypatch):
    database, command, original = limit_command
    limits = replace(DEFAULT_LIMITS, preview_size=2, max_page_size=201)
    monkeypatch.setattr(fix_cli, "DEFAULT_LIMITS", limits)
    read_snapshot = Store.read_snapshot
    opened_with = []

    @contextmanager
    def checked_snapshot(store):
        with read_snapshot(store):
            with store.connection() as connection:
                assert connection.in_transaction
                assert connection.execute("PRAGMA query_only").fetchone()[0] == 1
            opened_with.append(store.limits)
            yield

    monkeypatch.setattr(Store, "read_snapshot", checked_snapshot)
    with pytest.raises(SystemExit) as help_result:
        invoke(database, *command, "--help")
    assert help_result.value.code == 0
    assert "default: 2; maximum: 201" in " ".join(capsys.readouterr().out.split())

    with pytest.raises(SystemExit) as rejected:
        invoke(database, *command, "--limit", "202")
    assert rejected.value.code == 2
    assert "--limit must be between 1 and 201" in capsys.readouterr().err
    assert not opened_with

    assert invoke(database, *command, "--limit", "201") == 0
    assert opened_with == [limits]
    assert not capsys.readouterr().err
    assert database.read_bytes() == original
