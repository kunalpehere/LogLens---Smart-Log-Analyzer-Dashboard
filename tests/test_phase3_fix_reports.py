from contextlib import contextmanager
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path

from log_analyzer.cli import cli
from log_analyzer.fix_reports import REPORT_SCHEMA_VERSION, REPORT_TYPE, build_fix_session_report
from log_analyzer import fix_cli
from log_analyzer.storage import Store
from log_analyzer.streams import SourceInput


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/fix44_session.log"
FIXED_TIME = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)


def memory_source(raw, name="report.fix", identity="report"):
    @contextmanager
    def opened():
        yield BytesIO(raw)
    return SourceInput(name, identity, opened)


def prepared(tmp_path, raw=None):
    store = Store(tmp_path / "report.db")
    source = SourceInput.file(FIXTURE) if raw is None else memory_source(raw)
    imported = store.import_fix_sources([source])
    source_id = imported.source_ids[0]
    store.analyze_fix_source(source_id)
    identified = next((item for item in store.page_fix_sessions(source_id, size=100)
                       if item["identity_status"] == "identified_within_capture"), None)
    return store, source_id, identified


def test_report_metadata_identity_statistics_and_findings_are_complete_and_pure(tmp_path):
    store, source_id, session = prepared(tmp_path)
    before = (store.count_fix_messages(source_id), store.count_fix_findings(source_id), store.count_fix_sessions(source_id))
    report = build_fix_session_report(store, source_id, session["session_key"], generated_at=FIXED_TIME)
    after = (store.count_fix_messages(source_id), store.count_fix_findings(source_id), store.count_fix_sessions(source_id))

    assert before == after
    assert report.metadata.report_type == REPORT_TYPE
    assert report.metadata.schema_version == REPORT_SCHEMA_VERSION == 1
    assert report.metadata.generated_at_utc == "2026-12-27T12:00:00+00:00"
    assert report.metadata.application_version == "0.6.0"
    assert report.metadata.source_revision == source_id
    assert report.metadata.source_identifier == str(FIXTURE)
    assert report.metadata.import_run_identifier == store.fix_source(source_id).run_id
    assert report.metadata.session_identifier == session["session_key"]
    assert report.metadata.investigation_rules_version == "fix-session-v2"
    assert report.session.begin_string == "FIX.4.4"
    assert (report.session.endpoint_a, report.session.endpoint_b) == ("CLIENT", "VENUE")
    assert report.session.identification_status == "identified_within_capture"
    assert set(report.session.directions) == {"CLIENT → VENUE", "VENUE → CLIENT"}

    stats = report.message_statistics
    assert stats.total_messages == store.count_fix_messages(source_id, session_key=session["session_key"])
    assert sum(item.count for item in stats.by_message_type) == stats.total_messages
    assert sum(item.count for item in stats.by_direction) == stats.total_messages
    type_counts = {item.message_type: item.count for item in stats.by_message_type}
    direction_counts = {item.direction: item.count for item in stats.by_direction}
    assert type_counts["0"] == 2 and type_counts["4"] == 4
    assert direction_counts["CLIENT → VENUE"] == 15 and direction_counts["VENUE → CLIENT"] == 2
    assert stats.first_observed_message.source_line == 1
    assert stats.last_observed_message.source_line == 19
    assert stats.parser_issue_count == 0
    assert stats.session_ineligible_message_count == 1

    assert report.session_events.logon[0].details["heart_bt_int"] == 30
    assert report.session_events.logon[0].details["encrypt_method"] == 0
    assert report.session_events.logout[0].physical_source_line == 13
    assert report.session_events.heartbeat[0].details["timestamp_parse_status"] == "valid"
    reject = report.session_events.reject[0]
    assert (reject.details["ref_seq_num"], reject.details["ref_tag_id"], reject.details["ref_msg_type"], reject.details["text"]) == (11, 55, "U", "Bad Symbol")
    assert {finding.finding_type for finding in report.session_events.sequence_reset} == {"sequence_reset", "invalid_sequence_reset"}

    sequence = report.sequence_investigation
    assert sequence.sequence_gaps[0].physical_source_line == 3
    assert sequence.repeated_sequences[0].related_message_identifier is not None
    assert sequence.out_of_order[0].expected_sequence_number == 5
    assert any(finding.finding_type == "missing_sequence" for finding in sequence.invalid_or_missing_sequence)
    assert sequence.unresolved_discontinuities == sequence.sequence_gaps
    gap = sequence.sequence_gaps[0]
    assert gap.source_revision == source_id and gap.source_identifier == str(FIXTURE)
    assert gap.message_identifier is not None and gap.physical_source_line == 3
    assert gap.original_raw_message_reference["message_id"] == gap.message_identifier
    assert "raw_message" not in gap.details
    assert "does not prove message loss" in gap.explanation
    assert any("cannot distinguish simultaneous connections" in item for item in report.limitations)


