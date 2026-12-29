"""FIX-specific commands backed by the existing revision store and analyzer."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .fix_investigation import session_identity
from .limits import DEFAULT_LIMITS, ResourceLimits
from .parsers.fix44 import fix_direction, format_fix_direction
from .runtime import output_directory
from .storage import Store


FIX_DB_NAME = output_directory() / ".runtime-tmp" / "fix-investigations.db"


# C0, DEL, C1, bidi controls, and Unicode line/paragraph separators.
_TERMINAL_CONTROLS = (
    *range(0x20), *range(0x7F, 0xA0), 0x061C, 0x200E, 0x200F,
    *range(0x2028, 0x202F), *range(0x2066, 0x2070),
)
_TERMINAL_ESCAPES = {code: ascii(chr(code))[1:-1] for code in _TERMINAL_CONTROLS}
_TERMINAL_ESCAPES[ord("\\")] = r"\\"


class _TerminalOutputError(Exception):
    def __init__(self, stream, cause):
        super().__init__(str(cause))
        self.stream = stream


def _write_terminal(value: str, stream) -> None:
    """Write formatted text using the destination's encoding."""
    encoding = getattr(stream, "encoding", None) or "utf-8"
    try:
        encoded = value.encode(encoding, errors="backslashreplace")
    except LookupError:
        encoding = "utf-8"
        encoded = value.encode(encoding, errors="backslashreplace")
    try:
        stream.write(encoded.decode(encoding))
    except (OSError, ValueError) as error:
        raise _TerminalOutputError(stream, error) from error


def _terminal_print(value: str, *, stream=None) -> None:
    """Render untrusted text as one line and distinguish literal backslashes."""
    _write_terminal(value.translate(_TERMINAL_ESCAPES) + "\n",
                    sys.stdout if stream is None else stream)


def _terminal_json(prefix: str, value) -> None:
    # ASCII JSON already distinguishes literal backslashes from escaped values.
    _write_terminal(prefix.translate(_TERMINAL_ESCAPES)
                    + json.dumps(value, ensure_ascii=True, sort_keys=True) + "\n", sys.stdout)


class _FixArgumentParser(argparse.ArgumentParser):
    def print_usage(self, file=None):
        _write_terminal(self.format_usage(), sys.stdout if file is None else file)

    def print_help(self, file=None):
        _write_terminal(self.format_help(), sys.stdout if file is None else file)

    def error(self, message):
        self.print_usage(sys.stderr)
        _terminal_print(f"{self.prog}: error: {message}", stream=sys.stderr)
        self.exit(2)


