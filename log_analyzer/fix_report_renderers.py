"""Deterministic JSON, CSV, and TXT renderers for in-memory FIX reports."""

from __future__ import annotations

import csv
from dataclasses import asdict, is_dataclass
from io import StringIO
import json
import os
from pathlib import Path
import tempfile

from .exporting import csv_safe_cell
from .limits import DEFAULT_LIMITS, ResourceLimitError
from .parsers.fix44 import fix_direction, format_fix_direction
from .paths import validate_output_path


SUPPORTED_REPORT_TYPES = frozenset({
    "fix_session_summary", "fix_sequence_investigation", "fix_findings_export", "fix_messages_export",
})
SUPPORTED_FORMATS = frozenset({"json", "csv", "txt"})
_COMMON_CSV = ("record_kind", "report_type", "schema_version", "generated_at_utc", "application_version",
               "source_identifier", "source_revision", "import_run_identifier", "session_identifier",
               "investigation_scope", "investigation_rules_version")
_FINDING_CSV = _COMMON_CSV + (
    "finding_identifier", "finding_type", "certainty", "direction", "source_line", "message_identifier",
    "related_message_identifier", "parser_issue_identifier", "expected_sequence_number",
    "observed_sequence_number", "explanation", "details_json", "evidence_reference_json", "structured_json",
    "csv_escaped_fields",
)
_SEQUENCE_CSV = _COMMON_CSV + (
    "finding_identifier", "finding_type", "direction", "expected_sequence_number", "observed_sequence_number",
    "source_line", "message_identifier", "related_message_identifier", "explanation", "reset_mode",
    "new_sequence_number", "reset_validation_result", "reset_analysis_effect", "structured_json", "csv_escaped_fields",
)
_MESSAGE_CSV = _COMMON_CSV + (
    "message_identifier", "source_line", "end_line", "direction", "begin_string", "message_type",
    "message_type_name", "sender_comp_id", "target_comp_id", "message_sequence_number", "sending_time",
    "original_sending_time", "ordered_tag_value_pairs_json", "repeated_tag_value_pairs_json",
    "unknown_tag_value_pairs_json", "delimiter", "original_raw_message", "structured_json", "csv_escaped_fields",
)


def _document(report) -> dict:
    if hasattr(report, "to_dict"):
        value = report.to_dict()
    elif is_dataclass(report):
        value = asdict(report)
    elif isinstance(report, dict):
        value = report
    else:
        raise TypeError("A supported FIX report model or report dictionary is required")
    if not isinstance(value, dict) or not isinstance(value.get("metadata"), dict):
        raise ValueError("FIX report is missing structured metadata")
    report_type = value["metadata"].get("report_type")
    if report_type not in SUPPORTED_REPORT_TYPES:
        raise ValueError(f"Unsupported FIX report type: {report_type!r}")
    if type(value["metadata"].get("schema_version")) is not int:
        raise ValueError("FIX report schema version is missing or invalid")
    return value


