from contextlib import contextmanager
import csv
from dataclasses import replace
from io import BytesIO, StringIO
import json
from pathlib import Path

import pytest

from log_analyzer.cli import cli
from log_analyzer.fix_reports import (
    build_fix_findings_export_report,
    build_fix_messages_export_report,
    build_fix_sequence_report,
    build_fix_session_report,
)
from log_analyzer.fix_report_renderers import (
    render_fix_report,
    render_fix_report_csv,
    render_fix_report_json,
    render_fix_report_txt,
    write_fix_report,
)
from log_analyzer.limits import ResourceLimitError
from log_analyzer.storage import Store
from log_analyzer.streams import SourceInput


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/fix44_session.log"


def memory_source(raw, identity="render-test"):
    @contextmanager
    def opened():
        yield BytesIO(raw)
    return SourceInput("render-test.fix", identity, opened)


def prepared(tmp_path):
    raw = ("8=FIX.4.4|9=0|35=U|34=1|49=ALPHA|56=BETA|52=20261227-12:00:00|"
           "58=\u00fc\u00f1icode|9999=custom|58=again|10=000\n"
           "8=FIX.4.4|9=0|35=U|34=3|49=ALPHA|56=BETA|52=20261227-12:00:02|10=000\n")
    store = Store(tmp_path / "renderer.db")
    source_id = store.import_fix_sources([memory_source(raw.encode())]).source_ids[0]
    store.analyze_fix_source(source_id)
    session = store.page_fix_sessions(source_id, size=10)[0]
    key = session["session_key"]
    reports = {
        "session": build_fix_session_report(store, source_id, key),
        "sequence": build_fix_sequence_report(store, source_id, key),
        "findings": build_fix_findings_export_report(store, source_id, key, limit=20),
        "messages": build_fix_messages_export_report(store, source_id, key, limit=20),
    }
    return store, source_id, key, reports


@pytest.mark.parametrize("kind", ["session", "sequence", "findings", "messages"])
def test_json_csv_txt_render_every_report_category_deterministically(tmp_path, kind):
    _, _, _, reports = prepared(tmp_path)
    report = reports[kind]
    first = render_fix_report_json(report)
    assert first == render_fix_report_json(report)
    document = json.loads(first)
    assert document["metadata"]["report_type"] == report.metadata.report_type
    assert document["metadata"]["schema_version"] == 1
    assert document["metadata"]["generated_at_utc"]
    if kind == "messages":
        assert "\u00fc\u00f1icode" in first

    rendered_csv = render_fix_report_csv(report)
    assert rendered_csv.startswith('"record_kind"')
    assert "\r\n" in rendered_csv and not rendered_csv.startswith("\ufeff")
    rows = list(csv.DictReader(StringIO(rendered_csv, newline="")))
    assert rows and rows[0]["record_kind"] == "summary"
    assert all(row["report_type"] == report.metadata.report_type for row in rows)
    if kind == "messages":
        assert "ordered_tag_value_pairs_json" in rows[0]
        message_row = next(row for row in rows if row["record_kind"] == "message")
        assert json.loads(message_row["ordered_tag_value_pairs_json"])[-4:] == [
            ["58", "\u00fc\u00f1icode"], ["9999", "custom"], ["58", "again"], ["10", "000"]]
        assert message_row["original_raw_message"].endswith("10=000")
    if kind == "findings":
        finding_row = next(row for row in rows if row["record_kind"] == "finding")
        assert finding_row["finding_identifier"] and finding_row["certainty"]
        assert json.loads(finding_row["evidence_reference_json"])["physical_source_line"]
    if kind == "sequence":
        assert "reset_analysis_effect" in rows[0]
    text = render_fix_report_txt(report)
    assert report.metadata.report_type in text and report.metadata.source_revision in text
    assert "\x1b" not in text and "\x1b[" not in text
    assert render_fix_report(report, "json") == first
    assert render_fix_report(report, "csv") == rendered_csv
    assert render_fix_report(report, "txt") == text


def test_csv_message_formula_guard_is_reversible_and_raw_tags_remain_ordered(tmp_path):
    _, _, _, reports = prepared(tmp_path)
    report = reports["messages"]
    item = replace(report.messages[0], original_raw_message="=1+1")
    report = replace(report, messages=(item,))
    rows = list(csv.DictReader(StringIO(render_fix_report_csv(report), newline="")))
    row = next(item for item in rows if item["record_kind"] == "message")
    escaped = json.loads(row["csv_escaped_fields"])
    assert "original_raw_message" in escaped
    assert row["original_raw_message"] == "'=1+1"
    assert row["ordered_tag_value_pairs_json"]


def test_text_message_keeps_control_evidence_as_visible_escape_not_terminal_code(tmp_path):
    _, _, _, reports = prepared(tmp_path)
    report = reports["messages"]
    item = replace(report.messages[0], original_raw_message="8=FIX.4.4|58=\x1b[31mred")
    text = render_fix_report_txt(replace(report, messages=(item,)))
    assert "\\u001b[31mred" in text
    assert "\x1b" not in text