def _parser(limits: ResourceLimits) -> argparse.ArgumentParser:
    parser = _FixArgumentParser(
        prog="log-analyzer fix",
        description="LogLens inspects imported FIX 4.4 captures read-only. Upgrade and refresh explicitly write to a selected database.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    sources = commands.add_parser("sources", help="List imported FIX source revisions")
    _database_argument(sources)
    _page_arguments(sources, limits)

    sessions = commands.add_parser("sessions", help="List sessions for a FIX source revision")
    _database_argument(sessions)
    sessions.add_argument("--source", required=True, help="FIX source revision ID from 'fix sources'")
    _page_arguments(sessions, limits)

    investigate = commands.add_parser("investigate", help="Summarize one session and its stored findings")
    _database_argument(investigate)
    investigate.add_argument("--source", required=True, help="FIX source revision ID")
    investigate.add_argument("--session", required=True, help="Session key from 'fix sessions'")
    _limit_argument(investigate, limits, "Maximum findings to display")

    findings = commands.add_parser("findings", help="Inspect persisted findings with source-line evidence")
    _database_argument(findings)
    findings.add_argument("--source", required=True, help="FIX source revision ID")
    findings.add_argument("--session", help="Limit to a session key; omit to include all session buckets")
    findings.add_argument("--type", dest="finding_type", help="Exact finding type filter")
    _page_arguments(findings, limits)

    message = commands.add_parser("message", help="Inspect one stored FIX message and its original evidence")
    _database_argument(message)
    message.add_argument("--source", required=True, help="FIX source revision ID")
    message.add_argument("--message-id", required=True, type=int, help="Stored message ID")

    report = commands.add_parser("report", help="Build an in-memory FIX session summary report preview")
    report_commands = report.add_subparsers(dest="report_command", required=True)
    session_report = report_commands.add_parser("session", help="Summarize one stored session")
    _database_argument(session_report)
    session_report.add_argument("--source", required=True, help="FIX source revision ID")
    session_report.add_argument("--session", required=True, help="Session key from 'fix sessions'")
    _report_file_arguments(session_report)
    from .fix_reports import SEQUENCE_FINDING_TYPES
    sequence_report = report_commands.add_parser("sequence", help="Summarize sequence findings for one stored session")
    _database_argument(sequence_report)
    sequence_report.add_argument("--source", required=True, help="FIX source revision ID")
    sequence_report.add_argument("--session", required=True, help="Session key from 'fix sessions'")
    sequence_report.add_argument("--sender-comp-id", help="Include only this direction's sender")
    sequence_report.add_argument("--target-comp-id", help="Include only this direction's target")
    sequence_report.add_argument("--finding-type", choices=sorted(SEQUENCE_FINDING_TYPES),
                                 help="Include only this sequence finding type")
    _report_file_arguments(sequence_report)
    findings_export = report_commands.add_parser("findings", help="Build a bounded findings export data report")
    _database_argument(findings_export)
    findings_export.add_argument("--source", required=True, help="FIX source revision ID")
    findings_export.add_argument("--session", required=True, help="Session key from 'fix sessions'")
    findings_export.add_argument("--sender-comp-id", help="Exact direction sender filter; requires target filter")
    findings_export.add_argument("--target-comp-id", help="Exact direction target filter; requires sender filter")
    findings_export.add_argument("--finding-type", help="Exact stored finding type filter")
    _page_arguments(findings_export, limits)
    _report_file_arguments(findings_export)
    messages_export = report_commands.add_parser("messages", help="Build a bounded message export data report")
    _database_argument(messages_export)
    messages_export.add_argument("--source", required=True, help="FIX source revision ID")
    messages_export.add_argument("--session", required=True, help="Session key from 'fix sessions'")
    messages_export.add_argument("--sender-comp-id", help="Exact direction sender filter; requires target filter")
    messages_export.add_argument("--target-comp-id", help="Exact direction target filter; requires sender filter")
    messages_export.add_argument("--message-id", dest="message_ids", action="append", type=int,
                                 help="Explicit stored message ID; may be repeated")
    _page_arguments(messages_export, limits)
    _report_file_arguments(messages_export)

    upgrade = commands.add_parser("upgrade", help="Upgrade an existing database and recover missing structured FIX fields")
    _database_argument(upgrade, required=True)
    refresh = commands.add_parser("refresh", help="Refresh derived FIX analysis for one source revision")
    _database_argument(refresh, required=True)
    refresh.add_argument("--source", required=True, help="FIX source revision ID from 'fix sources'")
    return parser


def _database_argument(parser: argparse.ArgumentParser, *, required: bool = False) -> None:
    parser.add_argument("--database", type=Path, default=None if required else FIX_DB_NAME, required=required,
                        help="FIX investigation database (shared with the dashboard)")


def _limit_argument(parser: argparse.ArgumentParser, limits: ResourceLimits, description: str) -> None:
    parser.add_argument("--limit", type=int, default=limits.preview_size,
                        help=f"{description} (default: {limits.preview_size}; maximum: {limits.max_page_size})")


def _page_arguments(parser: argparse.ArgumentParser, limits: ResourceLimits) -> None:
    _limit_argument(parser, limits, "Maximum rows")
    parser.add_argument("--offset", type=int, default=0, help="Zero-based row offset")


def _report_file_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--format", choices=("json", "csv", "txt"),
                        help="Render to this file format; requires --output (otherwise show the terminal preview)")
    parser.add_argument("--output", type=Path, help="Explicit output path; existing files are never overwritten")


def _check_page(args, parser, limits: ResourceLimits):
    if not 1 <= args.limit <= limits.max_page_size:
        parser.error(f"--limit must be between 1 and {limits.max_page_size}")
    if getattr(args, "offset", 0) < 0:
        parser.error("--offset must be zero or greater")


