"""Versioned disk-backed imports, revision snapshots, and bounded investigation queries."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

from .filtering import FilterSpec
from .grouping import signature_details, SIGNATURE_VERSION
from .ingestion import iter_records
from .limits import DEFAULT_LIMITS, ResourceLimitError
from .models import BlankLine, DEFAULT_OPTIONS, Event, ScanState, Severity
from .parsers.fix44 import FixMessage, FixParseIssue, fix_direction, fix_sequence_eligible, format_fix_direction, parse_fix44_line
from .parsers import get_fix_parser
from .streams import decoded_lines, fingerprint

SCHEMA_VERSION=3
_FIX_GENERATION_KEY = "fix_analysis_generation:"
_SCHEMA_V1_TABLES = frozenset({
    'schema_migrations', 'analysis_runs', 'source_revisions', 'stored_events', 'stored_issues',
    'selections', 'selected_events', 'selection_groups', 'store_settings', 'log_entries', 'legacy_log_entries_archive',
})
_SCHEMA_V2_TABLES = _SCHEMA_V1_TABLES | {'fix_messages', 'fix_issues'}
_SCHEMA_V3_TABLES = _SCHEMA_V2_TABLES | {'fix_investigations', 'fix_sessions', 'fix_findings'}
_FIX_V3_FIELDS = {
    'new_seq_no': ('36', 'INTEGER'),
    'gap_fill_flag': ('123', 'TEXT'),
    'ref_seq_num': ('45', 'INTEGER'),
    'ref_tag_id': ('371', 'INTEGER'),
    'ref_msg_type': ('372', 'TEXT'),
    'session_reject_reason': ('373', 'INTEGER'),
}
_ORDER='e.ts_key,e.source,e.start_line,e.end_line,e.level,e.message,e.raw_text,e.original_timestamp,e.timestamp_assumed,e.id'
_SCHEMA="""
CREATE TABLE IF NOT EXISTS legacy_log_entries_archive AS SELECT * FROM log_entries;
CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS analysis_runs(id TEXT PRIMARY KEY, status TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS source_revisions(
 id TEXT PRIMARY KEY,run_id TEXT NOT NULL REFERENCES analysis_runs(id),identity TEXT NOT NULL,source TEXT NOT NULL,
 sha256 TEXT NOT NULL,byte_count INTEGER NOT NULL,options_json TEXT NOT NULL,policy_json TEXT NOT NULL,
 stats_json TEXT NOT NULL,active INTEGER NOT NULL CHECK(active IN (0,1)));
CREATE UNIQUE INDEX IF NOT EXISTS active_source_identity ON source_revisions(run_id,identity) WHERE active=1;
CREATE TABLE IF NOT EXISTS stored_events(
 id INTEGER PRIMARY KEY,source_id TEXT NOT NULL REFERENCES source_revisions(id),source TEXT NOT NULL,
 ts_key TEXT NOT NULL,timestamp_utc TEXT NOT NULL,level TEXT NOT NULL,message TEXT NOT NULL,raw_text TEXT NOT NULL,
 original_timestamp TEXT NOT NULL,timestamp_assumed INTEGER NOT NULL,start_line INTEGER NOT NULL,end_line INTEGER NOT NULL,
 group_key TEXT,group_id TEXT,signature TEXT);
CREATE INDEX IF NOT EXISTS events_source_time ON stored_events(source_id,ts_key,id);
CREATE INDEX IF NOT EXISTS events_group ON stored_events(source_id,group_key);
CREATE TABLE IF NOT EXISTS stored_issues(
 id INTEGER PRIMARY KEY,source_id TEXT NOT NULL REFERENCES source_revisions(id),source TEXT NOT NULL,
 line_number INTEGER NOT NULL,end_line INTEGER NOT NULL,reason TEXT NOT NULL,raw_text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS issues_source_line ON stored_issues(source_id,line_number,id);
CREATE TABLE IF NOT EXISTS selections(id TEXT PRIMARY KEY,source_ids_json TEXT NOT NULL,filters_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS selected_events(
 selection_id TEXT NOT NULL REFERENCES selections(id),position INTEGER NOT NULL,event_id INTEGER NOT NULL REFERENCES stored_events(id),
 group_key TEXT,PRIMARY KEY(selection_id,position));
CREATE INDEX IF NOT EXISTS selected_group ON selected_events(selection_id,group_key,position);
CREATE TABLE IF NOT EXISTS selection_groups(
 selection_id TEXT NOT NULL REFERENCES selections(id),group_key TEXT NOT NULL,group_id TEXT NOT NULL,level TEXT NOT NULL,
 signature TEXT NOT NULL,count INTEGER NOT NULL,first_seen TEXT NOT NULL,last_seen TEXT NOT NULL,
 PRIMARY KEY(selection_id,group_key));
CREATE TABLE IF NOT EXISTS store_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
"""
_FIX_SCHEMA="""
CREATE TABLE IF NOT EXISTS fix_messages(
 id INTEGER PRIMARY KEY,source_id TEXT NOT NULL REFERENCES source_revisions(id),source TEXT NOT NULL,
 line_number INTEGER NOT NULL,end_line INTEGER NOT NULL,delimiter TEXT NOT NULL,raw_message TEXT NOT NULL,
 begin_string TEXT NOT NULL,body_length INTEGER,checksum TEXT NOT NULL,msg_type TEXT NOT NULL,msg_type_name TEXT NOT NULL,
 msg_seq_num INTEGER,sender_comp_id TEXT,target_comp_id TEXT,sending_time TEXT,original_sending_time TEXT,
 poss_dup_flag TEXT,cl_ord_id TEXT,order_id TEXT,ord_status TEXT,side TEXT,symbol TEXT,text_value TEXT,
 encrypt_method INTEGER,heart_bt_int INTEGER,tags_json TEXT NOT NULL,parse_status TEXT NOT NULL,warnings_json TEXT NOT NULL,
 session_eligible INTEGER NOT NULL CHECK(session_eligible IN (0,1)));
CREATE INDEX IF NOT EXISTS fix_messages_source_line ON fix_messages(source_id,line_number,id);
CREATE INDEX IF NOT EXISTS fix_messages_session_type ON fix_messages(begin_string,sender_comp_id,target_comp_id,msg_type,msg_seq_num);
CREATE INDEX IF NOT EXISTS fix_messages_source_session ON fix_messages(source_id,begin_string,sender_comp_id,target_comp_id,line_number,id);
CREATE INDEX IF NOT EXISTS fix_messages_clordid ON fix_messages(cl_ord_id);
CREATE TABLE IF NOT EXISTS fix_issues(
 id INTEGER PRIMARY KEY,source_id TEXT NOT NULL REFERENCES source_revisions(id),source TEXT NOT NULL,
 line_number INTEGER NOT NULL,end_line INTEGER NOT NULL,raw_message TEXT NOT NULL,category TEXT NOT NULL,explanation TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS fix_issues_source_line ON fix_issues(source_id,line_number,id);
"""
_FIX_ANALYSIS_SCHEMA="""
CREATE TABLE IF NOT EXISTS fix_investigations(
 source_id TEXT PRIMARY KEY REFERENCES source_revisions(id),rules_version TEXT NOT NULL,status TEXT NOT NULL,
 analyzed_at TEXT NOT NULL,message_count INTEGER NOT NULL,finding_count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS fix_sessions(
 source_id TEXT NOT NULL REFERENCES fix_investigations(source_id),session_key TEXT NOT NULL,
 identity_status TEXT NOT NULL,begin_string TEXT,endpoint_a TEXT,endpoint_b TEXT,
 message_count INTEGER NOT NULL DEFAULT 0,issue_count INTEGER NOT NULL DEFAULT 0,
 first_line INTEGER,last_line INTEGER,first_message_id INTEGER REFERENCES fix_messages(id),
 last_message_id INTEGER REFERENCES fix_messages(id),PRIMARY KEY(source_id,session_key));
CREATE TABLE IF NOT EXISTS fix_findings(
 id INTEGER PRIMARY KEY,source_id TEXT NOT NULL REFERENCES fix_investigations(source_id),session_key TEXT,
 direction_sender TEXT,direction_target TEXT,message_id INTEGER REFERENCES fix_messages(id),
 related_message_id INTEGER REFERENCES fix_messages(id),issue_id INTEGER REFERENCES fix_issues(id),
 source TEXT NOT NULL,line_number INTEGER NOT NULL,finding_type TEXT NOT NULL,certainty TEXT NOT NULL,
 explanation TEXT NOT NULL,expected_sequence INTEGER,observed_sequence INTEGER,details_json TEXT NOT NULL,
 finding_key TEXT NOT NULL,UNIQUE(source_id,finding_key));
CREATE INDEX IF NOT EXISTS fix_findings_source_session ON fix_findings(source_id,session_key,finding_type,line_number,id);
CREATE INDEX IF NOT EXISTS fix_findings_message ON fix_findings(source_id,message_id,line_number,id);
"""
_EVENT_INSERT='INSERT INTO stored_events(source_id,source,ts_key,timestamp_utc,level,message,raw_text,original_timestamp,timestamp_assumed,start_line,end_line,group_key,group_id,signature) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)'
_ISSUE_INSERT='INSERT INTO stored_issues(source_id,source,line_number,end_line,reason,raw_text) VALUES (?,?,?,?,?,?)'
_FIX_INSERT='''INSERT INTO fix_messages(source_id,source,line_number,end_line,delimiter,raw_message,begin_string,body_length,checksum,msg_type,msg_type_name,msg_seq_num,sender_comp_id,target_comp_id,sending_time,original_sending_time,poss_dup_flag,cl_ord_id,order_id,ord_status,side,symbol,text_value,encrypt_method,heart_bt_int,tags_json,parse_status,warnings_json,session_eligible,new_seq_no,gap_fill_flag,ref_seq_num,ref_tag_id,ref_msg_type,session_reject_reason)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)'''

class ImportFailure(RuntimeError):
    def __init__(self,source,error):
        self.source=source
        self.reason=f'{type(error).__name__}: {error}'
        super().__init__(f'{source}: {self.reason}')

@dataclass(frozen=True)
class ImportResult:
    run_id: str
    source_ids: tuple[str,...]
    reused: int
    published: bool
    peak_event_batch: int
    peak_issue_batch: int


@dataclass(frozen=True)
class FixSourceSummary:
    id: str
    run_id: str
    source: str
    identity: str
    sha256: str
    byte_count: int
    stats: dict


@dataclass(frozen=True)
class FixInvestigationSummary:
    source_id: str
    rules_version: str
    status: str
    message_count: int
    finding_count: int
    reused: bool

@dataclass(frozen=True)
class DatabaseUpgradeResult:
    previous_version: int
    schema_version: int
    repaired_messages: int = 0
    recovered_fields: int = 0
    stale_investigations: int = 0
    unrecoverable_messages: int = 0

@dataclass(frozen=True)
class SourceSummary:
    id: str
    run_id: str
    source: str
    identity: str
    sha256: str
    byte_count: int
    options: dict
    stats: dict
    @property
    def state(self): return ScanState(self.stats['state'])
    @property
    def parsed_count(self): return self.stats['parsed_count']
    @property
    def rejected_count(self): return self.stats['rejected_count']
    @property
    def counts(self): return {Severity(key):value for key,value in self.stats['counts'].items()}
    @property
    def error_count(self): return self.counts[Severity.ERROR]+self.counts[Severity.CRITICAL]
    @property
    def warning_count(self): return self.counts[Severity.WARNING]

class Store:
    def __init__(self,path,limits=DEFAULT_LIMITS,*,timeout=2.0,mode='rwc'):
        """Open application storage, a current ro/rw store, or an explicit upgrade."""
        if mode not in ('rwc', 'ro', 'rw', 'upgrade'):
            raise ValueError('Invalid Store access mode')
        self.path=Path(path).resolve(); self.limits=limits; self.timeout=timeout
        self._mode = 'rw' if mode == 'upgrade' else mode
        self._read_connection = None
        if mode == 'rwc':
            self.path.parent.mkdir(parents=True,exist_ok=True)
            self._migrate()
        elif mode == 'upgrade':
            self.upgrade_result = self._migrate(repair_existing=True)
        else:
            with self.connection() as conn:
                conn.execute('BEGIN')
                version = self._schema_version(conn)
                self._check_schema(conn, version)
                if version < SCHEMA_VERSION:
                    raise ValueError(f'Database schema v{version} requires an explicit upgrade. '
                                     'Run fix upgrade --database DATABASE_PATH first.')

    @contextmanager
    def connection(self):
        if self._read_connection is not None:
            yield self._read_connection
            return
        if self._mode == 'rwc':
            conn = sqlite3.connect(self.path, timeout=self.timeout)
        else:
            conn = sqlite3.connect(f'{self.path.as_uri()}?mode={self._mode}', timeout=self.timeout, uri=True)
        try:
            conn.row_factory=sqlite3.Row
            conn.execute('PRAGMA foreign_keys=ON')
            conn.execute('PRAGMA temp_store=FILE')
            conn.execute('PRAGMA cache_size=-4096')
            if self._mode == 'ro':
                conn.execute('PRAGMA query_only=ON')
            conn.create_function('unicode_casefold',1,lambda value:value.casefold(),deterministic=True)
            from .fix_investigation import session_identity
            conn.create_function('fix_session_key',4,lambda source,begin,sender,target:session_identity(source,begin,sender,target)[0],deterministic=True)
            conn.create_function('fix_has_direction', 2, lambda sender, target: fix_direction(sender, target) is not None, deterministic=True)
            conn.create_function('fix_sequence_eligible', 3, fix_sequence_eligible, deterministic=True)
            yield conn
        finally: conn.close()

    @contextmanager
    def read_snapshot(self):
        """Keep a read-only command's metadata and evidence pages on one SQLite snapshot."""
        if self._mode != 'ro' or self._read_connection is not None:
            raise ValueError('A read snapshot requires an idle read-only Store')
        with self.connection() as conn:
            conn.execute('BEGIN')
            self._read_connection = conn
            try:
                yield
            finally:
                self._read_connection = None
                conn.rollback()

    def read_only(self):
        """Open an independent read-only Store with the same bounds."""
        return Store(self.path, self.limits, timeout=self.timeout, mode="ro")

    @staticmethod
    def _schema_version(conn):
        version = conn.execute('PRAGMA user_version').fetchone()[0]
        if version > SCHEMA_VERSION:
            raise ValueError(f'Unsupported future schema version: {version}')
        if version < 0:
            raise ValueError(f'Unsupported schema version: {version}')
        return version

    @staticmethod
    def _check_schema(conn, version):
        if version == 0:
            columns = {row[1] for row in conn.execute('PRAGMA table_info(log_entries)')}
            if not {'id', 'file', 'date', 'time', 'level', 'message'} <= columns:
                raise ValueError('Schema v0 does not contain the supported legacy log_entries table')
            return
        required = (_SCHEMA_V1_TABLES, _SCHEMA_V2_TABLES, _SCHEMA_V3_TABLES)[version - 1]
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not required <= tables:
            raise ValueError(f'Database schema v{version} is incomplete: required storage tables are missing')
        history = [row[0] for row in conn.execute('SELECT version FROM schema_migrations ORDER BY version LIMIT ?', (SCHEMA_VERSION + 1,))]
        if history != list(range(1, version + 1)):
            raise ValueError(f'Database schema v{version} has inconsistent migration history')
        if version == SCHEMA_VERSION:
            columns = {row[1] for row in conn.execute('PRAGMA table_info(fix_messages)')}
            if not _FIX_V3_FIELDS.keys() <= columns:
                raise ValueError(f'Database schema v{version} is incomplete: structured FIX columns are missing')

    def _migrate(self, *, repair_existing=False):
        with self.connection() as conn:
            version = self._schema_version(conn)
            if version == SCHEMA_VERSION and not repair_existing:
                self._check_schema(conn, version)
                return DatabaseUpgradeResult(version, version)
            try:
                conn.execute('BEGIN IMMEDIATE')
                previous = version = self._schema_version(conn)
                if repair_existing or previous == SCHEMA_VERSION:
                    self._check_schema(conn, version)
                if version==0:
                    # Preserve legacy rows and their unknown original timezone.
                    from database import _ensure_schema
                    _ensure_schema(conn)
                    for statement in _SCHEMA.split(';'):
                        if statement.strip(): conn.execute(statement)
                    conn.execute('INSERT OR IGNORE INTO schema_migrations VALUES (?,?)',(1,datetime.now(timezone.utc).isoformat()))
                    version=1
                if version==1:
                    for statement in _FIX_SCHEMA.split(';'):
                        if statement.strip(): conn.execute(statement)
                    conn.execute('INSERT OR IGNORE INTO schema_migrations VALUES (?,?)',(2,datetime.now(timezone.utc).isoformat()))
                    version=2
                if version==2:
                    columns={row[1] for row in conn.execute('PRAGMA table_info(fix_messages)')}
                    for name,(_,kind) in _FIX_V3_FIELDS.items():
                        if name not in columns: conn.execute(f'ALTER TABLE fix_messages ADD COLUMN {name} {kind}')
                    for statement in _FIX_ANALYSIS_SCHEMA.split(';'):
                        if statement.strip(): conn.execute(statement)
                    conn.execute('INSERT OR IGNORE INTO schema_migrations VALUES (?,?)',(3,datetime.now(timezone.utc).isoformat()))
                    version=3
                if version!=SCHEMA_VERSION: raise ValueError(f'No migration path from schema version {version}')
                repaired = self._recover_fix_metadata(conn) if previous < SCHEMA_VERSION or repair_existing else (0, 0, 0, 0)
                if previous != SCHEMA_VERSION:
                    conn.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
                conn.commit()
                return DatabaseUpgradeResult(previous, SCHEMA_VERSION, *repaired)
            except BaseException:
                conn.rollback(); raise

    def _recover_fix_metadata(self, conn):
        """Fill only recoverable nulls. The caller owns the schema/repair transaction."""
        columns = ','.join(_FIX_V3_FIELDS)
        has_null = ' OR '.join(f'{field} IS NULL' for field in _FIX_V3_FIELDS)
        query = f'SELECT id,source_id,source,line_number,raw_message,delimiter,tags_json,{columns} FROM fix_messages WHERE ({has_null})'
        last_id = None
        messages = fields = stale = unrecoverable = 0
        while True:
            query_scope, params = ('', ()) if last_id is None else (' AND id>?', (last_id,))
            batch = conn.execute(query + query_scope + ' ORDER BY id LIMIT ?', (*params, self.limits.batch_size)).fetchall()
            if not batch:
                return messages, fields, stale, unrecoverable
            last_id = batch[-1]['id']
            for row in batch:
                try:
                    tags = json.loads(row['tags_json'])
                except (ValueError, TypeError, RecursionError):
                    unrecoverable += 1
                    continue
                if not isinstance(tags, list) or any(not isinstance(pair, list) or len(pair) != 2
                        or not all(isinstance(value, str) for value in pair) for pair in tags):
                    unrecoverable += 1
                    continue
                tag_numbers = {tag for tag, _ in tags}
                candidates = [field for field, (tag, _) in _FIX_V3_FIELDS.items()
                              if row[field] is None and tag in tag_numbers]
                if not candidates:
                    continue
                raw, line = row['raw_message'], row['line_number']
                if not isinstance(raw, str) or type(line) is not int or line < 1:
                    unrecoverable += 1
                    continue
                parsed = parse_fix44_line(raw, row['source'], line)
                if (not isinstance(parsed, FixMessage) or parsed.raw_message != raw
                        or parsed.delimiter != row['delimiter'] or parsed.tags != tuple(map(tuple, tags))):
                    unrecoverable += 1
                    continue
                recovered = {field: getattr(parsed, field) for field in candidates if getattr(parsed, field) is not None}
                if not recovered:
                    continue
                assignments = ','.join(f'{field}=?' for field in recovered)
                conn.execute(f'UPDATE fix_messages SET {assignments} WHERE id=?', (*recovered.values(), row['id']))
                messages += 1
                fields += len(recovered)
                stale += conn.execute(
                    "UPDATE fix_investigations SET status='stale' WHERE source_id=? AND status='complete'",
                    (row['source_id'],)).rowcount

    @staticmethod
    def _active_run_modes(conn, run_id):
        modes=set()
        for row in conn.execute('SELECT options_json FROM source_revisions WHERE run_id=? AND active=1',(run_id,)):
            try: pipeline=json.loads(row[0]).get('pipeline_version','')
            except (TypeError,ValueError): pipeline=''
            modes.add('fix44' if str(pipeline).startswith('fix44-') else 'general')
        return modes

    def _flush(self,conn,events,issues):
        if events: conn.executemany(_EVENT_INSERT,events); events.clear()
        if issues: conn.executemany(_ISSUE_INSERT,issues); issues.clear()

    def import_sources(self,inputs,options=DEFAULT_OPTIONS,*,run_id=None):
        from itertools import islice
        inputs=tuple(islice(inputs,self.limits.max_sources+1))
        if not inputs or len(inputs)>self.limits.max_sources: raise ResourceLimitError('Source count must be within configured limit')
        if options.max_event_chars>self.limits.max_event_chars or options.max_event_lines>self.limits.max_event_lines:
            raise ResourceLimitError('Traceback options exceed import hard limits')
        if len({source.identity for source in inputs})!=len(inputs): raise ValueError('Duplicate source identities in one request')
        from .paths import validate_output_path
        for suffix in ('','-journal','-wal','-shm'):
            validate_output_path(str(self.path)+suffix,[source.source for source in inputs])
        run_id=run_id or uuid.uuid4().hex
        if not isinstance(run_id,str) or len(run_id)>128: raise ValueError("Invalid run ID")
        encoded_options=json.dumps(dict(asdict(options),pipeline_version='text-jsonl-v1',signature_version=SIGNATURE_VERSION),sort_keys=True)
        encoded_policy=json.dumps(self.limits.import_policy(),sort_keys=True)
        source_ids=[]; reused=0; peak_events=0; peak_issues=0
        current=inputs[0].source
        with self.connection() as conn:
            try:
                conn.execute('BEGIN IMMEDIATE')
                existing=conn.execute('SELECT id FROM analysis_runs WHERE id=?',(run_id,)).fetchone()
                if existing is None:
                    conn.execute('INSERT INTO analysis_runs VALUES (?,?,?)',(run_id,'importing',datetime.now(timezone.utc).isoformat()))
                if self._active_run_modes(conn,run_id)-{'general'}:
                    raise ValueError('A run with active FIX sources cannot accept general-log sources; use a separate run ID')
                active_total=conn.execute('SELECT COUNT(*) FROM source_revisions WHERE run_id=? AND active=1',(run_id,)).fetchone()[0]
                if active_total>self.limits.max_sources: raise ResourceLimitError('Existing run exceeds current source count limit')
                for source in inputs:
                    current=source.source
                    digest,size=fingerprint(source,self.limits)
                    previous=conn.execute('SELECT * FROM source_revisions WHERE run_id=? AND identity=? AND active=1',(run_id,source.identity)).fetchone()
                    if previous and previous['source']==source.source and previous['sha256']==digest and previous['options_json']==encoded_options and previous['policy_json']==encoded_policy:
                        source_ids.append(previous['id']); reused+=1; continue
                    active_count=conn.execute('SELECT COUNT(*) FROM source_revisions WHERE run_id=? AND active=1',(run_id,)).fetchone()[0]
                    if not previous and active_count>=self.limits.max_sources: raise ResourceLimitError('Run source count limit exceeded')
                    revision=uuid.uuid4().hex
                    conn.execute('INSERT INTO source_revisions VALUES (?,?,?,?,?,?,?,?,?,0)',(revision,run_id,source.identity,source.source,digest,size,encoded_options,encoded_policy,'{}'))
                    stats={'state':'empty','physical_lines':0,'total_lines':0,'parsed_count':0,'rejected_count':0,'issue_count':0,'continuation_lines':0,'counts':{level.value:0 for level in Severity}}
                    events=[]; issues=[]; records=0
                    with decoded_lines(source,self.limits) as (lines,reader):
                        for item in iter_records(lines,source.source,options):
                            if isinstance(item,BlankLine): stats['physical_lines']+=1; continue
                            records+=1
                            if records>self.limits.max_records: raise ResourceLimitError('Event/issue record limit exceeded')
                            stats['physical_lines']+=item.nonblank_lines
                            stats['total_lines']+=item.nonblank_lines
                            if isinstance(item,Event):
                                stats['parsed_count']+=1; stats['counts'][item.level.value]+=1
                                stats['continuation_lines']+=item.nonblank_lines-1
                                key=gid=signature=None
                                if item.level in (Severity.ERROR,Severity.CRITICAL):
                                    tokens,gid,signature=signature_details(item.level,item.message)
                                    key=json.dumps([SIGNATURE_VERSION,item.level.value,tokens],ensure_ascii=False,separators=(',',':'))
                                events.append((revision,source.source,item.timestamp.isoformat(timespec='microseconds'),item.timestamp.isoformat(),item.level.value,item.message,item.raw_text,item.original_timestamp,int(item.timestamp_assumed),item.start_line,item.end_line,key,gid,signature))
                                peak_events=max(peak_events,len(events))
                            else:
                                stats['issue_count']+=1; stats['rejected_count']+=item.nonblank_lines
                                issues.append((revision,source.source,item.line_number,item.end_line,item.reason,item.raw_text))
                                peak_issues=max(peak_issues,len(issues))
                            if len(events)>=self.limits.batch_size or len(issues)>=self.limits.batch_size:
                                self._flush(conn,events,issues)
                        if reader.digest.hexdigest()!=digest or reader.count!=size:
                            raise OSError('Source changed between fingerprint and parsing passes')
                    self._flush(conn,events,issues)
                    stats['state']='success' if stats['total_lines'] else 'empty'
                    assert stats['total_lines']==stats['parsed_count']+stats['continuation_lines']+stats['rejected_count']
                    if previous: conn.execute('UPDATE source_revisions SET active=0 WHERE id=?',(previous['id'],))
                    conn.execute('UPDATE source_revisions SET stats_json=?,active=1 WHERE id=?',(json.dumps(stats,sort_keys=True),revision))
                    source_ids.append(revision)
                conn.execute("UPDATE analysis_runs SET status='completed' WHERE id=?",(run_id,))
                published=all(json.loads(row[0])['parsed_count']>0 for row in conn.execute('SELECT stats_json FROM source_revisions WHERE run_id=? AND active=1',(run_id,)))
                if published:
                    conn.execute('DELETE FROM log_entries')
                    conn.execute("""INSERT INTO log_entries(file,date,time,level,message,timestamp_utc,original_timestamp,timestamp_assumed,start_line,end_line,raw_text)
                    SELECT e.source,substr(e.ts_key,1,10),substr(e.timestamp_utc,12,length(e.timestamp_utc)-17),e.level,e.message,e.timestamp_utc,e.original_timestamp,e.timestamp_assumed,e.start_line,e.end_line,e.raw_text
                    FROM stored_events e JOIN source_revisions s ON s.id=e.source_id WHERE s.run_id=? AND s.active=1 AND e.level IN ('ERROR','CRITICAL','WARNING')""",(run_id,))
                    conn.execute("INSERT OR REPLACE INTO store_settings VALUES ('active_run',?)",(run_id,))
                    published_ids=[row[0] for row in conn.execute('SELECT id FROM source_revisions WHERE run_id=? AND active=1 ORDER BY source,identity',(run_id,))]
                    conn.execute("INSERT OR REPLACE INTO store_settings VALUES ('active_source_revision_ids',?)",(json.dumps(published_ids),))
                conn.commit()
            except (OSError,UnicodeError,sqlite3.Error,ValueError) as error:
                conn.rollback(); raise ImportFailure(current,error) from error
            except BaseException:
                conn.rollback(); raise
        return ImportResult(run_id,tuple(source_ids),reused,published,peak_events,peak_issues)

    def import_fix_sources(self,inputs,*,run_id=None):
        """Import FIX 4.4 sources transactionally without creating generic Events."""
        from itertools import islice
        inputs=tuple(islice(inputs,self.limits.max_sources+1))
        if not inputs or len(inputs)>self.limits.max_sources:
            raise ResourceLimitError('Source count must be within configured limit')
        if len({source.identity for source in inputs})!=len(inputs):
            raise ValueError('Duplicate source identities in one request')
        from .paths import validate_output_path
        for suffix in ('','-journal','-wal','-shm'):
            validate_output_path(str(self.path)+suffix,[source.source for source in inputs])
        run_id=run_id or uuid.uuid4().hex
        if not isinstance(run_id,str) or len(run_id)>128: raise ValueError('Invalid run ID')
        encoded_options=json.dumps({'format':'fix44','parser_version':'fix44-v1','pipeline_version':'fix44-v1'},sort_keys=True)
        encoded_policy=json.dumps(self.limits.import_policy(),sort_keys=True)
        source_ids=[]; reused=0; peak_messages=0; peak_issues=0; current=inputs[0].source
        parser=get_fix_parser()
        with self.connection() as conn:
            try:
                conn.execute('BEGIN IMMEDIATE')
                if conn.execute('SELECT 1 FROM analysis_runs WHERE id=?',(run_id,)).fetchone() is None:
                    conn.execute('INSERT INTO analysis_runs VALUES (?,?,?)',(run_id,'importing',datetime.now(timezone.utc).isoformat()))
                if self._active_run_modes(conn,run_id)-{'fix44'}:
                    raise ValueError('A run with active general-log sources cannot accept FIX sources; use a separate run ID')
                active_total=conn.execute('SELECT COUNT(*) FROM source_revisions WHERE run_id=? AND active=1',(run_id,)).fetchone()[0]
                if active_total>self.limits.max_sources: raise ResourceLimitError('Existing run exceeds current source count limit')
                for source in inputs:
                    current=source.source
                    digest,size=fingerprint(source,self.limits)
                    previous=conn.execute('SELECT * FROM source_revisions WHERE run_id=? AND identity=? AND active=1',(run_id,source.identity)).fetchone()
                    if previous and previous['source']==source.source and previous['sha256']==digest and previous['options_json']==encoded_options and previous['policy_json']==encoded_policy:
                        source_ids.append(previous['id']); reused+=1; continue
                    active_count=conn.execute('SELECT COUNT(*) FROM source_revisions WHERE run_id=? AND active=1',(run_id,)).fetchone()[0]
                    if not previous and active_count>=self.limits.max_sources: raise ResourceLimitError('Run source count limit exceeded')
                    revision=uuid.uuid4().hex
                    conn.execute('INSERT INTO source_revisions VALUES (?,?,?,?,?,?,?,?,?,0)',(revision,run_id,source.identity,source.source,digest,size,encoded_options,encoded_policy,'{}'))
                    stats={'mode':'fix44','state':'empty','physical_lines':0,'total_lines':0,'parsed_count':0,'message_count':0,'rejected_count':0,'malformed_count':0,'issue_count':0}
                    messages=[]; issues=[]; records=0
                    with decoded_lines(source,self.limits) as (lines,reader):
                        for line_number,line in enumerate(lines,1):
                            stats['physical_lines']+=1
                            if not line.strip(): continue
                            stats['total_lines']+=1; records+=1
                            if records>self.limits.max_records: raise ResourceLimitError('Event/issue record limit exceeded')
                            result=parser.parse(line,source.source,line_number)
                            if isinstance(result,FixMessage):
                                stats['parsed_count']+=1; stats['message_count']+=1
                                messages.append((revision,result.source,result.line_number,result.end_line,result.delimiter,result.raw_message,result.begin_string,result.body_length,result.checksum,result.msg_type,result.msg_type_name,result.msg_seq_num,result.sender_comp_id,result.target_comp_id,result.sending_time,result.original_sending_time,result.poss_dup_flag,result.cl_ord_id,result.order_id,result.ord_status,result.side,result.symbol,result.text,result.encrypt_method,result.heart_bt_int,result.tags_json(),result.parse_status,json.dumps(result.warnings,ensure_ascii=False),int(result.session_eligible),result.new_seq_no,result.gap_fill_flag,result.ref_seq_num,result.ref_tag_id,result.ref_msg_type,result.session_reject_reason))
                                peak_messages=max(peak_messages,len(messages))
                            else:
                                stats['rejected_count']+=1; stats['malformed_count']+=1; stats['issue_count']+=1
                                issues.append((revision,result.source,result.line_number,result.end_line,result.raw_message,result.category,result.explanation))
                                peak_issues=max(peak_issues,len(issues))
                            if len(messages)>=self.limits.batch_size:
                                conn.executemany(_FIX_INSERT,messages); messages.clear()
                            if len(issues)>=self.limits.batch_size:
                                conn.executemany('INSERT INTO fix_issues(source_id,source,line_number,end_line,raw_message,category,explanation) VALUES (?,?,?,?,?,?,?)',issues); issues.clear()
                        if reader.digest.hexdigest()!=digest or reader.count!=size:
                            raise OSError('Source changed between fingerprint and parsing passes')
                    if messages: conn.executemany(_FIX_INSERT,messages)
                    if issues: conn.executemany('INSERT INTO fix_issues(source_id,source,line_number,end_line,raw_message,category,explanation) VALUES (?,?,?,?,?,?,?)',issues)
                    stats['state']='success' if stats['total_lines'] else 'empty'
                    if previous: conn.execute('UPDATE source_revisions SET active=0 WHERE id=?',(previous['id'],))
                    conn.execute('UPDATE source_revisions SET stats_json=?,active=1 WHERE id=?',(json.dumps(stats,sort_keys=True),revision))
                    source_ids.append(revision)
                conn.execute("UPDATE analysis_runs SET status='completed' WHERE id=?",(run_id,))
                published=all(json.loads(row[0]).get('total_lines',0)>0 for row in conn.execute('SELECT stats_json FROM source_revisions WHERE run_id=? AND active=1',(run_id,)))
                conn.commit()
            except (OSError,UnicodeError,sqlite3.Error,ValueError) as error:
                conn.rollback(); raise ImportFailure(current,error) from error
            except BaseException:
                conn.rollback(); raise
        return ImportResult(run_id,tuple(source_ids),reused,published,peak_messages,peak_issues)

    def fix_source(self,source_id):
        with self.connection() as conn:
            row=conn.execute('SELECT * FROM source_revisions WHERE id=?',(source_id,)).fetchone()
            if row is None: raise ValueError('Unknown source revision')
            options=json.loads(row['options_json'])
            if options.get('pipeline_version')!='fix44-v1': raise ValueError('Source revision is not FIX 4.4')
            return FixSourceSummary(row['id'],row['run_id'],row['source'],row['identity'],row['sha256'],row['byte_count'],json.loads(row['stats_json']))

    @staticmethod
    def _fix_source_scope(current_only):
        scope = """FROM source_revisions r JOIN analysis_runs a ON a.id=r.run_id
                   WHERE json_extract(r.options_json,'$.pipeline_version')='fix44-v1'"""
        if current_only:
            from .fix_investigation import RULES_VERSION
            return scope + """ AND EXISTS (
                SELECT 1 FROM fix_investigations i
                WHERE i.source_id=r.id AND i.status='complete' AND i.rules_version=?)""", (RULES_VERSION,)
        return scope, ()

    def count_fix_sources(self, *, current_only=False):
        """Count source revisions after applying the same eligibility as paging."""
        scope, args = self._fix_source_scope(current_only)
        with self.connection() as conn:
            return conn.execute('SELECT COUNT(*) ' + scope, args).fetchone()[0]

    def page_fix_sources(self,*,size=None,offset=0,current_only=False):
        """Return a bounded page of FIX source revisions and import metadata."""
        size=self.limits.preview_size if size is None else size
        if type(size) is not int or not 1<=size<=self.limits.max_page_size or type(offset) is not int or offset<0:
            raise ValueError('Invalid FIX source page request')
        scope, args = self._fix_source_scope(current_only)
        with self.connection() as conn:
            rows=conn.execute(
                'SELECT r.id,r.run_id,r.source,r.sha256,r.byte_count,r.stats_json,r.active,a.status AS run_status '
                + scope + ' ORDER BY r.source,r.id LIMIT ? OFFSET ?', (*args,size,offset))
            result=[]
            for row in rows:
                item=dict(row); item['stats']=json.loads(item.pop('stats_json')); item['active']=bool(item['active'])
                result.append(item)
            return result

    @staticmethod
    def _fix_session_details(conn, item):
        source_id, session_key = item['source_id'], item['session_key']
        pairs = []
        if item['identity_status'] != 'partial':
            pairs = [tuple(row) for row in conn.execute(
                '''SELECT DISTINCT sender_comp_id,target_comp_id FROM fix_messages
                   WHERE source_id=? AND fix_session_key(source_id,begin_string,sender_comp_id,target_comp_id)=?
                   ORDER BY sender_comp_id,target_comp_id''', (source_id, session_key))]
        item['direction_pairs'] = pairs
        item['directions'] = [format_fix_direction(pair) for pair in pairs]
        item['finding_counts'] = {row['finding_type']:row['n'] for row in conn.execute(
            'SELECT finding_type,COUNT(*) n FROM fix_findings WHERE source_id=? AND session_key=? GROUP BY finding_type ORDER BY finding_type',
            (source_id, session_key))}
        return item

    def fix_session_summary(self,source_id,session_key):
        """Return one session's identity, directions, and persisted finding counts."""
        self.fix_source(source_id)
        with self.connection() as conn:
            row=conn.execute('SELECT * FROM fix_sessions WHERE source_id=? AND session_key=?',(source_id,session_key)).fetchone()
            if row is None: return None
            return self._fix_session_details(conn, dict(row))

    @staticmethod
    def _fix_message_data(row):
        item = dict(row)
        item['tags'] = json.loads(item.pop('tags_json'))
        item['warnings'] = json.loads(item.pop('warnings_json'))
        # User stores may still contain an eligibility flag from an older parser.
        item['session_eligible'] = fix_sequence_eligible(item['msg_seq_num'], item['sender_comp_id'], item['target_comp_id'])
        return item

    def fix_message(self,source_id,message_id):
        """Return one source-owned FIX message with ordered tags and parser warnings."""
        self.fix_source(source_id)
        if type(message_id) is not int or message_id<1: raise ValueError('FIX message ID must be a positive integer')
        with self.connection() as conn:
            row=conn.execute('SELECT * FROM fix_messages WHERE source_id=? AND id=?',(source_id,message_id)).fetchone()
            if row is None: return None
            return self._fix_message_data(row)

    def analyze_fix_source(self,source_id,*,force=False):
        """Atomically replace deterministic derived sessions/findings for one revision."""
        from .fix_investigation import FixSessionAnalyzer, RULES_VERSION, session_identity
        self.fix_source(source_id)
        if type(force) is not bool: raise ValueError('force must be a boolean')
        with self.connection() as conn:
            prior=conn.execute('SELECT * FROM fix_investigations WHERE source_id=?',(source_id,)).fetchone()
            if prior and prior['rules_version']==RULES_VERSION and prior['status']=='complete' and not force:
                return FixInvestigationSummary(source_id,RULES_VERSION,'complete',prior['message_count'],prior['finding_count'],True)
            try:
                conn.execute('BEGIN IMMEDIATE')
                prior=conn.execute('SELECT * FROM fix_investigations WHERE source_id=?',(source_id,)).fetchone()
                if prior and prior['rules_version']==RULES_VERSION and prior['status']=='complete' and not force:
                    conn.rollback()
                    return FixInvestigationSummary(source_id,RULES_VERSION,'complete',prior['message_count'],prior['finding_count'],True)
                conn.execute('DELETE FROM fix_findings WHERE source_id=?',(source_id,))
                conn.execute('DELETE FROM fix_sessions WHERE source_id=?',(source_id,))
                conn.execute('DELETE FROM fix_investigations WHERE source_id=?',(source_id,))
                conn.execute('INSERT INTO fix_investigations VALUES (?,?,?,?,?,?)',(source_id,RULES_VERSION,'analyzing',datetime.now(timezone.utc).isoformat(),0,0))
                analyzer=FixSessionAnalyzer(source_id); finding_batch=[]; finding_count=0; message_count=0

                def touch_message(row):
                    key,status,endpoint_a,endpoint_b=session_identity(source_id,row['begin_string'],row['sender_comp_id'],row['target_comp_id'])
                    conn.execute('''INSERT INTO fix_sessions(source_id,session_key,identity_status,begin_string,endpoint_a,endpoint_b,message_count,issue_count,first_line,last_line,first_message_id,last_message_id)
                    VALUES (?,?,?,?,?,?,1,0,?,?,?,?) ON CONFLICT(source_id,session_key) DO UPDATE SET
                    message_count=fix_sessions.message_count+1,first_line=MIN(fix_sessions.first_line,excluded.first_line),
                    last_line=MAX(fix_sessions.last_line,excluded.last_line),first_message_id=COALESCE(fix_sessions.first_message_id,excluded.first_message_id),last_message_id=excluded.last_message_id''',
                    (source_id,key,status,row['begin_string'] if status!='partial' else None,endpoint_a,endpoint_b,row['line_number'],row['line_number'],row['id'],row['id']))

                def touch_issue(row):
                    conn.execute('''INSERT INTO fix_sessions(source_id,session_key,identity_status,begin_string,endpoint_a,endpoint_b,message_count,issue_count,first_line,last_line,first_message_id,last_message_id)
                    VALUES (?,'unassigned','partial',NULL,NULL,NULL,0,1,?,?,NULL,NULL)
                    ON CONFLICT(source_id,session_key) DO UPDATE SET issue_count=fix_sessions.issue_count+1,
                    first_line=MIN(fix_sessions.first_line,excluded.first_line),last_line=MAX(fix_sessions.last_line,excluded.last_line)''',
                    (source_id,row['line_number'],row['line_number']))

                def flush():
                    nonlocal finding_count
                    if finding_batch:
                        conn.executemany('''INSERT INTO fix_findings(source_id,session_key,direction_sender,direction_target,message_id,related_message_id,issue_id,source,line_number,finding_type,certainty,explanation,expected_sequence,observed_sequence,details_json,finding_key)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',finding_batch)
                        finding_count+=len(finding_batch); finding_batch.clear()

                def append(finding):
                    finding_batch.append((source_id,finding.session_key,finding.direction_sender,finding.direction_target,finding.message_id,finding.related_message_id,finding.issue_id,finding.source,finding.line_number,finding.finding_type,finding.certainty,finding.explanation,finding.expected_sequence,finding.observed_sequence,json.dumps(finding.details or {},ensure_ascii=False,sort_keys=True),finding.finding_key))

                for row in conn.execute('SELECT * FROM fix_messages WHERE source_id=? ORDER BY line_number,id',(source_id,)):
                    message_count+=1; touch_message(row)
                    for finding in analyzer.process_message(row): append(finding)
                    if len(finding_batch)>=self.limits.batch_size: flush()
                for row in conn.execute('SELECT * FROM fix_issues WHERE source_id=? ORDER BY line_number,id',(source_id,)):
                    touch_issue(row); append(analyzer.process_issue(row))
                    if len(finding_batch)>=self.limits.batch_size: flush()
                flush()
                conn.execute("UPDATE fix_investigations SET status='complete',analyzed_at=?,message_count=?,finding_count=? WHERE source_id=?",
                             (datetime.now(timezone.utc).isoformat(),message_count,finding_count,source_id))
                conn.execute(
                    "INSERT INTO store_settings(key,value) VALUES (?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (_FIX_GENERATION_KEY + source_id, uuid.uuid4().hex))
                conn.commit()
            except BaseException:
                conn.rollback(); raise
        return FixInvestigationSummary(source_id,RULES_VERSION,'complete',message_count,finding_count,False)

    def fix_investigation(self,source_id):
        self.fix_source(source_id)
        with self.connection() as conn:
            row=conn.execute('SELECT * FROM fix_investigations WHERE source_id=?',(source_id,)).fetchone()
            return dict(row) if row else None

    def current_fix_generation(self, source_id):
        """Identify current analysis, including v3 rows predating generation tokens."""
        from .fix_investigation import RULES_VERSION
        with self.connection() as conn:
            row = conn.execute(
                """SELECT s.value AS token, i.analyzed_at
                   FROM fix_investigations i LEFT JOIN store_settings s ON s.key=?
                   WHERE i.source_id=? AND i.status='complete' AND i.rules_version=?""",
                (_FIX_GENERATION_KEY + source_id, source_id, RULES_VERSION)).fetchone()
            return (row["token"], row["analyzed_at"]) if row is not None else None

    def current_fix_investigation(self, source_id, *, required=True):
        """Expose completed current results without changing derived state."""
        from .fix_investigation import RULES_VERSION
        analysis = self.fix_investigation(source_id)
        if analysis and analysis['status'] == 'complete' and analysis['rules_version'] == RULES_VERSION:
            return analysis
        if not required:
            return None
        refresh = 'Run fix refresh --database DATABASE_PATH --source SOURCE_REVISION_ID.'
        if analysis and analysis['rules_version'] != RULES_VERSION:
            raise ValueError(f'Stored FIX analysis uses an older rules version. {refresh}')
        if analysis and analysis['status'] == 'stale':
            raise ValueError(f'Stored FIX analysis is stale after metadata recovery. {refresh}')
        raise ValueError(f'No completed FIX analysis is available for this source revision. {refresh}')

    def count_fix_sessions(self,source_id):
        self.fix_source(source_id)
        with self.connection() as conn: return conn.execute('SELECT COUNT(*) FROM fix_sessions WHERE source_id=?',(source_id,)).fetchone()[0]

    def page_fix_sessions(self,source_id,*,size=None,offset=0,include_details=True):
        size=self.limits.preview_size if size is None else size; self.fix_source(source_id)
        if type(size) is not int or not 1<=size<=self.limits.max_page_size or type(offset) is not int or offset<0: raise ValueError('Invalid FIX session page request')
        with self.connection() as conn:
            rows=[dict(row) for row in conn.execute('SELECT * FROM fix_sessions WHERE source_id=? ORDER BY CASE identity_status WHEN \'identified_within_capture\' THEN 0 ELSE 1 END,endpoint_a,endpoint_b,session_key LIMIT ? OFFSET ?',(source_id,size,offset))]
            return [self._fix_session_details(conn, item) for item in rows] if include_details else rows

    @staticmethod
    def _fix_direction_filter(sender, target):
        if sender is None and target is None:
            return None
        if sender is None or target is None:
            raise ValueError('Both direction endpoints are required')
        direction = fix_direction(sender, target)
        if direction is None:
            raise ValueError('Direction endpoints must be nonempty and distinct')
        return direction

    @staticmethod
    def _fix_message_filters(source_id,*,session_key=None,direction_sender=None,direction_target=None,msg_type=None,sequence=None,finding_type=None):
        where=['m.source_id=?']; args=[source_id]
        if session_key=='unassigned': where.append('fix_has_direction(m.sender_comp_id,m.target_comp_id)=0')
        elif session_key is not None: where.append('fix_session_key(m.source_id,m.begin_string,m.sender_comp_id,m.target_comp_id)=?'); args.append(session_key)
        direction = Store._fix_direction_filter(direction_sender, direction_target)
        if direction is not None: where.extend(['m.sender_comp_id=?','m.target_comp_id=?']); args.extend(direction)
        if msg_type is not None: where.append('m.msg_type=?'); args.append(msg_type)
        if sequence is not None:
            if type(sequence) is not int or sequence<1: raise ValueError('Sequence filter must be a positive integer')
            where.append('m.msg_seq_num=?'); args.append(sequence)
        if finding_type is not None:
            where.append('EXISTS(SELECT 1 FROM fix_findings f WHERE f.source_id=m.source_id AND f.message_id=m.id AND f.finding_type=?)'); args.append(finding_type)
        return ' AND '.join(where),args

    def count_fix_messages(self,source_id,**filters):
        self.fix_source(source_id); where,args=self._fix_message_filters(source_id,**filters)
        with self.connection() as conn: return conn.execute('SELECT COUNT(*) FROM fix_messages m WHERE '+where,args).fetchone()[0]

    def count_fix_message_types(self, source_id, *, session_key=None, direction_sender=None, direction_target=None):
        self.fix_source(source_id)
        where, args = self._fix_message_filters(source_id, session_key=session_key,
                                               direction_sender=direction_sender, direction_target=direction_target)
        with self.connection() as conn:
            return conn.execute(
                "SELECT COUNT(DISTINCT m.msg_type) FROM fix_messages m WHERE m.msg_type<>'' AND " + where,
                args).fetchone()[0]

    def page_fix_message_types(self, source_id, *, size=None, offset=0, session_key=None,
                               direction_sender=None, direction_target=None):
        """Return a sorted page of distinct codes and one deterministic name per code."""
        size = self.limits.preview_size if size is None else size
        if type(size) is not int or not 1 <= size <= self.limits.max_page_size or type(offset) is not int or offset < 0:
            raise ValueError('Invalid FIX message type page request')
        self.fix_source(source_id)
        where, args = self._fix_message_filters(source_id, session_key=session_key,
                                               direction_sender=direction_sender, direction_target=direction_target)
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT m.msg_type, MIN(m.msg_type_name) AS msg_type_name FROM fix_messages m "
                "WHERE m.msg_type<>'' AND " + where + " GROUP BY m.msg_type ORDER BY m.msg_type LIMIT ? OFFSET ?",
                (*args, size, offset))
            return [dict(row) for row in rows]

    def _fix_finding_filters(self, source_id, *, session_key=None, finding_type=None,
                             direction_sender=None, direction_target=None):
        where = ['f.source_id=?']
        args = [source_id]
        if session_key is not None: where.append('f.session_key=?'); args.append(session_key)
        if finding_type is not None: where.append('f.finding_type=?'); args.append(finding_type)
        direction = self._fix_direction_filter(direction_sender, direction_target)
        if direction is not None: where.extend(['f.direction_sender=?','f.direction_target=?']); args.extend(direction)
        return ' AND '.join(where), args

    def count_fix_finding_types(self, source_id, *, session_key=None, direction_sender=None, direction_target=None):
        self.fix_source(source_id)
        where, args = self._fix_finding_filters(source_id, session_key=session_key,
                                               direction_sender=direction_sender, direction_target=direction_target)
        with self.connection() as conn:
            return conn.execute('SELECT COUNT(DISTINCT f.finding_type) FROM fix_findings f WHERE ' + where,
                                args).fetchone()[0]

    def page_fix_finding_types(self, source_id, *, size=None, offset=0, session_key=None,
                               direction_sender=None, direction_target=None):
        size = self.limits.preview_size if size is None else size
        if type(size) is not int or not 1 <= size <= self.limits.max_page_size or type(offset) is not int or offset < 0:
            raise ValueError('Invalid FIX finding type page request')
        self.fix_source(source_id)
        where, args = self._fix_finding_filters(source_id, session_key=session_key,
                                               direction_sender=direction_sender, direction_target=direction_target)
        with self.connection() as conn:
            return [row[0] for row in conn.execute(
                'SELECT DISTINCT f.finding_type FROM fix_findings f WHERE ' + where +
                ' ORDER BY f.finding_type LIMIT ? OFFSET ?', (*args, size, offset))]

    def count_fix_findings(self,source_id,*,session_key=None,finding_type=None,direction_sender=None,direction_target=None):
        self.fix_source(source_id)
        where, args = self._fix_finding_filters(source_id, session_key=session_key, finding_type=finding_type,
                                               direction_sender=direction_sender, direction_target=direction_target)
        with self.connection() as conn:
            return conn.execute('SELECT COUNT(*) FROM fix_findings f WHERE ' + where, args).fetchone()[0]

    def page_fix_findings(self,source_id,*,size=None,offset=0,session_key=None,finding_type=None,direction_sender=None,direction_target=None):
        size=self.limits.preview_size if size is None else size; self.fix_source(source_id)
        if type(size) is not int or not 1<=size<=self.limits.max_page_size or type(offset) is not int or offset<0: raise ValueError('Invalid FIX finding page request')
        where, args = self._fix_finding_filters(source_id, session_key=session_key, finding_type=finding_type,
                                               direction_sender=direction_sender, direction_target=direction_target)
        with self.connection() as conn:
            rows=conn.execute(
                '''SELECT f.*,COALESCE(m.raw_message,i.raw_message) AS raw_message,m.msg_type,m.msg_type_name,m.tags_json,m.warnings_json,
                          fix_sequence_eligible(m.msg_seq_num,m.sender_comp_id,m.target_comp_id) AS message_session_eligible,
                          rm.line_number AS related_message_line
                   FROM fix_findings f LEFT JOIN fix_messages m ON m.id=f.message_id
                   LEFT JOIN fix_messages rm ON rm.id=f.related_message_id LEFT JOIN fix_issues i ON i.id=f.issue_id
                   WHERE '''+where+' ORDER BY f.line_number,f.id LIMIT ? OFFSET ?',(*args,size,offset))
            result=[]
            for row in rows:
                item=dict(row); item['details']=json.loads(item.pop('details_json'))
                item['message_session_eligible'] = bool(item['message_session_eligible']) if item['message_id'] is not None else None
                if item.get('tags_json') is not None: item['tags']=json.loads(item.pop('tags_json')); item['warnings']=json.loads(item.pop('warnings_json'))
                else: item.pop('tags_json',None); item.pop('warnings_json',None)
                result.append(item)
            return result

    def findings_for_fix_message(self,source_id,message_id,*,size=None,offset=0):
        size=self.limits.preview_size if size is None else size; self.fix_source(source_id)
        if type(size) is not int or not 1<=size<=self.limits.max_page_size or type(offset) is not int or offset<0: raise ValueError('Invalid FIX finding page request')
        with self.connection() as conn:
            rows=conn.execute('SELECT * FROM fix_findings WHERE source_id=? AND message_id=? ORDER BY line_number,id LIMIT ? OFFSET ?',(source_id,message_id,size,offset))
            return [dict(row,details=json.loads(row['details_json'])) for row in rows]

    def page_fix_messages(self,source_ids,*,size=None,offset=0,session_key=None,direction_sender=None,direction_target=None,msg_type=None,sequence=None,finding_type=None):
        from itertools import islice
        size=self.limits.preview_size if size is None else size
        candidates=tuple(islice(source_ids,self.limits.max_sources+1))
        if len(candidates)>self.limits.max_sources:
            raise ValueError('FIX source revision count limit exceeded')
        ids=tuple(sorted(set(candidates)))
        if not ids or type(size) is not int or not 1<=size<=self.limits.max_page_size or type(offset) is not int or offset<0:
            raise ValueError('Invalid FIX message page request')
        for source_id in ids: self.fix_source(source_id)
        filters=(session_key,direction_sender,direction_target,msg_type,sequence,finding_type)
        if len(ids)!=1 and any(value is not None for value in filters): raise ValueError('FIX filters require one source revision')
        with self.connection() as conn:
            if any(value is not None for value in filters):
                where,args=self._fix_message_filters(ids[0],session_key=session_key,direction_sender=direction_sender,direction_target=direction_target,msg_type=msg_type,sequence=sequence,finding_type=finding_type)
                query='SELECT m.* FROM fix_messages m WHERE '+where+' ORDER BY m.line_number,m.id LIMIT ? OFFSET ?'; params=(*args,size,offset)
            else:
                query='SELECT * FROM fix_messages WHERE source_id IN ('+','.join('?' for _ in ids)+') ORDER BY source,line_number,id LIMIT ? OFFSET ?'; params=(*ids,size,offset)
            rows=conn.execute(query,params)
            return [self._fix_message_data(row) for row in rows]

    def page_fix_issues(self,source_id,*,size=None,offset=0):
        size=self.limits.preview_size if size is None else size
        self.fix_source(source_id)
        if type(size) is not int or not 1<=size<=self.limits.max_page_size or type(offset) is not int or offset<0:
            raise ValueError('Invalid FIX issue page request')
        with self.connection() as conn:
            return [dict(row) for row in conn.execute('SELECT id,source_id,source,line_number,end_line,raw_message,category,explanation FROM fix_issues WHERE source_id=? ORDER BY line_number,id LIMIT ? OFFSET ?',(source_id,size,offset))]

    def source(self,source_id):
        with self.connection() as conn:
            row=conn.execute('SELECT * FROM source_revisions WHERE id=?',(source_id,)).fetchone()
            if row is None: raise ValueError('Unknown source revision')
            return SourceSummary(row['id'],row['run_id'],row['source'],row['identity'],row['sha256'],row['byte_count'],json.loads(row['options_json']),json.loads(row['stats_json']))

    def run_sources(self,run_id):
        with self.connection() as conn:
            values=tuple(row[0] for row in conn.execute('SELECT id FROM source_revisions WHERE run_id=? AND active=1 ORDER BY source,identity LIMIT ?',(run_id,self.limits.max_sources+1)))
            if len(values)>self.limits.max_sources: raise ResourceLimitError('Run exceeds current source count limit')
            return values

    def source_history(self,run_id,*,size=None,offset=0):
        size=self.limits.preview_size if size is None else size
        if type(size) is not int or not 1<=size<=self.limits.max_page_size or type(offset) is not int or offset<0:
            raise ValueError('Invalid revision history page size/offset')
        with self.connection() as conn:
            return [dict(row) for row in conn.execute('SELECT id,run_id,identity,source,sha256,byte_count,active,stats_json FROM source_revisions WHERE run_id=? ORDER BY rowid DESC LIMIT ? OFFSET ?',(run_id,size,offset))]

    def published_sources(self):
        with self.connection() as conn:
            row=conn.execute("SELECT value FROM store_settings WHERE key='active_source_revision_ids'").fetchone()
            return tuple(json.loads(row[0])) if row else ()

    def page_legacy_archive(self,size=None,offset=0):
        size=self.limits.preview_size if size is None else size
        if type(size) is not int or not 1<=size<=self.limits.max_page_size or type(offset) is not int or offset<0:
            raise ValueError('Invalid legacy archive page size/offset')
        with self.connection() as conn:
            return [dict(row) for row in conn.execute("SELECT id,substr(file,1,1024) AS file,substr(date,1,64) AS date,substr(time,1,64) AS time,substr(level,1,64) AS level,substr(message,1,1024) AS message_preview FROM legacy_log_entries_archive ORDER BY id LIMIT ? OFFSET ?",(size,offset))]

    def list_runs(self,size=None,offset=0):
        size=self.limits.preview_size if size is None else size
        if type(size) is not int or not 1<=size<=self.limits.max_page_size or type(offset) is not int or offset<0:
            raise ValueError('Invalid run page size/offset')
        with self.connection() as conn:
            return [dict(row) for row in conn.execute('SELECT id,status,created_at FROM analysis_runs ORDER BY created_at DESC,id LIMIT ? OFFSET ?',(size,offset))]

    def view(self,source_ids,filters=FilterSpec()):
        from itertools import islice
        candidates=tuple(islice(source_ids,self.limits.max_sources+1))
        if len(candidates)>self.limits.max_sources: raise ValueError('Source revision count limit exceeded')
        ids=tuple(sorted(set(candidates)))
        if not ids or len(ids)>self.limits.max_sources: raise ValueError('Invalid source revision selection')
        sources=tuple(self.source(value) for value in ids)
        encoded=json.dumps([ids,filters.as_dict()],sort_keys=True,ensure_ascii=False)
        selection=hashlib.sha256(encoded.encode('utf-8')).hexdigest()
        with self.connection() as conn:
            if not conn.execute('SELECT 1 FROM selections WHERE id=?',(selection,)).fetchone():
                where=['e.source_id IN ('+','.join('?' for _ in ids)+')']; args=list(ids)
                if filters.start: where.append('e.ts_key>=?'); args.append(filters.start.isoformat(timespec='microseconds'))
                if filters.end: where.append('e.ts_key<=?'); args.append(filters.end.isoformat(timespec='microseconds'))
                if filters.severities is not None:
                    if filters.severities:
                        levels=sorted(level.value for level in filters.severities)
                        where.append('e.level IN ('+','.join('?' for _ in levels)+')'); args.extend(levels)
                    else: where.append('0')
                if filters.text:
                    where.append('instr(e.message,?)>0' if filters.case_sensitive else 'instr(unicode_casefold(e.message),?)>0')
                    args.append(filters.text if filters.case_sensitive else filters.text.casefold())
                try:
                    conn.execute('BEGIN IMMEDIATE')
                    conn.execute('INSERT OR IGNORE INTO selections VALUES (?,?,?)',(selection,json.dumps(ids),json.dumps(filters.as_dict(),sort_keys=True)))
                    conn.execute('INSERT OR IGNORE INTO selected_events SELECT ?,ROW_NUMBER() OVER (ORDER BY '+_ORDER+'),e.id,e.group_key FROM stored_events e WHERE '+' AND '.join(where),[selection,*args])
                    conn.execute("""INSERT OR IGNORE INTO selection_groups SELECT ?,s.group_key,e.group_id,e.level,e.signature,COUNT(*),MIN(e.ts_key),MAX(e.ts_key)
                    FROM selected_events s JOIN stored_events e ON e.id=s.event_id WHERE s.selection_id=? AND s.group_key IS NOT NULL GROUP BY s.group_key""",(selection,selection))
                    conn.commit()
                except BaseException: conn.rollback(); raise
        return StoredView(self,selection,sources,filters)

class StoredView:
    def __init__(self,store,selection_id,sources,filters):
        self.store=store; self.id=selection_id; self.sources=sources; self.filters=filters
        with store.connection() as conn:
            self.cache_number=conn.execute('SELECT rowid FROM selections WHERE id=?',(self.id,)).fetchone()[0]
            counts={Severity(row[0]):row[1] for row in conn.execute('SELECT e.level,COUNT(*) FROM selected_events s JOIN stored_events e ON e.id=s.event_id WHERE s.selection_id=? GROUP BY e.level',(self.id,))}
            self.counts={level:counts.get(level,0) for level in Severity}
            self.event_count=sum(self.counts.values())
            self.continuation_lines=conn.execute('SELECT COALESCE(SUM(e.end_line-e.start_line),0) FROM selected_events s JOIN stored_events e ON e.id=s.event_id WHERE s.selection_id=?',(self.id,)).fetchone()[0]
            self.group_count=conn.execute('SELECT COUNT(*) FROM selection_groups WHERE selection_id=?',(self.id,)).fetchone()[0]
    @property
    def error_count(self): return self.counts[Severity.ERROR]+self.counts[Severity.CRITICAL]
    @property
    def warning_count(self): return self.counts[Severity.WARNING]

    def _page(self,size,offset):
        size=self.store.limits.preview_size if size is None else size
        if type(size) is not int or not 1<=size<=self.store.limits.max_page_size or type(offset) is not int or offset<0:
            raise ValueError('Invalid page size or offset')
        return size,offset

    def _rows(self,sql,args):
        with self.store.connection() as conn:
            cursor=conn.execute(sql,args)
            while True:
                rows=cursor.fetchmany(self.store.limits.batch_size)
                if not rows: break
                for row in rows: yield dict(row)

    @staticmethod
    def event_row(row):
        stamp=datetime.fromisoformat(row['timestamp_utc'])
        return {'event_id':f"event-{row['position']:06d}",'source':row['source'],'line_number':row['start_line'],
                'start_line':row['start_line'],'end_line':row['end_line'],'timestamp_utc':row['timestamp_utc'],
                'original_timestamp':row['original_timestamp'],'timestamp_assumed':bool(row['timestamp_assumed']),
                'date':stamp.date().isoformat(),'time':stamp.time().isoformat(),'level':row['level'],
                'message':row['message'],'raw_text':row['raw_text'],'group_id':row['group_id']}

    def iter_events(self,*,group_key=None,source_id=None,size=None,offset=0,errors_only=False):
        sql='SELECT e.*,s.position FROM selected_events s JOIN stored_events e ON e.id=s.event_id WHERE s.selection_id=?'; args=[self.id]
        if group_key is not None: sql+=' AND s.group_key=?'; args.append(group_key)
        if source_id is not None:
            if source_id not in {source.id for source in self.sources}: raise ValueError('Source is outside investigation')
            sql+=' AND e.source_id=?'; args.append(source_id)
        if errors_only:
            sql+=" AND e.level IN ('ERROR','CRITICAL')"
        sql+=' ORDER BY s.position'
        if size is not None:
            size,offset=self._page(size,offset); sql+=' LIMIT ? OFFSET ?'; args.extend([size,offset])
        for row in self._rows(sql,args): yield self.event_row(row)

    def page_events(self,size=None,offset=0,*,group_key=None,source_id=None,errors_only=False):
        size,offset=self._page(size,offset)
        return list(self.iter_events(group_key=group_key,source_id=source_id,size=size,offset=offset,errors_only=errors_only))

    def iter_groups(self,size=None,offset=0):
        sql='SELECT * FROM selection_groups WHERE selection_id=? ORDER BY count DESC,first_seen,level,signature,group_key'; args=[self.id]
        if size is not None:
            size,offset=self._page(size,offset); sql+=' LIMIT ? OFFSET ?'; args.extend([size,offset])
        for row in self._rows(sql,args):
            row['first_seen_utc']=datetime.fromisoformat(row.pop('first_seen')).isoformat()
            row['last_seen_utc']=datetime.fromisoformat(row.pop('last_seen')).isoformat()
            row.pop('selection_id'); yield row

    def page_groups(self,size=None,offset=0):
        size,offset=self._page(size,offset)
        return list(self.iter_groups(size,offset))

    def iter_issues(self,source_id,*,size=None,offset=0):
        if source_id not in {source.id for source in self.sources}: raise ValueError('Source is outside investigation')
        sql='SELECT source,line_number,end_line,reason,raw_text FROM stored_issues WHERE source_id=? ORDER BY line_number,id'; args=[source_id]
        if size is not None:
            size,offset=self._page(size,offset); sql+=' LIMIT ? OFFSET ?'; args.extend([size,offset])
        yield from self._rows(sql,args)

    def examples(self,group_key):
        sql="""SELECT e.*,s.position FROM selected_events s JOIN stored_events e ON e.id=s.event_id
        WHERE s.selection_id=? AND s.group_key=? AND s.position IN
        (SELECT MIN(s2.position) FROM selected_events s2 JOIN stored_events e2 ON e2.id=s2.event_id
        WHERE s2.selection_id=? AND s2.group_key=? GROUP BY e2.message)
        ORDER BY s.position LIMIT 3"""
        return [self.event_row(row) for row in self._rows(sql,[self.id,group_key,self.id,group_key])]

    def iter_member_ids(self,group_key):
        for row in self._rows('SELECT position FROM selected_events WHERE selection_id=? AND group_key=? ORDER BY position',[self.id,group_key]):
            yield f"event-{row['position']:06d}"

    def iter_csv_events(self):
        sql="""SELECT e.*,s.position,g.signature AS group_signature,g.count AS group_count,
        g.first_seen AS group_first_seen,g.last_seen AS group_last_seen
        FROM selected_events s JOIN stored_events e ON e.id=s.event_id
        LEFT JOIN selection_groups g ON g.selection_id=s.selection_id AND g.group_key=s.group_key
        WHERE s.selection_id=? ORDER BY s.position"""
        for row in self._rows(sql,[self.id]):
            result=self.event_row(row)
            result.update(group_signature=row['group_signature'] or '',group_count=row['group_count'] or '',
                group_first_seen_utc=datetime.fromisoformat(row['group_first_seen']).isoformat() if row['group_first_seen'] else '',
                group_last_seen_utc=datetime.fromisoformat(row['group_last_seen']).isoformat() if row['group_last_seen'] else '')
            yield result
