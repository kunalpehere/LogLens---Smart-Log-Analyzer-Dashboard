"""Streamlit presentation using the same validated scans as the CLI."""

from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Sequence

from log_analyzer.runtime import output_directory, sample_directory
from log_analyzer.models import ScanOptions, ScanResult, Severity
from log_analyzer.exporting import render_export, render_metadata
from log_analyzer.filtering import FilterSpec, parse_filter_time
from log_analyzer.investigation import investigate
from status_policy import assess_investigation
from log_analyzer.diagnostics import DiagnosticOptions, DEFAULT_DIAGNOSTICS, summary, iter_buckets, iter_alerts, assess_status
from log_analyzer.storage import Store, ImportFailure
from log_analyzer.streams import SourceInput
from log_analyzer.stored_export import write_stored_export
from log_analyzer.fix_reports import (
    SEQUENCE_FINDING_TYPES,
    build_fix_findings_export_report,
    build_fix_messages_export_report,
    build_fix_sequence_report,
    build_fix_session_report,
)
from log_analyzer.fix_report_renderers import render_fix_report
from log_analyzer.parsers.fix44 import fix_direction, format_fix_direction
import sqlite3
import json
import uuid
import math
import re

BASE_DIR = output_directory()
DEFAULT_LOG_FILES = tuple(sample_directory() / name for name in ("app.log", "server.log", "database.log"))

_FIX_FINDING_PRESENTATION = {
    "heartbeat": ("Heartbeat observed", "Heartbeat seen; no missed-heartbeat conclusion."),
    "invalid_sequence": ("Invalid sequence number", "Missing or invalid MsgSeqNum excluded from ordinary sequence progression."),
    "invalid_sequence_reset": ("Invalid Sequence Reset", "Reset checks failed; sequence state stayed unchanged."),
    "logon": ("Logon observed", "Logon seen; session establishment is not proven."),
    "logout": ("Logout observed", "Logout seen; transport disconnection is not proven."),
    "malformed_message": ("Malformed message", "A capture line could not be parsed as a complete FIX message."),
    "missing_sequence": ("Missing sequence number", "No unique valid MsgSeqNum; excluded from sequence progression."),
    "out_of_order": ("Out-of-order sequence observation", "An unseen sequence was below the next expected value in capture order."),
    "reject": ("Reject observed", "A Reject message was observed in the capture."),
    "repeated_sequence": ("Repeated sequence number", "Previously seen MsgSeqNum; not proof of a duplicate or retransmission."),
    "sequence_gap": ("Sequence gap observed", "Expected sequence skipped in capture order; no message-loss claim."),
    "sequence_reset": ("Sequence Reset observed", "Reset passed existing checks and updated the next expected sequence."),
    "session_identity_incomplete": ("Incomplete session identity", "Session identity requires two unique, nonempty and distinct endpoint IDs."),
}


def _fix_finding_presentation(finding_type: str, stored_explanation: str | None = None) -> tuple[str, str]:
    """Return a neutral UI label and explanation without changing stored finding data."""
    presentation = _FIX_FINDING_PRESENTATION.get(finding_type)
    if presentation is not None:
        return presentation
    label = f"Other finding ({finding_type})"
    explanation = (stored_explanation or "").strip()
    return label, explanation or "The current investigation rules recorded this additional finding category."


def _fix_message_type_label(message_type: str, message_type_name: str | None) -> str:
    """Format a stored FIX code/name pair while keeping the code as its filter value."""
    name = (message_type_name or "").strip()
    if not name or name.startswith("Unmapped ("):
        return f"{message_type} — Unrecognized or custom message type"
    return f"{message_type} — {name}"


def _select_available(st, label, labels, *, key, preferred=None):
    """Keep a valid identity or explicitly synchronize the first eligible option."""
    options = list(labels)
    default = preferred if preferred in labels else options[0]
    if key in st.session_state and st.session_state[key] not in labels:
        st.session_state[key] = default
    return st.selectbox(label, options, index=options.index(default), format_func=labels.__getitem__, key=key)


def _source_label(source: str) -> str:
    """Return a compact filename for chart axes across Windows and POSIX paths."""
    value = str(source).rstrip("\\/")
    return value.replace("\\", "/").rsplit("/", 1)[-1] or str(source)


def _compact_filename(name: str, max_length: int = 72) -> str:
    if len(name) <= max_length:
        return name
    left = (max_length - 1) // 2
    right = max_length - left - 1
    return f"{name[:left]}…{name[-right:]}"


def _source_display_labels(sources: Sequence[str]) -> list[str]:
    """Build readable source labels without changing the underlying source identity."""
    names = [_compact_filename(_source_label(source)) or "Unnamed source" for source in sources]
    counts = {name: names.count(name) for name in set(names)}
    labels = []
    for source, name in zip(sources, names):
        if counts[name] == 1:
            labels.append(name)
            continue
        parts = [part for part in str(source).replace("\\", "/").rstrip("/").split("/") if part]
        context = "/".join(parts[-3:-1]) or "source"
        labels.append(_compact_filename(f"{name} — {context}"))
    collisions = {}
    for index, label in enumerate(labels):
        collisions.setdefault(label, []).append(index)
    for indices in collisions.values():
        if len(indices) > 1:
            for number, index in enumerate(indices, 1):
                labels[index] = _compact_filename(f"{labels[index]} (source {number})")
    return labels


def _count_label(count: int, singular: str, plural: str | None = None) -> str:
    plural = plural or f"{singular}s"
    return f"{count} {singular if count == 1 else plural}"


def _timeline_summary_rows(timeline: Sequence[dict]) -> list[dict]:
    grouped = {}
    for row in timeline:
        timestamp = row["Timestamp"]
        if not isinstance(timestamp, datetime):
            timestamp = datetime.fromisoformat(str(timestamp))
        label = row["File"]
        aggregate = grouped.setdefault(label, {"Source": label, "Errors": 0, "First error (UTC)": timestamp, "Last error (UTC)": timestamp})
        aggregate["Errors"] += 1
        aggregate["First error (UTC)"] = min(aggregate["First error (UTC)"], timestamp)
        aggregate["Last error (UTC)"] = max(aggregate["Last error (UTC)"], timestamp)
    return [
        {**row, "First error (UTC)": row["First error (UTC)"].isoformat(), "Last error (UTC)": row["Last error (UTC)"].isoformat()}
        for row in grouped.values()
    ]


def _render_bounded_summary_table(st, rows: list[dict], *, limit: int = 50) -> None:
    if rows:
        st.dataframe(rows[:limit], hide_index=True)
        if len(rows) > limit:
            st.caption(f"Showing {limit} of {len(rows)} source summaries. Chart totals cover all listed sources.")