def _show_source_rows(store: Store, args) -> int:
    rows = store.page_fix_sources(size=args.limit, offset=args.offset)
    if not rows:
        _terminal_print("No FIX source revisions found.")
        return 0
    _terminal_print("SOURCE_ID | SOURCE | RUN_ID | IMPORT_STATE | ACTIVE | MESSAGES | ISSUES")
    for row in rows:
        stats = row["stats"]
        _terminal_print(" | ".join((row["id"], row["source"], row["run_id"], stats.get("state", row["run_status"]),
                        "yes" if row["active"] else "no", str(stats.get("message_count", 0)),
                        str(stats.get("malformed_count", 0)))))
    return 0


def _show_sessions(store: Store, args) -> int:
    store.current_fix_investigation(args.source)
    rows = store.page_fix_sessions(args.source, size=args.limit, offset=args.offset)
    if not rows:
        _terminal_print("No FIX sessions or partial-identity buckets found for this source.")
        return 0
    _terminal_print("SESSION_KEY | IDENTITY | BEGIN | ENDPOINTS | DIRECTIONS | MESSAGES | ISSUES | FINDINGS")
    for row in rows:
        endpoints = " ↔ ".join(value for value in (row["endpoint_a"], row["endpoint_b"]) if value) or "unassigned"
        directions = "; ".join(row["directions"]) or "unavailable"
        prefix = " | ".join((row["session_key"], row["identity_status"], row["begin_string"] or "-",
                             endpoints, directions, str(row["message_count"]), str(row["issue_count"])))
        _terminal_json(prefix + " | ", row["finding_counts"])
    return 0


def _show_investigation(store: Store, args) -> int:
    analysis = store.current_fix_investigation(args.source)
    session = store.fix_session_summary(args.source, args.session)
    if session is None:
        _terminal_print("Error: session key was not found for this source revision.")
        return 2
    _terminal_print(f"Source revision: {args.source}")
    _terminal_print(f"Session: {session['session_key']} ({session['identity_status']})")
    _terminal_print(f"BeginString: {session['begin_string'] or '-'}")
    _terminal_print(f"Endpoints: {session['endpoint_a'] or '-'} ↔ {session['endpoint_b'] or '-'}")
    _terminal_print(f"Directions: {'; '.join(session['directions']) or 'unavailable'}")
    _terminal_print(f"Messages: {session['message_count']}; parser issues: {session['issue_count']}")
    first = store.fix_message(args.source, session["first_message_id"]) if session["first_message_id"] else None
    last = store.fix_message(args.source, session["last_message_id"]) if session["last_message_id"] else None
    _terminal_print(f"First observed message: {first['id']} at line {first['line_number']}" if first else "First observed message: unavailable")
    _terminal_print(f"Last observed message: {last['id']} at line {last['line_number']}" if last else "Last observed message: unavailable")
    _terminal_print(f"Analysis: {analysis['rules_version']}, {analysis['status']}; findings: {analysis['finding_count']}")
    _terminal_json("Finding counts: ", session["finding_counts"])
    findings = store.page_fix_findings(args.source, size=args.limit, session_key=args.session)
    if not findings:
        _terminal_print("No findings recorded for this session.")
        return 0
    _terminal_print("FINDING_ID | TYPE | LINE | DIRECTION | EXPECTED | OBSERVED | EXPLANATION")
    for row in findings:
        pair = fix_direction(row["direction_sender"], row["direction_target"])
        direction = format_fix_direction(pair) if pair else "unassigned"
        _terminal_print(" | ".join((str(row["id"]), row["finding_type"], str(row["line_number"]), direction,
                                    str(row["expected_sequence"] or "-"), str(row["observed_sequence"] or "-"),
                                    row["explanation"])))
    count = store.count_fix_findings(args.source, session_key=args.session)
    if count > len(findings):
        _terminal_print(f"Finding preview limited to {len(findings)} of {count}; use 'fix findings' with --offset to page.")
    return 0


