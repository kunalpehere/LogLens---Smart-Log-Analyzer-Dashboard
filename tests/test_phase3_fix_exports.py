from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

import pytest

from log_analyzer.cli import cli
from log_analyzer.fix_reports import (
    build_fix_findings_export_report,
    build_fix_messages_export_report,
)
from log_analyzer.storage import Store
from log_analyzer.streams import SourceInput


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/fix44_session.log"


def memory_source(raw: bytes, identity: str) -> SourceInput:
    @contextmanager
    def opened():
        yield BytesIO(raw)
    return SourceInput("export-test.fix", identity, opened)


def prepared(tmp_path, raw=None):
    store = Store(tmp_path / "fix-export.db")
    source = SourceInput.file(FIXTURE) if raw is None else memory_source(raw, "export-test")
    source_id = store.import_fix_sources([source]).source_ids[0]
    store.analyze_fix_source(source_id)
    session = next(item for item in store.page_fix_sessions(source_id, size=100)
                   if item["identity_status"] == "identified_within_capture")
    return store, source_id, session


def test_findings_export_metadata_filters_limits_and_preserves_meaning(tmp_path):
    store, source_id, session = prepared(tmp_path)
    report = build_fix_findings_export_report(store, source_id, session["session_key"],
        sender_comp_id="CLIENT", target_comp_id="VENUE", finding_type="sequence_gap", limit=1)
    assert report.metadata.report_type == "fix_findings_export"
    assert report.metadata.schema_version == 1 and report.metadata.generated_at_utc.endswith("+00:00")
    assert report.metadata.source_revision == source_id and report.metadata.session_identifier == session["session_key"]
    assert report.total_matching_findings == 1 and report.exported_finding_count == 1
    finding = report.findings[0]
    stored = store.page_fix_findings(source_id, size=1, session_key=session["session_key"], finding_type="sequence_gap")[0]
    assert finding.finding_identifier == stored["id"]
    assert finding.certainty == stored["certainty"] and finding.explanation == stored["explanation"]
    assert finding.physical_source_line == stored["line_number"]
    assert finding.original_raw_message_reference["message_id"] == finding.message_identifier
    assert "severity" not in report.to_dict()["findings"][0]


def test_findings_export_empty_invalid_and_deterministic_pages(tmp_path):
    store, source_id, session = prepared(tmp_path)
    full = build_fix_findings_export_report(store, source_id, session["session_key"], limit=2)
    next_page = build_fix_findings_export_report(store, source_id, session["session_key"], limit=2, offset=2)
    assert [item.finding_identifier for item in next_page.findings] != [item.finding_identifier for item in full.findings]
    assert [item.finding_identifier for item in full.findings + next_page.findings] == sorted(
        item.finding_identifier for item in full.findings + next_page.findings)
    empty = build_fix_findings_export_report(store, source_id, session["session_key"], finding_type="unknown_type")
    assert empty.total_matching_findings == empty.exported_finding_count == 0
    assert empty.empty_state_message
    with pytest.raises(ValueError, match="Unknown source"):
        build_fix_findings_export_report(store, "missing", session["session_key"])
    with pytest.raises(ValueError, match="Unknown FIX session"):
        build_fix_findings_export_report(store, source_id, "missing")
    with pytest.raises(ValueError, match="both sender and target"):
        build_fix_findings_export_report(store, source_id, session["session_key"], sender_comp_id="CLIENT")


def test_message_export_keeps_order_repeats_unknown_raw_and_scopes_ids(tmp_path):
    raw = (b"8=FIX.4.4|9=0|35=U|34=1|49=ALPHA|56=BETA|52=20261227-12:00:00|"
           b"58=first|9999=custom|58=second|10=000\n"
           b"8=FIX.4.4|9=0|35=U|34=1|49=GAMMA|56=DELTA|52=20261227-12:00:00|10=000\n")
    store, source_id, session = prepared(tmp_path, raw)
    message_id = store.page_fix_messages([source_id], size=1)[0]["id"]
    report = build_fix_messages_export_report(store, source_id, session["session_key"],
        message_ids=[message_id], sender_comp_id="ALPHA", target_comp_id="BETA", limit=1)
    message = report.messages[0]
    assert report.total_matching_messages == report.exported_message_count == 1
    assert message.source_revision == source_id and message.source_line == 1
    tag_values = message.ordered_tag_value_pairs
    repeated_positions = [index for index, (tag, _) in enumerate(tag_values) if tag == "58"]
    assert tuple(tag_values[index] for index in repeated_positions) == (("58", "first"), ("58", "second"))
    assert tag_values[repeated_positions[0] + 1] == ("9999", "custom")
    assert message.repeated_tag_value_pairs == (("58", "first"), ("58", "second"))
    assert message.unknown_tag_value_pairs == (("9999", "custom"),)
    assert message.original_raw_message == raw.decode().splitlines()[0]
    other_id = store.page_fix_messages([source_id], size=1, offset=1)[0]["id"]
    with pytest.raises(ValueError, match="outside the selected session"):
        build_fix_messages_export_report(store, source_id, session["session_key"], message_ids=[other_id], limit=1)
    with pytest.raises(ValueError, match="does not belong to source revision"):
        build_fix_messages_export_report(store, source_id, session["session_key"], message_ids=[999999], limit=1)


def test_message_export_bounded_empty_and_refuses_oversize_raw_evidence(tmp_path):
    store, source_id, session = prepared(tmp_path)
    report = build_fix_messages_export_report(store, source_id, session["session_key"], limit=1)
    assert report.total_matching_messages == store.count_fix_messages(source_id, session_key=session["session_key"])
    assert report.exported_message_count == 1
    empty = build_fix_messages_export_report(store, source_id, session["session_key"],
        sender_comp_id="VENUE", target_comp_id="CLIENT", limit=1, offset=100)
    assert empty.exported_message_count == 0 and "requested page" in empty.empty_state_message
    message_id = report.messages[0].message_identifier
    with store.connection() as conn:
        conn.execute("UPDATE fix_messages SET raw_message=? WHERE source_id=? AND id=?",
                     ("x" * (store.limits.max_line_chars + 1), source_id, message_id))
        conn.commit()
    with pytest.raises(ValueError, match="complete message evidence was not exported"):
        build_fix_messages_export_report(store, source_id, session["session_key"], message_ids=[message_id], limit=1)


def test_export_cli_commands_are_bounded_and_do_not_print_raw_message(tmp_path, capsys):
    store, source_id, session = prepared(tmp_path)
    database = store.path
    common = ["--source", source_id, "--session", session["session_key"], "--database", str(database)]
    assert cli(["fix", "report", "findings", *common, "--limit", "1"]) == 0
    findings_output = capsys.readouterr().out
    assert "fix_findings_export schema 1" in findings_output and "1 exported of" in findings_output
    assert "No export file was written" in findings_output
    assert cli(["fix", "report", "messages", *common, "--limit", "1"]) == 0
    message_output = capsys.readouterr().out
    assert "fix_messages_export schema 1" in message_output and "1 exported of" in message_output
    assert "raw evidence" in message_output and FIXTURE.read_text(encoding="utf-8").splitlines()[0] not in message_output

