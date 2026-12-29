"""Regression checks for full-scope FIX discovery and safe report selection."""

from dataclasses import replace
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import dashboard
from log_analyzer.fix_reports import build_fix_messages_export_report
from log_analyzer.limits import DEFAULT_LIMITS
from log_analyzer.storage import Store
from log_analyzer.streams import SourceInput


FIXTURE = Path(__file__).parent / "fixtures/fix44_session.log"
REPORT_BUILDERS = {
    "session": dashboard.build_fix_session_report,
    "sequence": dashboard.build_fix_sequence_report,
    "findings": dashboard.build_fix_findings_export_report,
    "messages": dashboard.build_fix_messages_export_report,
}


def fix_line(kind, seq, sender, target, extra=""):
    return f"8=FIX.4.4|9=0|35={kind}|34={seq}|49={sender}|56={target}|52=20261227-12:00:00|{extra}10=000\n"


def wide_capture():
    lines = [fix_line("A", n, "AAA", "VENUE", "98=0|108=30|") for n in range(1, 201)]
    lines.append(fix_line("3", 201, "AAA", "VENUE", "45=200|371=58|372=A|373=0|58=late café 東京|"))
    lines.append(fix_line("0", 1, "VENUE", "AAA", "58=reverse direction|"))
    lines.extend(fix_line("0", 1, f"P{n:03}", "VENUE", f"58=session {n:03}|") for n in range(100))
    return "".join(lines).encode("utf-8")


def import_capture(store, raw, name, *, analyze=True):
    source, = store.import_fix_sources([SourceInput.upload(BytesIO(raw), name)]).source_ids
    if analyze:
        store.analyze_fix_source(source)
    return source


def seed_prior_revisions(store, count):
    for start in range(0, count, store.limits.max_sources):
        inputs = [
            SourceInput.upload(BytesIO(fix_line("0", 1, "OLD", "VENUE", f"58=source {n:03}|").encode()),
                               f"capture-{n:03}.fix")
            for n in range(start, min(start + store.limits.max_sources, count))
        ]
        for source in store.import_fix_sources(inputs).source_ids:
            store.analyze_fix_source(source)


def upload_fix(monkeypatch, root, raw, *, cap=None):
    monkeypatch.setattr(dashboard, "BASE_DIR", root)
    if cap is not None:
        limits = replace(DEFAULT_LIMITS, max_download_bytes=cap)
        monkeypatch.setattr(dashboard, "Store", lambda path: Store(path, limits=limits))
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=60)
    app.sidebar.radio[0].set_value("FIX Investigation").run(timeout=60)
    app.file_uploader[0].upload("wide.fix", raw, "text/plain").run(timeout=60)
    assert not app.exception and not app.error
    return app


def select_label(app, label):
    return next(item for item in app.selectbox if item.label == label)


def number_label(app, label):
    return next(item for item in app.number_input if item.label == label)


def test_late_message_and_finding_are_discoverable_and_inspectable(tmp_path, monkeypatch):
    app = upload_fix(monkeypatch, tmp_path, wide_capture())
    store = Store(tmp_path / ".runtime-tmp/fix-investigations.db")
    source = store.page_fix_sources()[0]["id"]
    session = store.page_fix_sessions(source, size=1)[0]["session_key"]
    assert store.page_fix_findings(source, session_key=session, size=1, offset=200)[0]["finding_type"] == "reject"
    assert "3 — Reject" in app.selectbox(key="fix_msg_type").options
    app.selectbox(key="fix_msg_type").set_value("3").run(timeout=60)
    assert any("source line 201" in caption.value for caption in app.caption)
    assert any("late café 東京" in code.value for code in app.get("code"))
    assert "Reject observed" in app.selectbox(key="fix_finding_type").options
    app.selectbox(key="fix_finding_type").set_value("reject").run(timeout=60)
    assert any("late café 東京" in code.value for code in app.get("code"))
    app.selectbox(key="fix_direction").set_value(("VENUE", "AAA")).run(timeout=60)
    assert app.selectbox(key="fix_msg_type").value == "3"
    assert any("No FIX messages match" in message.value for message in app.info)
    app.selectbox(key="fix_msg_type").set_value("").run(timeout=60)
    assert any("reverse direction" in code.value for code in app.get("code"))


