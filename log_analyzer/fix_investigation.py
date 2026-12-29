"""Deterministic, evidence-linked FIX session observations for one source."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re

from .parsers.fix44 import fix_direction, fix_sequence_eligible


RULES_VERSION = "fix-session-v2"
UNASSIGNED_SESSION_KEY = "unassigned"


@dataclass(frozen=True)
class FixFinding:
    session_key: str | None
    direction_sender: str | None
    direction_target: str | None
    message_id: int | None
    related_message_id: int | None
    issue_id: int | None
    source: str
    line_number: int
    finding_type: str
    certainty: str
    explanation: str
    expected_sequence: int | None = None
    observed_sequence: int | None = None
    details: dict | None = None

    @property
    def finding_key(self) -> str:
        identity = self.message_id if self.message_id is not None else f"issue-{self.issue_id}"
        related = self.related_message_id or ""
        return f"{self.finding_type}:{identity}:{related}:{self.expected_sequence}:{self.observed_sequence}"


def session_identity(source_id: str, begin_string: str, sender: str | None, target: str | None):
    """Return a capture-scoped session key, status, and canonical endpoints."""
    direction = fix_direction(sender, target)
    if direction is None:
        return UNASSIGNED_SESSION_KEY, "partial", None, None
    endpoint_a, endpoint_b = sorted(direction)
    encoded = json.dumps([source_id, begin_string, endpoint_a, endpoint_b], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest(), "identified_within_capture", endpoint_a, endpoint_b


def _tags(row) -> dict[str, list[str]]:
    values: dict[str, list[str]] = {}
    for tag, value in json.loads(row["tags_json"]):
        values.setdefault(tag, []).append(value)
    return values


def _single(values: dict[str, list[str]], tag: str) -> str | None:
    found = values.get(tag, ())
    return found[0] if len(found) == 1 else None


def _positive_int(value: str | None) -> int | None:
    if value is None or not value.isascii() or not value.isdigit() or len(value) > 18:
        return None
    number = int(value)
    return number if number > 0 else None


def _fix_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    match = re.fullmatch(r"([0-9]{8}-[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,6}))?", value)
    if not match:
        return None
    try:
        base = datetime.strptime(match[1], "%Y%m%d-%H:%M:%S")
    except ValueError:
        return None
    fraction = (match[2] or "").ljust(6, "0")
    return base.replace(microsecond=int(fraction or "0"), tzinfo=timezone.utc)


def _repeat_evidence_note(flags: list[str], original_times: list[str]) -> str:
    if not flags:
        return "PossDupFlag is missing."
    if len(flags) != 1:
        return "PossDupFlag is ambiguous."
    if flags[0] == "N":
        return "PossDupFlag is N."
    if flags[0] != "Y":
        return "PossDupFlag is invalid."
    if not original_times:
        return "PossDupFlag is Y and OrigSendingTime is missing."
    if len(original_times) != 1:
        return "PossDupFlag is Y and OrigSendingTime is ambiguous."
    if _fix_timestamp(original_times[0]) is None:
        return "PossDupFlag is Y and OrigSendingTime is malformed."
    return "PossDupFlag=Y and a usable OrigSendingTime support a possible retransmission."


def _finding(row, session_key, sender, target, kind, explanation, *, certainty="observation",
             expected=None, observed=None, related=None, details=None):
    return FixFinding(session_key, sender, target, row["id"], related, None, row["source"],
                      row["line_number"], kind, certainty, explanation, expected, observed, details or {})


class FixSessionAnalyzer:
    """Single-pass directional sequence state for one immutable source revision."""

    def __init__(self, source_id: str):
        self.source_id = source_id
        self.streams: dict[tuple[str, str, str], dict] = {}

    def process_message(self, row) -> tuple[FixFinding, ...]:
        values = _tags(row)
        sender, target = row["sender_comp_id"], row["target_comp_id"]
        key, identity_status, _, _ = session_identity(self.source_id, row["begin_string"], sender, target)
        findings: list[FixFinding] = []
        if identity_status == "partial":
            findings.append(_finding(row, UNASSIGNED_SESSION_KEY, None, None, "session_identity_incomplete",
                                     "Message is unassigned because session identity requires unique, nonempty and distinct SenderCompID and TargetCompID values.",
                                     certainty="parser_finding"))
            return tuple(findings)

        seq = row["msg_seq_num"]
        stream_key = (key, sender, target)
        state = self.streams.setdefault(stream_key, {
            "expected": None, "highest": None, "seen": {}, "last_heartbeat": None,
            "heart_bt_int": None,
        })
        msg_type = row["msg_type"]
        sequence_eligible = fix_sequence_eligible(seq, sender, target)
        if not sequence_eligible:
            findings.append(_finding(row, key, sender, target, "missing_sequence",
                                     "Message has no unique valid MsgSeqNum; it is excluded from ordinary sequence progression.",
                                     certainty="parser_finding"))

        if msg_type == "A":
            if row["heart_bt_int"] is not None:
                state["heart_bt_int"] = row["heart_bt_int"]
            findings.append(_finding(row, key, sender, target, "logon",
                                     "Logon message observed; this capture alone does not prove session establishment.",
                                     details={"encrypt_method": row["encrypt_method"], "heart_bt_int": row["heart_bt_int"]}))
        elif msg_type == "5":
            findings.append(_finding(row, key, sender, target, "logout",
                                     "Logout message observed; this capture alone does not prove transport disconnection."))
        elif msg_type == "3":
            findings.append(_finding(row, key, sender, target, "reject", "Reject message observed.", details={
                "ref_seq_num": row["ref_seq_num"], "ref_tag_id": row["ref_tag_id"],
                "ref_msg_type": row["ref_msg_type"], "session_reject_reason": row["session_reject_reason"],
                "text": row["text_value"],
            }))
        elif msg_type == "0":
            current = _fix_timestamp(row["sending_time"])
            previous = state["last_heartbeat"]
            interval = (current - previous).total_seconds() if current and previous and current >= previous else None
            bad_order = bool(current and previous and current < previous)
            if current and not bad_order:
                state["last_heartbeat"] = current
            findings.append(_finding(row, key, sender, target, "heartbeat",
                                     "Heartbeat message observed. No missed-heartbeat conclusion is made.",
                                     details={"sending_time": row["sending_time"], "interval_seconds": interval,
                                              "heart_bt_int": state["heart_bt_int"],
                                              "timestamp_parse_status": "valid" if current else "unavailable",
                                              "timestamp_out_of_order": bad_order}))

        if msg_type == "4":
            findings.extend(self._sequence_reset(row, values, key, sender, target, state))
        elif sequence_eligible:
            findings.extend(self._ordinary_sequence(row, values, key, sender, target, state, seq))
        return tuple(findings)

    def _ordinary_sequence(self, row, values, key, sender, target, state, seq):
        findings=[]
        expected=state["expected"]
        first=state["seen"].get(seq)
        if first is not None:
            flags = values.get("43", [])
            original_times = values.get("122", [])
            details = {"poss_dup_flag": _single(values, "43"), "original_sending_time": _single(values, "122")}
            if len(flags) > 1:
                details["poss_dup_flag_values"] = flags
            if len(original_times) > 1:
                details["original_sending_time_values"] = original_times
            resend_note = _repeat_evidence_note(flags, original_times)
            findings.append(_finding(row,key,sender,target,"repeated_sequence",
                                     f"Sequence {seq} was observed before; repetition is not proof of retransmission. {resend_note}",
                                     expected=expected,observed=seq,related=first,details=details))
        elif expected is not None and seq > expected:
            findings.append(_finding(row,key,sender,target,"sequence_gap",
                                     f"Observed sequence gap: expected {expected}, observed {seq}. This does not prove message loss.",
                                     expected=expected,observed=seq))
            state["seen"][seq]=row["id"]
            state["expected"]=seq+1
            state["highest"]=max(state["highest"] or seq,seq)
        elif expected is not None and seq < expected:
            findings.append(_finding(row,key,sender,target,"out_of_order",
                                     f"Sequence {seq} was observed below the next expected sequence {expected}; capture order is the basis for this observation.",
                                     expected=expected,observed=seq,related=state["seen"].get(state["highest"])))
            state["seen"][seq]=row["id"]
        else:
            state["seen"].setdefault(seq,row["id"])
            state["expected"]=seq+1
            state["highest"]=max(state["highest"] or seq,seq)
        return findings

    def _sequence_reset(self,row,values,key,sender,target,state):
        flags = values.get("123", [])
        flag=_single(values,"123")
        new_text=_single(values,"36")
        seq=row["msg_seq_num"]
        new_seq = _positive_int(new_text)
        if len(flags) > 1:
            repetition = "identical" if len(set(flags)) == 1 else "conflicting"
            return [_finding(row,key,sender,target,"invalid_sequence_reset",
                             f"Sequence Reset repeats GapFillFlag with {repetition} values; sequence state was not changed.",
                             certainty="parser_finding",expected=state["expected"],observed=seq,
                             details={"gap_fill_flag": None, "gap_fill_flag_values": flags,
                                      "new_seq_no": new_seq, "state_applied": False})]
        if new_seq is None:
            return [_finding(row,key,sender,target,"invalid_sequence_reset",
                             "Sequence Reset has missing, repeated, or invalid NewSeqNo; sequence state was not changed.",
                             certainty="warning",expected=state["expected"],observed=seq,
                             details={"gap_fill_flag":flag,"new_seq_no":new_text})]
        if flag not in (None,"Y","N"):
            return [_finding(row,key,sender,target,"invalid_sequence_reset",
                             "Sequence Reset has an unsupported GapFillFlag; sequence state was not changed.",
                             certainty="parser_finding",expected=state["expected"],observed=seq,
                             details={"gap_fill_flag":flag,"new_seq_no":int(new_text)})]
        expected=state["expected"]
        if flag=="Y":
            if seq is None or expected is None or seq!=expected or new_seq<=seq:
                return [_finding(row,key,sender,target,"invalid_sequence_reset",
                                 "Gap Fill requires MsgSeqNum to match the next expected sequence and NewSeqNo to advance beyond it; sequence state was not changed.",
                                 certainty="warning",expected=expected,observed=seq,
                                 details={"gap_fill_flag":"Y","new_seq_no":new_seq})]
            mode="gap_fill"
        else:
            if expected is not None and new_seq<=expected:
                return [_finding(row,key,sender,target,"invalid_sequence_reset",
                                 "Reset mode NewSeqNo does not increase the next expected sequence; sequence state was not changed.",
                                 certainty="warning",expected=expected,observed=seq,
                                 details={"gap_fill_flag":flag,"new_seq_no":new_seq})]
            mode="reset"
        prior=expected
        state["expected"]=new_seq
        state["highest"]=max(state["highest"] or 0,new_seq-1)
        if flag=="Y" and seq is not None: state["seen"].setdefault(seq,row["id"])
        return [_finding(row,key,sender,target,"sequence_reset",
                         f"Valid Sequence Reset observed in {mode.replace('_',' ')} mode; next expected sequence is {new_seq}.",
                         expected=prior,observed=seq,
                         details={"mode":mode,"gap_fill_flag":flag,"new_seq_no":new_seq,"state_applied":True})]

    def process_issue(self,row):
        raw=row["raw_message"]
        delimiter="\x01" if "\x01" in raw else "|"
        tags={}
        for field in raw.rstrip(delimiter).split(delimiter):
            if "=" in field:
                tag,value=field.split("=",1); tags.setdefault(tag,[]).append(value)
        reset=tags.get("35")==["4"]
        invalid_seq="34" in tags and ("Tag 34" in row["explanation"] or "MsgSeqNum" in row["explanation"])
        kind="invalid_sequence_reset" if reset else "invalid_sequence" if invalid_seq else "malformed_message"
        explanation=("Malformed Sequence Reset message; no sequence state was changed. " if reset else "") + row["explanation"]
        raw_seq=tags.get("34",[None])[0]
        observed=_positive_int(raw_seq)
        return FixFinding(UNASSIGNED_SESSION_KEY,None,None,None,None,row["id"],row["source"],row["line_number"],kind,
                          "parser_finding",explanation,None,observed,
                          {"category":row["category"],"raw_message":raw})
