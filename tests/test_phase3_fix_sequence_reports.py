from contextlib import contextmanager
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path

import pytest

from log_analyzer.cli import cli
from log_analyzer.fix_reports import (
    SEQUENCE_FINDING_TYPES,
    SEQUENCE_REPORT_SCHEMA_VERSION,
    SEQUENCE_REPORT_TYPE,
    build_fix_sequence_report,
)
from log_analyzer.storage import Store
from log_analyzer.streams import SourceInput


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/fix44_session.log"
FIXED_TIME = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)


def memory_source(raw, identity="sequence-report"):
    @contextmanager
    def opened():
        yield BytesIO(raw)
    return SourceInput("sequence-report.fix", identity, opened)


def prepared(tmp_path, raw=None):
    store = Store(tmp_path / "sequence-report.db")
    source = SourceInput.file(FIXTURE) if raw is None else memory_source(raw)
    imported = store.import_fix_sources([source])
    source_id = imported.source_ids[0]
    store.analyze_fix_source(source_id)
    session = next(item for item in store.page_fix_sessions(source_id, size=100)
                   if item["identity_status"] == "identified_within_capture") if raw is None else store.page_fix_sessions(source_id, size=100)[0]
    return store, source_id, session


def test_sequence_report_categories_statistics_and_evidence_are_unique(tmp_path):
    store, source_id, session = prepared(tmp_path)
    before = (store.count_fix_messages(source_id), store.count_fix_findings(source_id),
              store.count_fix_sessions(source_id), store.fix_investigation(source_id)["analyzed_at"])
    report = build_fix_sequence_report(store, source_id, session["session_key"], generated_at=FIXED_TIME)
    after = (store.count_fix_messages(source_id), store.count_fix_findings(source_id),
             store.count_fix_sessions(source_id), store.fix_investigation(source_id)["analyzed_at"])

    assert before == after
    assert report.metadata.report_type == SEQUENCE_REPORT_TYPE
    assert report.metadata.schema_version == SEQUENCE_REPORT_SCHEMA_VERSION == 1
    assert report.metadata.generated_at_utc == "2026-12-27T12:00:00+00:00"
    assert report.metadata.source_revision == source_id
    assert report.metadata.session_identifier == session["session_key"]
    assert report.metadata.investigation_rules_version == "fix-session-v2"
    assert report.session.identification_status == "identified_within_capture"
    assert set(report.directions_included) == {"CLIENT → VENUE", "VENUE → CLIENT"}
    assert report.statistics.total_sequence_findings == len(report.all_observations) == 9
    assert report.statistics.gap_count == 2
    assert report.statistics.repeated_sequence_count == 1
    assert report.statistics.out_of_order_count == 1
    assert report.statistics.invalid_or_missing_sequence_count == 1
    assert report.statistics.sequence_reset_count == 4
    assert report.statistics.valid_sequence_reset_count == 2
    assert report.statistics.invalid_sequence_reset_count == 2
    assert sum(item.count for item in report.statistics.by_direction) == 9
    assert sum(item.count for item in report.statistics.by_finding_type) == 9
    assert {item.finding_type for item in report.statistics.by_finding_type} <= SEQUENCE_FINDING_TYPES

    gap = report.sequence_gaps[0]
    assert gap.missing_sequence_range == (3, 3)
    assert gap.finding.expected_sequence_number == 3 and gap.finding.observed_sequence_number == 4
    assert gap.finding.source_revision == source_id and gap.finding.physical_source_line == 3
    assert gap.finding.message_identifier is not None
    assert gap.finding.original_raw_message_reference["message_id"] == gap.finding.message_identifier
    assert "does not prove message loss" in gap.finding.explanation

    repeated = report.repeated_sequences[0]
    assert repeated.sequence_number == 4
    assert repeated.related_message_identifiers
    assert repeated.related_message_source_lines == (3,)
    assert repeated.poss_dup_flag is None
    assert "not proof of retransmission" in repeated.finding.explanation
    out_of_order = report.out_of_order[0]
    assert out_of_order.finding.expected_sequence_number == 5
    assert out_of_order.finding.observed_sequence_number == 3
    assert out_of_order.related_message_source_lines

    missing = report.invalid_or_missing_sequences[0]
    assert missing.finding.finding_type == "missing_sequence"
    assert missing.message_eligible_for_sequence is False
    assert missing.finding.message_identifier is not None
    gap_fill = next(item for item in report.sequence_resets if item.finding.physical_source_line == 6)
    reset_mode = next(item for item in report.sequence_resets if item.finding.physical_source_line == 8)
    invalid_reset = next(item for item in report.sequence_resets if item.finding.physical_source_line == 10)
    missing_new_seq = next(item for item in report.sequence_resets if item.finding.physical_source_line == 19)
    assert (gap_fill.reset_mode, gap_fill.new_sequence_number, gap_fill.reset_validation_result, gap_fill.reset_analysis_effect) == ("gap_fill", 8, "valid", "applied")
    assert (reset_mode.reset_mode, reset_mode.new_sequence_number, reset_mode.reset_validation_result, reset_mode.reset_analysis_effect) == ("reset", 10, "valid", "applied")
    assert invalid_reset.reset_validation_result == "invalid" and invalid_reset.reset_analysis_effect == "not_applied"
    assert invalid_reset.original_sequence_context["expected_sequence_number"] == 11
    assert missing_new_seq.new_sequence_number is None and missing_new_seq.reset_analysis_effect == "not_applied"
    json.dumps(report.to_dict(), ensure_ascii=False)


