"""Regression coverage for dashboard selection identity and bounded error timelines."""
from io import BytesIO
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import dashboard
from log_analyzer.filtering import FilterSpec, parse_filter_time
from log_analyzer.storage import Store
from log_analyzer.streams import SourceInput


FIXTURE = Path(__file__).parent / "fixtures" / "fix44_session.log"


def synthetic_fix():
    def row(kind, seq, sender, target, *tags):
        sequence = () if seq is None else (f"34={seq}",)
        return "|".join(("8=FIX.4.4", "9=0", f"35={kind}", *sequence,
                         f"49={sender}", f"56={target}", *tags, "10=000"))

    lines = [
        row("A", 1, "ALPHA", "VENUE"),
        row("0", 1, "VENUE", "ALPHA"),
        *(row("U", n, "ALPHA", "VENUE", f"58=wide-{n}") for n in range(2, 55)),
        row("U", None, "ALPHA", "VENUE", "9001=first", "9001=second", "58=wide-tail"),
        row("0", 1, "OMEGA", "RELAY"),
        row("A", 1, "RELAY", "OMEGA"),
        row("U", 1, "ALPHA", "", "58=wide-unassigned"),
    ]
    return ("\n".join(lines) + "\n").encode()


def open_fix(tmp_path, monkeypatch, name, raw):
    monkeypatch.setattr(dashboard, "BASE_DIR", tmp_path)
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=30)
    app.sidebar.radio[0].set_value("FIX Investigation").run(timeout=30)
    app.file_uploader[0].upload(name, raw, "text/plain").run(timeout=30)
    store = Store(tmp_path / ".runtime-tmp/fix-investigations.db")
    return app, store


def assert_message(app, store, source, line):
    assert not app.exception and not app.error
    rows = store.page_fix_messages([source], size=store.limits.max_page_size)
    row = next(item for item in rows if item["line_number"] == line)
    choice = app.selectbox(key="fix_message_choice")
    assert choice.value == row["id"]
    label = choice.options[choice.index]
    assert label.startswith(f"Line {line} · {row['msg_type']} ")
    assert label.endswith(f"MsgSeqNum {row['msg_seq_num'] if row['msg_seq_num'] is not None else 'unavailable'}")
    assert f"Message ID {row['id']} · source line {line}" in [item.value for item in app.caption]
    assert app.get("code")[0].value == row["raw_message"]
    tags = next(item.value for item in app.dataframe if "Tag" in item.value.columns)
    assert tags.to_dict("records") == [{"Tag": tag, "Value": value} for tag, value in row["tags"]]
    return row["id"]


def test_fix_selection_follows_message_identity_through_filters_and_sessions(tmp_path, monkeypatch):
    app, store = open_fix(tmp_path, monkeypatch, "fix44_session.log", FIXTURE.read_bytes())
    source, = store.page_fix_sources()
    source_id = source["id"]
    original = store.page_fix_messages([source_id], size=50)
    initial = assert_message(app, store, source_id, 1)
    app.selectbox(key="fix_msg_type").set_value("U").run(timeout=30)
    assert assert_message(app, store, source_id, 3) != initial
    retained = next(row["id"] for row in original if row["line_number"] == 4)
    app.selectbox(key="fix_message_choice").set_value(retained).run(timeout=30)
    assert_message(app, store, source_id, 4)
    app.selectbox(key="fix_direction").set_value(("CLIENT", "VENUE")).run(timeout=30)
    assert assert_message(app, store, source_id, 4) == retained
    app.selectbox(key="fix_msg_type").set_value("").run(timeout=30)
    assert assert_message(app, store, source_id, 4) == retained

    app.selectbox(key="fix_msg_type").set_value("A").run(timeout=30)
    assert_message(app, store, source_id, 1)
    # The Reject appears in only the forward direction.
    app.selectbox(key="fix_msg_type").set_value("3").run(timeout=30)
    assert_message(app, store, source_id, 12)
    app.selectbox(key="fix_direction").set_value(("VENUE", "CLIENT")).run(timeout=30)
    assert not any(item.key == "fix_message_choice" for item in app.selectbox)
    assert not any("Message ID " in item.value for item in app.caption)
    assert any("No FIX messages match" in item.value for item in app.info)
    app.selectbox(key="fix_direction").set_value(()).run(timeout=30)
    assert_message(app, store, source_id, 12)

    app.selectbox(key="fix_msg_type").set_value("")
    app.selectbox(key="fix_session_choice").set_value("unassigned").run(timeout=30)
    assert_message(app, store, source_id, 18)
    assert store.page_fix_messages([source_id], size=50) == original


