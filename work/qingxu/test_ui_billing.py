"""Real Tk checks on synthetic request metadata; no real user files touched."""
import _tkinter
from concurrent.futures import Future
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import gc
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import threading
import time
import tkinter as tk
from tkinter import font, ttk
import unittest
from unittest.mock import patch

from billing import Request, quote
from billing_index import BillingIndex, zstd
from ui_billing import BillingPanel, PriceEditor
from test_billing import request
from test_billing_index import meta,ctx,event,write


class BillingGuiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name)/'home';(self.home/'sessions').mkdir(parents=True)
        self.root=tk.Tk();self.root.geometry('1000x800+0+0')
        self.previous_scaling = float(self.root.tk.call('tk', 'scaling'))
        self.root.tk.call('tk', 'scaling', 144 / 72)
        families = set(font.families(self.root))
        family = next((name for name in ('Microsoft YaHei UI', 'Noto Sans CJK SC') if name in families),
                      'TkDefaultFont')
        font.nametofont('TkDefaultFont', root=self.root).configure(family=family, size=10)
        style=ttk.Style(self.root);style.theme_use('clam')
        style.configure('.',font='TkDefaultFont');style.configure('Card.TFrame',background='white')
        self.app=SimpleNamespace(root=self.root,data_root=Path(self.tmp.name)/'data',
                prefs={'codex_home':str(self.home)},relay=SimpleNamespace(settings={'chat_db':str(self.home/'state.sqlite')}),
                chat={'chat_id':'t1','path':'/project'},font_family=family)
        self.panel=BillingPanel(self.root,self.app);self.panel.pack(fill='both',expand=True)
        self.now=datetime.now(timezone.utc).replace(microsecond=0)
        self.r1=request(time=(self.now-timedelta(hours=1)).isoformat(),status='success',tokens_per_second=20,ttft_ms=1500)
        self.r2=request(response_id='r2',time=(self.now-timedelta(days=1)).isoformat(),model='gpt-6-astra',status='error')
        self.panel.set_result({'requests':[self.r1,self.r2],'issues':{}})
        self.root.update_idletasks()
    def tearDown(self):
        self.root.tk.call('tk', 'scaling', self.previous_scaling)
        self.root.destroy()
        self.panel.executor.shutdown(wait=True,cancel_futures=True)
        del self.panel,self.app,self.root
        gc.collect()

    def wait_for_sync(self):
        deadline=time.monotonic()+15
        while self.panel.future is not None and time.monotonic()<deadline:
            self.root.update();time.sleep(.015)
        self.assertIsNone(self.panel.future)
    def test_default_summary_matches_rows(self):
        self.assertEqual(self.panel.stats['requests'],2)
        self.assertEqual(self.panel.stats['priced'],2)
        self.assertEqual(self.panel.tables.select(),str(self.panel.tab_frames['request']))
        self.panel.tables.select(self.panel.tab_frames['model']);self.root.update()
        self.assertEqual(len(self.panel.trees['model'].get_children()),2)
    def test_filter_reconciles_kpis_chart_and_tables(self):
        self.panel.model.set('gpt-6-astra');self.panel.apply_filters()
        self.assertEqual(self.panel.stats['requests'],1)
        self.assertEqual(sum(s['requests'] for _,s in self.panel.date_rows),1)
        self.assertEqual(len(self.panel.trees['request'].get_children()),1)

    def test_project_filter_and_drill_use_verified_identity(self):
        first = replace(self.r1, app_project_id='project-a')
        worktree = replace(self.r2, app_project_id='project-a', cwd='/another/worktree')
        other = replace(first, response_id='same-name-other', app_project_id='project-b')
        unassigned = replace(first, response_id='unassigned', app_project_id='')
        self.panel.set_result({'requests':[first, worktree, other, unassigned], 'issues':{}})
        self.app.chat['app_project_id']='project-a'
        self.panel.scope.set('当前项目');self.panel.apply_filters()
        self.assertEqual(self.panel.stats['requests'], 2)
        self.assertIn('项目归属未确认', self.panel.notice.get())
        self.app.chat['app_project_id']=''
        self.panel.apply_filters()
        self.assertEqual(self.panel.stats['requests'], 1)
        self.assertEqual(self.panel.filtered[0].response_id, 'unassigned')
        self.panel.scope.set('全部项目');self.panel.apply_filters()
        self.panel.tables.select(self.panel.tab_frames['project']);self.root.update()
        tree = self.panel.trees['project']
        other_row = next(iid for iid, (ident, _) in self.panel.row_objects['project'].items()
                         if ident[0] == 'project:project-b')
        tree.selection_set(other_row);self.panel.drill('project')
        self.assertIn('1 条请求', self.panel.detail_text.get())

    def test_file_limit_discloses_incomplete_scope(self):
        self.panel.set_result({'requests':[self.r1], 'issues':{'file_limit_reached':1}})
        self.assertIn('范围可能不完整', self.panel.notice.get())
    def test_compressed_failures_disclose_incomplete_scope(self):
        self.panel.set_result({'requests':[self.r1], 'issues':{'compressed_unavailable':1}})
        self.assertIn('范围可能不完整', self.panel.notice.get())
        self.assertIn('Python 3.11–3.13 需安装 backports.zstd', self.panel.notice.get())
        self.panel.set_result({'requests':[self.r1], 'issues':{'compressed_read_errors':1}})
        self.assertIn('范围可能不完整', self.panel.notice.get())
        self.assertIn('压缩归档损坏或截断，未纳入统计', self.panel.notice.get())
        self.panel.set_result({'requests':[self.r1], 'issues':{'compressed_files_unsupported':1}})
        self.assertIn('范围可能不完整', self.panel.notice.get())
    def test_daily_drill_keeps_selected_date(self):
        d=self.now.date().isoformat();self.panel.tz.set('UTC');self.panel.select_day(d)
        self.assertEqual(self.panel.start.get(),d);self.assertEqual(self.panel.end.get(),d)
        self.assertEqual(self.panel.tables.select(),str(self.panel.tab_frames['request']))
    def test_provider_model_double_click_drill(self):
        self.panel.tables.select(self.panel.tab_frames['model']);self.root.update()
        tree=self.panel.trees['model'];iid=tree.get_children()[0]
        ident,_=self.panel.row_objects['model'][iid];tree.selection_set(iid)
        self.panel.drill('model')
        self.assertEqual(self.panel.provider.get(),ident[0]);self.assertEqual(self.panel.model.get(),ident[1])
    def test_unknown_price_visible_not_zero(self):
        self.panel.set_result({'requests':[request(time=self.now.isoformat(),model='not-priced')],'issues':{}})
        self.assertEqual(self.panel.kpis['cost'][1].cget('text'),'—')
        self.assertIn('1 条价格或用量未知',self.panel.notice.get())
    def test_zero_and_missing_usage_not_confused(self):
        self.panel.set_result({'requests':[request(time=self.now.isoformat(),usage=None,status='error')],'issues':{}})
        self.assertEqual(self.panel.kpis['tokens'][1].cget('text'),'—')
        self.assertEqual(self.panel.stats['requests'],1)
    def test_missing_timing_status_displayed_unknown(self):
        self.panel.set_result({'requests':[request(time=self.now.isoformat())],'issues':{}})
        self.panel.tables.select(self.panel.tab_frames['model']);self.root.update()
        vals=self.panel.trees['model'].item('model-0','values')
        self.assertEqual(vals[4:7],('—','—','—'))
    def test_all_export_not_only_page(self):
        rows=[request(response_id=str(i),time=self.now.isoformat()) for i in range(150)]
        self.panel.set_result({'requests':rows,'issues':{}})
        self.assertEqual(len(self.panel.trees['request'].get_children()),100)
        self.panel.turn_page(1);self.assertEqual(len(self.panel.trees['request'].get_children()),50)
        target=Path(self.tmp.name)/'out.csv'
        with patch('ui_billing.filedialog.asksaveasfilename',return_value=str(target)):self.panel.export()
        self.assertEqual(len(target.read_text(encoding='utf-8').splitlines()),151)
    def test_no_automatic_worker_until_tab_activated(self):
        self.assertIsNone(self.panel.future)
    def test_narrow_filters_not_cut(self):
        self.root.geometry('730x620');self.root.update()
        b=self.panel.refresh_button
        self.assertLessEqual(b.winfo_rootx()+b.winfo_width(),self.root.winfo_rootx()+self.root.winfo_width())
        self.assertGreaterEqual(b.winfo_width(),b.winfo_reqwidth())

    def test_filter_controls_fit_at_windows_dpi_scales(self):
        self.panel.toggle_advanced(True)
        controls = list(self.panel.period_button.master.winfo_children()) + list(self.panel.extra_filters.winfo_children())
        self.root.geometry('730x620')
        for dpi in (96, 144, 192):
            with self.subTest(dpi=dpi):
                self.root.tk.call('tk', 'scaling', dpi / 72)
                ttk.Style(self.root).configure('.', font=('Microsoft YaHei UI', 10))
                self.root.update()
                left, top = self.panel.winfo_rootx(), self.panel.winfo_rooty()
                right, bottom = left + self.panel.winfo_width(), top + self.panel.winfo_height()
                for control in controls:
                    with self.subTest(control=str(control)):
                        self.assertTrue(control.winfo_ismapped())
                        self.assertGreaterEqual(control.winfo_rootx(), left)
                        self.assertLessEqual(control.winfo_rootx() + control.winfo_width(), right)
                        self.assertGreaterEqual(control.winfo_rooty(), top)
                        self.assertLessEqual(control.winfo_rooty() + control.winfo_height(), bottom)

    def test_short_panel_scrolls_focused_filters_into_view(self):
        self.panel.toggle_advanced(True)
        self.root.tk.call('tk', 'scaling', 192 / 72)
        ttk.Style(self.root).configure('.', font=('Microsoft YaHei UI', 10))
        self.root.geometry('730x152')
        self.root.update()
        self.assertTrue(self.panel._filters_in_canvas)
        controls=list(self.panel.period_button.master.winfo_children()) + list(self.panel.extra_filters.winfo_children())
        canvas=self.panel.canvas
        for control in controls:
            with self.subTest(control=str(control)):
                control.event_generate('<FocusIn>');self.root.update()
                x=control.winfo_rootx()-canvas.winfo_rootx()
                y=control.winfo_rooty()-canvas.winfo_rooty()
                self.assertGreaterEqual(x,0)
                self.assertGreaterEqual(y,0)
                self.assertLessEqual(x+control.winfo_width(),canvas.winfo_width())
                self.assertLessEqual(y+control.winfo_height(),canvas.winfo_height())
        canvas.yview_moveto(0);self.root.update()
        before=canvas.yview()
        unrelated=ttk.Label(self.root)
        self.panel._wheel(SimpleNamespace(widget=unrelated,delta=-120,num=0))
        self.assertEqual(canvas.yview(),before)
        self.panel._wheel(SimpleNamespace(widget=controls[0],delta=-120,num=0))
        self.assertGreater(canvas.yview()[0],before[0])

    def test_custom_minutes_filter_inclusive_end_and_day_drill_reset(self):
        rows=[request(response_id=str(i),time='2026-11-11T'+t+'Z') for i,t in enumerate(
            ('12:29:59','12:30:00','14:15:59','14:16:00'))]
        self.panel.period.set('自定义');self.panel.tz.set('UTC')
        self.panel.start.set('2026-11-11');self.panel.end.set('2026-11-11')
        self.panel.start_time.set('12:30');self.panel.end_time.set('14:15')
        self.panel.set_result({'requests':rows,'issues':{}})
        self.assertEqual([r.response_id for r in self.panel.filtered],['1','2'])
        self.panel._apply_period()
        self.assertEqual((self.panel.start_time.get(),self.panel.end_time.get()),('12:30','14:15'))
        self.panel.follow_now.set(True);self.panel.select_day('2026-11-11')
        self.assertEqual((self.panel.start_time.get(),self.panel.end_time.get()),('00:00','23:59'))
        self.assertFalse(self.panel.follow_now.get())
        self.assertEqual(len(self.panel.filtered),4)

    def test_first_request_row_not_clipped_at_150_percent(self):
        self.root.geometry('790x680');self.root.update()
        self.panel.canvas.yview_moveto(0);self.root.update()
        tree=self.panel.trees['request']
        row=tree.get_children()[0]
        x,y,w,h=tree.bbox(row)
        viewport=self.panel.canvas
        self.assertGreaterEqual(tree.winfo_rooty()+y,viewport.winfo_rooty())
        self.assertLessEqual(tree.winfo_rooty()+y+h,viewport.winfo_rooty()+viewport.winfo_height())

    def test_pricing_save_actions_pinned_at_small_height(self):
        win=PriceEditor(self.panel);win.geometry('720x650');self.root.update()
        def descend(node):
            for w in node.winfo_children():
                yield w;yield from descend(w)
        button=next(w for w in descend(win) if isinstance(w,ttk.Button) and w.cget('text')=='备份并保存单价')
        self.assertTrue(button.winfo_ismapped())
        self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),win.winfo_rooty()+win.winfo_height())
        win.destroy()
    def test_price_editor_changes_calculation_after_save(self):
        old=self.panel.stats['cost']
        win=PriceEditor(self.panel);win.tree.selection_set('1');win.choose()
        win.vars['input'].set('100');win.save();self.root.update()
        self.assertGreater(self.panel.stats['cost'],old)
        self.assertTrue(self.panel.price_store.path.is_file())
    def test_price_editor_preserves_source_without_field_edits(self):
        win=PriceEditor(self.panel);win.tree.selection_set('1');win.choose()
        win.allow.set(False);win.save()
        self.assertTrue(self.panel.prices['rates'][1]['source'].startswith('https:'))
    def test_source_change_clears_amount_and_pending_result(self):
        pending=Future();pending.set_result({'requests':[self.r1],'issues':{}})
        self.panel.future=pending;self.panel.source=str(self.home)
        self.app.prefs['codex_home']=str(self.home/'new')
        self.panel.source_changed();self.panel._poll()
        self.assertFalse(self.panel.requests)
        self.assertIn('丢弃旧',self.panel.sync_text.get())
    def test_real_async_scan_uses_isolated_log(self):
        write(self.home/'sessions'/'r.jsonl',[meta(),ctx(),event()])
        self.panel.refresh()
        self.wait_for_sync()
        self.assertEqual(len(self.panel.requests),1)

    def test_first_page_uses_verified_snapshot_while_scan_is_blocked(self):
        path=self.home/'sessions'/'r.jsonl'
        write(path,[meta(),ctx(),event('verified')])
        index=BillingIndex(self.panel._index_directory(str(self.home)))
        index.publish_snapshot(str(self.home),index.scan(self.home,self.home/'state.sqlite'))
        write(path,[event('new')],mode='a')
        started=threading.Event()
        release=threading.Event()

        class BlockedScan(BillingIndex):
            def scan(self,*args,**kwargs):
                started.set()
                release.wait()  # The test releases this in both success and failure paths.
                return super().scan(*args,**kwargs)

        self.panel.result=None
        self.panel.requests=[]
        self.panel.period.set('全部')
        try:
            with patch('ui_billing.BillingIndex',BlockedScan):
                self.panel.activate()
                deadline=time.monotonic()+30
                while (self.panel.snapshot_as_of is None or not started.is_set()) and time.monotonic()<deadline:
                    self.root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT)
                    time.sleep(.005)
                self.assertTrue(started.is_set())
                self.assertIsNotNone(self.panel.snapshot_as_of)
                self.assertIsNotNone(self.panel.future)
                self.assertFalse(self.panel.future.done())
                self.assertEqual([r.response_id for r in self.panel.row_objects['request'].values()],['verified'])
                self.assertTrue(all(value.cget('text')=='—' for _,value,_,_ in self.panel.kpis.values()))
                self.assertIn('正在核对',self.panel.page_label.cget('text'))
                release.set()
                self.wait_for_sync()
            self.assertIsNone(self.panel.snapshot_as_of)
            self.assertEqual(self.panel.stats['requests'],2)
            self.assertEqual({r.response_id for r in self.panel.row_objects['request'].values()},{'verified','new'})
        finally:
            release.set()

    def _check_empty_snapshot_while_syncing(self, *, available=True, fail=False, nondefault_sort=False):
        started,release=threading.Event(),threading.Event()
        painted=threading.Event()
        scan_observed=[]
        scan_times=[]
        paint_probes=[]
        self.addCleanup(release.set)
        row=self.r1
        now=self.now

        class ControlledIndex(BillingIndex):
            @staticmethod
            def query_snapshot(_directory,home,**_options):
                return ({'source':home,'as_of_utc':now.isoformat(),
                         'issues':{'file_limit_reached':1},'requests':[]} if available else None)
            def scan(self,*args,**kwargs):
                scan_observed.append(painted.is_set())
                scan_times.append(time.monotonic())
                started.set()
                if not release.wait(10):raise TimeoutError('test did not release scan')
                if fail:raise OSError('synthetic sync failure')
                return {'issues':{}}
            def load(self,*args,**kwargs):
                return {'requests':[row],'issues':{}}

        panel=self.panel
        panel.result=None
        panel.requests=[]
        panel.period.set('全部')
        if nondefault_sort:panel.sort_keys['request']=('model',True)
        release_scan=panel._release_initial_scan
        def track_release(presented=None):
            title=panel.chart_title
            if '暂无 · 核对中' in title.cget('text'):
                paint_probes.append((title.winfo_ismapped(),title.winfo_rooty(),title.winfo_height(),
                                     panel.canvas.winfo_rooty(),panel.canvas.winfo_height()))
                if (title.winfo_ismapped() and panel.canvas.winfo_height()>1
                        and title.winfo_rooty()>=panel.canvas.winfo_rooty()
                        and title.winfo_rooty()+title.winfo_height()<=panel.canvas.winfo_rooty()+panel.canvas.winfo_height()):
                    painted.set()
            return release_scan(presented)
        try:
            with patch('ui_billing.BillingIndex',ControlledIndex), \
                    patch.object(panel,'_release_initial_scan',side_effect=track_release):
                # This action starts from an already displayed application.
                self.root.update()
                panel.pack_forget()
                self.root.update()
                panel.pack(fill='both',expand=True)
                activated=time.monotonic()
                panel.activate()
                deadline=time.monotonic()+10
                while not started.is_set() and time.monotonic()<deadline:
                    self.root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT)
                    time.sleep(.005)
                self.assertTrue(started.is_set())
                self.assertLess(scan_times[0]-activated,5)
                if available and not scan_observed[0]:
                    # The standalone fixture does not install Workbench's
                    # production theme; allow only the bounded fallback here.
                    self.assertGreaterEqual(scan_times[0]-activated,.65,str(paint_probes))
                while 'first_page' in panel.calculations and time.monotonic()<deadline:
                    self.root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT)
                    time.sleep(.005)
                self.assertNotIn('first_page',panel.calculations)
                self.assertIsNotNone(panel.pending_request_filter)
                self.assertFalse(panel.trees['request'].get_children())
                self.assertTrue(all(value.cget('text')=='—' for _,value,_,_ in panel.kpis.values()))
                if available:
                    self.assertIsNotNone(panel.snapshot_as_of)
                    self.assertIn('快照暂无记录',panel.page_label.cget('text'))
                    self.assertIn('正在核对',panel.notice.get())
                    self.assertIn('尚未完成',panel.notice.get())
                    self.assertIn('范围可能不完整',panel.notice.get())
                    self.assertIn(panel.snapshot_as_of,panel.chart_title.cget('text'))
                else:
                    self.assertIsNone(panel.snapshot_as_of)
                    self.assertNotIn('暂无记录',panel.page_label.cget('text'))
                with patch('ui_billing.filedialog.asksaveasfilename') as dialog:
                    panel.export()
                    dialog.assert_not_called()
                panel.turn_page(1)
                self.assertEqual(panel.page,0)
                release.set()
                self.wait_for_sync()
            if fail:
                self.assertTrue(panel.sync_failed)
                self.assertIn('同步失败',panel.chart_title.cget('text'))
                self.assertIn('同步失败',panel.notice.get())
                self.assertIsNotNone(panel.pending_request_filter)
                self.assertTrue(all(value.cget('text')=='—' for _,value,_,_ in panel.kpis.values()))
            else:
                self.assertIsNone(panel.pending_request_filter)
                self.assertIsNone(panel.snapshot_as_of)
                self.assertEqual(panel.stats['requests'],1)
                self.assertEqual([r.response_id for r in panel.row_objects['request'].values()],
                                 [row.response_id])
        finally:
            release.set()

    def test_empty_verified_snapshot_is_provisional_until_sync_succeeds(self):
        self._check_empty_snapshot_while_syncing()

    def test_missing_snapshot_does_not_claim_no_records(self):
        self._check_empty_snapshot_while_syncing(available=False)

    def test_empty_verified_snapshot_preserves_sync_failure(self):
        self._check_empty_snapshot_while_syncing(fail=True)

    def test_empty_snapshot_with_nondefault_sort_remains_provisional_and_fails_safely(self):
        self._check_empty_snapshot_while_syncing(fail=True,nondefault_sort=True)

    def test_nonempty_snapshot_with_nondefault_sort_is_not_presented(self):
        panel=self.panel
        panel.active=True
        panel.result=None
        panel.requests=[]
        panel.period.set('全部')
        panel.sort_keys['request']=('model',True)
        snapshot={'source':str(self.home),'as_of_utc':self.now.isoformat(),
                  'issues':{},'requests':[self.r1]}
        with patch.object(BillingIndex,'query_snapshot',return_value=snapshot):
            panel.apply_filters()
            deadline=time.monotonic()+10
            while 'first_page' in panel.calculations and time.monotonic()<deadline:
                self.root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT)
                time.sleep(.005)
        self.assertNotIn('first_page',panel.calculations)
        self.assertIsNone(panel.snapshot_as_of)
        self.assertIsNotNone(panel.pending_request_filter)
        self.assertFalse(panel.trees['request'].get_children())
        panel.source,panel.source_db=panel._source()
        panel.future=Future()
        panel.future.set_exception(OSError('synthetic sync failure'))
        panel._poll()
        self.assertTrue(panel.sync_failed)
        self.assertIn('同步失败',panel.chart_title.cget('text'))
        self.assertNotIn('暂无记录',panel.page_label.cget('text'))
        self.assertFalse(panel.trees['request'].get_children())

    def _check_replaced_snapshot_release_job_is_cancelled(self, *, make_timer):
        panel=self.panel
        panel.active=True
        panel.result=None
        panel.requests=[]
        panel.period.set('全部')
        presented=threading.Event()
        panel.snapshot_presented=presented
        panel.snapshot_release_deadline=time.monotonic()+10
        calls=[]
        def query(_directory,home,**options):
            calls.append(options.get('provider',''))
            return {'source':home,'as_of_utc':self.now.isoformat(),'issues':{},'requests':[]}
        def complete_query():
            deadline=time.monotonic()+5
            while not panel.calculations['first_page'][0].done() and time.monotonic()<deadline:
                time.sleep(.005)
            self.assertTrue(panel.calculations['first_page'][0].done())
            if panel.calculation_job is not None:
                panel.after_cancel(panel.calculation_job)
                panel.calculation_job=None
            panel._receive_calculations()
        def scheduled(identifier):
            return identifier in self.root.tk.splitlist(self.root.tk.call('after','info'))
        with patch.object(BillingIndex,'query_snapshot',side_effect=query):
            panel.apply_filters()
            complete_query()
            old=panel.snapshot_release_job
            self.assertTrue(old and scheduled(old))
            if make_timer:
                panel._cancel_snapshot_release()
                with patch.object(panel.canvas,'winfo_height',return_value=1):
                    panel._release_after_preview(presented,panel.snapshot_release_deadline)
                old=panel.snapshot_release_job
                self.assertTrue(old and scheduled(old))
            panel.provider.set('synthetic-other-provider')
            panel.apply_filters()
            self.assertFalse(scheduled(old))
            complete_query()
            current=panel.snapshot_release_job
            self.assertTrue(current and scheduled(current))
            self.assertNotEqual(current,old)
            self.assertEqual(calls,['','synthetic-other-provider'])
            panel.destroy()
            self.assertTrue(presented.is_set())
            self.assertFalse(scheduled(old))
            self.assertFalse(scheduled(current))
            self.root.update()

    def test_new_snapshot_completion_cancels_old_idle_before_destroy(self):
        self._check_replaced_snapshot_release_job_is_cancelled(make_timer=False)

    def test_new_snapshot_completion_cancels_old_timer_before_destroy(self):
        self._check_replaced_snapshot_release_job_is_cancelled(make_timer=True)

    def _check_stale_empty_snapshot(self, *, change_source):
        entered,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        calls=[]
        now=self.now

        def query(_directory,home,**_options):
            calls.append(home)
            if len(calls)==1:
                entered.set()
                if not release.wait(10):raise TimeoutError('test did not release snapshot')
                return {'source':home,'as_of_utc':now.isoformat(),'issues':{},'requests':[]}
            return None

        panel=self.panel
        panel.active=True
        panel.result=None
        panel.requests=[]
        panel.period.set('全部')
        try:
            with patch.object(BillingIndex,'query_snapshot',side_effect=query):
                panel.apply_filters()
                self.assertTrue(entered.wait(5))
                if change_source:
                    self.app.prefs['codex_home']=str(self.home/'other')
                    panel.source_changed()
                else:
                    panel.provider.set('synthetic-other-provider')
                    panel.apply_filters()
                release.set()
                deadline=time.monotonic()+10
                while 'first_page' in panel.calculations and time.monotonic()<deadline:
                    self.root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT)
                    time.sleep(.005)
                self.assertNotIn('first_page',panel.calculations)
            self.assertIsNone(panel.snapshot_as_of)
            self.assertNotIn('快照暂无记录',panel.page_label.cget('text'))
            self.assertFalse(panel.trees['request'].get_children())
            self.assertEqual(len(calls),1 if change_source else 2)
        finally:
            release.set()

    def test_stale_empty_snapshot_does_not_override_new_filter(self):
        self._check_stale_empty_snapshot(change_source=False)

    def test_stale_empty_snapshot_does_not_override_new_source(self):
        self._check_stale_empty_snapshot(change_source=True)

    def test_snapshot_waits_for_current_caption_width_before_scan(self):
        panel=self.panel
        presented=threading.Event()
        panel.snapshot_presented=presented
        panel.snapshot_as_of='11-29 12:00'
        title=panel.chart_title
        title.configure(text='截至 11-29 12:00 · 暂无 · 核对中')
        deadline=time.monotonic()+1
        with patch.object(title,'winfo_ismapped',return_value=True), \
                patch.object(panel.canvas,'winfo_rooty',return_value=0), \
                patch.object(panel.canvas,'winfo_height',return_value=1000), \
                patch.object(title,'winfo_rooty',return_value=10), \
                patch.object(title,'winfo_height',return_value=20), \
                patch.object(title,'winfo_reqwidth',return_value=1):
            with patch.object(title,'winfo_width',return_value=1):
                panel._release_after_preview(presented,deadline)
            self.assertFalse(presented.is_set())
            self.assertIsNotNone(panel.snapshot_release_job)
            panel._cancel_snapshot_release()
            with patch.object(title,'winfo_width',return_value=1000):
                panel._release_after_preview(presented,deadline)
            self.assertTrue(presented.is_set())

    def test_snapshot_error_releases_scan_after_ui_processing(self):
        started=threading.Event()
        row=self.r1
        class FaultIndex(BillingIndex):
            @staticmethod
            def query_snapshot(*_args,**_kwargs):
                raise OSError('synthetic snapshot failure')
            def scan(self,*_args,**_kwargs):
                started.set()
                return {'issues':{}}
            def load(self,*_args,**_kwargs):
                return {'requests':[row],'issues':{}}
        self.panel.result=None
        self.panel.requests=[]
        self.panel.period.set('全部')
        with patch('ui_billing.BillingIndex',FaultIndex):
            self.panel.activate()
            deadline=time.monotonic()+10
            while not started.is_set() and time.monotonic()<deadline:
                self.root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT)
                time.sleep(.005)
            self.assertTrue(started.is_set())
            self.wait_for_sync()
        self.assertEqual(self.panel.stats['requests'],1)

    def test_slow_snapshot_has_bounded_scan_wait(self):
        entered,release,started=threading.Event(),threading.Event(),threading.Event()
        self.addCleanup(release.set)
        row=self.r1
        class SlowIndex(BillingIndex):
            @staticmethod
            def query_snapshot(*_args,**_kwargs):
                entered.set()
                if not release.wait(10):raise TimeoutError('test did not release snapshot')
                return None
            def scan(self,*_args,**_kwargs):
                started.set()
                return {'issues':{}}
            def load(self,*_args,**_kwargs):
                return {'requests':[row],'issues':{}}
        self.panel.result=None
        self.panel.requests=[]
        self.panel.period.set('全部')
        try:
            with patch('ui_billing.BillingIndex',SlowIndex):
                self.panel.activate()
                self.assertTrue(entered.wait(5))
                # Do not pump Tk: the existing 0.85-second fallback must work
                # even when the preview query or UI event loop is delayed.
                self.assertTrue(started.wait(3))
                release.set()
                self.wait_for_sync()
            self.assertEqual(self.panel.stats['requests'],1)
        finally:
            release.set()

    def test_source_change_releases_waiting_scan_without_reading_old_source(self):
        entered,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        scans=[]
        class DelayedIndex(BillingIndex):
            @staticmethod
            def query_snapshot(*_args,**_kwargs):
                entered.set()
                if not release.wait(10):raise TimeoutError('test did not release snapshot')
                return None
            def scan(self,*_args,**_kwargs):
                scans.append('old')
                return {'issues':{}}
        self.panel.result=None
        self.panel.requests=[]
        try:
            with patch('ui_billing.BillingIndex',DelayedIndex):
                self.panel.activate()
                self.assertTrue(entered.wait(5))
                self.app.prefs['codex_home']=str(self.home/'other')
                self.panel.source_changed()
                release.set()
                self.wait_for_sync()
            self.assertFalse(scans)
            self.assertIsNone(self.panel.snapshot_as_of)
            self.assertFalse(self.panel.requests)
        finally:
            release.set()

    def test_sync_failure_labels_snapshot_and_blocks_paging(self):
        snapshot_rows=list(self.panel.trees['request'].get_children())
        self.panel.snapshot_as_of='11-26 20:00'
        self.panel.pending_request_filter=('test-source',)
        self.panel.source,self.panel.source_db=self.panel._source()
        self.panel.future=Future()
        self.panel.future.set_exception(OSError('读取失败'))
        self.panel._poll()
        self.assertIn('同步失败',self.panel.chart_title.cget('text'))
        self.assertIn('仅显示上次快照',self.panel.page_label.cget('text'))
        self.assertEqual(list(self.panel.trees['request'].get_children()),snapshot_rows)
        self.panel.turn_page(1)
        self.assertEqual(self.panel.page,0)
        self.assertIsNotNone(self.panel.pending_request_filter)

        self.panel.active=True
        self.panel.result=None
        snapshot={'source':self.panel.source,'as_of_utc':self.now.isoformat(),
                  'issues':{},'requests':[self.r1]}
        with patch.object(BillingIndex,'query_snapshot',return_value=snapshot):
            self.panel.period.set('全部')
            self.panel.apply_filters()
            deadline=time.monotonic()+30
            while self.panel.snapshot_as_of is None and time.monotonic()<deadline:
                self.root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT)
                time.sleep(.005)
        self.assertIsNotNone(self.panel.snapshot_as_of)
        self.assertIn('同步失败',self.panel.chart_title.cget('text'))
        self.assertIn('仅显示上次快照',self.panel.page_label.cget('text'))
        self.assertIsNone(self.panel.future)

    def test_pending_snapshot_uses_current_price_table(self):
        started=threading.Event()
        release=threading.Event()
        calls=[]
        row=self.r1
        panel=self.panel
        panel.active=True
        panel.result=None
        panel.requests=[]
        old=panel.prices

        def read_snapshot(_directory,home,**_options):
            calls.append(home)
            if len(calls)==1:
                started.set()
                if not release.wait(10):
                    raise TimeoutError('test did not release the old price query')
            return {'source':home,'as_of_utc':self.now.isoformat(),'issues':{},'requests':[row]}

        with patch.object(BillingIndex,'query_snapshot',side_effect=read_snapshot), \
                patch.object(panel,'_draw_table',wraps=panel._draw_table) as draw:
            try:
                panel.apply_filters()
                self.assertTrue(started.wait(5))
                rates=[{**rate,'input':'100'} for rate in old['rates']]
                panel.prices={**old,'rates':rates}
                panel.apply_filters()
            finally:
                release.set()
            deadline=time.monotonic()+10
            while not draw.called and time.monotonic()<deadline:
                self.root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT)
                time.sleep(.005)
            self.assertEqual(draw.call_count,1)
            self.assertEqual(len(calls),2)
            self.assertNotEqual(quote(row,old).amount,quote(row,panel.prices).amount)
            self.assertEqual(draw.call_args.kwargs['preview_costs'],[quote(row,panel.prices).amount])

    @unittest.skipIf(zstd is None,'Python Zstandard decoder is unavailable')
    def test_real_compressed_archive_syncs_multiple_batches(self):
        items=[meta(),ctx(),event('request-a'),event('request-b'),event('request-c')]
        source=b''.join((json.dumps(item)+'\n').encode('utf-8') for item in items)
        (self.home/'sessions'/'synthetic.jsonl.zst').write_bytes(zstd.compress(source))
        calls=[]
        class SmallBudgetIndex(BillingIndex):
            def scan(self,*args,**kwargs):
                calls.append(('scan',kwargs.get('include_requests')))
                return super().scan(*args,budget=128,**kwargs)
            def load(self,*args,**kwargs):
                calls.append(('load',None))
                return super().load(*args,**kwargs)
        with patch('ui_billing.BillingIndex',SmallBudgetIndex):
            self.panel.refresh()
            self.wait_for_sync()
        self.assertGreater(len(calls),2)
        self.assertEqual(calls[-1],('load',None))
        self.assertEqual(sum(item[0]=='load' for item in calls),1)
        self.assertTrue(all(not include for kind,include in calls if kind=='scan'))
        self.assertEqual({r.response_id for r in self.panel.requests},
                         {'request-a','request-b','request-c'})
        self.assertGreater(self.panel.result['issues']['sync_batches'],1)
        self.assertFalse(self.panel.result['issues'].get('resume_required'))
        self.panel.tz.set('UTC');self.panel.period.set('自定义');self.panel._apply_period()
        self.panel.start.set('2026-11-11');self.panel.end.set('2026-11-11');self.panel.apply_filters()
        self.assertEqual(self.panel.stats['requests'],3)

    def test_refresh_worker_does_not_capture_widgets(self):
        pending=Future()
        with patch.object(self.panel.executor,'submit',return_value=pending) as submit:
            self.panel.refresh()
            work=submit.call_args.args[0]
        self.assertFalse(any(isinstance(cell.cell_contents,tk.Misc) for cell in work.__closure__))
        pending.cancel()

    def test_refresh_continues_batches_and_imports_only_once(self):
        calls=[];r1=self.r1
        def scan(home,db,*,stop,include_requests):
            calls.append(('scan',threading.get_ident(),include_requests))
            return {'issues':{'resume_required':len(calls)<4,'bytes_read':100}}
        def load(home,db,issues,*,stop=None):
            calls.append(('load',threading.get_ident()))
            return {'requests':[r1],'issues':dict(issues)}
        def import_file(path):
            calls.append(('import',threading.get_ident()))
            return 1
        index=SimpleNamespace(scan=scan,load=load,import_file=import_file)
        with patch('ui_billing.BillingIndex',return_value=index):
            self.panel.refresh('ledger.json')
            self.wait_for_sync()
        self.assertEqual([c[0] for c in calls],['import','scan','scan','scan','load'])
        self.assertTrue(all(c[1]!=threading.get_ident() for c in calls))
        self.assertTrue(all(not c[2] for c in calls if c[0]=='scan'))
        self.assertEqual(self.panel.result['issues']['bytes_read'],300)
        self.assertEqual(self.panel.result['issues']['sync_batches'],3)
        self.assertEqual(self.panel.result['imported'],1)
        self.assertIn('3 批',self.panel.sync_text.get())

    def test_source_change_stops_batch_loop(self):
        started=threading.Event();release=threading.Event();calls=[];r1=self.r1
        self.addCleanup(release.set)
        def scan(home,db,*,stop,include_requests):
            calls.append('scan');started.set()
            if not release.wait(10):raise TimeoutError('test did not release scan')
            return {'issues':{'resume_required':1,'bytes_read':100}}
        def load(*args):
            calls.append('load')
            return {'requests':[r1],'issues':{}}
        index=SimpleNamespace(scan=scan,load=load)
        with patch('ui_billing.BillingIndex',return_value=index):
            self.panel.refresh()
            self.assertTrue(started.wait(10))
            self.app.prefs['codex_home']=str(self.home/'new')
            self.panel.source_changed();release.set()
            self.wait_for_sync()
        self.assertEqual(calls,['scan'])
        self.assertFalse(self.panel.requests)
        self.assertIn('丢弃旧',self.panel.sync_text.get())

    def test_source_change_starts_new_scan_only_after_old_worker_stops(self):
        started=threading.Event();release=threading.Event();calls=[];r1=self.r1
        self.addCleanup(release.set)
        def old_scan(home,db,*,stop,include_requests):
            calls.append('old');started.set()
            if not release.wait(10):raise TimeoutError('test did not release scan')
            return {'issues':{'resume_required':1,'bytes_read':100}}
        def new_scan(home,db,*,stop,include_requests):
            if not release.is_set():raise AssertionError('old worker did not finish')
            calls.append('new')
            return {'issues':{'resume_required':0,'bytes_read':10}}
        def new_load(home,db,issues,*,stop=None):
            calls.append('load')
            return {'requests':[r1],'issues':dict(issues)}
        old=SimpleNamespace(scan=old_scan)
        new=SimpleNamespace(scan=new_scan,load=new_load)
        with patch('ui_billing.BillingIndex',side_effect=[old,new]):
            self.panel.refresh()
            self.assertTrue(started.wait(10))
            self.app.prefs['codex_home']=str(self.home/'new')
            self.panel.source_changed();self.panel.activate();release.set()
            self.wait_for_sync()
        self.assertEqual(calls,['old','new','load'])
        self.assertEqual(self.panel.result['issues']['bytes_read'],10)

    def test_zero_progress_stops_automatic_retry_and_warns(self):
        calls=[];r1=self.r1
        def scan(home,db,*,stop,include_requests):
            calls.append('scan')
            return {'issues':{'resume_required':1,'bytes_read':0,'compressed_read_errors':1}}
        def load(home,db,issues,*,stop=None):
            calls.append('load')
            return {'requests':[r1],'issues':dict(issues)}
        index=SimpleNamespace(scan=scan,load=load)
        with patch('ui_billing.BillingIndex',return_value=index):
            self.panel.refresh()
            self.wait_for_sync()
        self.assertEqual(calls,['scan','load'])
        self.assertEqual(self.panel.result['issues']['continuation_stalled'],1)
        self.assertIn('范围可能不完整',self.panel.notice.get())
    def test_reset_filters(self):
        self.panel.model.set('gpt-6-astra');self.panel.scope.set('当前会话');self.panel.reset()
        self.assertEqual(self.panel.model.get(),'全部模型');self.assertEqual(self.panel.scope.get(),'全部项目')
    def test_kpi_switches_chart_metric(self):
        self.panel.select_metric('tokens');self.assertEqual(self.panel.chart.metric,'tokens')
    def test_request_details_open(self):
        self.panel.request_detail(self.r1);self.root.update()
        dialogs=[c for c in self.panel.winfo_children() if isinstance(c,tk.Toplevel)]
        self.assertEqual(len(dialogs),1)
        body=next(w for frame in dialogs[0].winfo_children() for w in frame.winfo_children() if isinstance(w,tk.Text))
        content=body.get('1.0','end')
        self.assertIn(self.r1.model,content)
        self.assertIn(self.r1.time,content)
        self.assertIn('当前价表 Token 估算：',content)
        dialogs[0].destroy()

    def test_clipped_model_hover_and_keyboard_details(self):
        long_model='synthetic-model-with-an-extraordinarily-long-name-0123456789'
        row=replace(self.r1,model=long_model)
        self.panel.set_result({'requests':[row],'issues':{}})
        self.panel.canvas.yview_moveto(1)
        self.root.update()
        tree=self.panel.trees['request']
        iid=tree.get_children()[0]
        tree.column('model',minwidth=64,width=80,stretch=False)
        tree.selection_set(iid);tree.focus_force();self.root.update()
        x,y,width,height=tree.bbox(iid,'model')
        event=SimpleNamespace(x=x+width//2,y=y+height//2,x_root=tree.winfo_rootx()+x+width//2,
                              y_root=tree.winfo_rooty()+y+height//2)
        focused=self.root.focus_get()
        self.panel._model_hover(event)
        tip=self.panel._model_tip
        self.assertIsNotNone(tip, (event.x, event.y, tree.bbox(iid,'time'), tree.identify_region(event.x,event.y),
                                  tree.identify_column(event.x), tree.identify_row(event.y),
                                  tree.bbox(iid,'model'), tree.column('model','width')))
        self.assertIn(long_model,tip.winfo_children()[0].cget('text'))
        self.assertIn('双击或按 Enter',tip.winfo_children()[0].cget('text'))
        self.root.update()
        self.assertIs(self.root.focus_get(),focused)
        self.assertEqual(self.panel.row_objects['request'][iid].model,long_model)
        tree.event_generate('<Leave>');self.root.update()
        self.assertFalse(tip.winfo_exists())
        tree.column('model',width=900,minwidth=64,stretch=False)
        self.panel._model_hover(event)
        self.assertIsNone(self.panel._model_tip)
        tree.column('model',width=80,minwidth=64,stretch=False)
        self.panel._model_hover(event)
        self.assertIsNotNone(self.panel._model_tip)
        self.panel.tables.select(self.panel.tab_frames['provider']);self.root.update()
        self.assertIsNone(self.panel._model_tip)
        self.panel.tables.select(self.panel.tab_frames['request']);self.root.update()
        with patch.object(self.panel,'request_detail') as details:
            tree.selection_set(iid);tree.focus_force();self.root.update()
            tree.event_generate('<Return>');self.root.update()
            details.assert_called_once_with(row)

if __name__=='__main__':unittest.main()