def _render_metric_rows(st, metrics, columns: int) -> None:
    """Render metrics in stable rows so labels keep enough width on small screens."""
    for start in range(0, len(metrics), columns):
        row = st.columns(columns)
        for column, (label, value, help_text) in zip(row, metrics[start:start + columns]):
            column.metric(label, value, help=help_text)


def render_results(st, results: Sequence[ScanResult], filters: FilterSpec = FilterSpec()) -> None:
    view = investigate(results, filters)
    event_rows = view.event_rows
    st.subheader("Selected event summary")
    metrics = [
        ("Evidence lines", sum(event.nonblank_lines for event in view.events), "Nonblank source lines represented by the selected events."),
        ("Selected events", len(view.events), "Logical events included by the current filters."),
        ("Rejected lines", sum(result.rejected_count for result in results), "Rejected source lines; this ingestion-quality total is not filtered."),
        ("Errors", view.error_count, "Combined ERROR and CRITICAL events."),
        ("Warnings", view.warning_count, "Selected WARNING events."),
        ("Sources", len(results), "Log sources included in this analysis."),
    ]
    _render_metric_rows(st, metrics, columns=3)
    status = assess_investigation(view)
    st.subheader("Analysis status")
    getattr(st, status.tone)(f"{status.label}: {status.message}")
    st.caption(f"UTC timestamps; {view.continuation_lines} traceback continuation lines. Counts describe logical events. Failed reads discard partial results.")

    st.caption("Tables, charts, groups, and downloads use the same selected events. Source rejection counts and ingestion quality remain unfiltered.")
    st.subheader("Per-file selection and source ingestion quality")
    source_labels = _source_display_labels([result.source for result in results])
    for result, source_label in zip(results, source_labels):
        source_view = investigate([result], filters)
        with st.expander(source_label):
            st.caption(f"Full source path: {result.source}")
            st.write(f"Format: {result.options.format.value}; naive timestamp policy: {result.options.naive_policy.value}; UTC display; continuation lines: {result.continuation_lines}")
            st.write(f"Scan state: {result.state.value}; physical lines: {result.physical_lines}; nonblank: {result.total_lines}; parsed: {result.parsed_count}; rejected: {result.rejected_count}")
            source_status = assess_investigation(source_view)
            getattr(st, source_status.tone)(f"{source_status.label}: {source_status.message}")
            if result.failure:
                st.error(result.failure)
            st.dataframe([{"Level": level.value, "Count": source_view.counts[level]} for level in Severity], hide_index=True)
            if result.issues:
                st.dataframe([asdict(issue) for issue in result.issues], hide_index=True)
            source_rows = [row for row in event_rows if row["source"] == result.source]
            if source_rows:
                st.write("Selected event evidence (UTC timestamps, original text, and source spans)")
                st.dataframe(source_rows, hide_index=True)

    counts = view.counts
    if sum(counts.values()):
        import plotly.express as px
        st.subheader("Visual analysis")
        distribution = [{"Level": level.value, "Count": count} for level, count in counts.items() if count]
        st.plotly_chart(px.pie(distribution, names="Level", values="Count", hole=0.5, title="Validated severity distribution"), width="stretch")
        st.caption("Severity distribution over selected events: " + "; ".join(
            f"{row['Level']}: {row['Count']}" for row in distribution
        ))
        source_counts = []
        source_labels = _source_display_labels([result.source for result in results])
        for result, source_label in zip(results, source_labels):
            selected = [event for event in view.events if event.source == result.source]
            source_counts.append({
                "Source": source_label,
                "Errors": sum(event.level in (Severity.ERROR, Severity.CRITICAL) for event in selected),
                "Warnings": sum(event.level == Severity.WARNING for event in selected),
            })
        per_file = [
            {"File": row["Source"], "Source": results[index].source, "Count": row[kind], "Type": kind}
            for index, row in enumerate(source_counts)
            for kind in ("Errors", "Warnings")
        ]
        with st.expander("Text summary — errors and warnings per source"):
            _render_bounded_summary_table(st, source_counts)
        file_count = len({item["File"] for item in per_file})
        bar = px.bar(per_file, x="Count", y="File", color="Type", barmode="group", orientation="h",
                     hover_data={"Source": True}, title="Errors and warnings per file")
        bar.update_layout(height=max(320, 65 * file_count + 130), margin=dict(l=12, r=16, t=55, b=35),
                          legend_title_text="Event type")
        bar.update_xaxes(title_text="Event count", rangemode="tozero")
        bar.update_yaxes(title_text="", categoryorder="total ascending")
        st.plotly_chart(bar, width="stretch")
        timeline = [
            {"Timestamp": datetime.fromisoformat(entry["timestamp_utc"]), "File": _source_label(entry["source"]),
             "Source": entry["source"], "Message": entry["message"]}
            for entry in event_rows if entry["level"] in ("ERROR", "CRITICAL")
        ]
        if timeline:
            timeline.sort(key=lambda entry: entry["Timestamp"])
            file_count = len({entry["File"] for entry in timeline})
            chart = px.scatter(timeline, x="Timestamp", y="File", color="File",
                               hover_data={"Source": True, "Message": True}, title="Error timeline by source (UTC)")
            chart.update_layout(height=max(320, 65 * file_count + 130), margin=dict(l=12, r=16, t=55, b=45),
                                showlegend=False)
            chart.update_xaxes(title_text="Timestamp (UTC)")
            chart.update_yaxes(title_text="")
            st.plotly_chart(chart, width="stretch")
            timeline_summary = _timeline_summary_rows(timeline)
            earliest = min(entry["Timestamp"] for entry in timeline)
            latest = max(entry["Timestamp"] for entry in timeline)
            st.caption(f"Error timeline: {_count_label(len(timeline), 'error')} from {earliest.isoformat()} to {latest.isoformat()} (UTC).")
            with st.expander("Text summary — error timeline (UTC)"):
                _render_bounded_summary_table(st, timeline_summary)
        else:
            st.info("No ERROR or CRITICAL events are selected, so the error timeline has no points.")

    st.subheader("Recurring error groups")
    st.caption("Counts describe selected ERROR/CRITICAL events. Grouping preserves exception types and error codes and does not establish a root cause.")
    if view.groups:
        st.dataframe(view.group_rows, hide_index=True)
        for group in view.groups:
            with st.expander(f"{group.count} {group.level.value} events â€” {group.signature_id[:12]}"):
                st.code(group.signature, language=None)
                st.write("Representative original messages and source evidence")
                st.dataframe([event_rows[index] for index in group.example_indices], hide_index=True)
                st.write("All selected group members (repeated source events retained)")
                st.dataframe([event_rows[index] for index in group.member_indices], hide_index=True)
    else:
        st.info("No error-level events in the current selection.")
    st.subheader("Download selected investigation")
    for format, suffix, mime in [("text", "txt", "text/plain"), ("csv", "csv", "text/csv"), ("json", "json", "application/json")]:
        st.download_button(f"Download {format.upper()}", render_export(view, format).encode("utf-8"),
                           file_name=f"investigation.{suffix}", mime=mime, key=f"export_{format}")
    st.download_button("Download CSV metadata", render_metadata(view).encode("utf-8"),
                       file_name="investigation.csv.metadata.json", mime="application/json", key="export_csv_metadata")
    st.caption("CSV uses documented reversible apostrophe escaping for formula-like cells. Keep its metadata file; JSON preserves original values.")

    for title, entries in [
        ("Error details", [entry for entry in event_rows if entry["level"] in ("ERROR", "CRITICAL")]),
        ("Warning details", [entry for entry in event_rows if entry["level"] == "WARNING"]),
    ]:
        st.subheader(title)
        if entries:
            st.dataframe(entries, hide_index=True)
        else:
            st.info("No matching records in the parsed input.")