def test_fix_selection_handles_pages_source_switching_and_distinct_session_directions(tmp_path, monkeypatch):
    app, store = open_fix(tmp_path, monkeypatch, "wide.fix", synthetic_fix())
    source, = store.page_fix_sources()
    source_id = source["id"]
    assert_message(app, store, source_id, 1)
    app.number_input(key="fix_message_page").set_value(2).run(timeout=30)
    assert_message(app, store, source_id, 51)
    message = next(row["id"] for row in store.page_fix_messages([source_id], size=100) if row["line_number"] == 56)
    app.selectbox(key="fix_message_choice").set_value(message).run(timeout=30)
    assert_message(app, store, source_id, 56)
    app.number_input(key="fix_message_page").set_value(1).run(timeout=30)
    assert_message(app, store, source_id, 1)

    app.selectbox(key="fix_direction").set_value(("ALPHA", "VENUE")).run(timeout=30)
    omega_session = next(row for row in store.page_fix_sessions(source_id) if row["endpoint_a"] == "OMEGA")
    app.selectbox(key="fix_session_choice").set_value(omega_session["session_key"]).run(timeout=30)
    assert app.selectbox(key="fix_direction").value == ()
    assert_message(app, store, source_id, 57)

    app.file_uploader[0].clear().run(timeout=30)
    app.file_uploader[0].upload("fix44_session.log", FIXTURE.read_bytes(), "text/plain").run(timeout=30)
    other_source = next(row["id"] for row in store.page_fix_sources() if row["id"] != source_id)
    complete = next(row for row in store.page_fix_sessions(other_source) if row["identity_status"] != "partial")
    app.selectbox(key="fix_session_choice").set_value(complete["session_key"]).run(timeout=30)
    assert_message(app, store, other_source, 1)


def general_app(tmp_path, monkeypatch, rows):
    monkeypatch.setattr(dashboard, "BASE_DIR", tmp_path)
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=30)
    if rows is not None:
        raw = ("\n".join(rows) + "\n").encode()
        app.file_uploader[0].upload("timeline.log", raw, "text/plain").run(timeout=30)
    return app


def timeline(app):
    assert not app.exception and not app.error
    for item in app.get("plotly_chart"):
        figure = json.loads(item.proto.spec)
        if "error timeline" in figure.get("layout", {}).get("title", {}).get("text", ""):
            return figure["data"]
    return []


def caption(app, prefix):
    return next(item.value for item in app.caption if item.value.startswith(prefix))


@pytest.mark.parametrize("level", ["ERROR", "CRITICAL"])
def test_timeline_includes_error_beyond_first_event_page(tmp_path, monkeypatch, level):
    rows = [f"2026-12-27T12:00:{i:02}Z INFO synthetic" for i in range(25)]
    rows.append(f"2026-12-27T12:01:00Z {level} boundary-26")
    app = general_app(tmp_path, monkeypatch, rows)
    app.selectbox(key="view_page_size").set_value(25).run(timeout=30)
    assert {m.label: m.value for m in app.metric}["Selected events"] == "26"
    assert {m.label: m.value for m in app.metric}["Errors"] == "1"
    trace, = timeline(app)
    assert trace["customdata"] == [["timeline.log", "boundary-26"]]
    summary = next(table.value for table in app.dataframe if "First error (UTC)" in table.value.columns)
    assert summary["Errors"].tolist() == [1]
    assert "1 error shown" in caption(app, "Error timeline preview")
    assert not any("No ERROR or CRITICAL" in item.value for item in app.info)