def _show_findings(store: Store, args) -> int:
    store.current_fix_investigation(args.source)
    rows = store.page_fix_findings(args.source, size=args.limit, offset=args.offset,
                                   session_key=args.session, finding_type=args.finding_type)
    count = store.count_fix_findings(args.source, session_key=args.session, finding_type=args.finding_type)
    if not rows:
        _terminal_print("No matching findings.")
        return 0
    _terminal_print("FINDING_ID | TYPE | CERTAINTY | SOURCE | REVISION | LINE | MESSAGE_ID | RELATED_ID | EXPECTED | OBSERVED | DIRECTION | EXPLANATION")
    for row in rows:
        pair = fix_direction(row["direction_sender"], row["direction_target"])
        direction = format_fix_direction(pair) if pair else "unassigned"
        _terminal_print(" | ".join((str(row["id"]), row["finding_type"], row["certainty"], row["source"], args.source,
                        str(row["line_number"]), str(row["message_id"] or "-"), str(row["related_message_id"] or "-"),
                        str(row["expected_sequence"] or "-"), str(row["observed_sequence"] or "-"), direction,
                        row["explanation"])))
    _terminal_print(f"Showing {len(rows)} of {count} matching findings (offset {args.offset}).")
    return 0


def _show_message(store: Store, args) -> int:
    row = store.fix_message(args.source, args.message_id)
    if row is None:
        _terminal_print("Error: message ID was not found in this source revision.")
        return 2
    _terminal_print(f"Message ID: {row['id']}")
    _terminal_print(f"Source: {row['source']} (revision {row['source_id']})")
    _terminal_print(f"Physical line: {row['line_number']}-{row['end_line']}")
    session_key, identity_status, _, _ = session_identity(args.source, row["begin_string"],
                                                           row["sender_comp_id"], row["target_comp_id"])
    _terminal_print(f"Session: {session_key} ({identity_status})")
    direction = fix_direction(row["sender_comp_id"], row["target_comp_id"])
    _terminal_print(f"Direction: {format_fix_direction(direction) if direction else 'unassigned'}")
    _terminal_print(f"Message type: {row['msg_type']} ({row['msg_type_name']})")
    _terminal_print(f"MsgSeqNum: {row['msg_seq_num'] if row['msg_seq_num'] is not None else '-'}")
    _terminal_print("Ordered tags (repeats and uninterpreted tags preserved):")
    for tag, value in row["tags"]:
        _terminal_print(f"  {tag}={value}")
    if row["warnings"]:
        _terminal_json("Parser warnings: ", row["warnings"])
    if store.current_fix_investigation(args.source, required=False):
        findings = store.findings_for_fix_message(args.source, row["id"], size=100)
        if findings:
            _terminal_print("Finding IDs: " + ", ".join(str(item["id"]) for item in findings))
    _terminal_print("Original raw message (authoritative evidence, terminal escapes shown):")
    _terminal_print(row["raw_message"])
    return 0


