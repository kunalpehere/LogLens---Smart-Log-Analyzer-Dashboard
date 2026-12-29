"""Regression coverage for the Phase 3.9B.1 FIX investigation corrections."""
import csv
from io import BytesIO, StringIO

import pytest

from log_analyzer.fix_cli import cli
from log_analyzer.fix_report_renderers import render_fix_report
from log_analyzer.fix_reports import (
    build_fix_findings_export_report,
    build_fix_messages_export_report,
    build_fix_sequence_report,
    build_fix_session_report,
)
from log_analyzer.storage import Store
from log_analyzer.streams import SourceInput


REPORT_BUILDERS = (
    build_fix_session_report,
    build_fix_sequence_report,
    build_fix_findings_export_report,
    build_fix_messages_export_report,
)


def fix(kind, *fields):
    return "|".join(("8=FIX.4.4", "9=0", f"35={kind}", *fields, "10=000"))


def capture(store, lines):
    data = ("\n".join(lines) + "\n").encode("utf-8")
    result = store.import_fix_sources([SourceInput.upload(BytesIO(data), "synthetic.fix")])
    source, = result.source_ids
    return source


@pytest.mark.parametrize("flags", [("123=Y", "123=N"), ("123=Y", "123=Y")], ids=["conflicting", "identical"])
def test_ambiguous_reset_preserves_directional_state_and_evidence(tmp_path, flags):
    lines = [
        fix("A", "34=1", "49=ALPHA", "56=BETA"),
        fix("A", "34=30", "49=BETA", "56=ALPHA"),
        fix("4", "34=2", "49=ALPHA", "56=BETA", "36=8", *flags),
        fix("0", "34=2", "49=ALPHA", "56=BETA"),
        fix("0", "34=31", "49=BETA", "56=ALPHA"),
    ]
    store = Store(tmp_path / "reset.db")
    source = capture(store, lines)
    store.analyze_fix_source(source)
    session, = store.page_fix_sessions(source)
    rows = store.page_fix_messages([source])
    report = build_fix_sequence_report(store, source, session["session_key"])
    observation, = report.all_observations
    assert observation.finding.finding_type == "invalid_sequence_reset"
    assert observation.finding.direction == "ALPHA → BETA"
    assert observation.finding.physical_source_line == 3
    assert observation.finding.message_identifier == rows[2]["id"]
    assert observation.finding.original_raw_message_reference["source_revision"] == source
    assert observation.original_sequence_context == {"expected_sequence_number": 2, "observed_sequence_number": 2}
    assert observation.reset_analysis_effect == "not_applied"
    assert observation.new_sequence_number == 8
    assert observation.finding.details["gap_fill_flag_values"] == [value[4:] for value in flags]
    assert rows[2]["raw_message"] == lines[2]
    assert [value for tag, value in rows[2]["tags"] if tag == "123"] == [value[4:] for value in flags]
    assert store.count_fix_findings(source, finding_type="heartbeat") == 2


@pytest.mark.parametrize("baseline,reset_fields,following_sequence,mode,issue", [
    (True, ("36=8",), 8, "reset", False),
    (True, ("36=8", "123=N"), 8, "reset", False),
    (True, ("36=8", "123=Y"), 8, "gap_fill", False),
    (True, ("36=8", "123=X"), 2, None, True),
    (True, ("36=8", "36=9", "123=N"), 2, None, False),
    (True, ("36=0", "123=N"), 2, None, True),
    (False, ("36=8",), 8, "reset", False),
    (False, ("36=8", "123=N"), 8, "reset", False),
    (False, ("36=8", "123=Y"), 2, None, False),
    (False, ("36=8", "123=N", "123=N"), 2, None, False),
], ids=["absent", "reset", "gap-fill", "invalid-flag", "ambiguous-new-seq", "invalid-new-seq",
        "initial-reset-absent", "initial-reset-no", "initial-gap-fill", "initial-ambiguous"])
def test_reset_flag_and_new_sequence_rules(tmp_path, baseline, reset_fields, following_sequence, mode, issue):
    common = ("49=ALPHA", "56=BETA")
    lines = [fix("A", "34=1", *common)] if baseline else []
    reset_line = len(lines) + 1
    lines.extend([
        fix("4", "34=2", *common, *reset_fields),
        fix("0", f"34={following_sequence}", *common),
        fix("0", f"34={following_sequence + 1}", *common),
    ])
    store = Store(tmp_path / "controls.db")
    source = capture(store, lines)
    store.analyze_fix_source(source)
    expected_type = "sequence_reset" if mode else "invalid_sequence_reset"
    reset, = store.page_fix_findings(source, finding_type=expected_type)
    assert reset["line_number"] == reset_line
    assert reset["raw_message"] == lines[reset_line - 1]
    assert (reset["issue_id"] is not None, reset["message_id"] is not None) == (issue, not issue)
    assert reset["details"].get("mode") == mode
    assert (reset["details"].get("state_applied") is True) == bool(mode)
    if not issue:
        assert reset["expected_sequence"] == (2 if baseline else None)
    for finding_type in ("sequence_gap", "out_of_order", "repeated_sequence"):
        assert store.count_fix_findings(source, finding_type=finding_type) == 0


