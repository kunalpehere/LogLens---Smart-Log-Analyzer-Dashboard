from pathlib import Path

import pytest

pytest.importorskip("streamlit", reason="Install requirements-dev.txt for dashboard tests")
from streamlit.testing.v1 import AppTest

import dashboard
from log_analyzer.storage import Store


ROOT = Path(__file__).resolve().parents[1]


def test_fix_dashboard_upload_exposes_bounded_sessions_messages_and_findings(monkeypatch, tmp_path):
    raw = (ROOT / "tests/fixtures/fix44_session.log").read_bytes()
    monkeypatch.setattr(dashboard, "BASE_DIR", tmp_path)
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=30)
    app.sidebar.radio[0].set_value("FIX Investigation").run(timeout=30)
    app.file_uploader[0].upload("synthetic.fix", raw, "text/plain").run(timeout=30)

    assert not app.exception
    assert not app.error
    assert [metric.label for metric in app.metric] == ["FIX messages", "Parse issues", "Sessions / buckets", "Findings"]
    assert [metric.value for metric in app.metric] == ["18", "2", "2", "17"]
    finding_summary = next(item.value for item in app.get("table") if {"Finding", "Count", "Explanation"}.issubset(item.value.columns))
    shared_store = Store(tmp_path / ".runtime-tmp" / "fix-investigations.db")
    source = shared_store.page_fix_sources(size=5)[0]
    sessions = shared_store.page_fix_sessions(source["id"], size=5)
    selected_session = next(item for item in app.selectbox if item.key == "fix_session_choice").value
    selected_counts = next(session["finding_counts"] for session in sessions if session["session_key"] == selected_session)
    expected_counts = {
        dashboard._fix_finding_presentation(kind)[0]: count
        for kind, count in selected_counts.items()
    }
    assert dict(zip(finding_summary["Finding"], finding_summary["Count"])) == expected_counts
    assert "Sequence gap observed" in finding_summary["Finding"].tolist()
    assert not any("sequence_gap" == label for label in finding_summary["Finding"].tolist())
    tag_table = next(item.value for item in app.dataframe if "Tag" in item.value.columns)
    assert not tag_table.empty
    assert any("Advanced diagnostic details" in item.label for item in app.expander)
    assert any("FIX.4.4" in str(code.value) for code in app.get("code"))
    assert source["stats"]["message_count"] > 0


@pytest.mark.parametrize("code,name,label", [
    ("0", "Heartbeat", "0 — Heartbeat"),
    ("3", "Reject", "3 — Reject"),
    ("4", "Sequence Reset", "4 — Sequence Reset"),
    ("5", "Logout", "5 — Logout"),
    ("A", "Logon", "A — Logon"),
    ("U", "Unmapped (U)", "U — Unrecognized or custom message type"),
])
def test_fix_message_type_labels_keep_recognized_and_custom_codes(code, name, label):
    assert dashboard._fix_message_type_label(code, name) == label


def test_fix_finding_presentation_preserves_unknown_categories_and_explanations():
    assert dashboard._fix_finding_presentation("sequence_gap")[0] == "Sequence gap observed"
    label, explanation = dashboard._fix_finding_presentation("future_rule", "Future rule evidence is retained.")
    assert "future_rule" in label
    assert explanation == "Future rule evidence is retained."


def test_fix_message_type_filter_uses_raw_custom_code_and_displays_neutral_label(monkeypatch, tmp_path):
    raw = (b"8=FIX.4.4|9=0|35=U|34=1|49=ALPHA|56=BETA|"
           b"52=20261227-12:00:00|58=custom|10=000\n")
    monkeypatch.setattr(dashboard, "BASE_DIR", tmp_path)
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=30)
    app.sidebar.radio[0].set_value("FIX Investigation").run(timeout=30)
    app.file_uploader[0].upload("custom.fix", raw, "text/plain").run(timeout=30)

    picker = next(item for item in app.selectbox if item.key == "fix_msg_type")
    assert any(option.startswith("U") and "Unrecognized or custom message type" in option for option in picker.options)
    picker.set_value("U").run(timeout=30)
    message_table = next(item.value for item in app.dataframe if "Type" in item.value.columns and "Seq" in item.value.columns)
    assert picker.value == "U"
    assert len(message_table) == 1
    assert message_table["Type"].iloc[0].startswith("U")
    assert "Unrecognized or custom message type" in message_table["Type"].iloc[0]
    assert not app.exception and not app.error


def test_fix_session_selectors_pluralize_message_and_issue_counts(monkeypatch, tmp_path):
    raw = (ROOT / "tests/fixtures/fix44_session.log").read_bytes().splitlines(keepends=True)[0]
    monkeypatch.setattr(dashboard, "BASE_DIR", tmp_path)
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=30)
    app.sidebar.radio[0].set_value("FIX Investigation").run(timeout=30)
    app.file_uploader[0].upload("single.fix", raw, "text/plain").run(timeout=30)

    assert not app.exception and not app.error
    session_picker = next(item for item in app.selectbox if item.key == "fix_session_choice")
    report_picker = next(item for item in app.selectbox if item.key.startswith("fix_report_session_choice_"))
    assert "1 message · 0 issues" in session_picker.options[0]
    assert "1 message · 0 issues" in report_picker.options[0]
    assert "1 messages" not in session_picker.options[0]
    assert "1 issues" not in session_picker.options[0]
