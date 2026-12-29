from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
import sqlite3

import pytest

from log_analyzer.storage import Store
from log_analyzer.streams import SourceInput


ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/'tests/fixtures/fix44_session.log'


def memory_source(raw,name,identity):
    @contextmanager
    def opened(): yield BytesIO(raw)
    return SourceInput(name,identity,opened)


def get_finding(store,source_id,kind,*,line=None):
    findings=store.page_fix_findings(source_id,size=200,finding_type=kind)
    return next(row for row in findings if line is None or row['line_number']==line)


def setup_investigation(tmp_path):
    store=Store(tmp_path/'phase2.db')
    imported=store.import_fix_sources([SourceInput.file(FIXTURE),memory_source(
        b'8=FIX.4.4|9=0|35=U|34=100|49=CLIENT|56=VENUE|10=000\n',
        'second-capture.fix','second-capture')])
    summaries=[store.analyze_fix_source(source_id) for source_id in imported.source_ids]
    return store,imported,summaries


def test_session_identity_is_capture_scoped_and_directional(tmp_path):
    store,imported,_=setup_investigation(tmp_path)
    first=store.page_fix_sessions(imported.source_ids[0],size=20)
    second=store.page_fix_sessions(imported.source_ids[1],size=20)
    identified=[row for row in first if row['identity_status']=='identified_within_capture']
    other=[row for row in second if row['identity_status']=='identified_within_capture']
    assert len(identified)==1 and len(other)==1
    assert identified[0]['session_key']!=other[0]['session_key']
    assert identified[0]['endpoint_a']=='CLIENT' and identified[0]['endpoint_b']=='VENUE'
    assert identified[0]['directions']==['CLIENT → VENUE','VENUE → CLIENT']
    assert any(row['identity_status']=='partial' for row in first)


def test_gap_repeated_and_out_of_order_findings_keep_message_evidence(tmp_path):
    store,imported,_=setup_investigation(tmp_path)
    source_id=imported.source_ids[0]
    gap=get_finding(store,source_id,'sequence_gap',line=3)
    repeated=get_finding(store,source_id,'repeated_sequence',line=4)
    out_of_order=get_finding(store,source_id,'out_of_order',line=5)
    assert (gap['expected_sequence'],gap['observed_sequence'])==(3,4)
    assert gap['message_id'] is not None and gap['raw_message'].startswith('8=FIX.4.4|')
    assert repeated['related_message_id'] is not None
    assert 'not proof of retransmission' in repeated['explanation']
    assert out_of_order['expected_sequence']==5 and out_of_order['observed_sequence']==3


def test_gap_fill_reset_mode_and_invalid_reset_state_rules(tmp_path):
    store,imported,_=setup_investigation(tmp_path)
    source_id=imported.source_ids[0]
    valid_gap_fill=get_finding(store,source_id,'sequence_reset',line=6)
    valid_reset=get_finding(store,source_id,'sequence_reset',line=8)
    invalid_gap_fill=get_finding(store,source_id,'invalid_sequence_reset',line=10)
    missing_new_seq=get_finding(store,source_id,'invalid_sequence_reset',line=19)
    invalid_flag=get_finding(store,source_id,'invalid_sequence_reset',line=20)
    assert valid_gap_fill['details']['mode']=='gap_fill'
    assert valid_gap_fill['details']['new_seq_no']==8
    assert valid_reset['details']['mode']=='reset'
    assert valid_reset['observed_sequence']==99  # ignored in reset mode
    assert invalid_gap_fill['expected_sequence']==11
    assert 'state was not changed' in invalid_gap_fill['explanation']
    assert missing_new_seq['issue_id'] is None
    assert invalid_flag['issue_id'] is not None
    # Sequence 11 is accepted after the invalid reset; it did not inherit a mutated expected value.
    assert store.findings_for_fix_message(source_id,get_finding(store,source_id,'sequence_reset',line=6)['message_id'])
    assert store.count_fix_messages(source_id,sequence=11)==1
    assert store.count_fix_messages(source_id,finding_type='invalid_sequence_reset')==2


def test_invalid_sequence_and_malformed_messages_are_traceable(tmp_path):
    store,imported,_=setup_investigation(tmp_path)
    source_id=imported.source_ids[0]
    missing=get_finding(store,source_id,'missing_sequence',line=16)
    invalid=get_finding(store,source_id,'invalid_sequence',line=17)
    incomplete=get_finding(store,source_id,'session_identity_incomplete',line=18)
    assert missing['message_id'] is not None
    assert invalid['issue_id'] is not None and invalid['raw_message'].endswith('10=000')
    assert incomplete['message_id'] is not None
    assert store.page_fix_messages([source_id],size=20,session_key='unassigned')


def test_session_events_reject_fields_and_heartbeat_interval(tmp_path):
    store,imported,_=setup_investigation(tmp_path)
    source_id=imported.source_ids[0]
    logon=get_finding(store,source_id,'logon',line=1)
    heartbeat=get_finding(store,source_id,'heartbeat',line=2)
    reject=get_finding(store,source_id,'reject',line=12)
    logout=get_finding(store,source_id,'logout',line=13)
    assert logon['details']['heart_bt_int']==30
    assert heartbeat['details']['interval_seconds'] is None
    assert heartbeat['details']['timestamp_parse_status']=='valid'
    assert 'missed' in heartbeat['explanation']
    assert (reject['details']['ref_seq_num'],reject['details']['ref_tag_id'],reject['details']['ref_msg_type'])==(11,55,'U')
    assert reject['details']['text']=='Bad Symbol'
    assert logout['message_id'] is not None


def test_analysis_is_cached_idempotent_and_rollback_safe(tmp_path):
    store=Store(tmp_path/'atomic.db'); imported=store.import_fix_sources([SourceInput.file(FIXTURE)])
    source_id=imported.source_ids[0]
    first=store.analyze_fix_source(source_id); count=store.count_fix_findings(source_id)
    second=store.analyze_fix_source(source_id)
    assert not first.reused and second.reused and count==second.finding_count
    with store.connection() as conn:
        conn.execute("CREATE TRIGGER fail_finding BEFORE INSERT ON fix_findings BEGIN SELECT RAISE(ABORT, 'injected analysis error'); END")
    with pytest.raises(sqlite3.Error,match='injected analysis error'):
        store.analyze_fix_source(source_id,force=True)
    assert store.count_fix_findings(source_id)==count
    assert store.fix_investigation(source_id)['status']=='complete'


def test_message_and_finding_filters_are_bounded_and_consistent(tmp_path):
    store,imported,_=setup_investigation(tmp_path); source_id=imported.source_ids[0]
    session=next(row for row in store.page_fix_sessions(source_id,size=20) if row['identity_status']=='identified_within_capture')
    assert store.count_fix_messages(source_id,session_key=session['session_key'],msg_type='3')==1
    messages=store.page_fix_messages([source_id],size=5,session_key=session['session_key'],msg_type='3')
    assert len(messages)==1 and messages[0]['msg_type']=='3'
    assert store.count_fix_findings(source_id,session_key=session['session_key'],finding_type='reject')==1
    assert store.page_fix_findings(source_id,size=1,session_key=session['session_key'])[0]['line_number']==1
