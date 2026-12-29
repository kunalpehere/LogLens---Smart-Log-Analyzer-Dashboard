from pathlib import Path
import json

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest
import streamlit as st

import dashboard
from log_analyzer.fix_reports import (
    build_fix_findings_export_report,
    build_fix_messages_export_report,
    build_fix_sequence_report,
    build_fix_session_report,
)
from log_analyzer.storage import Store


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/fix44_session.log"
BUILDERS = {
    "session": "build_fix_session_report",
    "sequence": "build_fix_sequence_report",
    "findings": "build_fix_findings_export_report",
    "messages": "build_fix_messages_export_report",
}


def dashboard_with_capture(monkeypatch, tmp_path, raw=None):
    monkeypatch.setattr(dashboard, "BASE_DIR", tmp_path)
    downloads = []
    renderer_calls = []
    original_download = st.download_button
    original_render = dashboard.render_fix_report

    def capture_download(label, data, *args, **kwargs):
        if str(kwargs.get("key", "")).startswith("fix_report_download_button_"):
            downloads.append({"label": label, "data": data, **kwargs})
        return original_download(label, data, *args, **kwargs)

    def capture_render(report, format_name):
        rendered = original_render(report, format_name)
        renderer_calls.append((report, format_name, rendered))
        return rendered

    monkeypatch.setattr(st, "download_button", capture_download)
    monkeypatch.setattr(dashboard, "render_fix_report", capture_render)
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=30)
    app.sidebar.radio[0].set_value("FIX Investigation").run(timeout=30)
    content = FIXTURE.read_bytes() if raw is None else raw
    app.file_uploader[0].upload("synthetic.fix", content, "text/plain").run(timeout=60)
    assert not app.exception and not app.error
    report_guidance = [item.value for item in app.caption]
    assert any("current investigation rules" in caption for caption in report_guidance)
    assert not any("Phase 2" in caption for caption in report_guidance)
    store = Store(tmp_path / ".runtime-tmp" / "fix-investigations.db")
    source_id = store.page_fix_sources(size=5)[0]["id"]
    session = store.page_fix_sessions(source_id, size=5)[0]
    return app, store, source_id, session["session_key"], downloads, renderer_calls


def widget(items, key):
    return next(item for item in items if item.key == key)


@pytest.mark.parametrize("kind,format_name", [(kind, fmt) for kind in BUILDERS for fmt in ("json", "csv", "txt")])
def test_dashboard_report_generate_download_uses_shared_renderer(tmp_path, monkeypatch, kind, format_name):
    calls = []
    original_builder = getattr(dashboard, BUILDERS[kind])

    def counting_builder(*args, **kwargs):
        with args[0].connection() as conn:
            assert conn.in_transaction and conn.execute("PRAGMA query_only").fetchone()[0] == 1
        calls.append((args, kwargs))
        return original_builder(*args, **kwargs)

    monkeypatch.setattr(dashboard, BUILDERS[kind], counting_builder)
    app, store, source_id, session_key, downloads, renderer_calls = dashboard_with_capture(monkeypatch, tmp_path)
    assert calls == []
    format_key = f"fix_report_{kind}_format"
    widget(app.selectbox, format_key).set_value(format_name).run(timeout=30)
    widget(app.button, f"fix_report_{kind}_generate").click().run(timeout=30)
    assert not app.exception and not app.error
    assert len(calls) == len(renderer_calls) == len(downloads) == 1
    report, rendered_format, rendered = renderer_calls[0]
    assert rendered_format == format_name
    payload = downloads[0]["data"]
    assert payload == rendered.encode("utf-8")
    label = {"session": "Session summary", "sequence": "Sequence investigation",
             "findings": "Findings export", "messages": "Message export"}[kind]
    assert downloads[0]["label"] == f"Download {label} ({format_name.upper()})"
    assert downloads[0]["file_name"].endswith(f".{format_name}")
    assert "/" not in downloads[0]["file_name"] and "\\" not in downloads[0]["file_name"]
    assert source_id[:12] in downloads[0]["file_name"]
    assert {"json": "application/json", "csv": "text/csv", "txt": "text/plain"}[format_name] == downloads[0]["mime"]
    assert session_key[:16] in downloads[0]["file_name"]
    assert any("Total matching" in item.value and "Included in report" in item.value for item in app.caption)
    if format_name == "json":
        document = json.loads(payload.decode("utf-8"))
        assert document["metadata"]["source_revision"] == source_id


def test_dashboard_generate_is_explicit_and_unrelated_rerun_does_not_rebuild(tmp_path, monkeypatch):
    calls = []
    original_builder = dashboard.build_fix_session_report

    def counting_builder(*args, **kwargs):
        calls.append(1)
        return original_builder(*args, **kwargs)

    monkeypatch.setattr(dashboard, "build_fix_session_report", counting_builder)
    app, _, _, _, downloads, renderer_calls = dashboard_with_capture(monkeypatch, tmp_path)
    assert calls == [] and downloads == [] and renderer_calls == []
    widget(app.button, "fix_report_session_generate").click().run(timeout=30)
    assert len(calls) == len(downloads) == 1
    widget(app.selectbox, "fix_msg_type").set_value("U").run(timeout=30)
    assert len(calls) == len(renderer_calls) == 1
    assert len(downloads) == 2 and downloads[0]["data"] == downloads[1]["data"]
    assert not app.exception