def test_report_is_deterministic_except_generation_time_and_json_compatible(tmp_path):
    store, source_id, session = prepared(tmp_path)
    first = build_fix_session_report(store, source_id, session["session_key"], generated_at=FIXED_TIME).to_dict()
    later = build_fix_session_report(store, source_id, session["session_key"],
                                     generated_at=FIXED_TIME.replace(minute=1)).to_dict()
    assert first["metadata"]["generated_at_utc"] != later["metadata"]["generated_at_utc"]
    first["metadata"].pop("generated_at_utc")
    later["metadata"].pop("generated_at_utc")
    assert first == later
    assert isinstance(first["all_findings"], tuple)
    assert first["all_findings"]
    json.dumps(first, ensure_ascii=False)


def test_partial_bucket_and_empty_message_session_are_safe(tmp_path):
    raw = (b"not a FIX message\n"
           b"8=FIX.4.4|9=0|35=U|34=bad|49=CLIENT|56=VENUE|10=000\n")
    store, source_id, _ = prepared(tmp_path, raw)
    report = build_fix_session_report(store, source_id, "unassigned", generated_at=FIXED_TIME)
    assert report.session.identification_status == "partial"
    assert report.session.endpoint_a is None and report.session.endpoint_b is None
    assert report.message_statistics.total_messages == 0
    assert report.message_statistics.first_observed_message is None
    assert report.message_statistics.last_observed_message is None
    assert report.message_statistics.parser_issue_count == 2
    assert report.investigation_warnings[0].code == "incomplete_session_identity"
    assert report.all_findings[0].parser_issue_identifier is not None
    assert report.all_findings[0].original_raw_message_reference["physical_source_line"] == 1
    assert any(finding.finding_type == "invalid_sequence" for finding in report.all_findings)


def test_empty_comp_id_message_is_counted_in_partial_bucket(tmp_path):
    raw = b"8=FIX.4.4|9=0|35=U|34=1|49=|56=VENUE|10=000\n"
    store, source_id, _ = prepared(tmp_path, raw)
    report = build_fix_session_report(store, source_id, "unassigned", generated_at=FIXED_TIME)
    assert report.message_statistics.total_messages == 1
    assert report.message_statistics.by_direction[0].direction == "unassigned"
    assert report.message_statistics.session_ineligible_message_count == 1


def test_missing_optional_event_fields_remain_null_and_create_specific_warnings(tmp_path):
    raw = b"8=FIX.4.4|9=0|35=A|34=1|49=CLIENT|56=VENUE|10=000\n8=FIX.4.4|9=0|35=3|34=2|49=CLIENT|56=VENUE|10=000\n"
    store, source_id, session = prepared(tmp_path, raw)
    report = build_fix_session_report(store, source_id, session["session_key"], generated_at=FIXED_TIME)
    assert report.session_events.logon[0].details["encrypt_method"] is None
    assert report.session_events.logon[0].details["heart_bt_int"] is None
    reject = report.session_events.reject[0]
    assert all(reject.details[field] is None for field in ("ref_seq_num", "ref_tag_id", "ref_msg_type", "text"))
    codes = {warning.code for warning in report.investigation_warnings}
    assert "missing_optional_logon_fields" in codes
    assert "missing_optional_reject_fields" in codes


def test_builder_rejects_unknown_or_unanalyzed_session_without_writing(tmp_path):
    store = Store(tmp_path / "unprocessed.db")
    imported = store.import_fix_sources([SourceInput.file(FIXTURE)])
    source_id = imported.source_ids[0]
    try:
        build_fix_session_report(store, source_id, "unknown", generated_at=FIXED_TIME)
    except ValueError as error:
        assert "Unknown FIX session" in str(error)
    else:
        raise AssertionError("unknown session should be rejected")
    assert store.fix_investigation(source_id) is None


def test_cli_session_report_preview_and_invalid_identifiers(tmp_path, capsys):
    store, source_id, session = prepared(tmp_path)
    database = store.path
    result = cli(["fix", "report", "session", "--source", source_id,
                  "--session", session["session_key"], "--database", str(database)])
    assert result == 0
    output = capsys.readouterr().out
    assert "fix_session_summary schema 1" in output
    assert "SequenceReset=" in output and "gaps=2" in output
    assert "No report file was written" in output
    assert cli(["fix", "report", "session", "--source", "missing", "--session", "missing",
                "--database", str(database)]) == 2
    assert "Unknown source revision" in capsys.readouterr().out
    assert cli(["fix", "report", "session", "--source", source_id, "--session", "missing",
                "--database", str(database)]) == 2
    assert "Unknown FIX session" in capsys.readouterr().out


def test_cli_report_handles_issue_only_partial_bucket(tmp_path, capsys):
    store, source_id, _ = prepared(tmp_path, b"not FIX\n")
    assert cli(["fix", "report", "session", "--source", source_id, "--session", "unassigned",
                "--database", str(store.path)]) == 0
    output = capsys.readouterr().out
    assert "Messages: 0; parser issues: 1" in output
    assert "Directions: unavailable" in output
    assert "incomplete_session_identity" in output


def test_terminal_preview_escapes_characters_unsupported_by_windows_console(monkeypatch):
    class Console:
        encoding = "cp1252"

        def __init__(self):
            self.value = ""

        def write(self, value):
            self.value += value

        def flush(self):
            pass

    console = Console()
    monkeypatch.setattr(fix_cli.sys, "stdout", console)
    fix_cli._terminal_print("CLIENT → VENUE")
    assert console.value == "CLIENT \\u2192 VENUE\n"