def _json_cell(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def render_fix_report_json(report) -> str:
    """Render a complete report as deterministic, newline-terminated UTF-8 JSON text."""
    return json.dumps(_document(report), ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def _csv_rows(document: dict):
    metadata = document["metadata"]
    common = {"report_type": metadata["report_type"], "schema_version": metadata["schema_version"],
              "generated_at_utc": metadata["generated_at_utc"], "source_identifier": metadata["source_identifier"],
              "source_revision": metadata["source_revision"], "import_run_identifier": metadata["import_run_identifier"],
              "session_identifier": metadata["session_identifier"],
              "application_version": metadata.get("application_version"),
              "investigation_scope": metadata["investigation_scope"],
              "investigation_rules_version": metadata["investigation_rules_version"]}
    report_type = metadata["report_type"]
    if report_type == "fix_session_summary":
        session_events = document["session_events"]
        sequence_summary = document["sequence_investigation"]
        yield _FINDING_CSV, dict(common, record_kind="summary", structured_json=_json_cell({
            "session": document["session"], "message_statistics": document["message_statistics"],
            "session_event_finding_identifiers": {name: [item["finding_identifier"] for item in values]
                                                   for name, values in session_events.items()},
            "sequence_finding_identifiers": {name: [item["finding_identifier"] for item in values]
                                             for name, values in sequence_summary.items()
                                             if isinstance(values, (list, tuple))},
            "sequence_interpretation": sequence_summary["interpretation"],
            "investigation_warnings": document["investigation_warnings"],
            "limitations": document["limitations"],
        }))
        findings = document.get("all_findings", ())
    elif report_type == "fix_sequence_investigation":
        yield _SEQUENCE_CSV, dict(common, record_kind="summary", structured_json=_json_cell({
            "directions_included": document.get("directions_included"), "filters": document.get("filters"),
            "statistics": document.get("statistics"), "empty_state_message": document.get("empty_state_message"),
        }))
        for observation in document.get("all_observations", ()):
            finding = observation["finding"]
            yield _SEQUENCE_CSV, dict(common, record_kind="observation",
                finding_identifier=finding["finding_identifier"], finding_type=finding["finding_type"],
                direction=finding["direction"], expected_sequence_number=finding["expected_sequence_number"],
                observed_sequence_number=finding["observed_sequence_number"],
                source_line=finding["physical_source_line"], message_identifier=finding["message_identifier"],
                related_message_identifier=finding["related_message_identifier"], explanation=finding["explanation"],
                reset_mode=observation["reset_mode"], new_sequence_number=observation["new_sequence_number"],
                reset_validation_result=observation["reset_validation_result"],
                reset_analysis_effect=observation["reset_analysis_effect"], structured_json=_json_cell(observation))
        return
    elif report_type == "fix_findings_export":
        yield _FINDING_CSV, dict(common, record_kind="summary", structured_json=_json_cell({
            "selection_scope": document.get("selection_scope"), "applied_filters": document.get("applied_filters"),
            "total_matching_findings": document.get("total_matching_findings"),
            "exported_finding_count": document.get("exported_finding_count"),
            "empty_state_message": document.get("empty_state_message"),
        }))
        findings = document.get("findings", ())
    elif report_type == "fix_messages_export":
        yield _MESSAGE_CSV, dict(common, record_kind="summary", structured_json=_json_cell({
            "selection_scope": document.get("selection_scope"), "applied_filters": document.get("applied_filters"),
            "total_matching_messages": document.get("total_matching_messages"),
            "exported_message_count": document.get("exported_message_count"),
            "empty_state_message": document.get("empty_state_message"),
        }))
        for message in document.get("messages", ()):
            direction = fix_direction(message["direction_sender"], message["direction_target"])
            yield _MESSAGE_CSV, dict(common, record_kind="message",
                message_identifier=message["message_identifier"], source_line=message["source_line"],
                end_line=message["end_line"], direction=format_fix_direction(direction) if direction else "unassigned",
                begin_string=message["begin_string"], message_type=message["message_type"],
                message_type_name=message["message_type_name"], sender_comp_id=message["sender_comp_id"],
                target_comp_id=message["target_comp_id"], message_sequence_number=message["message_sequence_number"],
                sending_time=message["sending_time"], original_sending_time=message["original_sending_time"],
                ordered_tag_value_pairs_json=_json_cell(message["ordered_tag_value_pairs"]),
                repeated_tag_value_pairs_json=_json_cell(message["repeated_tag_value_pairs"]),
                unknown_tag_value_pairs_json=_json_cell(message["unknown_tag_value_pairs"]),
                delimiter=_json_cell(message["delimiter"]), original_raw_message=message["original_raw_message"],
                structured_json=_json_cell(message))
        return
    else:
        raise ValueError(f"Unsupported FIX report type: {report_type!r}")

    for finding in findings:
        yield _FINDING_CSV, dict(common, record_kind="finding",
            finding_identifier=finding["finding_identifier"], finding_type=finding["finding_type"],
            certainty=finding["certainty"], direction=finding["direction"],
            source_line=finding["physical_source_line"], message_identifier=finding["message_identifier"],
            related_message_identifier=finding["related_message_identifier"],
            parser_issue_identifier=finding["parser_issue_identifier"],
            expected_sequence_number=finding["expected_sequence_number"],
            observed_sequence_number=finding["observed_sequence_number"], explanation=finding["explanation"],
            details_json=_json_cell(finding["details"]),
            evidence_reference_json=_json_cell(finding["original_raw_message_reference"]),
            structured_json=_json_cell(finding))


def render_fix_report_csv(report) -> str:
    """Render fixed per-report CSV columns using UTF-8 text and CRLF records.

    Formula-leading cells receive the existing reversible apostrophe guard;
    their names are listed in csv_escaped_fields for lossless recovery.
    """
    document = _document(report)
    output = StringIO(newline="")
    rows = iter(_csv_rows(document))
    headers, _ = next(rows)
    writer = csv.DictWriter(output, fieldnames=headers, extrasaction="ignore", quoting=csv.QUOTE_ALL,
                            lineterminator="\r\n")
    writer.writeheader()
    for _, row in _csv_rows(document):
        escaped = []
        prepared = {key: value for key, value in row.items() if key != "csv_escaped_fields"}
        for key, value in tuple(prepared.items()):
            prepared[key], changed = csv_safe_cell(value)
            if changed:
                escaped.append(key)
        prepared["csv_escaped_fields"] = _json_cell(escaped)
        writer.writerow(prepared)
    return output.getvalue()


def _text_value(value) -> str:
    text = str(value)
    return "".join(f"\\u{ord(char):04x}" if ord(char) < 32 or 0x7f <= ord(char) < 0xa0 else char for char in text)


def _json_line(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _finding_text(finding: dict) -> list[str]:
    lines = [f"Finding {finding['finding_identifier']} — {finding['finding_type']}",
             f"  Certainty: {_text_value(finding['certainty'])}",
             f"  Source line: {finding['physical_source_line']}; direction: {_text_value(finding['direction'] or 'unassigned')}",
             f"  Message IDs: primary={finding['message_identifier']}; related={finding['related_message_identifier']}; parser issue={finding['parser_issue_identifier']}",
             f"  Sequence: expected={finding['expected_sequence_number']}; observed={finding['observed_sequence_number']}",
             f"  Evidence reference: {_json_line(finding['original_raw_message_reference'])}",
             f"  Explanation: {_text_value(finding['explanation'])}",
             f"  Details: {_json_line(finding['details'])}"]
    return lines


def render_fix_report_txt(report) -> str:
    """Render a plain-text investigation report without ANSI styling."""
    document = _document(report)
    metadata = document["metadata"]
    report_type = metadata["report_type"]
    title = {"fix_session_summary": "FIX SESSION SUMMARY", "fix_sequence_investigation": "FIX SEQUENCE INVESTIGATION",
             "fix_findings_export": "FIX FINDINGS EXPORT", "fix_messages_export": "FIX MESSAGE EXPORT"}[report_type]
    lines = [title, "=" * len(title), f"Report type: {report_type}", f"Schema version: {metadata['schema_version']}",
             f"Generated (UTC): {_text_value(metadata['generated_at_utc'])}",
             f"Application version: {_text_value(metadata['application_version'] or 'unavailable')}",
             f"Source: {_text_value(metadata['source_identifier'])}", f"Source revision: {metadata['source_revision']}",
             f"Import run: {metadata['import_run_identifier']}", f"Session: {metadata['session_identifier']}",
             f"Scope: {_text_value(metadata['investigation_scope'])}",
             f"Investigation rules version: {_text_value(metadata['investigation_rules_version'])}"]

    if report_type == "fix_session_summary":
        stats = document["message_statistics"]
        session = document["session"]
        lines.extend(("", "SESSION SUMMARY", f"Messages: {stats['total_messages']}; parser issues: {stats['parser_issue_count']}; ineligible: {stats['session_ineligible_message_count']}",
                      f"Session identity: {_text_value(session['identification_status'])}; endpoints: {_text_value(session['endpoint_a'] or '-') } <-> {_text_value(session['endpoint_b'] or '-')}",
                      f"Directions: {_json_line(session['directions'])}",
                      f"Message types: {_json_line(stats['by_message_type'])}", f"Direction counts: {_json_line(stats['by_direction'])}"))
        sequence = document["sequence_investigation"]
        lines.append(f"Sequence observations: gaps={len(sequence['sequence_gaps'])}; repeats={len(sequence['repeated_sequences'])}; out-of-order={len(sequence['out_of_order'])}; invalid/missing={len(sequence['invalid_or_missing_sequence'])}; resets={len(sequence['sequence_resets'])}")
        lines.extend(("", "SESSION EVENTS", _json_line(document["session_events"])))
        if document["investigation_warnings"]:
            lines.extend(("", "WARNINGS"))
            lines.extend(_json_line(item) for item in document["investigation_warnings"])
        if document["limitations"]:
            lines.extend(("", "LIMITATIONS"))
            lines.extend(f"- {_text_value(item)}" for item in document["limitations"])
        findings = document["all_findings"]
        if findings:
            lines.extend(("", "FINDINGS", "-" * 8))
            for item in findings:
                lines.extend(_finding_text(item))
    elif report_type == "fix_sequence_investigation":
        lines.extend(("", "FILTERS", _json_line(document["filters"]), "", "STATISTICS", _json_line(document["statistics"]),
                      "", "INTERPRETATION", "These are stored sequence observations, not confirmed protocol violations. A gap does not prove message loss; a repeat does not prove retransmission."))
        if document["empty_state_message"]:
            lines.extend(("", _text_value(document["empty_state_message"])))
        for observation in document["all_observations"]:
            finding = observation["finding"]
            lines.extend(("", f"Finding {finding['finding_identifier']} — {finding['finding_type']}",
                f"  Direction: {_text_value(finding['direction'] or 'unassigned')}; source line: {finding['physical_source_line']}",
                f"  Expected/observed: {finding['expected_sequence_number']} / {finding['observed_sequence_number']}",
                f"  Message references: primary={finding['message_identifier']}; related={observation['related_message_identifiers']}; related source lines={observation['related_message_source_lines']}",
                f"  Evidence reference: {_json_line(finding['original_raw_message_reference'])}",
                f"  Explanation: {_text_value(finding['explanation'])}"))
            if observation["reset_validation_result"]:
                lines.append(f"  Sequence Reset: mode={observation['reset_mode']}; NewSeqNo={observation['new_sequence_number']}; validation={observation['reset_validation_result']}; state effect={observation['reset_analysis_effect']}")
                lines.append(f"  Sequence Reset context: {_json_line({'original_sequence_context': observation['original_sequence_context'], 'related_finding_identifiers': observation['related_finding_identifiers'], 'stored_details': finding['details']})}")
    elif report_type == "fix_findings_export":
        lines.extend(("", "SELECTION", f"Scope: {_text_value(document['selection_scope'])}",
                      f"Filters: {_json_line(document['applied_filters'])}",
                      f"Findings: {document['exported_finding_count']} exported of {document['total_matching_findings']} matching"))
        if document["empty_state_message"]:
            lines.append(_text_value(document["empty_state_message"]))
        for finding in document["findings"]:
            lines.extend(("", *_finding_text(finding)))
    else:
        lines.extend(("", "SELECTION", f"Scope: {_text_value(document['selection_scope'])}",
                      f"Filters: {_json_line(document['applied_filters'])}",
                      f"Messages: {document['exported_message_count']} exported of {document['total_matching_messages']} matching"))
        if document["empty_state_message"]:
            lines.append(_text_value(document["empty_state_message"]))
        for message in document["messages"]:
            direction = fix_direction(message["direction_sender"], message["direction_target"])
            direction_label = f"{_text_value(direction[0])} -> {_text_value(direction[1])}" if direction else "unassigned"
            lines.extend(("", f"MESSAGE {message['message_identifier']}", f"Source lines: {message['source_line']}-{message['end_line']}",
                f"Direction: {direction_label}",
                f"Session identity status: {_text_value(message['session_identity_status'])}",
                f"BeginString: {_text_value(message['begin_string'])}; type: {_text_value(message['message_type'])} ({_text_value(message['message_type_name'])})",
                f"MsgSeqNum: {message['message_sequence_number']}; SendingTime: {_text_value(message['sending_time'])}; OrigSendingTime: {_text_value(message['original_sending_time'])}",
                "ORDERED TAGS (JSON pairs, source order retained)", _json_line(message["ordered_tag_value_pairs"]),
                "REPEATED TAG PAIRS", _json_line(message["repeated_tag_value_pairs"]),
                "UNKNOWN TAG PAIRS", _json_line(message["unknown_tag_value_pairs"]),
                "ORIGINAL RAW MESSAGE EVIDENCE (reversible JSON string)", _json_line(message["original_raw_message"])))
    return "\n".join(lines) + "\n"


def render_fix_report(report, format: str) -> str:
    """Render any supported FIX report model using one of the three formats."""
    if format == "json":
        return render_fix_report_json(report)
    if format == "csv":
        return render_fix_report_csv(report)
    if format == "txt":
        return render_fix_report_txt(report)
    raise ValueError(f"Unsupported FIX report format: {format!r}")


def write_fix_report(report, output_path: str | Path, format: str, *, protected_inputs=(),
                     max_bytes: int = DEFAULT_LIMITS.max_export_bytes) -> Path:
    """Stage complete UTF-8 output and atomically publish it without overwriting."""
    if format not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported FIX report format: {format!r}")
    if type(max_bytes) is not int or max_bytes < 1:
        raise ValueError("max_bytes must be a positive integer")
    raw_path = Path(output_path).expanduser()
    if raw_path.is_symlink():
        raise ValueError("Output path must not be a symbolic link")
    destination = validate_output_path(raw_path, protected_inputs)
    if destination.suffix.casefold() != f".{format}":
        raise ValueError(f"Output extension must match --format {format!r}; expected .{format}")
    if not destination.parent.is_dir():
        raise ValueError("Output parent directory must already exist")
    if destination.exists():
        raise FileExistsError(f"Output already exists; refusing to overwrite: {destination}")
    rendered = render_fix_report(report, format)
    payload = rendered.encode("utf-8", errors="strict")
    if len(payload) > max_bytes:
        raise ResourceLimitError(f"FIX report exceeds the {max_bytes}-byte output limit")
    staged_path = None
    try:
        descriptor, name = tempfile.mkstemp(prefix=".fix-report-", suffix=".tmp", dir=destination.parent)
        staged_path = Path(name)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(staged_path, destination)
        except FileExistsError as error:
            raise FileExistsError(f"Output already exists; refusing to overwrite: {destination}") from error
        return destination
    finally:
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)
