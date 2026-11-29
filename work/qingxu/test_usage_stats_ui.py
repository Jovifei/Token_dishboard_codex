"""Usage statistics UI integration with synthetic records only."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import gc
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest

from billing import short_number
from test_billing import request
from ui_billing import BillingPanel, DailyChart, PriceEditor, PERIODS, TEAL


class UsageStatisticsUiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=tk.Tk();self.root.geometry('1000x800+0+0')
        self.root.withdraw()
        style=ttk.Style(self.root);style.theme_use('clam')
        style.configure('Card.TFrame',background='white')
        self.home=Path(self.tmp.name)/'home';(self.home/'sessions').mkdir(parents=True)
        self.today_values=[]
        self.app=SimpleNamespace(root=self.root,data_root=Path(self.tmp.name)/'data',
            prefs={'codex_home':str(self.home)},relay=SimpleNamespace(settings={'chat_db':str(self.home/'state.sqlite')}),
            chat={'chat_id':'t1','path':'/project'},font_family='TkDefaultFont',set_today_cost=self.today_values.append)
        self.panel=BillingPanel(self.root,self.app);self.panel.pack(fill='both',expand=True)
        self.now=datetime.now(timezone.utc)
        self.recent=request(response_id='recent',time=(self.now-timedelta(seconds=3)).isoformat())
        self.panel.set_result({'requests':[self.recent],'issues':{}})
        self.root.update_idletasks()

    def tearDown(self):
        self.root.destroy()
        self.panel.executor.shutdown(wait=True,cancel_futures=True)
        del self.panel,self.app,self.root
        gc.collect()

    def choose_period(self,kind):
        self.panel.period.set(kind);self.panel._apply_period();self.panel.apply_filters()
        self.root.update_idletasks()

    def test_periods_only_all_uses_heatmap(self):
        for kind,expected in (('今天','hour'),('近 24 小时','hour'),
                              ('近 7 天','day'),('近 30 天','day'),('全部','heatmap')):
            with self.subTest(period=kind):
                self.choose_period(kind)
                self.assertEqual(self.panel.chart.period,expected)
                self.assertEqual(self.panel.stats['requests'],1)
        self.panel.period.set('自定义');self.panel._apply_period()
        for days,expected in ((5,'day'),(90,'week'),(400,'month')):
            with self.subTest(custom_days=days):
                self.panel.start.set((self.now.date()-timedelta(days=days)).isoformat())
                self.panel.end.set(self.now.date().isoformat())
                self.panel.apply_filters()
                self.assertEqual(self.panel.chart.period,expected)
                self.assertNotEqual(self.panel.chart.period,'heatmap')

    def test_metric_switch_updates_both_chart_and_choice(self):
        for kind in ('近 7 天','全部'):
            self.choose_period(kind)
            for metric in ('tokens','requests','cost'):
                with self.subTest(period=kind,metric=metric):
                    self.panel.select_metric(metric)
                    self.assertEqual(self.panel.chart.metric,metric)
                    self.assertEqual(self.panel.metric_choice.get(),metric)

    def test_period_popup_custom_draft_survives_refresh(self):
        self.root.deiconify();self.root.update_idletasks()
        button=self.panel.period_button
        button.open();self.root.update_idletasks()
        popup=button.popup
        popup.choose_preset('近 30 天')
        self.assertEqual(popup.draft_period.get(),'近 30 天')
        popup.draft_period.set('自定义')
        popup.draft_start.set('2026-11-10');popup.draft_end.set('2026-11-11')
        popup.draft_start_time.set('08:15');popup.draft_end_time.set('17:42')
        self.panel.apply_filters();self.root.update_idletasks()
        self.assertEqual((popup.draft_start_time.get(),popup.draft_end_time.get()),('08:15','17:42'))
        popup.apply();self.root.update_idletasks()
        self.assertEqual((self.panel.start_time.get(),self.panel.end_time.get()),('08:15','17:42'))
        self.panel._apply_period();self.panel.apply_filters()
        self.assertEqual((self.panel.start_time.get(),self.panel.end_time.get()),('08:15','17:42'))

    def test_date_popup_rejects_24_hours_without_applying(self):
        self.root.deiconify();self.root.update_idletasks()
        button=self.panel.period_button
        original=(self.panel.period.get(),self.panel.start.get(),self.panel.end.get(),
                  self.panel.start_time.get(),self.panel.end_time.get())
        errors=[];button.on_error=errors.append
        button.open();self.root.update_idletasks()
        popup=button.popup
        try:
            popup.draft_start.set('2026-11-10');popup.draft_end.set('2026-11-11')
            popup.draft_start_time.set('24:00');popup.draft_end_time.set('23:59')
            popup.draft_follow_now.set(False);popup.draft_period.set('自定义')
            popup.apply();self.root.update_idletasks()
            self.assertTrue(popup.winfo_exists())
            self.assertTrue(errors and '时间无效' in errors[0])
            self.assertEqual((self.panel.period.get(),self.panel.start.get(),self.panel.end.get(),
                              self.panel.start_time.get(),self.panel.end_time.get()),original)
        finally:
            if popup.winfo_exists():popup.cancel()

    def test_open_date_popup_does_not_drain_unrelated_idle_work(self):
        self.root.deiconify();self.root.update()
        pending=[]
        self.root.after_idle(lambda:pending.append('processed'))
        self.panel.period_button.open()
        self.assertEqual(pending,[])
        self.root.update_idletasks()
        popup=self.panel.period_button.popup
        self.assertTrue(popup.winfo_viewable())
        self.assertEqual(pending,['processed'])
        self.root.update()
        self.assertEqual(self.root.grab_current(),popup)
        popup.cancel()
        self.assertIsNone(self.root.grab_current())

    def test_time_edits_do_not_rebuild_calendar_but_date_edits_do(self):
        self.root.deiconify();self.root.update()
        button=self.panel.period_button
        button.open();self.root.update_idletasks()
        popup=button.popup
        calls=[]
        original=popup._calendar
        def counted():
            calls.append(True)
            return original()
        popup._calendar=counted
        popup.draft_start_time.set('08:15')
        popup.draft_end_time.set('17:42')
        self.root.update_idletasks()
        self.assertEqual(calls,[])
        self.assertEqual(popup.draft_period.get(),'自定义')
        popup.draft_start.set('2026-11-10')
        self.root.update_idletasks()
        self.assertEqual(len(calls),1)
        popup.cancel()

    def test_closed_date_popup_releases_variable_callbacks(self):
        self.root.deiconify();self.root.update()
        button=self.panel.period_button
        button.open();self.root.update_idletasks()
        popup=button.popup
        variables=[variable for variable,_ in popup._draft_traces]
        self.assertTrue(all(variable.trace_info() for variable in variables))
        popup.cancel()
        self.assertTrue(all(not variable.trace_info() for variable in variables))
        popup.draft_start.set('2026-12-01')
        self.root.update_idletasks()

    def test_close_date_popup_before_mapping_cancels_pending_show(self):
        self.root.deiconify();self.root.update()
        button=self.panel.period_button
        button.open();popup=button.popup
        popup.cancel()
        self.root.update_idletasks()
        self.assertEqual(popup.state(),'withdrawn')
        self.assertIsNone(popup._present_job)
        self.assertIsNone(self.root.grab_current())

    def test_resizing_does_not_reinstall_global_dense_styles(self):
        from unittest.mock import patch
        writes=[]
        original=ttk.Style.configure
        def configure(style,name,*args,**kwargs):
            if name.startswith('Dense.') and kwargs:
                writes.append(name)
            return original(style,name,*args,**kwargs)
        with patch.object(ttk.Style,'configure',configure), \
             patch.object(self.panel,'winfo_width',return_value=800), \
             patch.object(self.panel,'winfo_height',return_value=600):
            self.panel._fit_density()
        self.assertEqual(writes,[])

    def test_reopening_date_popup_does_not_reconfigure_global_styles(self):
        from unittest.mock import patch
        self.root.deiconify();self.root.update()
        button=self.panel.period_button
        writes=[]
        original=ttk.Style.configure
        def configure(style,name,*args,**kwargs):
            if name.startswith(('Popup.','Calendar.','DateApply.')) and kwargs:
                writes.append(name)
            return original(style,name,*args,**kwargs)
        with patch.object(ttk.Style,'configure',configure):
            button.open()
        self.root.update_idletasks()
        self.assertEqual(writes,[])
        self.assertTrue(button.popup.winfo_viewable())
        button.popup.cancel()
        with patch.object(ttk.Style,'configure',configure):
            button.open()
        self.root.update_idletasks()
        self.assertEqual(writes,[])
        button.popup.cancel()

    def test_parent_hidden_before_mapping_does_not_leave_popup(self):
        self.root.deiconify();self.root.update()
        self.panel.period_button.open()
        popup=self.panel.period_button.popup
        self.root.withdraw();self.root.update_idletasks()
        self.assertEqual(popup.state(),'withdrawn')
        self.assertIsNone(popup._present_job)
        self.assertIsNone(self.root.grab_current())

    def test_hidden_anchor_before_show_does_not_leave_popup_or_grab(self):
        self.root.deiconify();self.root.update()
        button=self.panel.period_button
        self.assertTrue(button.winfo_viewable())
        button.open();popup=button.popup
        button.grid_remove()
        self.root.update_idletasks()
        self.assertEqual(popup.state(),'withdrawn')
        self.assertIsNone(popup._present_job)
        self.assertIsNone(self.root.grab_current())

    def test_hidden_anchor_before_focus_does_not_leave_popup_or_grab(self):
        self.root.deiconify();self.root.update()
        button=self.panel.period_button
        button.open();popup=button.popup
        entered=[]
        finish=popup._finish_present
        def hide_before_focus():
            entered.append(True)
            button.grid_remove()
            finish()
        popup._finish_present=hide_before_focus
        self.root.update()
        self.assertEqual(entered,[True])
        self.assertEqual(popup.state(),'withdrawn')
        self.assertIsNone(popup._present_job)
        self.assertIsNone(self.root.grab_current())


    def test_date_popup_warms_hidden_without_grab_or_filter_changes(self):
        button=self.panel.period_button
        before=(button.period.get(),button.start.get(),button.end.get())
        self.root.deiconify();self.root.update()
        popup=button.popup
        self.assertIsNotNone(popup)
        self.assertEqual(popup.state(),'withdrawn')
        self.assertIsNone(self.root.grab_current())
        self.assertIsNone(popup._initial_focus)
        self.assertEqual(popup._draft_traces,[])
        self.assertEqual((button.period.get(),button.start.get(),button.end.get()),before)
        cells=tuple(popup._day_cells)
        for _ in range(3):
            button.open();self.root.update()
            self.assertIs(button.popup,popup)
            self.assertEqual(tuple(popup._day_cells),cells)
            self.assertEqual(self.root.grab_current(),popup)
            self.assertEqual(len(popup._draft_traces),5)
            popup.cancel();self.root.update()
            self.assertEqual(popup._draft_traces,[])
            self.assertEqual(popup.state(),'withdrawn')
            self.assertIsNone(self.root.grab_current())

    def test_reused_date_popup_discards_cancelled_draft_and_applies_once(self):
        button=self.panel.period_button
        self.root.deiconify();self.root.update()
        button.open();self.root.update();popup=button.popup
        popup.draft_start.set('2026-01-01');popup.draft_start_time.set('bad')
        popup.error_text.set('previous error');popup._set_active('end')
        popup.cancel();self.root.update()
        button.period.set('自定义');button.start.set('2026-11-10');button.end.set('2026-11-11')
        button.start_time.set('08:15');button.end_time.set('17:42');button.follow_now.set(False)
        calls=[];button.on_apply=lambda:calls.append(True)
        button.open();self.root.update()
        self.assertIs(button.popup,popup)
        self.assertEqual(popup.draft_start.get(),'2026-11-10')
        self.assertEqual(popup.draft_start_time.get(),'08:15')
        self.assertEqual(popup.error_text.get(),'')
        self.assertEqual(popup._active_endpoint,'start')
        popup.apply();self.root.update()
        popup.apply();self.root.update()
        self.assertEqual(calls,[True])
        button.open();self.root.update()
        self.assertEqual(popup.draft_end_time.get(),'17:42')
        self.assertEqual(len(popup.draft_start.trace_info()),1)
        popup.cancel()

    def test_reused_date_popup_restores_current_grab_and_cleans_up_on_destroy(self):
        self.root.deiconify();self.root.update()
        button=self.panel.period_button
        owner=tk.Toplevel(self.root);ttk.Entry(owner).pack();self.root.update()
        owner.grab_set()
        button.open();self.root.update();popup=button.popup
        self.assertEqual(self.root.grab_current(),popup)
        variables=[variable for variable,_ in popup._draft_traces]
        popup.cancel();self.root.update()
        self.assertEqual(self.root.grab_current(),owner)
        owner.destroy()
        button.open();self.root.update()
        button.destroy();self.root.update()
        self.assertFalse(popup.winfo_exists())
        self.assertTrue(all(not variable.trace_info() for variable in variables))
        self.assertIsNone(self.root.grab_current())

    def test_reused_date_popup_keeps_escape_tab_and_return(self):
        self.root.deiconify();self.root.update()
        button=self.panel.period_button
        for _ in range(2):
            button.open();self.root.update();popup=button.popup
            self.root.focus_force();popup.start_entry.focus_force();self.root.update()
            popup.start_entry.event_generate('<Tab>');self.root.update()
            self.assertEqual(self.root.focus_get(),popup.start_clock_entry)
            popup.start_clock_entry.event_generate('<Escape>');self.root.update()
            self.assertEqual(popup.state(),'withdrawn')
            self.assertIsNone(self.root.grab_current())
        calls=[];button.on_apply=lambda:calls.append(True)
        button.open();self.root.update()
        self.root.focus_force();popup.start_entry.focus_force();self.root.update()
        popup.start_entry.event_generate('<Return>');self.root.update()
        self.assertEqual(calls,[True])
        self.assertEqual(popup.state(),'withdrawn')

    def test_hidden_date_popup_rebuilds_after_tk_scale_changes(self):
        self.root.deiconify();self.root.update()
        button=self.panel.period_button;old=button.popup
        scale=float(self.root.tk.call('tk','scaling'))
        try:
            self.root.tk.call('tk','scaling',scale*1.1)
            button.open();self.root.update()
            self.assertIsNot(button.popup,old)
            self.assertFalse(old.winfo_exists())
            button.popup.cancel()
        finally:self.root.tk.call('tk','scaling',scale)

    def test_date_clock_edits_do_not_reconfigure_unchanged_controls(self):
        from unittest.mock import patch
        self.root.deiconify();self.root.update()
        self.panel.period_button.open();self.root.update()
        popup=self.panel.period_button.popup
        popup.draft_period.set('自定义');popup._style_presets()
        controls=(*popup.preset_buttons.values(),popup.end_entry,popup.end_clock_entry,
                  *popup._endpoint_fields.values())
        writes=[];original=ttk.Widget.configure
        def configure(widget,*args,**kwargs):
            if widget in controls and kwargs:writes.append((str(widget),kwargs))
            return original(widget,*args,**kwargs)
        with patch.object(ttk.Widget,'configure',configure):
            popup.draft_start_time.set('08:15')
            popup.draft_start_time.set('08:16')
            popup._set_active('start')
        self.assertEqual(writes,[])
        self.assertEqual(popup.draft_start_time.get(),'08:16')
        popup.cancel()

    def test_unchanged_calendar_does_not_redraw_all_day_buttons(self):
        from unittest.mock import patch
        self.root.deiconify();self.root.update()
        self.panel.period_button.open();self.root.update()
        popup=self.panel.period_button.popup
        writes=[];original=tk.Button.configure
        def configure(widget,*args,**kwargs):
            if widget in popup._day_cells and kwargs:writes.append(str(widget))
            return original(widget,*args,**kwargs)
        with patch.object(tk.Button,'configure',configure):
            popup._calendar()
            self.assertEqual(writes,[])
            popup._move_month(1)
            self.assertGreaterEqual(len(writes),28)
            count=len(writes)
            popup._calendar()
            self.assertEqual(len(writes),count)
        popup.cancel()

    def test_cached_calendar_keeps_clicks_colors_and_year_boundaries_correct(self):
        import calendar
        from datetime import date
        self.root.deiconify();self.root.update()
        self.panel.period_button.open();self.root.update()
        popup=self.panel.period_button.popup
        popup.month=date(2026,2,1);popup._calendar()
        self.assertFalse(popup._day_cells[34].winfo_manager())
        unchanged=popup.draft_start.get()
        popup._day_cells[34].invoke()
        self.assertEqual(popup.draft_start.get(),unchanged)
        popup.month=date(2026,3,1);popup._calendar()
        popup._set_active('start');popup._day_cells[0].invoke()
        self.assertEqual(popup.draft_start.get(),'2026-03-01')
        days=list(calendar.Calendar(firstweekday=6).itermonthdays3(2026,3))
        popup._set_active('start');popup._day_cells[34].invoke()
        self.assertEqual(popup.draft_start.get(),date(*days[34]).isoformat())
        for boundary in (date(1,1,1),date(9999,12,1)):
            popup.month=boundary;popup._calendar()
            visible=[cell for cell in popup._day_cells if cell.winfo_manager()]
            self.assertTrue(visible)
            self.assertTrue(all(1<=cell._qingxu_day_state[0].year<=9999 for cell in visible))
        popup.month=date(2026,3,1)
        popup.draft_start.set('2026-03-01');popup.draft_end.set('2026-03-10');popup._calendar()
        self.assertEqual(popup._day_cells[0].cget('background'),'#F97316')
        popup.draft_start.set('invalid');popup._calendar()
        self.assertEqual(popup._day_cells[0].cget('background'),'#F0F0F3')
        popup.draft_start.set('2026-03-01');popup._calendar()
        self.assertEqual(popup._day_cells[0].cget('background'),'#F97316')
        popup.cancel()

    def test_reused_calendar_does_not_accumulate_tcl_click_commands(self):
        self.root.deiconify();self.root.update()
        button=self.panel.period_button
        button.open();self.root.update();popup=button.popup
        commands=[tuple(cell._tclCommands or ()) for cell in popup._day_cells]
        self.assertTrue(all(len(row)==1 for row in commands))
        for _ in range(6):
            popup._move_month(1)
            popup.cancel()
            button.open()
            self.assertIs(button.popup,popup)
            self.assertEqual([tuple(cell._tclCommands or ()) for cell in popup._day_cells],commands)
        popup.cancel();self.root.update()

    def test_more_metrics_fold_and_show_sample_coverage(self):
        panel=self.panel
        self.assertFalse(panel.more_metrics_visible)
        self.assertFalse(panel.more_metrics.winfo_manager())
        panel.more_button.invoke()
        self.assertTrue(panel.more_metrics_visible)
        self.assertEqual(panel.more_metrics.winfo_manager(),'pack')
        unknown=replace(self.recent,response_id='unknown-cache',cache_known=False)
        missing=replace(self.recent,response_id='missing-usage',usage=None,cache_known=False)
        panel.set_result({'requests':[self.recent,unknown,missing],'issues':{}})
        displayed={k:(value.cget('text'),note.cget('text'))
                   for k,(value,note) in panel.more_metric_values.items()}
        self.assertEqual(displayed['new_input'],('1K','按已记录拆分，写入缺失可能计入输入 · 部分 1/3 条缓存读取可用'))
        self.assertEqual(displayed['cache_read'],('8K','部分 1/3'))
        self.assertEqual(displayed['output'],('2K','部分 2/3'))
        self.assertEqual(displayed['cache_write'],('至少 2,000','可能缺失 · 部分 2/3 条用量可读'))
        panel.set_result({'requests':[missing],'issues':{}})
        for value,note in panel.more_metric_values.values():
            self.assertEqual((value.cget('text'),note.cget('text')),('—','无可用样本 · 0/1'))
        zero=request(response_id='zero',time=(self.now-timedelta(seconds=2)).isoformat(),
                     usage={'input_tokens':0,'cached_input_tokens':0,'cache_write_input_tokens':0,
                            'output_tokens':0,'total_tokens':0})
        panel.set_result({'requests':[zero],'issues':{}})
        for key,(value,note) in panel.more_metric_values.items():
            self.assertEqual(value.cget('text'),'至少 0' if key=='cache_write' else '0')
            self.assertIn('1/1',note.cget('text'))
            if key=='new_input':self.assertIn('写入缺失可能计入输入',note.cget('text'))
            if key=='cache_write':self.assertIn('条用量可读',note.cget('text'))
        exact=request(response_id='exact-lower-bound',time=(self.now-timedelta(seconds=2)).isoformat(),
                      usage={'input_tokens':10006,'cached_input_tokens':8000,'cache_write_input_tokens':1006,
                             'output_tokens':1000,'total_tokens':11006})
        panel.set_result({'requests':[exact],'issues':{}})
        self.assertEqual(panel.more_metric_values['cache_write'][0].cget('text'),'至少 1,006')
        panel.more_button.invoke()
        self.assertFalse(panel.more_metrics_visible)
        self.assertFalse(panel.more_metrics.winfo_manager())

    def test_more_metrics_reflow_inside_narrow_window(self):
        self.root.deiconify();self.root.geometry('500x650');self.root.update()
        self.panel.more_button.invoke();self.root.update()
        area=self.panel.more_metrics
        self.assertIn(self.panel._more_metric_columns,(1,2))
        for card in self.panel.more_metric_cards:
            self.assertTrue(card.winfo_ismapped())
            self.assertGreater(card.winfo_width(),0)
            self.assertGreaterEqual(card.winfo_rootx(),area.winfo_rootx())
            self.assertLessEqual(card.winfo_rootx()+card.winfo_width(),area.winfo_rootx()+area.winfo_width())

    def test_small_cost_bar_has_flat_base_and_nonzero_axis_labels(self):
        self.root.deiconify();self.root.update()
        chart=DailyChart(self.root,lambda _:None)
        chart.pack(fill='x');self.root.update()
        chart.render([('2026-11-11',{'requests':1,'cost':0.002,'unpriced':0})],metric='cost')
        height=chart.winfo_height()
        self.assertEqual(len(chart.hitboxes),1)
        left,right,_,_=chart.hitboxes[0]
        center=(left+right)/2
        for x in (center-18,center+18):
            items=chart.find_overlapping(x,height-36,x,height-36)
            self.assertTrue(any(chart.itemcget(item,'fill')==TEAL for item in items))
        axis=[item for item in chart.find_all() if chart.type(item)=='text' and chart.itemcget(item,'text').startswith('$')]
        labels=[chart.itemcget(item,'text') for item in axis]
        self.assertTrue(any(label.startswith('$0.00') and label!='$0.00' for label in labels))
        self.assertTrue(all(chart.bbox(item)[0]>=0 for item in axis))
        bounds=sorted((chart.bbox(item) for item in axis),key=lambda box:box[1])
        self.assertTrue(all(a[3]<=b[1] for a,b in zip(bounds,bounds[1:])))

    def test_metric_keyboard_focus_scrolls_into_a_short_window(self):
        self.root.deiconify();self.root.geometry('730x220');self.root.update()
        canvas=self.panel.canvas
        for button in (self.panel.more_button,self.panel.metric_buttons['tokens']):
            button.focus_force();self.root.update()
            self.assertEqual(self.root.focus_get(),button)
            # In the dense layout, More is pinned in the header rather than the canvas.
            area=self.panel.header if button is self.panel.more_button and self.panel._quiet_density[1] else canvas
            top=button.winfo_rooty()-area.winfo_rooty()
            self.assertGreaterEqual(top,0)
            self.assertLessEqual(top+button.winfo_height(),area.winfo_height())
        button=self.panel.more_button
        button.focus_force();self.root.update()
        before=self.panel.more_metrics_visible
        button.event_generate('<KeyPress-space>');button.event_generate('<KeyRelease-space>');self.root.update()
        self.assertNotEqual(self.panel.more_metrics_visible,before)

    def test_request_columns_and_unknown_values(self):
        unknown=replace(request(response_id='unknown',time=(self.now-timedelta(seconds=6)).isoformat(),
                                model='no-such-price'),cache_known=False)
        self.panel.set_result({'requests':[self.recent,unknown],'issues':{}})
        self.panel.tables.select(self.panel.tab_frames['request']);self.panel.render_tables()
        tree=self.panel.trees['request']
        self.assertEqual(tuple(tree.cget('columns')),('time','model','input','output','cached','cost'))
        rows={tree.item(iid,'values')[1]:tree.item(iid,'values') for iid in tree.get_children()}
        unknown_values=rows['no-such-price']
        self.assertEqual(unknown_values[2],short_number(unknown.usage['inputTokens']))
        self.assertEqual(unknown_values[3],short_number(unknown.usage['outputTokens']))
        self.assertEqual(unknown_values[4:6],('—','—'))
        self.panel.cost_mode.set('来源报告金额');self.panel.apply_filters()
        self.assertEqual(tree.heading('cost','text'),'来源金额')

    def test_request_sort_compares_instants_across_offsets(self):
        older=request(response_id='older',time='2026-11-11T23:00:00+08:00')
        newer=request(response_id='newer',time='2026-11-11T18:00:00+00:00')
        self.panel.period.set('全部')
        self.panel.set_result({'requests':[older,newer],'issues':{}})
        first=self.panel.trees['request'].get_children()[0]
        self.assertEqual(self.panel.row_objects['request'][first].response_id,'newer')

    def test_all_heatmap_exposes_days_across_years(self):
        history=[request(response_id='old',time=(self.now-timedelta(days=800)).isoformat()),
                 request(response_id='middle',time=(self.now-timedelta(days=400)).isoformat()),self.recent]
        self.panel.set_result({'requests':history,'issues':{}})
        self.panel.tz.set('UTC')
        self.choose_period('全部')
        self.assertTrue(self.panel.history_button.winfo_manager())
        self.assertLessEqual(int(float(self.panel.chart.cget('height'))),204)
        cells={hit[2] for hit in self.panel.chart.hitboxes}
        self.assertIn(self.recent.time[:10],cells)
        self.assertNotIn(history[0].time[:10],cells)
        self.panel.history_button.invoke()
        cells={hit[2] for hit in self.panel.chart.hitboxes}
        self.assertTrue({r.time[:10] for r in history} <= cells)
        self.assertGreater(int(float(self.panel.chart.cget('height'))),188)
        selected=[]
        self.panel.chart.on_day=selected.append
        for hit in self.panel.chart.hitboxes:
            if hit[2] in {r.time[:10] for r in history}:
                self.panel.chart.click(SimpleNamespace(x=(hit[0]+hit[1])/2,y=(hit[4]+hit[5])/2))
        self.assertEqual(set(selected),{r.time[:10] for r in history})

    def test_today_callback_and_source_change_clear(self):
        self.assertTrue(self.today_values[-1].startswith('今日 $'))
        self.panel.after_cancel(self.panel.today_job);self.panel.today_job=None
        self.panel.today_day-=timedelta(days=1)
        self.panel._check_today()
        self.assertEqual(self.panel.today_day,datetime.now(timezone.utc).astimezone().date())
        unknown=request(response_id='unpriced-today',time=(self.now-timedelta(seconds=2)).isoformat(),model='not-priced')
        self.panel.set_result({'requests':[self.recent,unknown],'issues':{}})
        self.assertTrue(self.today_values[-1].endswith('*'))
        self.panel.source_changed()
        self.assertEqual(self.today_values[-1],'今日 —')
        self.assertFalse(self.panel.requests)
        self.assertFalse(self.panel.quote_cache)

    def test_changing_price_invalidates_quote_cache(self):
        old=self.panel.stats['cost']
        old_quote=self.panel.quote_cache[id(self.recent)]
        editor=PriceEditor(self.panel)
        index=next(i for i,r in enumerate(editor.data['rates'])
                   if r['provider']==self.recent.provider and r['model']==self.recent.model)
        editor.tree.selection_set(str(index));editor.choose()
        editor.vars['input'].set('100');editor.save();self.root.update()
        self.assertGreater(self.panel.stats['cost'],old)
        self.assertIsNot(self.panel.quote_cache[id(self.recent)],old_quote)
        self.assertTrue(self.panel.price_store.path.is_file())
        self.assertTrue(self.today_values[-1].startswith('今日 $'))


if __name__=='__main__':
    unittest.main()
