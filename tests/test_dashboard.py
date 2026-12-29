from pathlib import Path

import pytest

pytest.importorskip("streamlit", reason="Install requirements-dev.txt for dashboard smoke tests")
pytest.importorskip("plotly", reason="Install requirements-dev.txt for dashboard smoke tests")
from streamlit.testing.v1 import AppTest

import dashboard
from analyzer import analyze_log_file

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("count,expected", [(0, "0 messages"), (1, "1 message"), (2, "2 messages")])
def test_count_label_uses_singular_only_for_one(count, expected):
    assert dashboard._count_label(count, "message") == expected


def test_compact_source_labels_keep_duplicate_names_distinguishable_across_path_styles():
    windows = r"C:\capture\one\investigation.log"
    posix = "/var/tmp/two/investigation.log"
    labels = dashboard._source_display_labels([windows, posix])
    assert labels[0] != labels[1]
    assert all("investigation.log" in label for label in labels)
    assert all(windows not in label and posix not in label for label in labels)


def test_compact_source_labels_bound_long_names_and_same_parent_duplicates():
    long_name = "x" * 120 + ".log"
    labels = dashboard._source_display_labels([
        f"/left/same/{long_name}", f"C:\\right\\same\\{long_name}",
    ])
    assert len(labels[0]) <= 72 and len(labels[1]) <= 72
    assert labels[0] != labels[1]


def test_default_dashboard_smoke_and_single_scan(monkeypatch):
    calls = []
    original=dashboard.Store.import_sources
    def counted(self, inputs, *args, **kwargs):
        inputs=tuple(inputs); calls.append(len(inputs))
        return original(self, inputs, *args, **kwargs)
    monkeypatch.setattr(dashboard.Store, "import_sources", counted)
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=20)
    assert not app.exception
    assert calls == [3]
    assert [metric.label for metric in app.metric] == ["Evidence lines", "Selected events", "Rejected lines", "Errors", "Warnings", "Sources"]
    assert [metric.value for metric in app.metric] == ["48", "48", "0", "17", "11", "3"]
    diagnostic_summary = next(item.value for item in app.get("table") if {"Diagnostic", "Value"}.issubset(item.value.columns))
    diagnostic_values = dict(zip(diagnostic_summary["Diagnostic"], diagnostic_summary["Value"]))
    assert diagnostic_values["Bucket duration (seconds)"] == "300"
    assert diagnostic_values["Error-rate threshold"] == "0.5"
    assert any(item.label == "Advanced diagnostic details" for item in app.expander)
    assert len(app.get("json")) >= 1
    assert any(item.value.startswith(("Rule alerts:", "No rule alerts:")) for item in [*app.warning, *app.info])
    assert len(app.get("plotly_chart")) == 3
    assert "source" in app.dataframe[-1].value.columns


def test_diagnostic_summary_handles_missing_optional_values_and_retains_unknown_fields(monkeypatch):
    monkeypatch.setattr(dashboard, "summary", lambda *_args: {
        "occupied_buckets": 0,
        "alert_count": 0,
        "denominator_definition": "No selected event rows.",
        "caveats": "No conclusion is available from an empty selection.",
        "options": None,
        "ranked_recurring_signatures": [],
        "future_diagnostic_field": {"preserved": True},
    })
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=20)
    assert not app.exception
    diagnostic_summary = next(item.value for item in app.get("table") if {"Diagnostic", "Value"}.issubset(item.value.columns))
    assert set(diagnostic_summary["Value"]) == {"Not available"}
    assert any(item.label == "Advanced diagnostic details" for item in app.expander)
    assert len(app.get("json")) == 1
    assert "future_diagnostic_field" in str(app.get("json")[0].value)


@pytest.mark.parametrize("content,label", [
    (b"", "Empty:"), (b"   \n", "Empty:"), (b"bad input", "Uninterpretable:"),
    (b"\xff", "Failed:"),
    (b"2026-10-15 12:00:00 INFO ready\nbad", "Incomplete:"),
])
def test_upload_result_dashboard_states(content, label):
    script = f"""
import streamlit as st
from analyzer import analyze_upload
from dashboard import render_results
render_results(st, [analyze_upload({content!r}, 'upload.log')])
"""
    app = AppTest.from_string(script).run(timeout=20)
    assert not app.exception
    messages = [item.value for item in app.warning] + [item.value for item in app.error]
    assert any(message.startswith(label) for message in messages)
    assert not app.success


def test_uploaded_mixed_input_uses_real_severity_counts():
    fixture = ROOT / "tests/fixtures/mixed.log"
    script = f"""
import streamlit as st
from pathlib import Path
from analyzer import analyze_upload
from dashboard import render_results
render_results(st, [analyze_upload(Path({str(fixture)!r}).read_bytes(), 'upload.log')])
"""
    app = AppTest.from_string(script).run(timeout=20)
    assert not app.exception
    assert [metric.value for metric in app.metric] == ["5", "5", "4", "2", "1", "1"]
    levels = app.dataframe[0].value
    assert levels.set_index("Level")["Count"].to_dict() == {"DEBUG": 1, "INFO": 1, "WARNING": 1, "ERROR": 1, "CRITICAL": 1}
    assert len(app.dataframe[1].value) == 4


def test_source_expanders_use_compact_names_and_keep_full_paths(monkeypatch):
    content = (ROOT / "tests/fixtures/investigation.log").read_bytes()
    paths = [r"C:\capture\one\investigation.log", "/var/tmp/two/investigation.log"]
    script = f"""
import streamlit as st
from analyzer import analyze_upload
from dashboard import render_results
content = {content!r}
paths = {paths!r}
render_results(st, [analyze_upload(content, path) for path in paths])
"""
    app = AppTest.from_string(script).run(timeout=20)
    assert not app.exception
    labels = [item.label for item in app.expander]
    assert len(labels) >= 2 and labels[0] != labels[1]
    captions = " ".join(str(item.value) for item in app.get("caption"))
    assert all(path in captions for path in paths)


def test_missing_default_source_is_visible(monkeypatch, tmp_path):
    monkeypatch.setattr(dashboard, "DEFAULT_LOG_FILES", [tmp_path / "missing.log"])
    app = AppTest.from_string("import dashboard; dashboard.main()").run(timeout=20)
    assert not app.exception
    assert app.error[0].value.startswith("Failed:")
    assert any("FileNotFoundError" in item.value for item in app.error)
    assert not app.success
