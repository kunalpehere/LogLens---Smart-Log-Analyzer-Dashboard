"""Exercise dashboard report generation across committed SQLite changes."""

from datetime import datetime, timezone
import json
import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

import dashboard
import log_analyzer.storage as storage
from log_analyzer.fix_reports import build_fix_session_report
from log_analyzer.storage import Store
from test_phase39b2_fix_database import REJECT, erase_metadata, import_capture, persistent_snapshot
from test_phase39b5_fix_discovery_exports import ReportOutput


SECOND_REJECT = "8=FIX.4.4|9=0|35=3|34=2|49=ALPHA|56=BETA|45=9|371=55|372=3|373=1|58=synthetic|10=000"
SESSION_CACHE = "_fix_report_download_session"


@pytest.fixture
def historical(tmp_path):
    raw = (REJECT + "\n" + SECOND_REJECT + "\n").encode("utf-8")
    store, source = import_capture(tmp_path / "historical.db", raw)
    with store.connection() as conn:
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        erase_metadata(conn, source)
        conn.commit()
    store.analyze_fix_source(source)
    session = store.page_fix_sessions(source)[0]["session_key"]
    return store, source, session


def rebuild(store, source):
    repair = Store(store.path, mode="upgrade").upgrade_result
    assert repair.recovered_fields == 8 and repair.stale_investigations == 1
    assert not store.analyze_fix_source(source).reused


def report_app(store, source, *, page_size=100):
    script = f"""
from dataclasses import replace
import streamlit as st
import dashboard
from log_analyzer.limits import DEFAULT_LIMITS
from log_analyzer.storage import Store
limits = replace(DEFAULT_LIMITS, preview_size={page_size}, max_page_size={page_size})
dashboard._render_fix_report_downloads(st, Store({str(store.path)!r}, limits=limits), {source!r})
"""
    return AppTest.from_string(script).run(timeout=60)


def generate(app):
    return app.button(key="fix_report_session_generate").click().run(timeout=60)


def warnings(payload):
    return {item["code"] for item in json.loads(payload)["investigation_warnings"]}


def test_cache_reuses_current_analysis_then_drops_report_after_rebuild(historical):
    store, source, _ = historical
    # Simulate a current v3 database first opened after the generation change.
    with store.connection() as conn:
        conn.execute("DELETE FROM store_settings WHERE key LIKE 'fix_analysis_generation:%'")
        conn.commit()
    app = report_app(store, source)
    initial_state = persistent_snapshot(store.path)
    generate(app)
    payload = app.session_state[SESSION_CACHE]["data"]
    assert "missing_optional_reject_fields" in warnings(payload)
    assert persistent_snapshot(store.path) == initial_state
    assert store.analyze_fix_source(source).reused
    app.run(timeout=60)
    assert app.session_state[SESSION_CACHE]["data"] == payload and app.success
    assert persistent_snapshot(store.path) == initial_state

    # The browser does not rerun while the investigation briefly has stale status.
    rebuild(store, source)
    current_state = persistent_snapshot(store.path)
    app.run(timeout=60)
    assert SESSION_CACHE not in app.session_state and not app.success
    generate(app)
    assert app.success
    assert "missing_optional_reject_fields" not in warnings(app.session_state[SESSION_CACHE]["data"])
    assert persistent_snapshot(store.path) == current_state


@pytest.mark.parametrize("state", ["stale", "missing"])
def test_unavailable_analysis_evicts_ready_report(historical, state):
    store, source, _ = historical
    app = generate(report_app(store, source))
    assert app.success and SESSION_CACHE in app.session_state
    if state == "stale":
        Store(store.path, mode="upgrade")
    else:
        with store.connection() as conn:
            for table in ("fix_findings", "fix_sessions", "fix_investigations"):
                conn.execute(f"DELETE FROM {table} WHERE source_id=?", (source,))
            conn.commit()
    app.run(timeout=60)
    assert not app.success and SESSION_CACHE not in app.session_state
    assert any("No source revisions" in item.value for item in app.info)


def test_committed_rebuild_has_distinct_generation_with_identical_timestamp(historical, monkeypatch):
    store, source, _ = historical

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 28, 12, tzinfo=timezone.utc)

    monkeypatch.setattr(storage, "datetime", FrozenDateTime)
    store.analyze_fix_source(source, force=True)
    before = store.current_fix_generation(source)
    timestamp = store.fix_investigation(source)["analyzed_at"]
    assert before is not None and store.analyze_fix_source(source).reused
    assert store.current_fix_generation(source) == before
    store.analyze_fix_source(source, force=True)
    assert store.fix_investigation(source)["analyzed_at"] == timestamp
    assert store.current_fix_generation(source) != before


def test_rebuild_between_finding_pages_pins_report_and_rejects_publication(historical, monkeypatch):
    store, source, _ = historical
    original_page = Store.page_fix_findings
    interleaved = []
    rendered = []
    original_render = dashboard.render_fix_report

    def rebuild_after_page(reader, source_id, **kwargs):
        rows = original_page(reader, source_id, **kwargs)
        if source_id == source and kwargs.get("offset") == 0:
            assert not interleaved and rows[0]["finding_type"] == "reject"
            rebuild(store, source)
            interleaved.append(True)
        return rows

    def observe_render(report, format_name):
        rendered.append([row.details["ref_seq_num"] for row in report.session_events.reject])
        return original_render(report, format_name)

    monkeypatch.setattr(Store, "page_fix_findings", rebuild_after_page)
    monkeypatch.setattr(dashboard, "render_fix_report", observe_render)
    app = generate(report_app(store, source, page_size=1))
    assert interleaved and rendered == [[None, None]]
    assert not app.exception and not app.success and SESSION_CACHE not in app.session_state
    assert any("analysis changed" in item.value.lower() for item in app.info)


def test_rebuild_after_serialization_rejects_publication(historical, monkeypatch):
    store, source, _ = historical
    original_render = dashboard.render_fix_report
    rendered = []

    def rebuild_after_render(report, format_name):
        text = original_render(report, format_name)
        rebuild(store, source)
        rendered.append(True)
        return text

    monkeypatch.setattr(dashboard, "render_fix_report", rebuild_after_render)
    app = generate(report_app(store, source))
    assert rendered and not app.success and SESSION_CACHE not in app.session_state
    assert any("analysis changed" in item.value.lower() for item in app.info)


@pytest.mark.parametrize("outcome", ["ready", "budget", "failure"])
def test_report_releases_read_only_snapshot_for_every_outcome(historical, outcome):
    store, source, session = historical
    ui = ReportOutput()
    connections = []

    def builder(reader):
        with reader.connection() as conn:
            assert conn.in_transaction and conn.execute("PRAGMA query_only").fetchone()[0] == 1
            connections.append((reader, conn))
        if outcome == "failure":
            raise ValueError("synthetic report failure")
        return build_fix_session_report(reader, source, session)

    before = persistent_snapshot(store.path)
    dashboard._render_fix_download_result(
        ui, store=store, report_kind="session", report_label="Session summary", format_name="json",
        source_id=source, session_key=session, request_key=(source, session, "json"),
        generate_clicked=True, builder=builder, max_download_bytes=1 if outcome == "budget" else 1_000_000,
    )
    (reader, conn), = connections
    assert reader._read_connection is None
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        conn.execute("SELECT 1")
    assert bool(ui.downloads) == (outcome == "ready")
    assert (SESSION_CACHE in ui.session_state) == (outcome == "ready")
    assert bool(ui.errors) == (outcome != "ready")
    assert persistent_snapshot(store.path) == before