def render_stored(st,view,diagnostics=DEFAULT_DIAGNOSTICS):
    limits=view.store.limits
    st.subheader("Selected event summary")
    metrics=[("Evidence lines",view.event_count+view.continuation_lines,"Nonblank source lines represented by the selected events."),
             ("Selected events",view.event_count,"Logical events included by the current filters."),
             ("Rejected lines",sum(source.rejected_count for source in view.sources),"Rejected source lines; this ingestion-quality total is not filtered."),
             ("Errors",view.error_count,"Combined ERROR and CRITICAL events."),
             ("Warnings",view.warning_count,"Selected WARNING events."),
             ("Sources",len(view.sources),"Log sources included in this analysis.")]
    _render_metric_rows(st,metrics,columns=3)
    status=assess_status(view,diagnostics); getattr(st,status.tone)(f"{status.label}: {status.message}")
    st.caption(f"UTC timestamps; {view.continuation_lines} traceback continuation lines. Tables are paginated; totals cover the full selection.")
    page_sizes=[size for size in (25,50,100,200) if size<=limits.max_page_size] or [limits.max_page_size]
    page_size=st.selectbox("Rows per page",page_sizes,index=page_sizes.index(100) if 100 in page_sizes else len(page_sizes)-1,key='view_page_size')
    ordered_sources = sorted(view.sources, key=lambda item: item.source)
    source_labels = _source_display_labels([source.source for source in ordered_sources])
    for source, source_label in zip(ordered_sources, source_labels):
        with st.expander(source_label):
            st.caption(f"Full source path: {source.source}")
            stats=source.stats; sub=view.store.view([source.id],view.filters)
            st.write(f"Format: {source.options['format']}; naive timestamp policy: {source.options['naive_policy']}; revision: {source.id}")
            st.write(f"Unfiltered ingestion: {stats['physical_lines']} physical lines; {source.parsed_count} events; {source.rejected_count} rejected lines")
            state=assess_status(sub,diagnostics); getattr(st,state.tone)(f"{state.label}: {state.message}")
            st.dataframe([{'Level':level.value,'Count':sub.counts[level]} for level in Severity],hide_index=True)
            if source.rejected_count:
                page=st.number_input('Issue page',min_value=1,max_value=max(1,math.ceil(stats['issue_count']/page_size)),value=1,key='issue_'+source.id)
                st.dataframe(list(view.iter_issues(source.id,size=page_size,offset=(page-1)*page_size)),hide_index=True)
            if sub.event_count:
                page=st.number_input('Event page',min_value=1,max_value=max(1,math.ceil(sub.event_count/page_size)),value=1,key='events_'+source.id+'_'+view.id)
                st.dataframe(view.page_events(page_size,(page-1)*page_size,source_id=source.id),hide_index=True)
    if view.event_count:
        import plotly.express as px
        distribution=[{'Level':level.value,'Count':count} for level,count in view.counts.items() if count]
        st.plotly_chart(px.pie(distribution,names='Level',values='Count',hole=.5,title='Validated severity distribution'),width="stretch")
        st.caption("Severity distribution over selected events: " + "; ".join(
            f"{row['Level']}: {row['Count']}" for row in distribution
        ))
        bars=[]
        source_counts=[]
        source_labels=_source_display_labels([source.source for source in ordered_sources])
        for source, source_label in zip(ordered_sources, source_labels):
            sub=view.store.view([source.id],view.filters)
            source_counts.append({'Source':source_label,'Errors':sub.error_count,'Warnings':sub.warning_count})
            bars.extend([{'File':source_label,'Source':source.source,'Count':sub.error_count,'Type':'Errors'},
                         {'File':source_label,'Source':source.source,'Count':sub.warning_count,'Type':'Warnings'}])
        with st.expander('Text summary — errors and warnings per source'):
            _render_bounded_summary_table(st,source_counts)
        file_count=len({item['File'] for item in bars})
        bar=px.bar(bars,x='Count',y='File',color='Type',barmode='group',orientation='h',hover_data={'Source':True},
                   title='Errors and warnings per file')
        bar.update_layout(height=max(320,65*file_count+130),margin=dict(l=12,r=16,t=55,b=35),legend_title_text='Event type')
        bar.update_xaxes(title_text='Event count',rangemode='tozero')
        bar.update_yaxes(title_text='',categoryorder='total ascending')
        st.plotly_chart(bar,width="stretch")
        timeline=[{**row,'Timestamp':datetime.fromisoformat(row['timestamp_utc']),
                   'File':next((label for source,label in zip(ordered_sources,source_labels) if source.source==row['source']),_source_label(row['source'])),
                   'Source':row['source']}
                  for row in view.page_events(page_size, errors_only=True)]
        if timeline:
            file_count=len({row['File'] for row in timeline})
            chart=px.scatter(timeline,x='timestamp_utc',y='File',color='File',hover_data={'Source':True,'message':True},
                             title='UTC error timeline (bounded selection preview)')
            chart.update_layout(height=max(320,65*file_count+130),margin=dict(l=12,r=16,t=55,b=45),showlegend=False)
            chart.update_xaxes(title_text='Timestamp (UTC)')
            chart.update_yaxes(title_text='')
            st.plotly_chart(chart,width="stretch")
            timeline_summary=_timeline_summary_rows(timeline)
            earliest=min(entry['Timestamp'] for entry in timeline)
            latest=max(entry['Timestamp'] for entry in timeline)
            st.caption(f"Error timeline preview: {_count_label(len(timeline),'error')} shown (limit {page_size}). "
                       f"{_count_label(view.error_count,'error')} total selected. "
                       f"Shown range: {earliest.isoformat()} to {latest.isoformat()} (UTC).")
            with st.expander('Text summary — error timeline (UTC)'):
                _render_bounded_summary_table(st,timeline_summary)
        else:
            st.info("No ERROR or CRITICAL events are selected, so the error timeline has no points.")
    st.subheader('Recurring error groups')
    st.caption('SQL aggregates cover all selected errors; grouping describes observations, not a proven root cause.')
    if view.group_count:
        page=st.number_input('Group page',min_value=1,max_value=max(1,math.ceil(view.group_count/page_size)),value=1,key='group_page_'+view.id)
        groups=view.page_groups(page_size,(page-1)*page_size)
        st.dataframe([{key:value for key,value in group.items() if key!='group_key'} for group in groups],hide_index=True)
        groups_by_key = {group['group_key']: group for group in groups}
        group_labels = {key: f"{group['count']} {group['level']} — {group['group_id'][:12]}"
                        for key, group in groups_by_key.items()}
        selected_group = _select_available(st, 'Inspect group', group_labels, key='chosen_'+view.id+str(page))
        group = groups_by_key[selected_group]
        with st.expander('Original group evidence'):
            st.code(group['signature'],language=None)
            st.dataframe(view.examples(group['group_key']),hide_index=True)
            member_page=st.number_input('Group member page',min_value=1,max_value=max(1,math.ceil(group['count']/page_size)),value=1,key='members_'+view.id+group['group_id'])
            st.dataframe(view.page_events(page_size,(member_page-1)*page_size,group_key=group['group_key']),hide_index=True)
    else: st.info('No error-level events in the current selection.')
    from itertools import islice
    st.subheader('Evidence-based diagnostics')
    findings=summary(view,diagnostics)
    st.write(f"Occupied UTC buckets: {findings['occupied_buckets']}; rule alerts: {findings['alert_count']}")
    st.caption(findings['denominator_definition'])
    st.caption(findings['caveats'])
    options = findings.get('options') or {}
    readable_diagnostics = [
        {"Diagnostic": "Bucket duration (seconds)", "Value": str(options.get("bucket_seconds", "Not available"))},
        {"Diagnostic": "Minimum errors per bucket", "Value": str(options.get("min_errors", "Not available"))},
        {"Diagnostic": "Error-rate threshold", "Value": str(options.get("error_rate", "Not available"))},
        {"Diagnostic": "Top recurring signatures", "Value": str(options.get("top_signatures", "Not available"))},
        {"Diagnostic": "Bucket origin (UTC)", "Value": str(findings.get("bucket_origin_utc") or "Not available")},
        {"Diagnostic": "Bucket boundary behavior", "Value": str(findings.get("boundaries") or "Not available")},
        {"Diagnostic": "Alert condition", "Value": str(findings.get("comparison") or "Not available")},
    ]
    st.table(readable_diagnostics)
    with st.expander('Advanced diagnostic details'):
        st.json(findings, expanded=False)
    if findings['occupied_buckets']:
        diagnostic_page=st.number_input('Diagnostic bucket page',min_value=1,max_value=max(1,math.ceil(findings['occupied_buckets']/page_size)),value=1,key='buckets_'+view.id+diagnostics.cache_key)
        st.dataframe(list(islice(iter_buckets(view,diagnostics),(diagnostic_page-1)*page_size,diagnostic_page*page_size)),hide_index=True)
    if findings['alert_count']:
        alert_page=st.number_input('Diagnostic alert page',min_value=1,max_value=max(1,math.ceil(findings['alert_count']/page_size)),value=1,key='alerts_'+view.id+diagnostics.cache_key)
        st.write('Observed threshold alerts, labeled hypotheses, and suggested next steps')
        st.dataframe(list(islice(iter_alerts(view,diagnostics),(alert_page-1)*page_size,alert_page*page_size)),hide_index=True)
    else:
        st.info('No configured diagnostic thresholds were met in the selected evidence. This does not establish system health.')
    if findings['ranked_recurring_signatures']:
        st.write('Ranked recurring signatures: counts, first/last UTC observations, and representative event IDs')
        st.dataframe(findings['ranked_recurring_signatures'],hide_index=True)
    st.caption('Event IDs refer to this combined selection; inspect the source and group evidence above or the complete exports. Hypotheses require independent verification.')
    st.subheader('Download selected investigation')
    export_key=view.id+diagnostics.cache_key
    folder=str(view.cache_number) if diagnostics==DEFAULT_DIAGNOSTICS else str(view.cache_number)+'-'+diagnostics.cache_key
    export_dir=view.store.path.parent/'exports'/folder
    ready=st.session_state.get('exports_'+export_key,False)
    if not ready and (view.event_count<=limits.preview_size or st.button('Prepare full streamed exports',key='prepare_'+view.id)):
        try:
            for format,suffix in [('text','txt'),('csv','csv'),('json','json')]: write_stored_export(view,export_dir/('investigation.'+suffix),format,diagnostics=diagnostics)
            st.session_state['exports_'+export_key]=True; ready=True
        except (OSError,ValueError,sqlite3.Error) as error: st.error(f'Export failed: {error}')
    if ready:
        for label,name,mime in [('Download TEXT','investigation.txt','text/plain'),('Download CSV','investigation.csv','text/csv'),('Download JSON','investigation.json','application/json'),('Download CSV metadata','investigation.csv.metadata.json','application/json')]:
            path=export_dir/name
            if path.stat().st_size>limits.max_download_bytes:
                st.info(f'{name} exceeds the browser download limit; the full export is saved at {path}'); continue
            with path.open('rb') as stream: data=stream.read(limits.max_download_bytes+1)
            if len(data)>limits.max_download_bytes: st.error('Download limit exceeded'); continue
            st.download_button(label,data,file_name=name,mime=mime,key='stored_'+name)
    rows=view.page_events(page_size)
    for title,levels in [('Error details',('ERROR','CRITICAL')),('Warning details',('WARNING',))]:
        st.subheader(title)
        matching=[row for row in rows if row['level'] in levels]
        if matching: st.dataframe(matching,hide_index=True)
        else: st.info('No matching records in this preview page; use paginated source/group evidence for the full selection.')