def _show_session_report(store: Store, args) -> int:
    from .fix_reports import build_fix_session_report
    report = build_fix_session_report(store, args.source, args.session)
    written = _write_report_if_requested(store, args, report)
    if written is not None:
        return written
    _terminal_print(f"Report: {report.metadata.report_type} schema {report.metadata.schema_version}")
    _terminal_print(f"Generated (UTC): {report.metadata.generated_at_utc}")
    _terminal_print(f"Source revision: {report.metadata.source_revision}; import run: {report.metadata.import_run_identifier}")
    _terminal_print(f"Session: {report.session.session_key} ({report.session.identification_status})")
    _terminal_print(f"Endpoints: {report.session.endpoint_a or '-'} ↔ {report.session.endpoint_b or '-'}")
    _terminal_print(f"Directions: {'; '.join(report.session.directions) or 'unavailable'}")
    stats = report.message_statistics
    _terminal_print(f"Messages: {stats.total_messages}; parser issues: {stats.parser_issue_count}; ineligible: {stats.session_ineligible_message_count}")
    if stats.by_message_type:
        preview = "; ".join(f"{item.message_type} ({item.message_type_name})={item.count}" for item in stats.by_message_type[:10])
        _terminal_print("Message types: " + preview + ("; additional types omitted" if len(stats.by_message_type) > 10 else ""))
    first_line = stats.first_observed_message.source_line if stats.first_observed_message else "-"
    last_line = stats.last_observed_message.source_line if stats.last_observed_message else "-"
    _terminal_print(f"First/last source lines: {first_line} / {last_line}")
    events = report.session_events
    _terminal_print("Session events: " + ", ".join((f"Logon={len(events.logon)}", f"Logout={len(events.logout)}",
        f"Heartbeat={len(events.heartbeat)}", f"Reject={len(events.reject)}", f"SequenceReset={len(events.sequence_reset)}")))
    sequence = report.sequence_investigation
    _terminal_print("Sequence observations: " + ", ".join((f"gaps={len(sequence.sequence_gaps)}",
        f"repeats={len(sequence.repeated_sequences)}", f"out-of-order={len(sequence.out_of_order)}",
        f"invalid/missing={len(sequence.invalid_or_missing_sequence)}")))
    for finding in report.all_findings[:10]:
        explanation = finding.explanation
        if len(explanation) > 320:
            explanation = explanation[:317] + "..."
        _terminal_print(f"Finding {finding.finding_identifier}: {finding.finding_type} at line {finding.physical_source_line} - {explanation}")
    if len(report.all_findings) > 10:
        _terminal_print(f"Finding preview limited to 10 of {len(report.all_findings)}; use 'fix findings' to page all details.")
    for warning in report.investigation_warnings[:10]:
        message = warning.message if len(warning.message) <= 320 else warning.message[:317] + "..."
        _terminal_print(f"Warning [{warning.code}]: {message}")
    for limitation in report.limitations[:3]:
        _terminal_print(f"Limitation: {limitation}")
    _terminal_print("No report file was written.")
    return 0


def _show_sequence_report(store: Store, args) -> int:
    from .fix_reports import build_fix_sequence_report
    report = build_fix_sequence_report(store, args.source, args.session,
        sender_comp_id=args.sender_comp_id, target_comp_id=args.target_comp_id,
        finding_type=args.finding_type)
    written = _write_report_if_requested(store, args, report)
    if written is not None:
        return written
    stats = report.statistics
    _terminal_print(f"Report: {report.metadata.report_type} schema {report.metadata.schema_version}")
    _terminal_print(f"Source revision: {report.metadata.source_revision}; session: {report.session.session_key}")
    _terminal_print("Directions included: " + ("; ".join(report.directions_included) or "unavailable"))
    _terminal_print(f"Sequence findings: {stats.total_sequence_findings}; gaps={stats.gap_count}; repeats={stats.repeated_sequence_count}; out-of-order={stats.out_of_order_count}; invalid/missing MsgSeqNum={stats.invalid_or_missing_sequence_count}; resets={stats.sequence_reset_count} (valid={stats.valid_sequence_reset_count}, invalid={stats.invalid_sequence_reset_count})")
    if report.empty_state_message:
        _terminal_print(report.empty_state_message)
    else:
        for observation in report.all_observations[:10]:
            finding = observation.finding
            direction = finding.direction or "unassigned"
            details = f"expected={finding.expected_sequence_number}; observed={finding.observed_sequence_number}"
            if observation.missing_sequence_range:
                details += f"; missing={observation.missing_sequence_range[0]}-{observation.missing_sequence_range[1]}"
            if observation.finding.finding_type == "repeated_sequence":
                details += f"; poss_dup={observation.poss_dup_flag or '-'}; related={observation.related_message_identifiers}"
            if observation.reset_validation_result:
                details += f"; mode={observation.reset_mode or '-'}; NewSeqNo={observation.new_sequence_number}; validation={observation.reset_validation_result}; effect={observation.reset_analysis_effect}"
            _terminal_print(f"Finding {finding.finding_identifier}: {finding.finding_type}; {direction}; line={finding.physical_source_line}; {details}")
        if len(report.all_observations) > 10:
            _terminal_print(f"Observation preview limited to 10 of {len(report.all_observations)}; use finding filters for narrower views.")
    if stats.by_direction:
        _terminal_print("Counts by direction: " + "; ".join(f"{item.direction}={item.count}" for item in stats.by_direction))
    if stats.by_finding_type:
        _terminal_print("Counts by finding type: " + "; ".join(f"{item.finding_type}={item.count}" for item in stats.by_finding_type))
    _terminal_print("No report file was written.")
    return 0