def test_timeline_preview_intersects_existing_filters_and_keeps_capture_order(tmp_path, monkeypatch):
    rows = [f"2026-12-27T12:00:{i:02}Z INFO filler" for i in range(25)]
    rows += [f"2026-12-27T12:01:{i:02}Z {'ERROR' if i % 2 == 0 else 'CRITICAL'} {'needle' if i % 3 == 0 else 'other'} error-{i:02}"
             for i in range(30)]
    app = general_app(tmp_path, monkeypatch, rows)
    app.selectbox(key="view_page_size").set_value(25).run(timeout=30)
    trace, = timeline(app)
    assert [sample.rsplit("-", 1)[-1] for _, sample in trace["customdata"]] == [f"{i:02}" for i in range(25)]
    assert "25 errors shown" in caption(app, "Error timeline preview")
    assert "30 errors total selected" in caption(app, "Error timeline preview")

    app.sidebar.multiselect[0].set_value(["INFO"]).run(timeout=30)
    assert timeline(app) == []
    assert any("No ERROR or CRITICAL" in item.value for item in app.info)
    app.sidebar.multiselect[0].set_value(["ERROR", "CRITICAL"])
    app.sidebar.text_input[0].set_value("2026-12-27T12:01:02Z")
    app.sidebar.text_input[1].set_value("2026-12-27T12:01:10Z")
    app.sidebar.text_input[2].set_value("needle").run(timeout=30)
    trace, = timeline(app)
    assert [sample for _, sample in trace["customdata"]] == ["needle error-03", "needle error-06", "needle error-09"]
    assert "3 errors total selected" in caption(app, "Error timeline preview")


def test_timeline_respects_pinned_source_time_text_and_severity(tmp_path):
    store = Store(tmp_path / "general.db")
    inputs = []
    for name, raw in {
        "first.log": b"2026-12-27T12:00:00Z ERROR needle outside time\n2026-12-27T12:00:03Z ERROR needle one\n",
        "second.log": b"2026-12-27T12:00:01Z ERROR unrelated\n2026-12-27T12:00:02Z CRITICAL needle wrong level\n2026-12-27T12:00:03Z ERROR needle two\n",
        "excluded.log": b"2026-12-27T12:00:02Z ERROR needle excluded source\n",
    }.items():
        inputs.append(SourceInput.upload(BytesIO(raw), name))
    first, second, _ = store.import_sources(inputs).source_ids
    filters = FilterSpec(parse_filter_time("2026-12-27T12:00:01Z"),
                         parse_filter_time("2026-12-27T12:00:04Z"), {"ERROR"}, "needle")
    view = store.view([first, second], filters)
    rows = view.page_events(size=2, errors_only=True)
    assert [(row["source"], row["message"]) for row in rows] == [
        ("first.log", "needle one"), ("second.log", "needle two")]
    assert rows == view.page_events(size=2)
    script = f"""
import streamlit as st
from dashboard import render_stored
from log_analyzer.filtering import FilterSpec, parse_filter_time
from log_analyzer.storage import Store
filters = FilterSpec(parse_filter_time('2026-12-27T12:00:01Z'),
                     parse_filter_time('2026-12-27T12:00:04Z'), {{'ERROR'}}, 'needle')
render_stored(st, Store({str(store.path)!r}).view({[first, second]!r}, filters))
"""
    app = AppTest.from_string(script).run(timeout=30)
    assert [item for trace in timeline(app) for item in trace["customdata"]] == [
        ["first.log", "needle one"], ["second.log", "needle two"]]
    summary = next(table.value for table in app.dataframe if "First error (UTC)" in table.value.columns)
    assert list(zip(summary["Source"], summary["Errors"], strict=True)) == [("first.log", 1), ("second.log", 1)]


def test_inspect_group_uses_current_group_identity_when_page_size_changes(tmp_path, monkeypatch):
    rows = [f"2026-12-27T12:00:{i:02}Z ERROR [E{100+i}] synthetic group" for i in range(56)]
    app = general_app(tmp_path, monkeypatch, rows)
    app.selectbox(key="view_page_size").set_value(25).run(timeout=30)
    group_page = next(item for item in app.number_input if item.label == "Group page")
    group_page.set_value(2).run(timeout=30)
    group = next(item for item in app.selectbox if item.label == "Inspect group")
    assert isinstance(group.value, str)
    old_key = group.value
    assert "[E125]" in app.get("code")[0].value
    app.selectbox(key="view_page_size").set_value(50).run(timeout=30)
    group = next(item for item in app.selectbox if item.label == "Inspect group")
    assert isinstance(group.value, str) and group.value != old_key
    assert group.options[group.index] == group.options[0]
    assert "[E150]" in app.get("code")[0].value