def main() -> None:
    import streamlit as st
    st.set_page_config(page_title="LogLens", page_icon=":bar_chart:", layout="wide", initial_sidebar_state="auto")
    st.title("LogLens")
    st.write("Log & FIX Investigation Dashboard")
    st.sidebar.title("Controls")
    st.sidebar.caption("On narrow screens, collapse Controls with the chevron to restore the full-width analysis view.")
    mode = st.sidebar.radio("Analysis mode", ["General Log Analysis", "FIX Investigation"], key="analysis_mode")
    if mode == "FIX Investigation":
        _main_fix(st)
        return
    format_name = st.sidebar.selectbox("Input format", ["text", "jsonl"])
    naive_policy = st.sidebar.selectbox("Timestamps without a timezone", ["utc", "reject"], format_func=lambda value: {"utc": "Assume UTC", "reject": "Reject"}[value])
    tracebacks = st.sidebar.checkbox("Assemble supported Python tracebacks (text)", value=True)
    max_lines = st.sidebar.number_input("Maximum lines per event", min_value=1, value=200, step=1)
    max_chars = st.sidebar.number_input("Maximum characters per event", min_value=1, value=65536, step=1)
    options = ScanOptions(format_name, naive_policy, tracebacks, int(max_lines), int(max_chars))
    st.sidebar.caption("All timestamps are normalized to UTC. Format selection applies to every input; no autodetection.")
    st.sidebar.subheader("Investigation filters")
    start_text = st.sidebar.text_input("Start time (inclusive, Z or offset)")
    end_text = st.sidebar.text_input("End time (inclusive, Z or offset)")
    levels = st.sidebar.multiselect("Selected severities", [level.value for level in Severity], default=[level.value for level in Severity])
    contains = st.sidebar.text_input("Message contains (literal text)")
    case_sensitive = st.sidebar.checkbox("Case-sensitive message matching", value=False)
    try:
        filters = FilterSpec(parse_filter_time(start_text), parse_filter_time(end_text), frozenset(levels), contains, case_sensitive)
    except ValueError as error:
        st.error(f"Invalid filters: {error}")
        st.stop()
    st.sidebar.subheader('Diagnostic rules')
    bucket_seconds=st.sidebar.number_input('UTC bucket seconds',min_value=1,max_value=86400,value=300,step=1)
    min_errors=st.sidebar.number_input('Minimum bucket errors',min_value=1,max_value=2147483647,value=5,step=1)
    error_rate=st.sidebar.text_input('Error rate threshold (fraction 0..1)',value='0.5')
    top_signatures=st.sidebar.number_input('Top recurring signatures',min_value=1,max_value=100,value=10,step=1)
    try:
        diagnostics=DiagnosticOptions(int(bucket_seconds),int(min_errors),error_rate,int(top_signatures))
    except ValueError as error:
        st.error(f'Invalid diagnostic rules: {error}')
        st.stop()
    uploaded_file = st.sidebar.file_uploader("Choose a log or JSON Lines file", type=["log", "txt", "jsonl", "ndjson"])
    st.sidebar.write("Default files: app.log, server.log, database.log")
    refresh=st.sidebar.button('Refresh sources')
    if '_store_dir' not in st.session_state:
        st.session_state['_store_dir']=str(BASE_DIR/'.runtime-tmp'/('dashboard-'+uuid.uuid4().hex))
    try:
        store=Store(Path(st.session_state['_store_dir'])/'investigations.db')
        if uploaded_file is not None:
            inputs=[SourceInput.upload(uploaded_file,uploaded_file.name)]
            token=(getattr(uploaded_file,'file_id',id(uploaded_file)),getattr(uploaded_file,'size',None))
        else:
            inputs=[SourceInput.file(path) for path in DEFAULT_LOG_FILES]
            token=tuple((str(path),path.stat().st_size,path.stat().st_mtime_ns) for path in DEFAULT_LOG_FILES)
        identities=tuple(source.identity for source in inputs)
        key=(identities,token,json.dumps(asdict(options),sort_keys=True))
        previous=st.session_state.get('_import_key')
        if refresh or previous!=key:
            run_id=st.session_state.get('_run_id') if previous and previous[0]==identities else None
            imported=store.import_sources(inputs,options,run_id=run_id)
            st.session_state['_run_id']=imported.run_id
            st.session_state['_source_ids']=imported.source_ids
            st.session_state['_import_key']=key
        view=store.view(st.session_state['_source_ids'],filters)
        render_stored(st,view,diagnostics)
    except (ImportFailure,OSError,ValueError,sqlite3.Error) as error:
        st.error(f'Failed: {type(error).__name__}: {error}. Previous completed investigations are preserved. Retry with Refresh sources.')