def test_report_eligibility_error_uses_user_facing_rule_wording(tmp_path, monkeypatch):
    app, _, _, _, _, _ = dashboard_with_capture(monkeypatch, tmp_path)

    def unavailable_report(*_args, **_kwargs):
        raise ValueError("A completed Phase 2 session analysis is required before building a summary report")

    monkeypatch.setattr(dashboard, "build_fix_session_report", unavailable_report)
    widget(app.button, "fix_report_session_generate").click().run(timeout=30)
    error = next(item.value for item in app.error)
    assert "Phase 2" not in error
    assert "current investigation rules" in error


def test_dashboard_sequence_and_findings_filters_match_downloaded_report(tmp_path, monkeypatch):
    app, store, source_id, session_key, downloads, renderer_calls = dashboard_with_capture(monkeypatch, tmp_path)
    widget(app.selectbox, "fix_report_sequence_direction").set_value(("CLIENT", "VENUE")).run(timeout=30)
    widget(app.selectbox, "fix_report_sequence_type").set_value("sequence_gap").run(timeout=30)
    widget(app.selectbox, "fix_report_sequence_format").set_value("json").run(timeout=30)
    widget(app.button, "fix_report_sequence_generate").click().run(timeout=30)
    sequence = json.loads(downloads[-1]["data"].decode("utf-8"))
    assert sequence["filters"]["sender_comp_id"] == "CLIENT"
    assert sequence["filters"]["target_comp_id"] == "VENUE"
    assert sequence["filters"]["finding_type"] == "sequence_gap"

    widget(app.selectbox, "fix_report_findings_direction").set_value(("CLIENT", "VENUE")).run(timeout=30)
    widget(app.selectbox, "fix_report_findings_type").set_value("sequence_gap").run(timeout=30)
    widget(app.number_input, "fix_report_findings_limit").set_value(1).run(timeout=30)
    widget(app.number_input, "fix_report_findings_offset").set_value(0).run(timeout=30)
    widget(app.button, "fix_report_findings_generate").click().run(timeout=30)
    findings = json.loads(downloads[-1]["data"].decode("utf-8"))
    expected = build_fix_findings_export_report(store, source_id, session_key,
        sender_comp_id="CLIENT", target_comp_id="VENUE", finding_type="sequence_gap", limit=1, offset=0)
    assert findings["total_matching_findings"] == expected.total_matching_findings
    assert findings["exported_finding_count"] == expected.exported_finding_count == 1
    assert len(renderer_calls) == 2


def test_dashboard_explicit_message_ids_are_validated_as_one_selection(tmp_path, monkeypatch):
    calls = []
    original_builder = dashboard.build_fix_messages_export_report

    def counting_builder(*args, **kwargs):
        calls.append(1)
        return original_builder(*args, **kwargs)

    monkeypatch.setattr(dashboard, "build_fix_messages_export_report", counting_builder)
    app, _, _, _, downloads, renderer_calls = dashboard_with_capture(monkeypatch, tmp_path)
    widget(app.radio, "fix_report_messages_selection_mode").set_value("Explicit message IDs").run(timeout=30)
    widget(app.text_input, "fix_report_messages_ids").set_value("1,not-an-id").run(timeout=30)
    widget(app.button, "fix_report_messages_generate").click().run(timeout=30)
    assert any("Enter comma-separated positive integer message IDs" in item.value for item in app.error)
    assert calls == [] and downloads == [] and renderer_calls == []
    widget(app.text_input, "fix_report_messages_ids").set_value("999999999").run(timeout=30)
    widget(app.button, "fix_report_messages_generate").click().run(timeout=30)
    assert any("does not belong to source revision" in item.value for item in app.error)
    assert len(calls) == 1 and downloads == [] and renderer_calls == []


def test_dashboard_explicit_message_export_preserves_full_tags_and_raw_payload(tmp_path, monkeypatch):
    raw = (b"8=FIX.4.4|9=0|35=U|34=1|49=ALPHA|56=BETA|52=20261227-12:00:00|"
           b"58=first|9999=unknown|58=second|10=000\n")
    app, store, source_id, session_key, downloads, _ = dashboard_with_capture(monkeypatch, tmp_path, raw)
    msg_id = store.page_fix_messages([source_id], size=1, session_key=session_key)[0]["id"]
    widget(app.radio, "fix_report_messages_selection_mode").set_value("Explicit message IDs").run(timeout=30)
    widget(app.text_input, "fix_report_messages_ids").set_value(str(msg_id)).run(timeout=30)
    widget(app.selectbox, "fix_report_messages_format").set_value("json").run(timeout=30)
    widget(app.button, "fix_report_messages_generate").click().run(timeout=30)
    document = json.loads(downloads[-1]["data"].decode("utf-8"))
    message = document["messages"][0]
    assert message["message_identifier"] == msg_id
    assert message["ordered_tag_value_pairs"][-4:] == [["58", "first"], ["9999", "unknown"], ["58", "second"], ["10", "000"]]
    assert message["unknown_tag_value_pairs"] == [["9999", "unknown"]]
    assert message["original_raw_message"] == raw.decode().strip()