def test_session_101_and_eligible_revision_201_are_selectable(tmp_path, monkeypatch):
    store = Store(tmp_path / ".runtime-tmp/fix-investigations.db")
    seed_prior_revisions(store, 200)
    app = upload_fix(monkeypatch, tmp_path, wide_capture())
    late_source = store.page_fix_sources(size=1, offset=200)[0]["id"]
    late_session = store.page_fix_sessions(late_source, size=1, offset=100)[0]["session_key"]
    number_label(app, "Capture session page").set_value(2).run(timeout=60)
    assert select_label(app, "Capture session").value == late_session
    assert any("58=session 099" in code.value for code in app.get("code"))
    number_label(app, "Report source page").set_value(2).run(timeout=60)
    assert select_label(app, "Report source revision").value == late_source
    number_label(app, "Report session page").set_value(2).run(timeout=60)
    assert select_label(app, "Report session").value == late_session
    app.button(key="fix_report_session_generate").click().run(timeout=60)
    cache = app.session_state["_fix_report_download_session"]
    metadata = json.loads(cache["data"])["metadata"]
    assert metadata["source_revision"] == late_source
    assert metadata["session_identifier"] == late_session
    number_label(app, "Report source page").set_value(1).run(timeout=60)
    assert select_label(app, "Report source revision").value != late_source
    assert not app.success and "_fix_report_download_session" not in app.session_state


def test_current_source_paging_and_distinct_type_queries_keep_scope(tmp_path):
    store = Store(tmp_path / "discovery.db")
    seed_prior_revisions(store, 3)
    raw = "".join(fix_line(f"T{i:03}", i + 1, "AAA", "VENUE") for i in range(201))
    raw += fix_line("All", 1, "VENUE", "AAA") + fix_line("OTHER", 1, "OTHER", "VENUE")
    source = import_capture(store, raw.encode(), "wide.fix")
    import_capture(store, wide_capture(), "000-unreviewed.fix", analyze=False)
    stale = import_capture(store, wide_capture(), "001-stale.fix")
    older = import_capture(store, wide_capture(), "002-older.fix")
    with store.connection() as conn:
        conn.execute("UPDATE fix_investigations SET status='stale' WHERE source_id=?", (stale,))
        conn.execute("UPDATE fix_investigations SET rules_version='fix-session-v1' WHERE source_id=?", (older,))
        conn.commit()
    session = store.page_fix_sessions(source, size=1)[0]["session_key"]
    scope = {"session_key": session, "direction_sender": "AAA", "direction_target": "VENUE"}
    assert store.count_fix_message_types(source, **scope) == 201
    assert store.page_fix_message_types(source, size=1, offset=200, **scope)[0]["msg_type"] == "T200"
    assert store.count_fix_message_types(source, session_key=session) == 202
    assert store.page_fix_message_types(source, size=1, session_key=session)[0]["msg_type"] == "All"
    with pytest.raises(ValueError, match="page"):
        store.page_fix_message_types(source, size=store.limits.max_page_size + 1, **scope)
    assert store.count_fix_sources(current_only=True) == 4
    assert store.page_fix_sources(size=1, offset=3, current_only=True)[0]["id"] == source


def test_dashboard_rejects_oversized_download(tmp_path, monkeypatch):
    app = upload_fix(monkeypatch, tmp_path, FIXTURE.read_bytes(), cap=64)
    app.button(key="fix_report_session_generate").click().run(timeout=60)
    assert any("64-byte download limit" in error.value for error in app.error)
    assert not app.success and "_fix_report_download_session" not in app.session_state


class ReportOutput:
    def __init__(self):
        self.session_state = {}
        self.downloads = []
        self.errors = []

    def error(self, value):
        self.errors.append(value)

    def success(self, _value):
        pass

    caption = info = success

    def download_button(self, _label, *, data, **_options):
        self.downloads.append(data)


@pytest.fixture(scope="module")
def report_capture(tmp_path_factory):
    store = Store(tmp_path_factory.mktemp("reports") / "fix.db")
    source = import_capture(store, wide_capture(), "café-東京.fix")
    session = store.page_fix_sessions(source, size=1)[0]["session_key"]
    other = import_capture(store, fix_line("0", 1, "OTHER", "VENUE").encode(), "other.fix")
    foreign_id = store.page_fix_messages([other], size=1)[0]["id"]
    return store, source, session, foreign_id