def _fix_page_offset(st, label, total, size, *, key):
    pages = max(1, (total + size - 1) // size)
    if pages == 1:
        st.session_state.pop(key, None)
        return 0
    if st.session_state.get(key, 1) > pages:
        st.session_state[key] = pages
    page = st.number_input(label, min_value=1, max_value=pages, value=1, step=1, key=key)
    offset = (page - 1) * size
    st.caption(f"Showing {offset + 1:,}–{min(offset + size, total):,} of {total:,}.")
    return offset


def _fix_session_label(item):
    endpoints = (f"{item['endpoint_a']} ↔ {item['endpoint_b']}"
                 if item["identity_status"] == "identified_within_capture" else "Unassigned / partial evidence")
    return f"{endpoints} · {_count_label(item['message_count'], 'message')} · {_count_label(item['issue_count'], 'issue')}"


def _fix_direction_labels(session):
    return {(): "All directions", **dict(zip(session["direction_pairs"], session["directions"], strict=True))}


def _fix_finding_choice(st, store, source_id, session_key, *, page_label, key):
    size = store.limits.max_page_size
    total = store.count_fix_finding_types(source_id, session_key=session_key)
    offset = _fix_page_offset(st, page_label, total, size, key=f"{key}_page")
    kinds = store.page_fix_finding_types(source_id, session_key=session_key, size=size, offset=offset)
    labels = {"": "All finding types", **{kind: _fix_finding_presentation(kind)[0] for kind in kinds}}
    return _select_available(st, "Finding type", labels, key=key) or None


def _main_fix(st) -> None:
    """Render bounded FIX investigation pages for one uploaded capture."""
    st.subheader("FIX 4.4 session investigation")
    st.caption("Offline capture analysis. Sequence findings describe observations in source line order; they do not establish message loss or transport state.")
    uploaded = st.file_uploader("Choose a FIX capture", type=["fix", "log", "txt"], key="fix_upload")
    if uploaded is None:
        _clear_fix_report_downloads(st)
        st.info("Upload a FIX capture to inspect its sessions and evidence.")
        return
    try:
        store = Store(BASE_DIR / ".runtime-tmp" / "fix-investigations.db")
        source_input = SourceInput.upload(uploaded, uploaded.name)
        token = (getattr(uploaded, "file_id", id(uploaded)), getattr(uploaded, "size", None))
        key = (source_input.identity, token)
        if st.session_state.get("_fix_import_key") != key:
            imported = store.import_fix_sources([source_input])
            st.session_state["_fix_source_id"] = imported.source_ids[0]
            st.session_state["_fix_import_key"] = key
        source_id = st.session_state["_fix_source_id"]
        summary = store.analyze_fix_source(source_id)
        source = store.fix_source(source_id)
        total_sessions = store.count_fix_sessions(source_id)
        total_findings = store.count_fix_findings(source_id)
        metrics = [
            ("FIX messages", source.stats["message_count"], "Parsed FIX messages in this capture."),
            ("Parse issues", source.stats["malformed_count"], "Malformed or incomplete capture lines."),
            ("Sessions / buckets", total_sessions, "Identified sessions and unassigned evidence buckets."),
            ("Findings", total_findings, "Sequence and session observations generated for this capture."),
        ]
        _render_metric_rows(st, metrics, columns=2)
        st.caption(f"Analysis rules {summary.rules_version}; source revision {source_id[:12]}")
        if not total_sessions:
            _clear_fix_report_downloads(st)
            st.info("No FIX messages or parse issues were found in this capture.")
            return
        size = min(100, store.limits.max_page_size)
        offset = _fix_page_offset(st, "Capture session page", total_sessions, size,
                                  key=f"fix_capture_session_page_{source_id}")
        sessions = store.page_fix_sessions(source_id, size=size, offset=offset, include_details=False)
        if not sessions:
            _clear_fix_report_downloads(st)
            st.info("No session buckets are available on this capture page.")
            return
        labels = {item["session_key"]: _fix_session_label(item) for item in sessions}
        session_key = _select_available(st, "Capture session", labels, key="fix_session_choice")
        selected = store.fix_session_summary(source_id, session_key)
        session_filter = session_key
        if selected["identity_status"] != "partial":
            st.write("Observed directions", "; ".join(selected["directions"]) or "None")
        else:
            st.caption("Partial messages and parse issues remain in the unassigned evidence bucket; they are not attributed to a complete session identity.")
        finding_counts = selected.get("finding_counts") or {}
        if finding_counts:
            finding_summary = []
            for finding_type, finding_count in sorted(finding_counts.items()):
                stored_explanation = None
                if finding_type not in _FIX_FINDING_PRESENTATION:
                    sample = store.page_fix_findings(source_id, size=1, session_key=session_key,
                                                     finding_type=finding_type)
                    stored_explanation = sample[0].get("explanation") if sample else None
                label, explanation = _fix_finding_presentation(finding_type, stored_explanation)
                finding_summary.append({"Finding": label, "Count": finding_count, "Explanation": explanation})
            st.subheader("Finding summary")
            st.table(finding_summary)
        else:
            st.subheader("Finding summary")
            st.info("No findings were recorded for this capture session.")
        with st.expander("Advanced diagnostic details — finding codes and counts"):
            st.json({"finding_counts": finding_counts}, expanded=False)
        message_tab, finding_tab = st.tabs(["Message explorer", "Findings and evidence"])
        with message_tab:
            size = store.limits.max_page_size
            total_types = store.count_fix_message_types(source_id, session_key=session_filter)
            offset = _fix_page_offset(st, "Message type page", total_types, size, key="fix_msg_type_page")
            types = store.page_fix_message_types(source_id, session_key=session_filter, size=size, offset=offset)
            type_labels = {"": "All message types"}
            type_labels.update({row["msg_type"]: _fix_message_type_label(row["msg_type"], row["msg_type_name"])
                                for row in types})
            chosen_type = _select_available(st, "Message type", type_labels, key="fix_msg_type") or None
            direction_labels = _fix_direction_labels(selected)
            selected_direction = _select_available(st, "Direction", direction_labels, key="fix_direction")
            direction_sender, direction_target = selected_direction or (None, None)
            total_messages = store.count_fix_messages(source_id, session_key=session_filter,
                direction_sender=direction_sender, direction_target=direction_target, msg_type=chosen_type)
            st.caption(_count_label(total_messages, "matching message"))
            page_size = min(50, store.limits.max_page_size)
            page = st.number_input("Message page", min_value=1, max_value=max(1, (total_messages + page_size - 1) // page_size), value=1, key="fix_message_page")
            messages = store.page_fix_messages([source_id], size=page_size, offset=(page - 1) * page_size,
                session_key=session_filter, direction_sender=direction_sender, direction_target=direction_target, msg_type=chosen_type)
            message_table = []
            for row in messages:
                direction = fix_direction(row["sender_comp_id"], row["target_comp_id"])
                message_table.append({"Line": row["line_number"], "Type": _fix_message_type_label(row["msg_type"], row["msg_type_name"]),
                                      "Seq": row["msg_seq_num"], "Direction": format_fix_direction(direction) if direction else "Unassigned",
                                      "Status": row["parse_status"]})
            st.dataframe(message_table, hide_index=True)
            if messages:
                messages_by_id = {row["id"]: row for row in messages}
                message_labels = {}
                for message_id, row in messages_by_id.items():
                    msg_type_label = _fix_message_type_label(row["msg_type"], row["msg_type_name"])
                    sequence = row["msg_seq_num"] if row["msg_seq_num"] is not None else "unavailable"
                    message_labels[message_id] = f"Line {row['line_number']} · {msg_type_label} · MsgSeqNum {sequence}"
                selected_message = _select_available(st, "Inspect message", message_labels, key="fix_message_choice")
                message = messages_by_id[selected_message]
                st.caption(f"Message ID {message['id']} · source line {message['line_number']}")
                st.code(message["raw_message"], language=None)
                st.write("Ordered tags")
                st.dataframe([{"Tag": tag, "Value": value} for tag, value in message["tags"]], hide_index=True)
                related = store.findings_for_fix_message(source_id, message["id"], size=100)
                if related:
                    st.write("Message findings")
                    st.dataframe([{"Finding": _fix_finding_presentation(row["finding_type"], row["explanation"])[0], "Expected": row["expected_sequence"],
                                   "Observed": row["observed_sequence"], "Explanation": row["explanation"]} for row in related], hide_index=True)
                    with st.expander("Advanced diagnostic details — message findings"):
                        st.json({"related_findings": [
                            {key: value for key, value in dict(row).items() if key != "raw_message"}
                            for row in related
                        ]}, expanded=False)
            else:
                st.session_state.pop("fix_message_choice", None)
                st.info("No FIX messages match the current session and filters.")
        with finding_tab:
            chosen_finding = _fix_finding_choice(st, store, source_id, session_key,
                                                 page_label="Finding type page", key="fix_finding_type")
            count = store.count_fix_findings(source_id, session_key=session_key, finding_type=chosen_finding)
            st.caption(_count_label(count, "matching finding"))
            page_size = min(50, store.limits.max_page_size)
            page = st.number_input("Finding page", min_value=1, max_value=max(1, (count + page_size - 1) // page_size), value=1, key="fix_findings_page")
            findings = store.page_fix_findings(source_id, size=page_size, offset=(page - 1) * page_size,
                                               session_key=session_key, finding_type=chosen_finding)
            st.dataframe([{"Line": row["line_number"], "Finding": _fix_finding_presentation(row["finding_type"], row["explanation"])[0], "Certainty": row["certainty"],
                           "Expected": row["expected_sequence"], "Observed": row["observed_sequence"],
                           "Explanation": row["explanation"]} for row in findings], hide_index=True)
            if findings:
                st.subheader("Selected finding evidence")
                finding_label, finding_explanation = _fix_finding_presentation(findings[0]["finding_type"], findings[0]["explanation"])
                st.write(f"**{finding_label}**")
                st.caption(finding_explanation)
                st.write(findings[0]["explanation"])
                with st.expander("Advanced diagnostic details — selected finding"):
                    st.json({key: value for key, value in dict(findings[0]).items() if key != "raw_message"}, expanded=False)
                if findings[0].get("raw_message") is not None:
                    st.code(findings[0]["raw_message"], language=None)
            else:
                st.info("No findings match this session and filter.")
        _render_fix_report_downloads(st, store, source_id)
    except (ImportFailure, OSError, ValueError, sqlite3.Error) as error:
        _clear_fix_report_downloads(st)
        st.error(f"FIX investigation failed: {type(error).__name__}: {error}")


def _safe_download_part(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", str(value)).strip("._-")
    return (cleaned[:24] or "selection")


def _fix_download_name(report_type: str, source_id: str, session_key: str, format_name: str) -> str:
    return f"{report_type}_{_safe_download_part(source_id)}_{_safe_download_part(session_key)}.{format_name}"


def _report_record_counts(report, report_kind: str) -> tuple[str, int, int, str | None]:
    if report_kind == "session":
        count = report.message_statistics.total_messages
        return "Messages summarized", count, count, None
    if report_kind == "sequence":
        count = report.statistics.total_sequence_findings
        return "Sequence observations", count, count, report.empty_state_message
    if report_kind == "findings":
        return "Findings", report.total_matching_findings, report.exported_finding_count, report.empty_state_message
    return "Messages", report.total_matching_messages, report.exported_message_count, report.empty_state_message


def _render_fix_download_result(st, *, store: Store, report_kind: str, report_label: str, format_name: str,
                                source_id: str, session_key: str, request_key: tuple,
                                generate_clicked: bool, builder, max_download_bytes: int) -> None:
    cache_key = f"_fix_report_download_{report_kind}"
    cache = st.session_state.get(cache_key)
    if cache and (generate_clicked or cache["request_key"] != request_key
                  or not cache.get("generation") or len(cache["data"]) > max_download_bytes):
        st.session_state.pop(cache_key, None)
        cache = None
    if not (generate_clicked or cache):
        return

    try:
        reader = store.read_only()
        if generate_clicked:
            with reader.read_snapshot():
                generation = reader.current_fix_generation(source_id)
                if generation is None:
                    raise ValueError("The source needs completed analysis under the current FIX investigation rules.")
                report = builder(reader)
            rendered = render_fix_report(report, format_name)
            data = rendered.encode("utf-8") if isinstance(rendered, str) else bytes(rendered)
            if len(data) > max_download_bytes:
                st.error(f"Could not generate {report_label.lower()} download. The report is {len(data):,} bytes "
                         f"and exceeds the {max_download_bytes:,}-byte download limit. "
                         "Choose a smaller format or selection and generate again.")
                return
            count_label, total, included, empty_message = _report_record_counts(report, report_kind)
            report_type = report.metadata.report_type
            cache = {
                "request_key": request_key,
                "generation": generation,
                "data": data,
                "file_name": _fix_download_name(report_type, source_id, session_key, format_name),
                "mime": {"json": "application/json", "csv": "text/csv", "txt": "text/plain"}[format_name],
                "report_label": report_label,
                "format": format_name,
                "count_label": count_label,
                "total": total,
                "included": included,
                "empty_message": empty_message,
            }
        # Use a fresh read after construction and serialization, outside the pinned snapshot.
        if reader.current_fix_generation(source_id) != cache["generation"]:
            st.session_state.pop(cache_key, None)
            st.info("FIX analysis changed or became unavailable. Generate the report again when analysis is current.")
            return
        if generate_clicked:
            st.session_state[cache_key] = cache
    except (ValueError, OSError, TypeError, sqlite3.Error) as error:
        st.session_state.pop(cache_key, None)
        user_error = str(error).replace(
            "Phase 2 session analysis", "FIX analysis under the current investigation rules"
        )
        st.error(f"Could not prepare {report_label.lower()} download: {type(error).__name__}: {user_error}")
        return

    st.success(f"{cache['report_label']} is ready to download as {cache['format'].upper()}.")
    st.caption(f"Total matching: {cache['total']} · Included in report: {cache['included']} · {cache['count_label']}")
    if cache["empty_message"]:
        st.info(cache["empty_message"])
    st.download_button(
        f"Download {cache['report_label']} ({cache['format'].upper()})",
        data=cache["data"], file_name=cache["file_name"], mime=cache["mime"],
        key=f"fix_report_download_button_{report_kind}_{cache['format']}", on_click="ignore",
    )


def _clear_fix_report_downloads(st):
    for kind in ("session", "sequence", "findings", "messages"):
        st.session_state.pop(f"_fix_report_download_{kind}", None)


def _render_fix_report_downloads(st, store: Store, current_source_id: str) -> None:
    st.subheader("FIX report downloads")
    st.caption("Reports use the selected source revision and session. Data is generated only when you press Generate; downloads use the shared FIX report renderers and are sent through your browser.")
    source_size = store.limits.max_page_size
    source_total = store.count_fix_sources(current_only=True)
    source_offset = _fix_page_offset(st, "Report source page", source_total, source_size,
                                     key="fix_report_source_page")
    sources = store.page_fix_sources(size=source_size, offset=source_offset, current_only=True)
    if not sources:
        _clear_fix_report_downloads(st)
        st.info("No source revisions have a completed current FIX investigation to export.")
        return
    source_labels = {item["id"]: f"Revision {item['id']} · {_compact_filename(item['source'])}" for item in sources}
    selected_source_id = _select_available(st, "Report source revision", source_labels,
                                           key="fix_report_source_revision", preferred=current_source_id)
    st.caption(f"Selected source revision: {selected_source_id[:12]}")
    session_total = store.count_fix_sessions(selected_source_id)
    session_page_size = min(100, store.limits.max_page_size)
    session_offset = _fix_page_offset(st, "Report session page", session_total, session_page_size,
                                      key=f"fix_report_session_page_{selected_source_id}")
    sessions = store.page_fix_sessions(selected_source_id, size=session_page_size,
                                       offset=session_offset, include_details=False)
    if not sessions:
        _clear_fix_report_downloads(st)
        st.info("No session buckets are available for this source revision.")
        return
    session_labels = {item["session_key"]: _fix_session_label(item) for item in sessions}
    report_session_key = _select_available(st, "Report session", session_labels,
                                          key=f"fix_report_session_choice_{selected_source_id}")
    selected_session = store.fix_session_summary(selected_source_id, report_session_key)
    direction_labels = _fix_direction_labels(selected_session)
    max_download_bytes = store.limits.max_download_bytes

    st.caption(f"Selected session: {report_session_key[:16]} · source revision {selected_source_id[:12]}")
    st.caption("Only captures successfully analyzed with the current investigation rules are listed. Generating a report does not analyze additional captures.")

    tabs = st.tabs(["Session summary", "Sequence investigation", "Findings export", "Message export"])
    with tabs[0]:
        format_name = st.selectbox("Session summary format", ["json", "csv", "txt"], key="fix_report_session_format")
        st.caption("Selection: one complete source revision and one session bucket; all session summary sections are included.")
        clicked = st.button("Generate session summary", key="fix_report_session_generate")
        request = (selected_source_id, report_session_key, format_name)
        _render_fix_download_result(st, store=store, report_kind="session", report_label="Session summary", format_name=format_name,
            source_id=selected_source_id, session_key=report_session_key, request_key=request,
            generate_clicked=clicked, max_download_bytes=max_download_bytes,
            builder=lambda reader: build_fix_session_report(reader, selected_source_id, report_session_key))

    with tabs[1]:
        direction = _select_available(st, "Sequence direction", direction_labels, key="fix_report_sequence_direction")
        sequence_type_options = ["All sequence finding types", *sorted(SEQUENCE_FINDING_TYPES)]
        finding_type = st.selectbox("Sequence finding type", sequence_type_options, key="fix_report_sequence_type")
        format_name = st.selectbox("Sequence report format", ["json", "csv", "txt"], key="fix_report_sequence_format")
        sender, target = direction or (None, None)
        sequence_type = None if finding_type == "All sequence finding types" else finding_type
        st.caption(f"Active filters: direction={direction_labels[direction]}; finding type={sequence_type or 'all'}")
        clicked = st.button("Generate sequence report", key="fix_report_sequence_generate")
        request = (selected_source_id, report_session_key, sender, target, sequence_type, format_name)
        _render_fix_download_result(st, store=store, report_kind="sequence", report_label="Sequence investigation", format_name=format_name,
            source_id=selected_source_id, session_key=report_session_key, request_key=request,
            generate_clicked=clicked, max_download_bytes=max_download_bytes,
            builder=lambda reader: build_fix_sequence_report(reader, selected_source_id, report_session_key,
                sender_comp_id=sender, target_comp_id=target, finding_type=sequence_type))

    with tabs[2]:
        direction = _select_available(st, "Findings direction", direction_labels, key="fix_report_findings_direction")
        chosen_type = _fix_finding_choice(st, store, selected_source_id, report_session_key,
                                         page_label="Findings export type page", key="fix_report_findings_type")
        limit = int(st.number_input("Findings export limit", min_value=1, max_value=store.limits.max_page_size,
                                    value=min(100, store.limits.max_page_size), step=1, key="fix_report_findings_limit"))
        offset = int(st.number_input("Findings export offset", min_value=0, max_value=2**31 - 1,
                                     value=0, step=1, key="fix_report_findings_offset"))
        format_name = st.selectbox("Findings report format", ["json", "csv", "txt"], key="fix_report_findings_format")
        sender, target = direction or (None, None)
        st.caption(f"Active filters: direction={direction_labels[direction]}; finding type={chosen_type or 'all'}; limit={limit}; offset={offset}")
        clicked = st.button("Generate findings report", key="fix_report_findings_generate")
        request = (selected_source_id, report_session_key, sender, target, chosen_type, limit, offset, format_name)
        _render_fix_download_result(st, store=store, report_kind="findings", report_label="Findings export", format_name=format_name,
            source_id=selected_source_id, session_key=report_session_key, request_key=request,
            generate_clicked=clicked, max_download_bytes=max_download_bytes,
            builder=lambda reader: build_fix_findings_export_report(reader, selected_source_id, report_session_key,
                sender_comp_id=sender, target_comp_id=target, finding_type=chosen_type, limit=limit, offset=offset))

    with tabs[3]:
        direction = _select_available(st, "Message export direction", direction_labels, key="fix_report_messages_direction")
        selection_mode = st.radio("Message selection", ["Bounded session page", "Explicit message IDs"],
                                  horizontal=True, key="fix_report_messages_selection_mode")
        limit = int(st.number_input("Message export limit", min_value=1, max_value=store.limits.max_page_size,
                                    value=min(100, store.limits.max_page_size), step=1, key="fix_report_messages_limit"))
        if selection_mode == "Bounded session page":
            offset = int(st.number_input("Message export offset", min_value=0, max_value=2**31 - 1,
                                         value=0, step=1, key="fix_report_messages_offset"))
            ids_text = ""
        else:
            ids_text = st.text_input("Explicit message IDs (comma-separated; every ID must match scope)",
                                     key="fix_report_messages_ids")
            offset = 0
        format_name = st.selectbox("Message report format", ["json", "csv", "txt"], key="fix_report_messages_format")
        sender, target = direction or (None, None)
        st.caption(f"Active filters: direction={direction_labels[direction]}; selection={selection_mode}; limit={limit}; offset={offset if selection_mode == 'Bounded session page' else 'not used'}")
        clicked = st.button("Generate message report", key="fix_report_messages_generate")
        request = (selected_source_id, report_session_key, sender, target, selection_mode, ids_text, limit, offset, format_name)

        def build_messages(reader):
            message_ids = None
            if selection_mode == "Explicit message IDs":
                if not ids_text.strip():
                    raise ValueError("Enter at least one positive message ID.")
                parts = [part.strip() for part in ids_text.split(",", limit)]
                if len(parts) > limit:
                    raise ValueError(f"Enter at most {limit} message IDs or increase the export limit.")
                if not all(re.fullmatch(r"[0-9]{1,19}", part) for part in parts):
                    raise ValueError("Enter comma-separated positive integer message IDs.")
                message_ids = [int(part) for part in parts]
            return build_fix_messages_export_report(reader, selected_source_id, report_session_key,
                sender_comp_id=sender, target_comp_id=target, message_ids=message_ids, limit=limit, offset=offset)

        _render_fix_download_result(st, store=store, report_kind="messages", report_label="Message export", format_name=format_name,
            source_id=selected_source_id, session_key=report_session_key, request_key=request,
            generate_clicked=clicked, max_download_bytes=max_download_bytes, builder=build_messages)


if __name__ == "__main__":
    main()
