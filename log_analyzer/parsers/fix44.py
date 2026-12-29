"""Bounded, evidence-preserving parsing for one FIX 4.4 message per line.

This module validates a small framing contract. It is not a FIX engine and
does not claim complete FIX protocol compliance.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re


_TYPE_NAMES = {
    "0": "Heartbeat",
    "3": "Reject",
    "4": "Sequence Reset",
    "5": "Logout",
    "A": "Logon",
}
_NUMERIC_TAGS = {"9", "10", "34", "36", "45", "98", "108", "371", "373"}
_FRAMING_TAGS = {"8", "9", "35", "10"}
_SESSION_TAGS = {"34", "49", "56"}
KNOWN_FIX_TAGS = frozenset({
    "8", "9", "10", "11", "34", "35", "36", "37", "39", "43", "45", "49", "52",
    "54", "55", "56", "58", "98", "108", "122", "123", "371", "372", "373",
})
_KNOWN_TAGS = KNOWN_FIX_TAGS


def fix_direction(sender: str | None, target: str | None) -> tuple[str, str] | None:
    """Return the ordered identity of a message with distinct, unambiguous endpoints."""
    if not sender or not target or sender == target:
        return None
    return sender, target


def fix_sequence_eligible(sequence: int | None, sender: str | None, target: str | None) -> bool:
    return sequence is not None and sequence > 0 and fix_direction(sender, target) is not None


def format_fix_direction(direction: tuple[str, str]) -> str:
    sender, target = direction
    if " → " in sender or " → " in target:
        return f"{sender!r} → {target!r}"
    return f"{sender} → {target}"


def _tag_sort_key(tag: str) -> tuple[int, str]:
    normalized = tag.lstrip("0") or "0"
    return len(normalized), normalized


@dataclass(frozen=True)
class FixParseIssue:
    source: str
    line_number: int
    end_line: int
    raw_message: str
    category: str
    explanation: str


@dataclass(frozen=True)
class FixMessage:
    source: str
    line_number: int
    end_line: int
    raw_message: str
    delimiter: str
    tags: tuple[tuple[str, str], ...]
    begin_string: str
    body_length: int | None
    checksum: str
    msg_type: str
    msg_type_name: str
    msg_seq_num: int | None
    sender_comp_id: str | None
    target_comp_id: str | None
    sending_time: str | None
    original_sending_time: str | None
    poss_dup_flag: str | None
    cl_ord_id: str | None
    order_id: str | None
    ord_status: str | None
    side: str | None
    symbol: str | None
    text: str | None
    encrypt_method: int | None
    heart_bt_int: int | None
    new_seq_no: int | None
    gap_fill_flag: str | None
    ref_seq_num: int | None
    ref_tag_id: int | None
    ref_msg_type: str | None
    session_reject_reason: int | None
    parse_status: str
    warnings: tuple[str, ...]

    @property
    def session_eligible(self) -> bool:
        """Whether this message is eligible for ordinary sequence progression."""
        return fix_sequence_eligible(self.msg_seq_num, self.sender_comp_id, self.target_comp_id)

    def tags_json(self) -> str:
        return json.dumps(self.tags, ensure_ascii=False, separators=(",", ":"))


FixParseResult = FixMessage | FixParseIssue


def _issue(source: str, line_number: int, raw: str, category: str, reason: str) -> FixParseIssue:
    return FixParseIssue(source, line_number, line_number, raw, category, reason)


def _validate_wire_framing(raw: str, tags: tuple[tuple[str, str], ...]) -> str | None:
    """Validate FIX body length and checksum for SOH framing only."""
    fields = raw.split("\x01")
    if not fields or not fields[-1] == "":
        return "SOH-framed message must end with the field delimiter"
    if len(fields) < 5 or not fields[0].startswith("8=") or not fields[1].startswith("9=") or not fields[-2].startswith("10="):
        return "SOH framing requires BeginString first, BodyLength second, and CheckSum last"
    checksum_field = fields[-2]
    if not re.fullmatch(r"10=[0-9]{3}", checksum_field):
        return "CheckSum must contain exactly three decimal digits"
    checksum_value = int(checksum_field[3:])
    if checksum_value > 255:
        return "CheckSum must be between 000 and 255"

    second_delimiter = raw.find("\x01", raw.find("\x01") + 1)
    checksum_start = raw.rfind("\x0110=") + 1
    if second_delimiter < 0 or checksum_start < 0:
        return "Could not locate FIX body framing"
    try:
        encoded = raw.encode("utf-8")
        body_length = len(raw[second_delimiter + 1:checksum_start].encode("utf-8"))
        declared_length = int(tags[1][1])
        checksum = sum(encoded[:len(raw[:checksum_start].encode("utf-8"))]) % 256
    except (ValueError, UnicodeEncodeError):
        return "Invalid body length or message encoding"
    if body_length != declared_length:
        return f"BodyLength mismatch: declared {declared_length}, measured {body_length} bytes"
    if checksum != checksum_value:
        return f"CheckSum mismatch: declared {checksum_value:03d}, calculated {checksum:03d}"
    return None


def parse_fix44_line(line: str, source: str, line_number: int) -> FixParseResult:
    """Parse and validate one physical line, retaining its original delimiter."""
    if not isinstance(line, str):
        raise TypeError("FIX input line must be text")
    if type(line_number) is not int or line_number < 1:
        raise ValueError("line_number must be a positive integer")
    raw = line.rstrip("\r\n")
    if not raw.strip():
        return _issue(source, line_number, raw, "empty-message", "Blank lines do not contain a FIX message")

    has_soh = "\x01" in raw
    delimiter = "\x01" if has_soh else "|"
    if delimiter not in raw:
        return _issue(source, line_number, raw, "malformed-field", "Expected SOH or pipe-delimited tag=value fields")
    pieces = raw.split(delimiter)
    if pieces and pieces[-1] == "":
        pieces.pop()
    tags: list[tuple[str, str]] = []
    for field in pieces:
        if "=" not in field:
            return _issue(source, line_number, raw, "malformed-field", f"Field lacks '=' separator: {field[:80]}")
        tag, value = field.split("=", 1)
        if not re.fullmatch(r"[0-9]+", tag):
            return _issue(source, line_number, raw, "malformed-tag", f"Tag is not a positive decimal integer: {tag[:80]}")
        if not tag.strip("0"):
            return _issue(source, line_number, raw, "malformed-tag", "Tag numbers must be positive")
        tags.append((tag, value))
    if not tags:
        return _issue(source, line_number, raw, "malformed-field", "No tag/value fields found")

    by_tag: dict[str, list[str]] = {}
    for tag, value in tags:
        by_tag.setdefault(tag, []).append(value)
    for tag in sorted(_FRAMING_TAGS):
        if len(by_tag.get(tag, ())) > 1:
            return _issue(source, line_number, raw, "ambiguous-framing", f"Framing tag {tag} occurs more than once")
    missing = sorted(_FRAMING_TAGS - by_tag.keys(), key=_tag_sort_key)
    if missing:
        return _issue(source, line_number, raw, "missing-framing-tag", "Missing required framing tag(s): " + ", ".join(missing))
    if tags[0][0] != "8" or len(tags) < 2 or tags[1][0] != "9" or tags[-1][0] != "10":
        return _issue(source, line_number, raw, "malformed-framing", "BeginString must be first, BodyLength second, and CheckSum last")
    if any(not by_tag[tag][0] for tag in ("8", "35")):
        return _issue(source, line_number, raw, "invalid-required-field", "BeginString and MsgType must not be empty")

    first_tag, first_value = tags[0]
    if first_tag != "8" or first_value != "FIX.4.4":
        return _issue(source, line_number, raw, "unsupported-version", "BeginString must be the first field and equal FIX.4.4")
    for tag in _NUMERIC_TAGS:
        for value in by_tag.get(tag, ()):
            if not re.fullmatch(r"[0-9]+", value) or len(value) > 10:
                return _issue(source, line_number, raw, "invalid-numeric-field", f"Tag {tag} must contain decimal digits")
    if any(int(value) > 255 for value in by_tag["10"]):
        return _issue(source, line_number, raw, "invalid-numeric-field", "CheckSum must be between 000 and 255")
    if int(by_tag["9"][0]) < 0:
        return _issue(source, line_number, raw, "invalid-numeric-field", "BodyLength cannot be negative")
    if "34" in by_tag and int(by_tag["34"][0]) < 1:
        return _issue(source, line_number, raw, "invalid-numeric-field", "MsgSeqNum must be positive")
    for tag, name in (("36", "NewSeqNo"), ("45", "RefSeqNum"), ("371", "RefTagID")):
        if tag in by_tag and any(int(value) < 1 for value in by_tag[tag]):
            return _issue(source, line_number, raw, "invalid-numeric-field", f"{name} must be positive")
    if "43" in by_tag and any(value not in {"Y", "N"} for value in by_tag["43"]):
        return _issue(source, line_number, raw, "invalid-field-value", "PossDupFlag must be Y or N")
    if "123" in by_tag and any(value not in {"Y", "N"} for value in by_tag["123"]):
        return _issue(source, line_number, raw, "invalid-field-value", "GapFillFlag must be Y or N")

    if delimiter == "\x01":
        framing_error = _validate_wire_framing(raw, tuple(tags))
        if framing_error:
            category = "invalid-body-length" if framing_error.startswith("BodyLength") else "invalid-checksum-or-framing"
            return _issue(source, line_number, raw, category, framing_error)

    warnings: list[str] = []
    for tag in sorted(set(by_tag), key=_tag_sort_key):
        if len(by_tag[tag]) > 1:
            if tag in _SESSION_TAGS or tag in {"35", "52", "43", "122", "123"}:
                warnings.append(f"ambiguous tag {tag}: repeated values preserved")
            elif tag not in _FRAMING_TAGS:
                warnings.append(f"repeated tag {tag}: all values preserved")
    unknown = sorted(set(by_tag) - _KNOWN_TAGS, key=_tag_sort_key)
    if unknown:
        warnings.append("uninterpreted tag(s) preserved: " + ", ".join(unknown))

    def one(tag: str) -> str | None:
        values = by_tag.get(tag, ())
        return values[0] if len(values) == 1 else None

    session_missing = sorted(_SESSION_TAGS - by_tag.keys(), key=_tag_sort_key)
    if session_missing:
        warnings.append("missing session field(s): " + ", ".join(session_missing))
    empty_session = sorted((tag for tag in ("49", "56") if one(tag) == ""), key=_tag_sort_key)
    if empty_session:
        warnings.append("empty session field(s): " + ", ".join(empty_session))
    sequence = one("34")
    sender, target = one("49"), one("56")
    msg_seq_num = int(sequence) if sequence is not None else None
    if sender and sender == target:
        warnings.append("SenderCompID and TargetCompID must be distinct for session identity")
    if not fix_sequence_eligible(msg_seq_num, sender, target):
        warnings.append("message is not eligible for ordinary sequence progression")

    msg_type = one("35")
    if msg_type is None:
        return _issue(source, line_number, raw, "ambiguous-message-type", "MsgType must have exactly one value")
    body_length_text = one("9")
    checksum = one("10")
    return FixMessage(
        source=source, line_number=line_number, end_line=line_number, raw_message=raw,
        delimiter=delimiter, tags=tuple(tags), begin_string=one("8") or "FIX.4.4",
        body_length=int(body_length_text) if body_length_text is not None else None,
        checksum=checksum or "", msg_type=msg_type,
        msg_type_name=_TYPE_NAMES.get(msg_type, f"Unmapped ({msg_type})"),
        msg_seq_num=msg_seq_num,
        sender_comp_id=sender, target_comp_id=target, sending_time=one("52"),
        original_sending_time=one("122"), poss_dup_flag=one("43"), cl_ord_id=one("11"),
        order_id=one("37"), ord_status=one("39"), side=one("54"), symbol=one("55"),
        text=one("58"), encrypt_method=int(one("98")) if one("98") is not None else None,
        heart_bt_int=int(one("108")) if one("108") is not None else None,
        new_seq_no=int(one("36")) if one("36") is not None else None,
        gap_fill_flag=one("123"), ref_seq_num=int(one("45")) if one("45") is not None else None,
        ref_tag_id=int(one("371")) if one("371") is not None else None,
        ref_msg_type=one("372") or None, session_reject_reason=int(one("373")) if one("373") is not None else None,
        parse_status="warning" if warnings else "valid", warnings=tuple(warnings),
    )


class Fix44Parser:
    """Parser adapter for the FIX-specific result contract."""

    version = "fix44-v1"

    def parse(self, line: str, source: str, line_number: int) -> FixParseResult:
        return parse_fix44_line(line, source, line_number)
