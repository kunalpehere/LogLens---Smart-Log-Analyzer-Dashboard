import pytest

from log_analyzer.parsers.fix44 import FixMessage, FixParseIssue, parse_fix44_line


def pipe(*fields):
    return "|".join(fields)


def soh_message(body_fields, *, body_length_adjust=0, checksum_adjust=0):
    body = "".join(f"{tag}={value}\x01" for tag, value in body_fields)
    body_length = len(body.encode("utf-8")) + body_length_adjust
    prefix = f"8=FIX.4.4\x019={body_length}\x01{body}"
    checksum = (sum(prefix.encode("utf-8")) + checksum_adjust) % 256
    return prefix + f"10={checksum:03d}\x01"


def base_pipe(*extra):
    return pipe("8=FIX.4.4", "9=0", "35=A", "34=7", "49=CLIENT", "56=VENUE", "52=20261015-12:00:00", *extra, "10=000")


def test_pipe_message_preserves_order_delimiter_raw_and_unknown_tags():
    raw = base_pipe("9000=first", "9000=second")
    result = parse_fix44_line(raw + "\r\n", "sample.fix", 12)
    assert isinstance(result, FixMessage)
    assert result.raw_message == raw
    assert result.delimiter == "|"
    assert result.line_number == result.end_line == 12
    assert result.tags[-3:-1] == (("9000", "first"), ("9000", "second"))
    assert result.msg_type_name == "Logon"
    assert result.msg_seq_num == 7
    assert result.session_eligible
    assert any("uninterpreted tag" in warning for warning in result.warnings)


def test_soh_body_length_and_checksum_are_validated():
    raw = soh_message([("35", "0"), ("34", "8"), ("49", "CLIENT"), ("56", "VENUE"), ("52", "20261015-12:00:00Z")])
    result = parse_fix44_line(raw, "wire.fix", 1)
    assert isinstance(result, FixMessage)
    assert result.delimiter == "\x01"
    assert result.msg_type_name == "Heartbeat"
    assert result.body_length is not None


@pytest.mark.parametrize("body_adjust,checksum_adjust,category", [
    (1, 0, "invalid-body-length"),
    (0, 1, "invalid-checksum-or-framing"),
])
def test_soh_framing_mismatches_are_reported(body_adjust, checksum_adjust, category):
    raw = soh_message([("35", "0"), ("34", "8"), ("49", "CLIENT"), ("56", "VENUE")],
                      body_length_adjust=body_adjust, checksum_adjust=checksum_adjust)
    result = parse_fix44_line(raw, "wire.fix", 3)
    assert isinstance(result, FixParseIssue)
    assert result.category == category
    assert result.raw_message == raw


@pytest.mark.parametrize("raw,category", [
    ("8=FIX.4.2|9=0|35=A|10=000", "unsupported-version"),
    ("8=FIX.4.4|35=A|10=000", "missing-framing-tag"),
    ("8=FIX.4.4|9=0|35=A|10=000|bad-field", "malformed-field"),
    ("8=FIX.4.4|9=x|35=A|10=000", "invalid-numeric-field"),
    ("8=FIX.4.4|9=0|35=|10=000", "invalid-required-field"),
    ("8=FIX.4.4|35=A|9=0|10=000", "malformed-framing"),
    ("8=FIX.4.4|9=0|35=A|35=5|10=000", "ambiguous-framing"),
    ("8=FIX.4.4|9=0|35=A|10=256", "invalid-numeric-field"),
])
def test_invalid_messages_return_structured_issues(raw, category):
    result = parse_fix44_line(raw, "bad.fix", 9)
    assert isinstance(result, FixParseIssue)
    assert result.category == category
    assert result.line_number == 9
    assert result.raw_message == raw


def test_repeated_session_tag_is_preserved_but_not_session_eligible():
    raw = base_pipe("34=8")
    result = parse_fix44_line(raw, "sample.fix", 2)
    assert isinstance(result, FixMessage)
    assert result.tags[-2] == ("34", "8")
    assert result.msg_seq_num is None
    assert not result.session_eligible
    assert any("ambiguous tag 34" in warning for warning in result.warnings)


@pytest.mark.parametrize("msg_type,label", [("A", "Logon"), ("5", "Logout"), ("0", "Heartbeat"), ("3", "Reject"), ("4", "Sequence Reset"), ("D", "Unmapped (D)")])
def test_message_type_labels(msg_type, label):
    raw = base_pipe().replace("35=A", "35=" + msg_type)
    result = parse_fix44_line(raw, "sample.fix", 1)
    assert isinstance(result, FixMessage)
    assert result.msg_type_name == label


def test_missing_session_fields_remain_explorable_with_warning():
    raw = "8=FIX.4.4|9=0|35=U|10=000"
    result = parse_fix44_line(raw, "sample.fix", 1)
    assert isinstance(result, FixMessage)
    assert result.parse_status == "warning"
    assert not result.session_eligible