def test_repeated_sequence_keeps_possdup_indicator_without_claiming_retransmission(tmp_path):
    raw = (
        b"8=FIX.4.4|9=0|35=A|34=1|49=CLIENT|56=VENUE|98=0|108=30|10=000\n"
        b"8=FIX.4.4|9=0|35=U|34=1|49=CLIENT|56=VENUE|43=Y|122=20261227-11:59:00|10=000\n"
    )
    store, source_id, session = prepared(tmp_path, raw)
    report = build_fix_sequence_report(store, source_id, session["session_key"], generated_at=FIXED_TIME)
    repeated = report.repeated_sequences[0]
    assert repeated.poss_dup_flag == "Y"
    assert repeated.original_sending_time == "20261227-11:59:00"
    assert "not proof of retransmission" in repeated.finding.explanation
    assert report.statistics.repeated_sequence_count == 1


def test_invalid_sequence_parser_issue_has_issue_evidence_and_no_direction(tmp_path):
    raw = b"8=FIX.4.4|9=0|35=U|34=bad|49=CLIENT|56=VENUE|10=000\n"
    store, source_id, session = prepared(tmp_path, raw)
    report = build_fix_sequence_report(store, source_id, session["session_key"], generated_at=FIXED_TIME)
    invalid = report.invalid_or_missing_sequences[0]
    assert invalid.finding.finding_type == "invalid_sequence"
    assert invalid.finding.parser_issue_identifier is not None
    assert invalid.finding.message_identifier is None
    assert invalid.message_eligible_for_sequence is False
    assert invalid.finding.direction is None
    assert invalid.finding.physical_source_line == 1


def test_direction_and_type_filters_and_empty_results(tmp_path):
    store, source_id, session = prepared(tmp_path)
    forward = build_fix_sequence_report(store, source_id, session["session_key"],
        sender_comp_id="CLIENT", target_comp_id="VENUE", generated_at=FIXED_TIME)
    assert forward.directions_included == ("CLIENT → VENUE",)
    assert forward.statistics.by_direction[0].direction == "CLIENT → VENUE"
    assert forward.statistics.gap_count == 1
    only_gaps = build_fix_sequence_report(store, source_id, session["session_key"],
        sender_comp_id="CLIENT", target_comp_id="VENUE", finding_type="sequence_gap", generated_at=FIXED_TIME)
    assert only_gaps.statistics.total_sequence_findings == only_gaps.statistics.gap_count == 1
    empty = build_fix_sequence_report(store, source_id, session["session_key"],
        finding_type="invalid_sequence", generated_at=FIXED_TIME)
    assert empty.statistics.total_sequence_findings == 0
    assert empty.empty_state_message
    assert empty.directions_included == tuple(session["directions"])
    with pytest.raises(ValueError, match="Direction is not present"):
        build_fix_sequence_report(store, source_id, session["session_key"],
            sender_comp_id="OTHER", target_comp_id="VENUE", generated_at=FIXED_TIME)
    with pytest.raises(ValueError, match="both sender and target"):
        build_fix_sequence_report(store, source_id, session["session_key"],
            sender_comp_id="CLIENT", generated_at=FIXED_TIME)


def test_cli_sequence_report_filters_preview_and_empty_state(tmp_path, capsys):
    store, source_id, session = prepared(tmp_path)
    args = ["fix", "report", "sequence", "--source", source_id, "--session", session["session_key"],
            "--database", str(store.path)]
    assert cli(args) == 0
    output = capsys.readouterr().out
    assert "fix_sequence_investigation schema 1" in output
    assert "gaps=2" in output and "valid=2, invalid=2" in output
    assert "missing=3-3" in output and "No report file was written" in output
    assert cli([*args, "--sender-comp-id", "CLIENT", "--target-comp-id", "VENUE", "--finding-type", "sequence_gap"]) == 0
    filtered = capsys.readouterr().out
    assert "gaps=1" in filtered and "repeats=0" in filtered
    assert cli([*args, "--finding-type", "invalid_sequence"]) == 0
    assert "No sequence-related findings match" in capsys.readouterr().out
    assert cli(["fix", "report", "sequence", "--source", "missing", "--session", "missing",
                "--database", str(store.path)]) == 2
    assert "Unknown source revision" in capsys.readouterr().out
    assert cli([*args, "--sender-comp-id", "OTHER", "--target-comp-id", "VENUE"]) == 2
    assert "Direction is not present" in capsys.readouterr().out