def test_stale_rules_require_deliberate_refresh_and_keep_imported_evidence(tmp_path):
    common = ("49=ALPHA", "56=BETA")
    lines = [
        fix("A", "34=1", *common),
        fix("4", "34=2", *common, "36=8", "123=Y", "123=N"),
        fix("0", "34=2", *common),
    ]
    store = Store(tmp_path / "stale.db")
    source = capture(store, lines)
    store.analyze_fix_source(source)
    session_key = store.page_fix_sessions(source)[0]["session_key"]
    messages = store.page_fix_messages([source])
    imported = store.fix_source(source)
    with store.connection() as conn:
        conn.execute("UPDATE fix_investigations SET rules_version='fix-session-v1' WHERE source_id=?", (source,))
        conn.execute("UPDATE fix_findings SET finding_type='sequence_reset', details_json=? WHERE source_id=? AND line_number=2",
                     ('{"state_applied": true, "new_seq_no": 8}', source))
        conn.commit()
    before_reports = store.path.read_bytes()
    for build_report in REPORT_BUILDERS:
        with pytest.raises(ValueError, match="older rules version"):
            build_report(store, source, session_key)
    assert store.path.read_bytes() == before_reports
    assert store.page_fix_findings(source, finding_type="sequence_reset")[0]["details"]["state_applied"] is True

    refreshed = store.analyze_fix_source(source)
    assert refreshed.rules_version == "fix-session-v2" and not refreshed.reused
    assert store.analyze_fix_source(source).reused
    assert store.fix_source(source) == imported
    assert store.page_fix_messages([source]) == messages
    for build_report in REPORT_BUILDERS:
        assert build_report(store, source, session_key).metadata.investigation_rules_version == refreshed.rules_version
    observation, = build_fix_sequence_report(store, source, session_key).all_observations
    assert observation.finding.message_identifier == messages[1]["id"]
    assert observation.reset_validation_result == "invalid"
    assert observation.reset_analysis_effect == "not_applied"