@pytest.mark.parametrize("kind", REPORT_BUILDERS)
@pytest.mark.parametrize("format_name", ("json", "csv", "txt"))
def test_download_limits_check_serialized_utf8_and_evict_stale_cache(report_capture, kind, format_name):
    store, source, session, _ = report_capture
    builder = REPORT_BUILDERS[kind]
    report = builder(store, source, session, generated_at=datetime(2026, 12, 27, tzinfo=timezone.utc))
    rendered = dashboard.render_fix_report(report, format_name)
    payload = rendered.encode("utf-8")
    assert len(payload) > len(rendered)
    ui = ReportOutput()
    request = dict(store=store, report_kind=kind, report_label=kind.capitalize(), format_name=format_name,
                   source_id=source, session_key=session, request_key=(source, session, format_name),
                   builder=lambda _reader: report)
    cache_key = f"_fix_report_download_{kind}"
    for cap in (len(payload) + 1, len(payload)):
        dashboard._render_fix_download_result(ui, **request, max_download_bytes=cap, generate_clicked=True)
        assert ui.downloads[-1] == payload
        assert ui.session_state[cache_key]["data"] == payload
    cap = len(payload) - 1
    before = len(ui.downloads)
    dashboard._render_fix_download_result(ui, **request, max_download_bytes=cap, generate_clicked=False)
    assert len(ui.downloads) == before and cache_key not in ui.session_state
    dashboard._render_fix_download_result(ui, **request, max_download_bytes=cap, generate_clicked=True)
    assert len(ui.downloads) == before and cache_key not in ui.session_state
    assert f"{cap:,}-byte download limit" in ui.errors[-1]


def test_blank_and_invalid_explicit_requests_clear_previous_download(tmp_path, monkeypatch):
    app = upload_fix(monkeypatch, tmp_path, FIXTURE.read_bytes())
    store = Store(tmp_path / ".runtime-tmp/fix-investigations.db")
    source = store.page_fix_sources()[0]["id"]
    session = store.page_fix_sessions(source, size=1)[0]["session_key"]
    first, second = store.page_fix_messages([source], session_key=session, size=2)
    app.radio(key="fix_report_messages_selection_mode").set_value("Explicit message IDs").run(timeout=60)
    app.text_input(key="fix_report_messages_ids").set_value(str(first["id"])).run(timeout=60)
    app.button(key="fix_report_messages_generate").click().run(timeout=60)
    assert app.success and "_fix_report_download_messages" in app.session_state
    for invalid in ("", "  ", "no", "0", "-1", "1,", f"{first['id']},{first['id']}", f"{first['id']},999999"):
        app.text_input(key="fix_report_messages_ids").set_value(invalid).run(timeout=60)
        assert not app.success
        app.button(key="fix_report_messages_generate").click().run(timeout=60)
        assert app.error and not app.success and "_fix_report_download_messages" not in app.session_state
    app.text_input(key="fix_report_messages_ids").set_value(f"{second['id']}, {first['id']}").run(timeout=60)
    app.button(key="fix_report_messages_generate").click().run(timeout=60)
    assert app.success and app.session_state["_fix_report_download_messages"]["included"] == 2


def test_explicit_id_builder_is_all_or_nothing(report_capture):
    store, source, session, foreign_id = report_capture
    first, second = store.page_fix_messages([source], session_key=session, size=2)
    outside_session = store.page_fix_messages([source], size=1, offset=202)[0]["id"]
    for ids, message in [
        ([], "at least one"), ((), "at least one"), (["x"], "positive"),
        ([0], "positive"), ([-1], "positive"), ([2**63], "positive"),
        ([first["id"], first["id"]], "duplicates"),
        ([first["id"], outside_session], "outside the selected session"),
        ([foreign_id], "does not belong to source revision"),
        ([first["id"], 999999], "does not belong to source revision"),
    ]:
        with pytest.raises(ValueError, match=message):
            build_fix_messages_export_report(store, source, session, message_ids=ids)
    for ids in ([first["id"]], [second["id"], first["id"]]):
        report = build_fix_messages_export_report(store, source, session, message_ids=ids)
        assert [row.message_identifier for row in report.messages] == sorted(ids)
    empty = build_fix_messages_export_report(store, source, session, offset=1000)
    assert empty.exported_message_count == 0 and "requested page" in empty.empty_state_message
