from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from billing_index import BillingIndex,consume
from billing import Request, filter_requests

THREAD='12345678-1111-4111-8111-111111111111'
NOW='2026-11-11T01:00:00Z'

def meta():return dict(type='session_meta',timestamp=NOW,payload=dict(id=THREAD,cwd='/demo',model_provider='openai'))
def ctx(model='gpt-6.1-sol',turn='turn1'):
    return dict(type='turn_context',timestamp=NOW,payload=dict(turn_id=turn,model=model))
def event(identity='response1',**kwargs):
    payload=dict(response_id=identity,thread_id=THREAD,turn_id='turn1',usage=dict(input_tokens=1000,cached_input_tokens=700,output_tokens=10,total_tokens=1010))
    payload.update(kwargs)
    return dict(type='token_usage_record',timestamp=NOW,payload=payload)

def write(p,items,mode='w'):
    with p.open(mode,encoding='utf-8') as f:
        for item in items:f.write(json.dumps(item)+'\n')

class IndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.home=self.root/'home';(self.home/'sessions').mkdir(parents=True)
        self.log=self.home/'sessions'/'rollout-demo.jsonl';self.index=BillingIndex(self.root/'cache')
        write(self.log,[meta(),ctx(),event()])
    def scan(self):return self.index.scan(self.home)
    def test_request_record_and_context_model(self):
        result=self.scan();r=result['requests'][0]
        self.assertEqual(r.model,'gpt-6.1-sol');self.assertEqual(r.model_source,'turn_context')
    def test_no_snapshot_counted_as_request(self):
        write(self.log,[dict(type='event_msg',timestamp=NOW,payload=dict(type='token_count',info={'total_token_usage':{'total_tokens':9999999}}))],'a')
        r=self.scan();self.assertEqual(len(r['requests']),1);self.assertEqual(r['issues']['context_snapshots_ignored'],1)
    def test_duplicates_in_same_and_archived_copy(self):
        write(self.log,[event()],'a');(self.home/'archived_sessions').mkdir()
        (self.home/'archived_sessions'/'copy.jsonl').write_bytes(self.log.read_bytes())
        r=self.scan();self.assertEqual(len(r['requests']),1);self.assertEqual(r['issues']['duplicates'],3)
    def test_conflicting_request_removed_not_last_wins(self):
        write(self.log,[event(model='other')],'a')
        r=self.scan();self.assertFalse(r['requests']);self.assertEqual(r['issues']['conflicts_excluded'],1)
    def test_inherited_request_not_charged_to_child(self):
        write(self.log,[event('inherited',thread_id='parent')],'a')
        r=self.scan();self.assertEqual(len(r['requests']),1);self.assertEqual(r['issues']['inherited_or_unbound'],1)
    def test_inherited_meta_does_not_replace_owner(self):
        write(self.log,[dict(type='session_meta',timestamp=NOW,payload=dict(id='parent',model_provider='wrong')),event('r2')],'a')
        r=self.scan();self.assertEqual(len(r['requests']),2);self.assertEqual({x.provider for x in r['requests']},{'openai'})
    def test_model_switch_uses_matching_turn(self):
        write(self.log,[ctx('gpt-6-astra','turn2'),event('r2',turn_id='turn2'),event('r3',turn_id='turn1')],'a')
        data={r.response_id:r.model for r in self.scan()['requests']}
        self.assertEqual(data['r2'],'gpt-6-astra');self.assertEqual(data['r3'],'gpt-6.1-sol')
    def test_unknown_turn_model_not_just_latest_model(self):
        write(self.log,[event('r2',turn_id='not-seen')],'a')
        self.assertEqual(next(r for r in self.scan()['requests'] if r.response_id=='r2').model,'unknown')
    def test_append_incremental_no_rescan(self):
        first=self.scan();second=self.scan();self.assertEqual(second['issues']['bytes_read'],0)
        addition=json.dumps(event('r2'))+'\n'
        with self.log.open('a', encoding='utf-8', newline='') as f:f.write(addition)
        third=self.scan();self.assertEqual(len(third['requests']),2)
        self.assertEqual(third['issues']['bytes_read'],len(addition.encode()))
    def test_partial_line_waits_for_newline(self):
        self.scan();line=json.dumps(event('r2'))
        with self.log.open('a') as f:f.write(line[:-5])
        self.assertEqual(len(self.scan()['requests']),1)
        waiting=self.scan()
        self.assertEqual(waiting['issues']['bytes_read'],0)
        self.assertGreater(waiting['issues'].get('incomplete_files',0),0)
        with self.log.open('a') as f:f.write(line[-5:]+'\n')
        self.assertEqual(len(self.scan()['requests']),2)
    def test_rewrite_rescans_removes_deleted_requests(self):
        self.scan();write(self.log,[meta(),ctx(),event('new')])
        self.assertEqual([r.response_id for r in self.scan()['requests']],['new'])
    def test_deleted_file_not_left_in_totals(self):
        self.scan();self.log.unlink();self.assertEqual(len(self.scan()['requests']),0)
    def test_sensitive_message_body_not_saved(self):
        write(self.log,[dict(type='response_item',timestamp=NOW,payload={'role':'user','content':'PRIVATE_SECRET_NEVER_STORE'})],'a')
        self.scan();self.assertNotIn(b'PRIVATE_SECRET_NEVER_STORE',self.index.db.read_bytes())
    def test_symlink_not_followed(self):
        link=self.home/'sessions'/'link.jsonl'
        try:link.symlink_to(self.log)
        except OSError:self.skipTest('symlink permissions unavailable')
        self.assertEqual(self.scan()['issues']['unsafe_files'],1)
    def test_budget_reports_incomplete(self):
        r=self.index.scan(self.home,budget=100)
        self.assertGreater(r['issues'].get('incomplete_files',0),0)
        self.assertEqual(len(self.scan()['requests']),1)
    def test_cancel(self):
        import threading
        e=threading.Event();e.set()
        with self.assertRaises(InterruptedError):self.index.scan(self.home,stop=e)
    def imported(self,rid='import1',**extra):
        return dict(response_id=rid,time=NOW,provider='proxy',model='demo',thread_id=THREAD,
                    usage=dict(input_tokens=100,cached_input_tokens=60,output_tokens=20,total_tokens=120),**extra)
    def test_import_idempotence(self):
        p=self.root/'requests.json';p.write_text(json.dumps({'schema':'qingxu.requests.v1','requests':[self.imported()]}))
        self.assertEqual(self.index.import_file(p),1);self.assertEqual(self.index.import_file(p),0)
        self.assertEqual(len(self.scan()['requests']),2)

    def test_cached_records_resolve_current_project_identity_without_rescan(self):
        self.scan()
        database = self.home/'state.sqlite'
        with closing(sqlite3.connect(database)) as conn:
            conn.execute('CREATE TABLE threads (id TEXT, name TEXT, cwd TEXT, project_id TEXT, source TEXT)')
            conn.execute('CREATE TABLE projects (id TEXT, name TEXT)')
            conn.execute('INSERT INTO projects VALUES (?, ?)', ('project-a', '同名项目'))
            conn.execute('INSERT INTO threads VALUES (?, ?, ?, ?, ?)', (THREAD, '聊天', '/demo', 'project-a', 'user'))
            conn.commit()
        result = self.index.scan(self.home, database)
        self.assertEqual(result['issues']['bytes_read'], 0)
        self.assertEqual(result['requests'][0].app_project_id, 'project-a')
        with closing(sqlite3.connect(database)) as conn:
            conn.execute('UPDATE projects SET name=? WHERE id=?', ('新名称', 'project-a'))
            conn.commit()
        self.assertEqual(self.index.scan(self.home, database)['requests'][0].project, '新名称')

    def test_child_project_uses_only_unique_trusted_parent_without_rescan(self):
        children = ('child', 'other-project', 'multiple-parents', 'agent-parent', 'missing-child')
        for identity in children:
            header = meta()
            header['payload'].update(id=identity, agent_role='worker')
            write(self.home/'sessions'/f'{identity}.jsonl',
                  [header, ctx(), event('request-'+identity, thread_id=identity)])
        imported = self.imported('imported-child')
        imported.update(thread_id='child', role='child')
        input_file = self.root/'imported-child.json'
        input_file.write_text(json.dumps({'schema': 'qingxu.requests.v1', 'requests': [imported]}),
                              encoding='utf-8')
        self.assertEqual(self.index.import_file(input_file), 1)
        before = self.index.scan(self.home)
        self.assertTrue(all(not r.app_project_id for r in before['requests']))

        database = self.home/'state.sqlite'
        with closing(sqlite3.connect(database)) as conn:
            conn.executescript('''
                CREATE TABLE projects(id TEXT, name TEXT);
                CREATE TABLE threads(id TEXT, name TEXT, cwd TEXT, project_id TEXT,
                                     source TEXT, agent_role TEXT, thread_source TEXT);
                CREATE TABLE thread_spawn_edges(child_thread_id TEXT, parent_thread_id TEXT);
            ''')
            conn.executemany('INSERT INTO projects VALUES (?, ?)',
                             [('project-a', '甲项目'), ('project-b', '乙项目')])
            conn.executemany('INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, ?)', [
                ('parent-a', '父聊甲', '/parent-a', 'project-a', 'cli', None, 'user'),
                ('parent-b', '父聊乙', '/parent-b', 'project-b', 'cli', None, 'user'),
                ('worker-parent', '非人类父线程', '/worker', 'project-a', 'subagent', 'worker', None),
                ('child', '子聊', '/worktree', None, 'subagent', 'worker', None),
                ('other-project', '明确归属乙', '/other', 'project-b', 'subagent', 'worker', None),
                ('multiple-parents', '多父线程', '/shared', None, 'subagent', 'worker', None),
                ('agent-parent', '非人类父边', '/unassigned', None, 'subagent', 'worker', None),
            ])
            conn.executemany('INSERT INTO thread_spawn_edges VALUES (?, ?)', [
                ('child', 'parent-a'), ('other-project', 'parent-a'),
                ('multiple-parents', 'parent-a'), ('multiple-parents', 'parent-b'),
                ('agent-parent', 'worker-parent'), ('missing-child', 'parent-a'),
            ])
            conn.commit()

        result = self.index.scan(self.home, database)
        self.assertEqual(result['issues']['bytes_read'], 0)
        found = {r.response_id: r for r in result['requests']}
        self.assertEqual((found['request-child'].app_project_id, found['request-child'].project), ('project-a', '甲项目'))
        self.assertEqual((found['request-child'].title, found['request-child'].role, found['request-child'].cwd),
                         ('子聊', 'child', '/demo'))
        self.assertEqual(found['request-other-project'].app_project_id, 'project-b')
        self.assertEqual(found['request-multiple-parents'].app_project_id, '')
        self.assertEqual(found['request-agent-parent'].app_project_id, '')
        self.assertEqual(found['request-missing-child'].app_project_id, 'project-a')
        self.assertTrue(all(r.app_project_id == 'project-a' for r in result['requests']
                            if r.thread_id == 'child'))
        self.assertEqual(self.index.import_file(input_file), 0)

        isolated = self.root/'other-home'
        isolated.mkdir()
        isolated_index = BillingIndex(self.root/'other-cache')
        self.assertFalse(isolated_index.scan(isolated, database)['requests'])

    def test_import_validation_atomic(self):
        p=self.root/'requests.json';p.write_text(json.dumps({'schema':'qingxu.requests.v1','requests':[self.imported(),{'response_id':'broken'}]}))
        with self.assertRaises(ValueError):self.index.import_file(p)
        self.assertEqual(len(self.scan()['requests']),1)
    def test_import_conflict_rolls_back_all(self):
        p=self.root/'requests.json';p.write_text(json.dumps({'schema':'qingxu.requests.v1','requests':[self.imported()]}));self.index.import_file(p)
        changed=self.imported();changed['model']='different'
        p.write_text(json.dumps({'schema':'qingxu.requests.v1','requests':[self.imported('new'),changed]}))
        with self.assertRaises(ValueError):self.index.import_file(p)
        self.assertEqual(len(self.scan()['requests']),2)
    def test_empty_import_not_success(self):
        p=self.root/'requests.json';p.write_text('{"schema":"qingxu.requests.v1","requests":[]}')
        with self.assertRaises(ValueError):self.index.import_file(p)
    def test_source_scope_is_separate(self):
        self.scan();other=self.root/'other';other.mkdir()
        self.assertFalse(self.index.scan(other)['requests'])
    def test_oversize_record_excluded(self):
        huge=event('huge');huge['payload']['extra']='x'*1100000
        write(self.log,[huge],'a')
        r=self.scan();self.assertEqual(len(r['requests']),1);self.assertEqual(r['issues']['oversize_requests'],1)

    def test_matching_duplicate_can_enrich_reported_status(self):
        write(self.log,[event(status='success',reported_cost_usd='0.25',duration_ms=1000)],'a')
        result=self.scan();self.assertEqual(len(result['requests']),1)
        self.assertEqual(result['requests'][0].status,'success')
        self.assertEqual(result['requests'][0].reported_cost_usd,'0.25')

    def test_conflicting_duplicate_times_and_status_are_excluded(self):
        item=event();item['timestamp']='2026-11-11T02:00:00Z'
        write(self.log,[item],'a');self.assertEqual(self.scan()['issues']['conflicts_excluded'],1)
        write(self.log,[meta(),ctx(),event(status='success'),event(status='error')])
        self.assertFalse(self.scan()['requests'])

    def test_oversized_body_drains_across_budget_then_indexes_next_request(self):
        from billing_index import MAX_LINE
        self.scan()
        with self.log.open('a') as f:
            f.write('x'*(MAX_LINE*2+50)+'\n')
            f.write(json.dumps(event('after-large'))+'\n')
        first=self.index.scan(self.home,budget=MAX_LINE)
        self.assertEqual(len(first['requests']),1)
        second=self.scan();self.assertEqual(len(second['requests']),2)
        self.assertEqual(second['issues']['oversize_other_lines'],1)

    def test_snapshot_missing_is_read_only_and_old_ledger_unchanged(self):
        absent=self.root/'not-created'
        self.assertIsNone(BillingIndex.query_snapshot(absent,self.home))
        self.assertFalse(absent.exists())
        self.assertIsNone(BillingIndex.query_snapshot(self.index.directory,self.home))
        result=self.scan()
        old_bytes=self.index.db.read_bytes()
        receipt=self.index.publish_snapshot(self.home,result)
        self.assertEqual(self.index.db.read_bytes(),old_bytes)
        found=BillingIndex.query_snapshot(self.index.directory,self.home)
        self.assertEqual(found['requests'],result['requests'])
        self.assertEqual(found['source'],str(self.home))
        self.assertEqual(found['as_of_utc'],result['synced_at'])
        self.assertEqual(found['generation'],receipt['generation'])
        self.assertEqual(found['snapshot_size'],1)
        self.assertEqual(found['schema_version'],1)
        self.assertEqual(found['issues'],result['issues'])

    def test_snapshot_only_accepts_sealed_same_source_load(self):
        result=self.scan()
        with self.assertRaises(ValueError):self.index.publish_snapshot(self.home,dict(result))
        with self.assertRaises(ValueError):self.index.publish_snapshot(self.root,result)
        other=BillingIndex(self.root/'other-cache')
        with self.assertRaises(ValueError):other.publish_snapshot(self.home,result)
        result['requests'].append(Request.from_dict(self.imported('not-verified')))
        result['issues']['forged']=1
        self.index.publish_snapshot(self.home,result)
        found=BillingIndex.query_snapshot(self.index.directory,self.home)
        self.assertEqual([r.response_id for r in found['requests']],['response1'])
        self.assertNotIn('forged',found['issues'])

    def test_snapshot_matches_verified_filters_and_deserializes_only_limit(self):
        beginning=datetime(2026,11,11,1,tzinfo=timezone.utc)
        items=[meta(),ctx()]
        for i in range(150):
            item=event('r%03d'%i)
            item['timestamp']=(beginning+timedelta(seconds=i)).isoformat()
            items.append(item)
        duplicate=event('duplicate')
        conflict=event('conflict')
        items.extend((duplicate,duplicate,conflict,event('conflict',model='different')))
        write(self.log,items)
        header=meta();header['payload'].update(id='other',cwd='/other')
        write(self.home/'sessions'/'other.jsonl',[header,ctx('other-model'),event('other-request',thread_id='other')])
        p=self.root/'import.json'
        imported=self.imported('unassigned');imported['thread_id']='unknown'
        p.write_text(json.dumps({'schema':'qingxu.requests.v1','requests':[imported]}),encoding='utf-8')
        self.index.import_file(p)
        database=self.home/'state.sqlite'
        with closing(sqlite3.connect(database)) as con:
            con.executescript('CREATE TABLE projects(id TEXT,name TEXT); CREATE TABLE threads(id TEXT,name TEXT,cwd TEXT,project_id TEXT,source TEXT);')
            con.executemany('INSERT INTO projects VALUES (?,?)',[('p1','项目一'),('p2','项目二')])
            con.executemany('INSERT INTO threads VALUES (?,?,?,?,?)',[(THREAD,'甲','/demo','p1','cli'),('other','乙','/other','p2','cli')])
            con.commit()
        result=self.index.scan(self.home,database)
        self.assertGreater(result['issues']['duplicates'],0)
        self.assertEqual(result['issues']['conflicts_excluded'],1)
        self.index.publish_snapshot(self.home,result)
        cases=({}, {'provider':'openai'}, {'model':'other-model'}, {'app_project_id':'p1'},
               {'cwd':'/other','unassigned_only':False}, {'thread_id':'other'}, {'unassigned_only':True},
               {'start_at':beginning+timedelta(seconds=40),'end_at':beginning+timedelta(seconds=60)})
        for constraints in cases:
            with self.subTest(constraints=constraints):
                expected=filter_requests(result['requests'],**constraints)
                with patch.object(Request,'from_dict',wraps=Request.from_dict) as decoded:
                    found=BillingIndex.query_snapshot(self.index.directory,self.home,database=database,limit=7,**constraints)
                self.assertEqual(found['requests'],expected[:7])
                self.assertEqual(decoded.call_count,len(expected[:7]))
                self.assertNotIn('conflict',[r.response_id for r in found['requests']])
        self.assertEqual(BillingIndex.query_snapshot(self.index.directory,self.home,database=database,limit=0)['requests'],[])
        with self.assertRaises(ValueError):BillingIndex.query_snapshot(self.index.directory,self.home,limit=-1)
        with self.assertRaises(ValueError):BillingIndex.query_snapshot(self.index.directory,self.home,start_at=datetime(2026,1,1))
        with self.assertRaises(ValueError):BillingIndex.query_snapshot(self.index.directory,self.home,start_at=beginning,end_at=beginning-timedelta(seconds=1))

    def test_snapshot_cancel_rolls_back_and_reader_sees_previous_generation(self):
        previous=self.scan();self.index.publish_snapshot(self.home,previous)
        before=BillingIndex.query_snapshot(self.index.directory,self.home)
        write(self.log,[event('new-%04d'%i) for i in range(600)],'a')
        updated=self.scan()
        class CancelAfterBatch:
            def __init__(self):self.calls=0
            def is_set(self):
                self.calls+=1
                return self.calls>=3
        with self.assertRaises(InterruptedError):self.index.publish_snapshot(self.home,updated,stop=CancelAfterBatch())
        unchanged=BillingIndex.query_snapshot(self.index.directory,self.home)
        self.assertEqual(unchanged['generation'],before['generation'])
        self.assertEqual(unchanged['requests'],before['requests'])

        entered=threading.Event();release=threading.Event();failures=[]
        class PauseDuringBatch:
            def __init__(self):self.calls=0
            def is_set(self):
                self.calls+=1
                if self.calls==3:
                    entered.set()
                    if not release.wait(10):raise RuntimeError('test publisher timed out')
                return False
        def publish():
            try:self.index.publish_snapshot(self.home,updated,stop=PauseDuringBatch())
            except BaseException as exc:failures.append(exc)
        worker=threading.Thread(target=publish)
        worker.start()
        try:
            self.assertTrue(entered.wait(10))
            during=BillingIndex.query_snapshot(self.index.directory,self.home)
            self.assertEqual(during['generation'],before['generation'])
            self.assertEqual(during['requests'],before['requests'])
        finally:
            release.set();worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertFalse(failures)
        after=BillingIndex.query_snapshot(self.index.directory,self.home)
        self.assertNotEqual(after['generation'],before['generation'])
        self.assertEqual(after['snapshot_size'],len(updated['requests']))

    def test_snapshot_future_schema_not_read_or_overwritten(self):
        result=self.scan();self.index.publish_snapshot(self.home,result)
        path=self.index._snapshot_path(self.index.directory)
        with closing(sqlite3.connect(path)) as con:
            self.assertEqual(con.execute('PRAGMA journal_mode=DELETE').fetchone()[0].lower(),'delete')
            con.execute('PRAGMA user_version=2');con.commit()
        self.assertIsNone(BillingIndex.query_snapshot(self.index.directory,self.home))
        with self.assertRaises(ValueError):self.index.publish_snapshot(self.home,result)
        with closing(sqlite3.connect(path)) as con:
            self.assertEqual(con.execute('PRAGMA user_version').fetchone()[0],2)
            self.assertEqual(con.execute('PRAGMA journal_mode').fetchone()[0].lower(),'delete')

    def test_snapshot_unchanged_result_reuses_rows_and_updates_diagnostics(self):
        first=self.scan();initial=self.index.publish_snapshot(self.home,first)
        self.assertFalse(initial['reused'])
        second=self.scan();self.assertEqual(second['issues']['bytes_read'],0)
        class StopBeforeCommit:
            def __init__(self):self.calls=0
            def is_set(self):
                self.calls+=1
                return self.calls>=3
        with self.assertRaises(InterruptedError):self.index.publish_snapshot(self.home,second,stop=StopBeforeCommit())
        self.assertEqual(BillingIndex.query_snapshot(self.index.directory,self.home)['as_of_utc'],first['synced_at'])
        updated=self.index.publish_snapshot(self.home,second)
        self.assertTrue(updated['reused'])
        self.assertEqual(updated['generation'],initial['generation'])
        found=BillingIndex.query_snapshot(self.index.directory,self.home)
        self.assertEqual(found['issues'],second['issues'])
        self.assertEqual(found['as_of_utc'],second['synced_at'])
        self.assertEqual(found['requests'],second['requests'])
        with self.assertRaises(ValueError):self.index.publish_snapshot(self.home,first)
        self.assertEqual(BillingIndex.query_snapshot(self.index.directory,self.home)['as_of_utc'],second['synced_at'])

        # A v1 snapshot from an older build has no digest and must be safely rebuilt once.
        path=self.index._snapshot_path(self.index.directory)
        with closing(sqlite3.connect(path)) as con:
            con.execute('DROP TABLE snapshot_digest');con.commit()
        third=self.scan();rebuilt=self.index.publish_snapshot(self.home,third)
        self.assertFalse(rebuilt['reused'])
        self.assertEqual(BillingIndex.query_snapshot(self.index.directory,self.home)['requests'],third['requests'])

    def test_snapshot_refreshes_on_new_event_and_relevant_project_mapping(self):
        database=self.home/'state.sqlite'
        with closing(sqlite3.connect(database)) as con:
            con.executescript('CREATE TABLE projects(id TEXT,name TEXT); CREATE TABLE threads(id TEXT,name TEXT,cwd TEXT,project_id TEXT,source TEXT);')
            con.executemany('INSERT INTO projects VALUES (?,?)',[('p1','原项目'),('p2','不相关项目')])
            con.executemany('INSERT INTO threads VALUES (?,?,?,?,?)',[(THREAD,'甲','/demo','p1','cli'),('unused','乙','/unused','p2','cli')])
            con.commit()
        first=self.index.scan(self.home,database);published=self.index.publish_snapshot(self.home,first)
        with closing(sqlite3.connect(database)) as con:
            con.execute('UPDATE projects SET name=? WHERE id=?',('无关改名','p2'));con.commit()
        irrelevant=self.index.scan(self.home,database)
        reused=self.index.publish_snapshot(self.home,irrelevant)
        self.assertTrue(reused['reused']);self.assertEqual(reused['generation'],published['generation'])
        with closing(sqlite3.connect(database)) as con:
            con.execute('UPDATE projects SET name=? WHERE id=?',('项目已改名','p1'));con.commit()
        changed=self.index.scan(self.home,database)
        remapped=self.index.publish_snapshot(self.home,changed)
        self.assertFalse(remapped['reused']);self.assertNotEqual(remapped['generation'],published['generation'])
        found=BillingIndex.query_snapshot(self.index.directory,self.home,database=database)
        self.assertEqual(found['requests'][0].project,'项目已改名')
        write(self.log,[event('new')],'a')
        newer=self.index.scan(self.home,database)
        changed_rows=self.index.publish_snapshot(self.home,newer)
        self.assertFalse(changed_rows['reused'])
        self.assertEqual(BillingIndex.query_snapshot(self.index.directory,self.home,database=database)['snapshot_size'],2)

    def test_snapshot_binds_chat_database_and_preserves_separate_generations(self):
        db_a=self.home/'a.sqlite';db_b=self.home/'b.sqlite'
        for database,project_id,name in ((db_a,'p1','项目甲'),(db_b,'p2','项目乙')):
            with closing(sqlite3.connect(database)) as con:
                con.executescript('CREATE TABLE projects(id TEXT,name TEXT); CREATE TABLE threads(id TEXT,name TEXT,cwd TEXT,project_id TEXT,source TEXT);')
                con.execute('INSERT INTO projects VALUES (?,?)',(project_id,name))
                con.execute('INSERT INTO threads VALUES (?,?,?,?,?)',(THREAD,'聊天','/demo',project_id,'cli'))
                con.commit()
        older_a=self.index.scan(self.home,db_a)
        newer_b=self.index.scan(self.home,db_b)
        b=self.index.publish_snapshot(self.home,newer_b)
        self.assertIsNone(BillingIndex.query_snapshot(self.index.directory,self.home,database=db_a))
        self.assertIsNone(BillingIndex.query_snapshot(self.index.directory,self.home))
        self.assertIsNone(BillingIndex.query_snapshot(self.index.directory,self.home,database=self.home/'c.sqlite'))
        self.index.publish_snapshot(self.home,older_a)
        found_b=BillingIndex.query_snapshot(self.index.directory,self.home,database=db_b)
        found_a=BillingIndex.query_snapshot(self.index.directory,self.home,database=db_a)
        self.assertEqual(found_b['generation'],b['generation'])
        self.assertEqual(found_b['requests'][0].project,'项目乙')
        self.assertEqual(found_a['requests'][0].project,'项目甲')
        self.assertEqual(found_a['requests'][0].app_project_id,'p1')
        newer_a=self.index.scan(self.home,db_a)
        fresh_a=self.index.publish_snapshot(self.home,newer_a)
        with self.assertRaises(ValueError):self.index.publish_snapshot(self.home,older_a)
        self.assertEqual(BillingIndex.query_snapshot(self.index.directory,self.home,database=db_a)['generation'],fresh_a['generation'])
        self.assertEqual(BillingIndex.query_snapshot(self.index.directory,self.home,database=db_b)['generation'],b['generation'])


if __name__=='__main__':unittest.main()