def test_partial_session_contract_and_legacy_eligibility(tmp_path, capsys):
    lines = [
        fix("A", "34=1", "49=ALPHA", "56=BETA"),
        fix("U", "34=500", "49=ALPHA", "56=ALPHA"),
        fix("U", "34=501", "56=BETA"),
        fix("U", "34=502", "49=ALPHA"),
        fix("U", "34=503", "49=", "56=BETA"),
        fix("U", "34=504", "49=ALPHA", "56="),
        fix("U", "34=505", "49=ALPHA", "49=ALPHA", "56=BETA"),
        fix("U", "34=506", "49=ALPHA", "56=BETA", "56=GAMMA"),
        fix("A", "49=ALPHA", "56=BETA"),
        fix("U", "34=bad", "49=ALPHA", "56=BETA"),
        fix("U", "34=9", "34=10", "49=ALPHA", "56=BETA"),
        fix("0", "34=2", "49=ALPHA", "56=BETA"),
    ]
    store = Store(tmp_path / "identities.db")
    source = capture(store, lines)
    original = {row["line_number"]: row for row in store.page_fix_messages([source])}
    assert original[2]["session_eligible"] is False
    with store.connection() as conn:
        fresh = dict(conn.execute("SELECT line_number, session_eligible FROM fix_messages WHERE source_id=?", (source,)))
        assert {line for line, eligible in fresh.items() if eligible} == {1, 12}
        conn.execute("UPDATE fix_messages SET session_eligible=1 WHERE id IN (?, ?)", (original[2]["id"], original[9]["id"]))
        conn.execute("UPDATE fix_messages SET session_eligible=0 WHERE id=?", (original[1]["id"],))
        conn.commit()

    store.analyze_fix_source(source)
    identified, partial = store.page_fix_sessions(source)
    assert (identified["message_count"], identified["directions"]) == (4, ["ALPHA → BETA"])
    assert (partial["message_count"], partial["issue_count"], partial["directions"]) == (7, 1, [])
    assert store.fix_session_summary(source, "unassigned") == partial
    assert store.fix_session_summary(source, identified["session_key"]) == identified
    assert store.count_fix_messages(source, session_key="unassigned") == 7
    assert store.fix_message(source, original[2]["id"])["session_eligible"] is False

    identified_report = build_fix_session_report(store, source, identified["session_key"])
    partial_report = build_fix_session_report(store, source, "unassigned")
    assert identified_report.message_statistics.session_ineligible_message_count == 2
    assert partial_report.message_statistics.session_ineligible_message_count == 7
    assert partial_report.session.directions == ()
    assert [item.direction for item in partial_report.message_statistics.by_direction] == ["unassigned"]
    assert [item.physical_source_line for item in identified_report.session_events.logon] == [1, 9]

    sequence = build_fix_sequence_report(store, source, identified["session_key"])
    assert [(item.finding.physical_source_line, item.message_eligible_for_sequence)
            for item in sequence.all_observations] == [(9, False), (11, False)]
    partial_sequence = build_fix_sequence_report(store, source, "unassigned")
    issue, = partial_sequence.all_observations
    assert (issue.finding.physical_source_line, issue.finding.direction, issue.message_eligible_for_sequence) == (10, None, False)
    assert issue.finding.parser_issue_identifier is not None
    assert store.page_fix_issues(source)[0]["raw_message"] == lines[9]

    findings = build_fix_findings_export_report(store, source, "unassigned").findings
    assert all(finding.direction is None for finding in findings)
    partial_export = build_fix_messages_export_report(store, source, "unassigned")
    partial_rows = partial_export.messages
    assert [item.source_line for item in partial_rows] == list(range(2, 9))
    for record in partial_rows:
        expected = original[record.source_line]
        assert record.message_identifier == expected["id"]
        assert record.original_raw_message == expected["raw_message"]
        assert record.ordered_tag_value_pairs == tuple(map(tuple, expected["tags"]))
        assert (record.direction_sender, record.direction_target) == (None, None)
    assert (partial_rows[0].sender_comp_id, partial_rows[0].target_comp_id) == ("ALPHA", "ALPHA")
    csv_rows = list(csv.DictReader(StringIO(render_fix_report(partial_export, "csv"))))
    assert {row["direction"] for row in csv_rows if row["record_kind"] == "message"} == {"unassigned"}
    assert render_fix_report(partial_export, "txt").count("Direction: unassigned\n") == 7
    assert cli(["message", "--database", str(store.path), "--source", source,
                "--message-id", str(original[2]["id"])]) == 0
    assert "Direction: unassigned\n" in capsys.readouterr().out

    for builder in REPORT_BUILDERS[1:]:
        with pytest.raises(ValueError, match="Direction is not present"):
            builder(store, source, "unassigned", sender_comp_id="ALPHA", target_comp_id="ALPHA")
        with pytest.raises(ValueError, match="Direction is not present"):
            builder(store, source, "unassigned", sender_comp_id="ALPHA", target_comp_id="None")
    assert build_fix_messages_export_report(store, source, identified["session_key"],
        sender_comp_id="ALPHA", target_comp_id="BETA").exported_message_count == 4
    assert store.fix_message(source, original[1]["id"])["session_eligible"] is True
    with store.connection() as conn:
        persisted = dict(conn.execute("SELECT line_number, session_eligible FROM fix_messages WHERE source_id=?", (source,)))
    assert (persisted[1], persisted[2], persisted[9]) == (0, 1, 1)


def test_fix_direction_filters_use_exact_endpoint_pairs(tmp_path):
    sender, target = "ALPHA → BETA", "GAMMA"
    store = Store(tmp_path / "directions.db")
    source = capture(store, [
        fix("A", "34=1", f"49={sender}", f"56={target}"),
        fix("A", "34=1", f"49={target}", f"56={sender}"),
    ])
    store.analyze_fix_source(source)
    session, = store.page_fix_sessions(source)
    assert session["direction_pairs"] == [(sender, target), (target, sender)]
    for builder in REPORT_BUILDERS[1:]:
        with pytest.raises(ValueError, match="Direction is not present"):
            builder(store, source, session["session_key"], sender_comp_id="ALPHA", target_comp_id="BETA → GAMMA")
    report = build_fix_messages_export_report(store, source, session["session_key"],
        sender_comp_id=sender, target_comp_id=target)
    record, = report.messages
    assert (record.direction_sender, record.direction_target, record.source_line) == (sender, target, 1)


