"""Structured, in-memory FIX investigation and export reports."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import importlib.metadata
from pathlib import Path
import tomllib

from .parsers.fix44 import KNOWN_FIX_TAGS, fix_direction, format_fix_direction


REPORT_TYPE = "fix_session_summary"
REPORT_SCHEMA_VERSION = 1
SEQUENCE_REPORT_TYPE = "fix_sequence_investigation"
SEQUENCE_REPORT_SCHEMA_VERSION = 1
SEQUENCE_FINDING_TYPES = frozenset({
    "sequence_gap", "repeated_sequence", "out_of_order", "invalid_sequence",
    "missing_sequence", "sequence_reset", "invalid_sequence_reset",
})
FINDINGS_EXPORT_TYPE = "fix_findings_export"
MESSAGES_EXPORT_TYPE = "fix_messages_export"
EXPORT_SCHEMA_VERSION = 1
_EVENT_TYPES = {
    "logon": "A",
    "logout": "5",
    "heartbeat": "0",
    "reject": "3",
    "sequence_reset": "4",
    "invalid_sequence_reset": "4",
}
_SEQUENCE_TYPES = {
    "sequence_gaps": {"sequence_gap"},
    "repeated_sequences": {"repeated_sequence"},
    "out_of_order": {"out_of_order"},
    "invalid_or_missing_sequence": {"invalid_sequence", "missing_sequence", "invalid_sequence_reset"},
    "sequence_resets": {"sequence_reset", "invalid_sequence_reset"},
}


@dataclass(frozen=True)
class ReportMetadata:
    report_type: str
    schema_version: int
    generated_at_utc: str
    application_version: str | None
    source_identifier: str
    source_revision: str
    import_run_identifier: str
    investigation_scope: str
    session_identifier: str
    investigation_rules_version: str


@dataclass(frozen=True)
class MessageReference:
    message_id: int
    source_revision: str
    source_line: int
    message_type: str
    message_type_name: str
    sequence_number: int | None
    sending_time: str | None


@dataclass(frozen=True)
class MessageTypeCount:
    message_type: str
    message_type_name: str
    count: int


@dataclass(frozen=True)
class DirectionCount:
    direction: str
    sender_comp_id: str | None
    target_comp_id: str | None
    count: int


@dataclass(frozen=True)
class MessageStatistics:
    total_messages: int
    by_message_type: tuple[MessageTypeCount, ...]
    by_direction: tuple[DirectionCount, ...]
    parser_issue_count: int
    session_ineligible_message_count: int
    first_observed_message: MessageReference | None
    last_observed_message: MessageReference | None


@dataclass(frozen=True)
class SessionIdentity:
    begin_string: str | None
    endpoint_a: str | None
    endpoint_b: str | None
    session_key: str
    directions: tuple[str, ...]
    identification_status: str
    ambiguity_classification: str


@dataclass(frozen=True)
class ReportFinding:
    finding_identifier: int
    finding_type: str
    certainty: str
    explanation: str
    direction: str | None
    source_identifier: str
    source_revision: str
    physical_source_line: int
    message_identifier: int | None
    related_message_identifier: int | None
    parser_issue_identifier: int | None
    expected_sequence_number: int | None
    observed_sequence_number: int | None
    details: dict
    original_raw_message_reference: dict


@dataclass(frozen=True)
class ReportWarning:
    code: str
    message: str
    related_finding_identifiers: tuple[int, ...] = ()


@dataclass(frozen=True)
class SessionEventSummary:
    logon: tuple[ReportFinding, ...]
    logout: tuple[ReportFinding, ...]
    heartbeat: tuple[ReportFinding, ...]
    reject: tuple[ReportFinding, ...]
    sequence_reset: tuple[ReportFinding, ...]


@dataclass(frozen=True)
class SequenceInvestigationSummary:
    sequence_gaps: tuple[ReportFinding, ...]
    repeated_sequences: tuple[ReportFinding, ...]
    out_of_order: tuple[ReportFinding, ...]
    invalid_or_missing_sequence: tuple[ReportFinding, ...]
    sequence_resets: tuple[ReportFinding, ...]
    unresolved_discontinuities: tuple[ReportFinding, ...]
    interpretation: str


@dataclass(frozen=True)
class FixSessionSummaryReport:
    metadata: ReportMetadata
    session: SessionIdentity
    message_statistics: MessageStatistics
    session_events: SessionEventSummary
    sequence_investigation: SequenceInvestigationSummary
    all_findings: tuple[ReportFinding, ...]
    investigation_warnings: tuple[ReportWarning, ...]
    limitations: tuple[str, ...]

    def to_dict(self) -> dict:
        """Return the documented JSON-compatible report structure."""
        return asdict(self)


@dataclass(frozen=True)
class SequenceObservation:
    finding: ReportFinding
    session_identifier: str
    sequence_number: int | None
    missing_sequence_range: tuple[int, int] | None
    related_message_identifiers: tuple[int, ...]
    related_message_source_lines: tuple[int, ...]
    poss_dup_flag: str | None
    original_sending_time: str | None
    message_eligible_for_sequence: bool
    reset_mode: str | None
    new_sequence_number: int | None
    original_sequence_context: dict
    reset_validation_result: str | None
    reset_analysis_effect: str | None
    related_finding_identifiers: tuple[int, ...]


@dataclass(frozen=True)
class SequenceDirectionCount:
    direction: str
    sender_comp_id: str | None
    target_comp_id: str | None
    count: int


@dataclass(frozen=True)
class SequenceFindingTypeCount:
    finding_type: str
    count: int


@dataclass(frozen=True)
class SequenceReportStatistics:
    total_sequence_findings: int
    gap_count: int
    repeated_sequence_count: int
    out_of_order_count: int
    invalid_or_missing_sequence_count: int
    sequence_reset_count: int
    valid_sequence_reset_count: int
    invalid_sequence_reset_count: int
    by_direction: tuple[SequenceDirectionCount, ...]
    by_finding_type: tuple[SequenceFindingTypeCount, ...]


@dataclass(frozen=True)
class SequenceReportFilters:
    sender_comp_id: str | None
    target_comp_id: str | None
    finding_type: str | None


@dataclass(frozen=True)
class FixSequenceInvestigationReport:
    metadata: ReportMetadata
    session: SessionIdentity
    directions_included: tuple[str, ...]
    filters: SequenceReportFilters
    statistics: SequenceReportStatistics
    sequence_gaps: tuple[SequenceObservation, ...]
    repeated_sequences: tuple[SequenceObservation, ...]
    out_of_order: tuple[SequenceObservation, ...]
    invalid_or_missing_sequences: tuple[SequenceObservation, ...]
    sequence_resets: tuple[SequenceObservation, ...]
    all_observations: tuple[SequenceObservation, ...]
    empty_state_message: str | None

    def to_dict(self) -> dict:
        """Return the documented JSON-compatible sequence report structure."""
        return asdict(self)


@dataclass(frozen=True)
class FixFindingsExportReport:
    metadata: ReportMetadata
    selection_scope: str
    applied_filters: dict
    total_matching_findings: int
    exported_finding_count: int
    findings: tuple[ReportFinding, ...]
    empty_state_message: str | None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class FixMessageExportRecord:
    message_identifier: int
    source_identifier: str
    source_revision: str
    source_line: int
    end_line: int
    session_identifier: str
    session_identity_status: str
    direction_sender: str | None
    direction_target: str | None
    begin_string: str
    message_type: str
    message_type_name: str
    sender_comp_id: str | None
    target_comp_id: str | None
    message_sequence_number: int | None
    sending_time: str | None
    original_sending_time: str | None
    ordered_tag_value_pairs: tuple[tuple[str, str], ...]
    repeated_tag_value_pairs: tuple[tuple[str, str], ...]
    unknown_tag_value_pairs: tuple[tuple[str, str], ...]
    delimiter: str
    original_raw_message: str


@dataclass(frozen=True)
class FixMessagesExportReport:
    metadata: ReportMetadata
    selection_scope: str
    applied_filters: dict
    total_matching_messages: int
    exported_message_count: int
    messages: tuple[FixMessageExportRecord, ...]
    empty_state_message: str | None

    def to_dict(self) -> dict:
        return asdict(self)


def _application_version() -> str | None:
    try:
        return importlib.metadata.version("log-analyzer-local")
    except importlib.metadata.PackageNotFoundError:
        project_file = Path(__file__).resolve().parents[1] / "pyproject.toml"
        try:
            with project_file.open("rb") as stream:
                return tomllib.load(stream).get("project", {}).get("version")
        except (OSError, tomllib.TOMLDecodeError):
            return None


def _message_reference(row, source_revision: str) -> MessageReference:
    return MessageReference(row["id"], source_revision, row["line_number"], row["msg_type"],
                            row["msg_type_name"], row["msg_seq_num"], row["sending_time"])


def _report_finding(row, source_revision: str) -> ReportFinding:
    details = {key: value for key, value in (row.get("details") or {}).items() if key != "raw_message"}
    reference = {
        "source_revision": source_revision,
        "message_id": row["message_id"],
        "issue_id": row["issue_id"],
        "physical_source_line": row["line_number"],
    }
    direction = fix_direction(row["direction_sender"], row["direction_target"])
    return ReportFinding(
        row["id"], row["finding_type"], row["certainty"], row["explanation"], format_fix_direction(direction) if direction else None,
        row["source"], source_revision, row["line_number"], row["message_id"],
        row["related_message_id"], row["issue_id"], row["expected_sequence"],
        row["observed_sequence"], details, reference,
    )


def _paged_messages(store, source_id: str, session_key: str, count: int):
    size = min(1000, store.limits.max_page_size)
    for offset in range(0, count, size):
        yield from store.page_fix_messages([source_id], size=size, offset=offset, session_key=session_key)


def _paged_findings(store, source_id: str, session_key: str, count: int):
    size = min(1000, store.limits.max_page_size)
    for offset in range(0, count, size):
        yield from store.page_fix_findings(source_id, size=size, offset=offset, session_key=session_key)


def build_fix_session_report(store, source_id: str, session_key: str, *, generated_at: datetime | None = None) -> FixSessionSummaryReport:
    """Build a complete session report from an already completed Phase 2 analysis.

    Reads all messages/findings in bounded pages and does not trigger analysis,
    mutate imported evidence, or persist a report artifact.
    """
    source = store.fix_source(source_id)
    session = store.fix_session_summary(source_id, session_key)
    if session is None:
        raise ValueError("Unknown FIX session for this source revision")
    analysis = store.current_fix_investigation(source_id)
    if generated_at is None:
        generated_at = datetime.now(timezone.utc)
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("Report generation timestamp must include a timezone")
    generated_at = generated_at.astimezone(timezone.utc)

    message_count = store.count_fix_messages(source_id, session_key=session_key)
    by_type: Counter[tuple[str, str]] = Counter()
    by_direction: Counter[tuple[str | None, str | None]] = Counter()
    ineligible_count = 0
    first_row = last_row = None
    for row in _paged_messages(store, source_id, session_key, message_count):
        by_type[(row["msg_type"], row["msg_type_name"])] += 1
        direction = fix_direction(row["sender_comp_id"], row["target_comp_id"]) or (None, None)
        by_direction[direction] += 1
        ineligible_count += int(not row["session_eligible"])
        if first_row is None:
            first_row = row
        last_row = row

    all_finding_count = store.count_fix_findings(source_id, session_key=session_key)
    findings = tuple(_report_finding(row, source_id)
                     for row in _paged_findings(store, source_id, session_key, all_finding_count))
    grouped = {name: tuple(item for item in findings if item.finding_type in types)
               for name, types in _SEQUENCE_TYPES.items()}
    events = {name: tuple(item for item in findings if item.finding_type == name)
              for name in ("logon", "logout", "heartbeat", "reject")}
    events["sequence_reset"] = tuple(item for item in findings
                                     if item.finding_type in _EVENT_TYPES and item.finding_type.endswith("sequence_reset"))

    warnings: list[ReportWarning] = []
    if session["identity_status"] == "partial":
        warnings.append(ReportWarning("incomplete_session_identity",
            "This bucket contains messages or parser issues without an established pair of unique, nonempty and distinct endpoint IDs."))
    logons = events["logon"]
    missing_logon = tuple(item.finding_identifier for item in logons
                          if item.details.get("encrypt_method") is None or item.details.get("heart_bt_int") is None)
    if missing_logon:
        warnings.append(ReportWarning("missing_optional_logon_fields",
            "At least one observed Logon is missing EncryptMethod or HeartBtInt; absent values remain null.", missing_logon))
    rejects = events["reject"]
    reject_fields = ("ref_seq_num", "ref_tag_id", "ref_msg_type", "text")
    missing_reject = tuple(item.finding_identifier for item in rejects
                           if any(item.details.get(field) is None for field in reject_fields))
    if missing_reject:
        warnings.append(ReportWarning("missing_optional_reject_fields",
            "At least one observed Reject is missing one or more reference fields or Text; absent values remain null.", missing_reject))
    unreliable_heartbeat = tuple(item.finding_identifier for item in events["heartbeat"]
                                 if item.details.get("timestamp_parse_status") != "valid"
                                 or item.details.get("timestamp_out_of_order"))
    if unreliable_heartbeat:
        warnings.append(ReportWarning("heartbeat_timestamp_unavailable_or_out_of_order",
            "At least one Heartbeat SendingTime could not be used for interval calculation or decreased in capture order.",
            unreliable_heartbeat))
    parser_findings = tuple(item.finding_identifier for item in findings
                            if item.finding_type in {"malformed_message", "invalid_sequence", "missing_sequence", "invalid_sequence_reset"})
    if parser_findings:
        warnings.append(ReportWarning("parser_or_sequence_validation_findings",
            "The selected session bucket contains parser or sequence validation findings; inspect their source lines and evidence references.",
            parser_findings))
    app_version = _application_version()
    if app_version is None:
        warnings.append(ReportWarning("application_version_unavailable",
            "Application version metadata was not available in this installation."))

    source_name = source.source
    identity_status = session["identity_status"]
    limitations = [
        "Ordering and sequence observations use this source revision's physical line order; timestamps do not establish cross-capture order.",
        "Sequence gaps are observations, not proof of message loss; repeated sequence values are not proof of retransmission.",
    ]
    if identity_status == "identified_within_capture":
        limitations.append("The endpoint-pair identity cannot distinguish simultaneous connections reusing the same IDs within this capture.")
    if identity_status == "partial":
        limitations.append("Partial identity evidence is unassigned and must not be treated as one confirmed FIX session.")

    message_statistics = MessageStatistics(
        message_count,
        tuple(MessageTypeCount(kind, label, count) for (kind, label), count in sorted(by_type.items())),
        tuple(DirectionCount("unassigned" if sender is None else format_fix_direction((sender, target)), sender, target, count)
              for (sender, target), count in sorted(by_direction.items(), key=lambda item: ((item[0][0] or ""), (item[0][1] or "")))),
        session["issue_count"], ineligible_count,
        _message_reference(first_row, source_id) if first_row else None,
        _message_reference(last_row, source_id) if last_row else None,
    )
    session_identity = SessionIdentity(session["begin_string"], session["endpoint_a"], session["endpoint_b"],
        session_key, tuple(session["directions"]), identity_status,
        "incomplete" if identity_status == "partial" else "endpoint_pair_only")
    metadata = ReportMetadata(REPORT_TYPE, REPORT_SCHEMA_VERSION, generated_at.isoformat(), app_version,
        source_name, source_id, source.run_id, "one source revision and one stored FIX session bucket",
        session_key, analysis["rules_version"])
    event_summary = SessionEventSummary(events["logon"], events["logout"], events["heartbeat"],
                                        events["reject"], events["sequence_reset"])
    sequence_summary = SequenceInvestigationSummary(
        grouped["sequence_gaps"], grouped["repeated_sequences"], grouped["out_of_order"],
        grouped["invalid_or_missing_sequence"], grouped["sequence_resets"],
        grouped["sequence_gaps"],
        "Every sequence-gap observation remains unresolved because Phase 2 does not establish resolution; this is not a message-loss conclusion.",
    )
    return FixSessionSummaryReport(metadata, session_identity, message_statistics, event_summary,
                                   sequence_summary, findings, tuple(warnings), tuple(limitations))


def _sequence_observation(row, source_id: str, session_key: str, related_finding_ids: tuple[int, ...]) -> SequenceObservation:
    finding = _report_finding(row, source_id)
    expected = finding.expected_sequence_number
    observed = finding.observed_sequence_number
    missing_range = (expected, observed - 1) if finding.finding_type == "sequence_gap" and expected is not None and observed is not None and 0 < expected < observed else None
    related_ids = (finding.related_message_identifier,) if finding.related_message_identifier is not None else ()
    related_lines = (row["related_message_line"],) if row.get("related_message_line") is not None else ()
    details = finding.details
    is_reset = finding.finding_type in {"sequence_reset", "invalid_sequence_reset"}
    new_sequence = details.get("new_seq_no")
    if type(new_sequence) is not int:
        new_sequence = None
    message_eligible = row.get("message_session_eligible") is True
    return SequenceObservation(
        finding, session_key, observed, missing_range, related_ids, related_lines,
        details.get("poss_dup_flag"), details.get("original_sending_time"), message_eligible,
        details.get("mode") if is_reset else None, new_sequence,
        {"expected_sequence_number": expected, "observed_sequence_number": observed} if is_reset else {},
        ("valid" if finding.finding_type == "sequence_reset" else "invalid") if is_reset else None,
        ("applied" if details.get("state_applied") is True else "not_applied") if is_reset else None,
        related_finding_ids if is_reset else (),
    )


def build_fix_sequence_report(store, source_id: str, session_key: str, *,
                              sender_comp_id: str | None = None, target_comp_id: str | None = None,
                              finding_type: str | None = None,
                              generated_at: datetime | None = None) -> FixSequenceInvestigationReport:
    """Build a filtered sequence report using completed Phase 2 findings only.

    Messages and findings are read through bounded Store pages. This function
    does not run analysis or persist report output.
    """
    source = store.fix_source(source_id)
    session = store.fix_session_summary(source_id, session_key)
    if session is None:
        raise ValueError("Unknown FIX session for this source revision")
    analysis = store.current_fix_investigation(source_id)
    selected_direction = _validate_report_direction(session, sender_comp_id, target_comp_id)
    if finding_type is not None and finding_type not in SEQUENCE_FINDING_TYPES:
        raise ValueError("Unsupported sequence finding type")
    if generated_at is None:
        generated_at = datetime.now(timezone.utc)
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("Report generation timestamp must include a timezone")
    generated_at = generated_at.astimezone(timezone.utc)

    selected_types = (finding_type,) if finding_type else tuple(sorted(SEQUENCE_FINDING_TYPES))
    rows = []
    size = min(1000, store.limits.max_page_size)
    for kind in selected_types:
        count = store.count_fix_findings(source_id, session_key=session_key, finding_type=kind)
        for offset in range(0, count, size):
            page = store.page_fix_findings(source_id, size=size, offset=offset,
                                           session_key=session_key, finding_type=kind)
            if selected_direction is None:
                rows.extend(page)
            else:
                rows.extend(row for row in page
                            if row["direction_sender"] == sender_comp_id and row["direction_target"] == target_comp_id)
    rows.sort(key=lambda row: (row["line_number"], row["id"]))
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate finding identifiers were returned for this sequence report")

    finding_ids_by_message: dict[int, list[int]] = {}
    for row in rows:
        if row["message_id"] is not None:
            finding_ids_by_message.setdefault(row["message_id"], []).append(row["id"])
    observations = tuple(_sequence_observation(
        row, source_id, session_key,
        tuple(value for value in finding_ids_by_message.get(row["message_id"], ()) if value != row["id"]))
        for row in rows)
    gap_rows = tuple(item for item in observations if item.finding.finding_type == "sequence_gap")
    repeated_rows = tuple(item for item in observations if item.finding.finding_type == "repeated_sequence")
    out_of_order_rows = tuple(item for item in observations if item.finding.finding_type == "out_of_order")
    invalid_rows = tuple(item for item in observations if item.finding.finding_type in {"invalid_sequence", "missing_sequence"})
    reset_rows = tuple(item for item in observations if item.finding.finding_type in {"sequence_reset", "invalid_sequence_reset"})

    direction_counts: Counter[tuple[str | None, str | None]] = Counter()
    type_counts: Counter[str] = Counter()
    for row in rows:
        type_counts[row["finding_type"]] += 1
        direction = fix_direction(row["direction_sender"], row["direction_target"]) or (None, None)
        direction_counts[direction] += 1
    stats = SequenceReportStatistics(
        len(observations), len(gap_rows), len(repeated_rows), len(out_of_order_rows), len(invalid_rows),
        len(reset_rows), sum(item.reset_validation_result == "valid" for item in reset_rows),
        sum(item.reset_validation_result == "invalid" for item in reset_rows),
        tuple(SequenceDirectionCount("unassigned" if sender is None else format_fix_direction((sender, target)), sender, target, count)
              for (sender, target), count in sorted(direction_counts.items(), key=lambda item: ((item[0][0] or ""), (item[0][1] or "")))),
        tuple(SequenceFindingTypeCount(kind, type_counts[kind]) for kind in sorted(type_counts)),
    )
    identity_status = session["identity_status"]
    identity = SessionIdentity(session["begin_string"], session["endpoint_a"], session["endpoint_b"],
        session_key, tuple(session["directions"]), identity_status,
        "incomplete" if identity_status == "partial" else "endpoint_pair_only")
    scope = "one source revision and one FIX session bucket"
    if selected_direction:
        scope += f"; direction {selected_direction}"
    if finding_type:
        scope += f"; finding type {finding_type}"
    metadata = ReportMetadata(SEQUENCE_REPORT_TYPE, SEQUENCE_REPORT_SCHEMA_VERSION, generated_at.isoformat(),
        _application_version(), source.source, source_id, source.run_id, scope, session_key, analysis["rules_version"])
    directions_included = ((selected_direction,) if selected_direction else
                           (("unassigned",) if identity_status == "partial" else tuple(session["directions"])))
    return FixSequenceInvestigationReport(
        metadata, identity, directions_included,
        SequenceReportFilters(sender_comp_id, target_comp_id, finding_type), stats,
        gap_rows, repeated_rows, out_of_order_rows, invalid_rows, reset_rows, observations,
        "No sequence-related findings match the selected session and filters." if not observations else None,
    )


def _export_context(store, source_id: str, session_key: str, report_type: str,
                    generated_at: datetime | None):
    source = store.fix_source(source_id)
    session = store.fix_session_summary(source_id, session_key)
    if session is None:
        raise ValueError("Unknown FIX session for this source revision")
    analysis = store.current_fix_investigation(source_id)
    if generated_at is None:
        generated_at = datetime.now(timezone.utc)
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("Report generation timestamp must include a timezone")
    generated_at = generated_at.astimezone(timezone.utc)
    metadata = ReportMetadata(report_type, EXPORT_SCHEMA_VERSION, generated_at.isoformat(),
        _application_version(), source.source, source_id, source.run_id,
        "one source revision and one FIX session bucket", session_key, analysis["rules_version"])
    identity = SessionIdentity(session["begin_string"], session["endpoint_a"], session["endpoint_b"],
        session_key, tuple(session["directions"]), session["identity_status"],
        "incomplete" if session["identity_status"] == "partial" else "endpoint_pair_only")
    return source, session, metadata, identity


def _validate_export_page(store, limit: int, offset: int) -> None:
    if type(limit) is not int or not 1 <= limit <= store.limits.max_page_size:
        raise ValueError(f"Export limit must be between 1 and {store.limits.max_page_size}")
    if type(offset) is not int or offset < 0:
        raise ValueError("Export offset must be zero or greater")


def _validate_report_direction(session, sender_comp_id: str | None, target_comp_id: str | None) -> str | None:
    if (sender_comp_id is None) != (target_comp_id is None):
        raise ValueError("Direction filters require both sender and target CompIDs")
    if sender_comp_id is None:
        return None
    direction = (sender_comp_id, target_comp_id)
    if direction not in session["direction_pairs"]:
        raise ValueError("Direction is not present in the selected session")
    return format_fix_direction(direction)


def build_fix_findings_export_report(store, source_id: str, session_key: str, *,
                                     sender_comp_id: str | None = None, target_comp_id: str | None = None,
                                     finding_type: str | None = None, limit: int | None = None,
                                     offset: int = 0, generated_at: datetime | None = None) -> FixFindingsExportReport:
    """Build one bounded findings page without changing stored Phase 2 meaning."""
    _, session, metadata, _ = _export_context(store, source_id, session_key, FINDINGS_EXPORT_TYPE, generated_at)
    limit = store.limits.preview_size if limit is None else limit
    _validate_export_page(store, limit, offset)
    direction = _validate_report_direction(session, sender_comp_id, target_comp_id)
    if finding_type is not None and (not isinstance(finding_type, str) or not finding_type.strip()):
        raise ValueError("Finding type must be a nonempty exact stored type")
    query = dict(session_key=session_key, finding_type=finding_type,
                 direction_sender=sender_comp_id, direction_target=target_comp_id)
    total = store.count_fix_findings(source_id, **query)
    rows = store.page_fix_findings(source_id, size=limit, offset=offset, **query)
    findings = tuple(_report_finding(row, source_id) for row in rows)
    filters = {"source_revision": source_id, "session": session_key,
               "direction_sender": sender_comp_id, "direction_target": target_comp_id,
               "finding_type": finding_type, "limit": limit, "offset": offset}
    scope = "one source revision and one FIX session bucket"
    if direction:
        scope += f"; direction {direction}"
    if finding_type:
        scope += f"; finding type {finding_type}"
    empty_message = ("No findings match the selected source, session, and filters." if total == 0 else
                     "No findings fall within the requested page; matching findings exist at other offsets." if not findings else None)
    return FixFindingsExportReport(metadata, scope, filters, total, len(findings), findings, empty_message)


def _message_export_record(row, source_id: str, session_key: str, identity_status: str) -> FixMessageExportRecord:
    tags = tuple((str(tag), str(value)) for tag, value in row["tags"])
    counts = Counter(tag for tag, _ in tags)
    sender, target = fix_direction(row["sender_comp_id"], row["target_comp_id"]) or (None, None)
    return FixMessageExportRecord(
        row["id"], row["source"], source_id, row["line_number"], row["end_line"], session_key,
        identity_status, sender, target, row["begin_string"],
        row["msg_type"], row["msg_type_name"], row["sender_comp_id"], row["target_comp_id"],
        row["msg_seq_num"], row["sending_time"], row["original_sending_time"], tags,
        tuple((tag, value) for tag, value in tags if counts[tag] > 1),
        tuple((tag, value) for tag, value in tags if tag not in KNOWN_FIX_TAGS),
        row["delimiter"], row["raw_message"],
    )


def build_fix_messages_export_report(store, source_id: str, session_key: str, *,
                                     sender_comp_id: str | None = None, target_comp_id: str | None = None,
                                     message_ids: tuple[int, ...] | list[int] | None = None,
                                     limit: int | None = None, offset: int = 0,
                                     generated_at: datetime | None = None) -> FixMessagesExportReport:
    """Build a bounded message page, preserving complete raw and ordered tag evidence."""
    from .fix_investigation import session_identity

    _, session, metadata, _ = _export_context(store, source_id, session_key, MESSAGES_EXPORT_TYPE, generated_at)
    limit = store.limits.preview_size if limit is None else limit
    _validate_export_page(store, limit, offset)
    direction = _validate_report_direction(session, sender_comp_id, target_comp_id)
    if message_ids is not None:
        if offset:
            raise ValueError("Offset cannot be combined with explicit message IDs")
        if not isinstance(message_ids, (tuple, list)):
            raise ValueError("Explicit message IDs must be supplied as a list or tuple")
        ids = tuple(message_ids)
        if not ids:
            raise ValueError("Provide at least one positive message ID for an explicit selection")
        if any(type(value) is not int or not 1 <= value <= 2**63 - 1 for value in ids):
            raise ValueError("Explicit message IDs must be positive integers within the stored ID range")
        if len(set(ids)) != len(ids):
            raise ValueError("Explicit message IDs must not contain duplicates")
        if len(ids) > limit:
            raise ValueError("Explicit message ID count exceeds --limit; raise the limit or select fewer IDs")
        rows = []
        for message_id in ids:
            row = store.fix_message(source_id, message_id)
            if row is None:
                raise ValueError(f"Message ID {message_id} does not belong to source revision {source_id}")
            computed_key, _, _, _ = session_identity(source_id, row["begin_string"], row["sender_comp_id"], row["target_comp_id"])
            if computed_key != session_key:
                raise ValueError(f"Message ID {message_id} is outside the selected session; no messages were exported")
            if direction and (row["sender_comp_id"] != sender_comp_id or row["target_comp_id"] != target_comp_id):
                raise ValueError(f"Message ID {message_id} is outside the selected direction; no messages were exported")
            rows.append(row)
        total = len(rows)
    else:
        query = {"session_key": session_key, "direction_sender": sender_comp_id,
                 "direction_target": target_comp_id}
        total = store.count_fix_messages(source_id, **query)
        rows = store.page_fix_messages([source_id], size=limit, offset=offset, **query)
    rows.sort(key=lambda row: (row["line_number"], row["id"]))
    for row in rows:
        if len(row["raw_message"]) > store.limits.max_line_chars:
            raise ValueError(f"Message ID {row['id']} exceeds the configured {store.limits.max_line_chars}-character raw-evidence limit; complete message evidence was not exported")
    messages = tuple(_message_export_record(row, source_id, session_key, session["identity_status"]) for row in rows)
    filters = {"source_revision": source_id, "session": session_key,
               "direction_sender": sender_comp_id, "direction_target": target_comp_id,
               "message_ids": tuple(message_ids) if message_ids is not None else None,
               "limit": limit, "offset": offset}
    scope = "one source revision and one FIX session bucket"
    if direction:
        scope += f"; direction {direction}"
    if message_ids is not None:
        scope += "; explicit message IDs"
    empty_message = ("No messages match the selected source, session, and filters." if total == 0 else
                     "No messages fall within the requested page; matching messages exist at other offsets." if not messages else None)
    return FixMessagesExportReport(metadata, scope, filters, total, len(messages), messages, empty_message)