def _show_findings_export(store: Store, args) -> int:
    from .fix_reports import build_fix_findings_export_report
    report = build_fix_findings_export_report(store, args.source, args.session,
        sender_comp_id=args.sender_comp_id, target_comp_id=args.target_comp_id,
        finding_type=args.finding_type, limit=args.limit, offset=args.offset)
    written = _write_report_if_requested(store, args, report)
    if written is not None:
        return written
    _terminal_print(f"Report: {report.metadata.report_type} schema {report.metadata.schema_version}")
    _terminal_print(f"Source revision: {report.metadata.source_revision}; session: {report.metadata.session_identifier}")
    _terminal_print(f"Scope: {report.selection_scope}")
    _terminal_json("Filters: ", report.applied_filters)
    _terminal_print(f"Findings: {report.exported_finding_count} exported of {report.total_matching_findings} matching")
    for finding in report.findings[:10]:
        explanation = finding.explanation
        if len(explanation) > 180:
            explanation = explanation[:177] + "..."
        _terminal_print(f"Finding {finding.finding_identifier}: {finding.finding_type}; line {finding.physical_source_line}; direction {finding.direction or 'unassigned'}; message {finding.message_identifier or '-'}; related {finding.related_message_identifier or '-'}")
        _terminal_print(f"  expected={finding.expected_sequence_number if finding.expected_sequence_number is not None else '-'} observed={finding.observed_sequence_number if finding.observed_sequence_number is not None else '-'}; {explanation}")
    if len(report.findings) > 10:
        _terminal_print(f"Preview limited to 10 of {len(report.findings)} exported findings.")
    if report.empty_state_message:
        _terminal_print(report.empty_state_message)
    _terminal_print("No export file was written.")
    return 0


def _show_messages_export(store: Store, args) -> int:
    from .fix_reports import build_fix_messages_export_report
    report = build_fix_messages_export_report(store, args.source, args.session,
        sender_comp_id=args.sender_comp_id, target_comp_id=args.target_comp_id,
        message_ids=args.message_ids, limit=args.limit, offset=args.offset)
    written = _write_report_if_requested(store, args, report)
    if written is not None:
        return written
    _terminal_print(f"Report: {report.metadata.report_type} schema {report.metadata.schema_version}")
    _terminal_print(f"Source revision: {report.metadata.source_revision}; session: {report.metadata.session_identifier}")
    _terminal_print(f"Scope: {report.selection_scope}")
    _terminal_json("Filters: ", report.applied_filters)
    _terminal_print(f"Messages: {report.exported_message_count} exported of {report.total_matching_messages} matching")
    for message in report.messages[:10]:
        direction = (format_fix_direction((message.direction_sender, message.direction_target))
                     if message.direction_sender is not None else "unassigned")
        _terminal_print(f"Message {message.message_identifier}: line {message.source_line}; {direction}; type {message.message_type} ({message.message_type_name}); MsgSeqNum {message.message_sequence_number if message.message_sequence_number is not None else '-'}; tags {len(message.ordered_tag_value_pairs)}; raw evidence {len(message.original_raw_message)} chars preserved")
        tag_preview = message.ordered_tag_value_pairs[:8]
        if tag_preview:
            preview = "; ".join(f"{tag}={value[:72]}{'...' if len(value) > 72 else ''}" for tag, value in tag_preview)
            _terminal_print("  Ordered tags: " + preview + ("; additional tags omitted" if len(message.ordered_tag_value_pairs) > 8 else ""))
    if len(report.messages) > 10:
        _terminal_print(f"Preview limited to 10 of {len(report.messages)} exported messages.")
    if report.empty_state_message:
        _terminal_print(report.empty_state_message)
    _terminal_print("No export file was written.")
    return 0