def test_dashboard_partial_bucket_shows_unassigned_direction(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    import dashboard

    monkeypatch.setattr(dashboard, "BASE_DIR", tmp_path)
    raw = fix("U", "34=1", "49=ALPHA", "56=ALPHA").encode("utf-8")
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=30)
    app.sidebar.radio[0].set_value("FIX Investigation").run(timeout=30)
    app.file_uploader[0].upload("partial.fix", raw, "text/plain").run(timeout=30)
    assert not app.exception and not app.error
    assert app.selectbox(key="fix_direction").options == ["All directions"]
    assert any("Partial messages and parse issues remain in the unassigned evidence bucket" in item.value
               for item in app.caption)
    table = next(item.value for item in app.dataframe if {"Line", "Seq", "Direction"}.issubset(item.value.columns))
    assert table["Direction"].tolist() == ["Unassigned"]


@pytest.mark.parametrize("extra,wording,supports_retry", [
    (("43=Y", "122=20261227-11:59:00"), "support a possible retransmission", True),
    (("43=Y",), "OrigSendingTime is missing", False),
    (("43=Y", "122=invalid"), "OrigSendingTime is malformed", False),
    (("43=Y", "122=20261227-11:59:00", "122=20261227-11:59:00"), "OrigSendingTime is ambiguous", False),
    (("43=Y", "122=20261227-11:59:00", "122=20261227-11:58:00"), "OrigSendingTime is ambiguous", False),
    (("43=N", "122=20261227-11:59:00"), "PossDupFlag is N", False),
    (("122=20261227-11:59:00",), "PossDupFlag is missing", False),
    (("43=Y", "43=N", "122=20261227-11:59:00"), "PossDupFlag is ambiguous", False),
    (("43=Y", "43=Y", "122=20261227-11:59:00"), "PossDupFlag is ambiguous", False),
], ids=["usable", "no-time", "bad-time", "duplicate-time", "conflicting-time", "no-dup", "no-flag", "conflicting-flag", "duplicate-flag"])
def test_repeated_sequence_wording_reflects_available_evidence(tmp_path, extra, wording, supports_retry):
    common = ("49=ALPHA", "56=BETA")
    lines = [fix("A", "34=1", *common), fix("U", "34=1", *common, *extra), fix("0", "34=2", *common)]
    store = Store(tmp_path / "repeat.db")
    source = capture(store, lines)
    store.analyze_fix_source(source)
    session, = store.page_fix_sessions(source)
    report = build_fix_sequence_report(store, source, session["session_key"])
    observation, = report.all_observations
    rows = store.page_fix_messages([source])
    assert observation.finding.finding_type == "repeated_sequence"
    assert observation.finding.certainty == "observation"
    assert observation.finding.related_message_identifier == rows[0]["id"]
    assert observation.finding.message_identifier == rows[1]["id"]
    assert observation.related_message_source_lines == (1,)
    assert observation.finding.expected_sequence_number == 2
    assert wording in observation.finding.explanation
    assert observation.message_eligible_for_sequence is True
    assert ("support a possible retransmission" in observation.finding.explanation) == supports_retry
    assert "not proof of retransmission" in observation.finding.explanation
    finding, = build_fix_findings_export_report(store, source, session["session_key"], finding_type="repeated_sequence").findings
    assert finding.explanation == observation.finding.explanation
    assert finding.explanation in render_fix_report(report, "txt")
    assert rows[1]["raw_message"] == lines[1]
    assert [f"{tag}={value}" for tag, value in rows[1]["tags"] if tag in {"43", "122"}] == list(extra)
    for tag, key in (("43", "poss_dup_flag"), ("122", "original_sending_time")):
        values = [value for field, value in rows[1]["tags"] if field == tag]
        assert finding.details[key] == (values[0] if len(values) == 1 else None)
        if len(values) > 1:
            assert finding.details[f"{key}_values"] == values


def test_invalid_poss_dup_flag_preserves_parser_issue_without_changing_sequence(tmp_path):
    common = ("49=ALPHA", "56=BETA")
    lines = [
        fix("A", "34=1", *common),
        fix("U", "34=1", *common, "43=X", "122=20261227-11:59:00"),
        fix("0", "34=2", *common),
    ]
    store = Store(tmp_path / "invalid-flag.db")
    source = capture(store, lines)
    store.analyze_fix_source(source)
    issue, = store.page_fix_issues(source)
    assert issue["line_number"] == 2 and issue["raw_message"] == lines[1]
    finding, = store.page_fix_findings(source, session_key="unassigned")
    assert finding["issue_id"] == issue["id"]
    assert "PossDupFlag must be Y or N" in finding["explanation"]
    for finding_type in ("repeated_sequence", "sequence_gap", "out_of_order"):
        assert store.count_fix_findings(source, finding_type=finding_type) == 0