@pytest.mark.parametrize("kind", ["sequence", "findings", "messages"])
def test_empty_report_renders_in_all_formats(tmp_path, kind):
    store, source_id, key, _ = prepared(tmp_path)
    if kind == "sequence":
        report = build_fix_sequence_report(store, source_id, key, finding_type="invalid_sequence")
    elif kind == "findings":
        report = build_fix_findings_export_report(store, source_id, key, finding_type="no_such_type")
    else:
        report = build_fix_messages_export_report(store, source_id, key, offset=100, limit=1)
    assert report.empty_state_message
    assert json.loads(render_fix_report_json(report))["empty_state_message"]
    assert len(list(csv.DictReader(StringIO(render_fix_report_csv(report), newline="")))) == 1
    assert report.empty_state_message in render_fix_report_txt(report)


@pytest.mark.parametrize("kind,command", [
    ("session", "session"), ("sequence", "sequence"), ("findings", "findings"), ("messages", "messages"),
])
@pytest.mark.parametrize("format", ["json", "csv", "txt"])
def test_cli_exports_every_report_category_and_format(tmp_path, capsys, kind, command, format):
    store, source_id, key, _ = prepared(tmp_path)
    output = tmp_path / f"{kind}.{format}"
    argv = ["fix", "report", command, "--source", source_id, "--session", key,
            "--database", str(store.path), "--format", format, "--output", str(output)]
    if command in {"findings", "messages"}:
        argv.extend(("--limit", "10"))
    assert cli(argv) == 0
    message = capsys.readouterr().out
    assert f"Wrote {format.upper()} FIX report" in message
    payload = output.read_bytes()
    assert payload and not payload.startswith(b"\xef\xbb\xbf")
    if format == "json":
        assert json.loads(payload.decode("utf-8"))["metadata"]["source_revision"] == source_id
    elif format == "csv":
        assert list(csv.reader(StringIO(payload.decode("utf-8"), newline="")))
    else:
        assert b"FIX " in payload and b"Generated (UTC)" in payload


def test_cli_preview_pairing_extension_and_no_overwrite(tmp_path, capsys):
    store, source_id, key, _ = prepared(tmp_path)
    common = ["fix", "report", "sequence", "--source", source_id, "--session", key,
              "--database", str(store.path)]
    assert cli([*common, "--format", "json"]) == 2
    assert "must be provided together" in capsys.readouterr().out
    output = tmp_path / "report.csv"
    assert cli([*common, "--format", "json", "--output", str(output)]) == 2
    assert "extension must match" in capsys.readouterr().out
    output = tmp_path / "report.json"
    assert cli([*common, "--format", "json", "--output", str(output)]) == 0
    capsys.readouterr()
    original = output.read_bytes()
    assert cli([*common, "--format", "json", "--output", str(output)]) == 1
    assert "refusing to overwrite" in capsys.readouterr().out
    assert output.read_bytes() == original
    assert cli([*common]) == 0
    assert "No report file was written" in capsys.readouterr().out


def test_output_writer_rejects_protected_paths_missing_parents_and_size_before_publish(tmp_path):
    store, source_id, key, reports = prepared(tmp_path)
    protected = tmp_path / "capture.fix"
    protected.write_text("source evidence", encoding="utf-8")
    with pytest.raises(ValueError, match="overwrite input"):
        write_fix_report(reports["session"], protected, "json", protected_inputs=[protected])
    with pytest.raises(ValueError, match="parent directory must already exist"):
        write_fix_report(reports["session"], tmp_path / "missing" / "x.json", "json")
    destination = tmp_path / "too-large.json"
    with pytest.raises(ResourceLimitError, match="output limit"):
        write_fix_report(reports["messages"], destination, "json", max_bytes=1)
    assert not destination.exists()
    assert not list(tmp_path.glob(".fix-report-*.tmp"))
    with pytest.raises(ValueError, match="Unsupported FIX report format"):
        render_fix_report(reports["session"], "yaml")
    with pytest.raises(ValueError, match="overwrite input"):
        write_fix_report(reports["session"], store.path, "json", protected_inputs=[store.path])
    with pytest.raises(ValueError, match="overwrite input"):
        write_fix_report(reports["session"], ROOT / "pyproject.toml", "json",
                         protected_inputs=[ROOT / "pyproject.toml"])


def test_failed_rendering_leaves_no_destination_or_stage_file(tmp_path):
    invalid = {"metadata": {"report_type": "fix_session_summary", "schema_version": 1}, "not_json": float("nan")}
    destination = tmp_path / "invalid.json"
    with pytest.raises(ValueError):
        write_fix_report(invalid, destination, "json")
    assert not destination.exists()
    assert not list(tmp_path.glob(".fix-report-*.tmp"))