def _write_report_if_requested(store: Store, args, report) -> int | None:
    if args.format is None and args.output is None:
        return None
    if args.format is None or args.output is None:
        _terminal_print("Error: --format and --output must be provided together; omit both for a terminal preview.")
        return 2
    from .fix_report_renderers import write_fix_report
    source = store.fix_source(args.source)
    protected = [source.source, store.path, *(Path(str(store.path) + suffix) for suffix in ("-journal", "-wal", "-shm"))]
    project_root = Path(__file__).resolve().parents[1]
    protected.extend(project_root / name for name in (
        "pyproject.toml", "requirements.txt", "AGENTS.md", "README.md",
        "docs/ATTRIBUTION.md", "docs/UPSTREAM_PROVENANCE.json",
    ))
    destination = write_fix_report(report, args.output, args.format, protected_inputs=protected,
                                   max_bytes=store.limits.max_export_bytes)
    byte_count = destination.stat().st_size
    _terminal_print(f"Wrote {args.format.upper()} FIX report to {destination} ({byte_count} UTF-8 bytes).")
    return 0


def _inspect(store, args) -> int:
    if args.command == "sources":
        return _show_source_rows(store, args)
    if args.command == "sessions":
        return _show_sessions(store, args)
    if args.command == "investigate":
        return _show_investigation(store, args)
    if args.command == "findings":
        return _show_findings(store, args)
    if args.command == "message":
        return _show_message(store, args)
    store.current_fix_investigation(args.source)
    if args.report_command == "session":
        return _show_session_report(store, args)
    if args.report_command == "sequence":
        return _show_sequence_report(store, args)
    if args.report_command == "findings":
        return _show_findings_export(store, args)
    return _show_messages_export(store, args)


def _run_command(argv: list[str]) -> int:
    limits = DEFAULT_LIMITS
    parser = _parser(limits)
    args = parser.parse_args(argv)
    if args.command == "report" and args.report_command in {"session", "sequence", "findings", "messages"}:
        if (args.format is None) != (args.output is None):
            _terminal_print("Error: --format and --output must be provided together; omit both for a terminal preview.")
            return 2
    if hasattr(args, "limit"):
        _check_page(args, parser, limits)
    path = args.database
    try:
        if not path.is_file():
            _terminal_print(f"Error: database file was not found or is not a regular file: {path}. "
                            "Choose an existing database or import a FIX capture in the dashboard.")
            return 1
        if args.command == "upgrade":
            _terminal_print(f"Upgrading or repairing existing database: {path}")
            result = Store(path, mode="upgrade").upgrade_result
            _terminal_print(f"Schema v{result.previous_version} -> v{result.schema_version}. "
                            f"Recovered {result.recovered_fields} field(s) in {result.repaired_messages} message(s). "
                            f"Marked {result.stale_investigations} investigation(s) stale. "
                            f"Skipped {result.unrecoverable_messages} message(s) with unusable evidence.")
            return 0
        if args.command == "refresh":
            store = Store(path, mode="rw")
            result = store.analyze_fix_source(args.source)
            action = "Reused" if result.reused else "Rebuilt"
            _terminal_print(f"{action} FIX analysis for source revision {result.source_id}. "
                            f"Rules {result.rules_version}. {result.message_count} message(s), {result.finding_count} finding(s).")
            return 0
        store = Store(path, limits=limits, mode="ro")
        with store.read_snapshot():
            return _inspect(store, args)
    except (TypeError, ValueError) as error:
        _terminal_print(f"Error: {error}")
        return 2
    except (OSError, sqlite3.Error) as error:
        if (args.command not in {"upgrade", "refresh"}
                and (getattr(error, "sqlite_errorcode", 0) & 0xFF) in (sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_READONLY)):
            _terminal_print(f"FIX read-only access failed: {error}. "
                            "Check database permissions and SQLite WAL/shared-memory sidecar access.")
        else:
            _terminal_print(f"FIX command failed: {type(error).__name__}: {error}")
        return 1


def cli(argv: list[str]) -> int:
    try:
        return _run_command(argv)
    except _TerminalOutputError as error:
        if error.stream is sys.stderr:
            raise
        _terminal_print(f"FIX terminal output failed: {error}", stream=sys.stderr)
        return 1

