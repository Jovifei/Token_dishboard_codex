"""Quiet UI regression checks, synthetic Tk display only."""
import tkinter as tk
from tkinter import ttk
import unittest

from ui_controls import install_controls
from ui_motion import attach_motion_tree
from ui_quiet import install_quiet, decorate_panels, BLUE, SURFACE


class QuietControlsTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.geometry('540x300+0+0')
        self.errors=[]
        self.root.report_callback_exception=lambda *a:self.errors.append(a)
        self.style=ttk.Style(self.root);self.style.theme_use('clam')
        install_controls(self.root);install_quiet(self.root,'DejaVu Sans')
        self.calls=[]
        self.button=ttk.Button(self.root,text='Continue',style='Primary.TButton',command=lambda:self.calls.append(1))
        self.button.pack(padx=20,pady=20)
        attach_motion_tree(self.root)
        self.root.update()

    def tearDown(self):
        self.root.destroy()
        self.assertEqual(self.errors,[])

    def bounds(self,b=None):
        b=b or self.button
        return b.winfo_x(),b.winfo_y(),b.winfo_width(),b.winfo_height(),b.winfo_reqwidth(),b.winfo_reqheight()

    def test_all_states_hold_geometry(self):
        before=self.bounds()
        for state in ('active','pressed','focus','disabled'):
            self.button.state([state]);self.root.update_idletasks()
            self.assertEqual(self.bounds(),before,state)
            self.button.state(['!'+state])

    def test_entire_pointer_cycle_invokes_once(self):
        before=self.bounds()
        for event in ('<Enter>','<ButtonPress-1>','<ButtonRelease-1>','<Leave>'):
            self.button.event_generate(event,x=12,y=12)
            self.root.update()
            self.assertEqual(self.bounds(),before)
        self.assertEqual(self.calls,[1])

    def test_keyboard_space_invokes_once_without_changing_geometry(self):
        self.button.focus_force();self.root.update()
        before=self.bounds()
        self.button.event_generate('<KeyPress-space>')
        self.button.event_generate('<KeyRelease-space>')
        self.root.update()
        self.assertEqual(self.calls,[1])
        self.assertEqual(before,self.bounds())

    def test_button_colors_and_focus_remain_visible(self):
        self.assertNotEqual(self.style.lookup('Primary.TButton','background',('active',)),BLUE)
        self.assertNotEqual(self.style.lookup('Primary.TButton','background',('pressed',)),BLUE)
        self.assertEqual(self.style.lookup('Primary.TButton','background',('disabled',)),'#F1F3F7')
        self.assertEqual(self.style.lookup('Primary.TButton','bordercolor',('focus',)),BLUE)
        self.assertEqual(self.style.lookup('Primary.TButton','foreground',('disabled',)),'#94A0B1')

    def test_dragging_out_cancels_native_click(self):
        self.button.event_generate('<Enter>',x=10,y=10)
        self.button.event_generate('<ButtonPress-1>',x=10,y=10)
        self.button.event_generate('<Leave>',x=-5,y=-5)
        self.button.event_generate('<ButtonRelease-1>',x=-5,y=-5)
        self.root.update()
        self.assertEqual(self.calls,[])

    def test_disabled_is_non_interactive(self):
        self.button.state(['disabled']);self.button.invoke()
        self.button.event_generate('<ButtonPress-1>',x=10,y=10)
        self.button.event_generate('<ButtonRelease-1>',x=10,y=10)
        self.root.update();self.assertEqual(self.calls,[])

    def test_legacy_motion_does_not_wrap_new_controls(self):
        attach_motion_tree(self.root)
        self.assertFalse(hasattr(self.button,'_qingxu_motion'))
        self.assertEqual(self.button.cget('style'),'Primary.TButton')

    def test_primary_uses_flat_native_surface(self):
        layout=str(self.style.layout('Primary.TButton'))
        self.assertIn('Button.border',layout)
        self.assertIn('Button.focus',layout)
        for state in ('pressed','selected','active'):
            self.assertEqual(str(self.style.lookup('Primary.TButton','relief',(state,))),'flat')
        self.assertEqual(int(self.style.lookup('Primary.TButton','shiftrelief')),0)

    def test_segment_and_notebook_selected_states_do_not_shift(self):
        for state in ('selected','pressed','active'):
            self.assertEqual(self.style.lookup('Toolbutton','relief',(state,)),'flat')
        for name in ('TNotebook.Tab','Line.TNotebook.Tab'):
            normal=self.style.lookup(name,'padding',('!selected',))
            selected=self.style.lookup(name,'padding',('selected',))
            self.assertEqual(str(normal),str(selected),name)
            self.assertNotEqual(self.style.lookup(name,'background',('selected',)),
                                self.style.lookup(name,'background',('!selected',)),name)
            self.assertEqual(self.style.lookup(name,'bordercolor',('focus',)),BLUE)

    def test_styles_install_once_per_root(self):
        count=len(self.root._quiet_themes['clam'])
        install_quiet(self.root,'DejaVu Sans')
        self.assertEqual(len(self.root._quiet_themes['clam']),count)

    def test_panel_decoration_does_not_negotiate_geometry(self):
        panel=ttk.Frame(self.root,style='Panel.TFrame',padding=16)
        panel.pack();ttk.Label(panel,text='Native contents').pack()
        self.root.update_idletasks();before=self.bounds(panel)
        decorate_panels(panel);self.root.update_idletasks()
        self.assertEqual(before,self.bounds(panel))
        self.assertEqual(panel._quiet_surface.winfo_manager(),'place')
        self.assertFalse(int(panel._quiet_surface.cget('takefocus')))
        first=panel._quiet_surface;decorate_panels(panel)
        self.assertIs(panel._quiet_surface,first)

    def test_destroyed_panel_cancels_no_application_work(self):
        panel=ttk.Frame(self.root,style='Panel.TFrame');panel.pack()
        decorate_panels(panel);self.root.update();panel.destroy();self.root.update()
        self.assertTrue(self.root.winfo_exists())


    def test_checkbox_labels_are_clickable_and_keyboard_focus_visible(self):
        for name in ('TCheckbutton', 'Clean.TCheckbutton',
                     'Preferences.TCheckbutton', 'Popup.TCheckbutton'):
            with self.subTest(style=name):
                value = tk.BooleanVar(self.root, value=False)
                check = ttk.Checkbutton(self.root, text='整行标签测试', variable=value, style=name)
                check.pack(fill='x', padx=20)
                self.root.update()
                y = check.winfo_height() // 2
                labels = [x for x in range(check.winfo_width()) if 'label' in check.identify(x, y)]
                self.assertTrue(labels, name)
                x = labels[len(labels) // 2]
                for event in ('<Enter>', '<ButtonPress-1>', '<ButtonRelease-1>'):
                    check.event_generate(event, x=x, y=y)
                self.root.update()
                self.assertTrue(value.get())
                check.focus_force()
                self.root.update()
                self.assertTrue(check.instate(['focus']))
                self.assertIn('Checkbutton.indicator', str(self.style.layout(name)))
                self.assertEqual(self.style.lookup(name, 'focuscolor', ('focus',)), BLUE)
                check.event_generate('<KeyPress-space>')
                check.event_generate('<KeyRelease-space>')
                self.root.update()
                self.assertFalse(value.get())
                check.state(['disabled'])
                check.invoke()
                self.assertFalse(value.get())
                check.destroy()

    def test_checkbox_indicator_tracks_font_scaling(self):
        spans=[]
        for dpi in (96,144,192):
            root=tk.Tk()
            initial=float(root.tk.call('tk','scaling'))
            try:
                root.tk.call('tk','scaling',dpi/72)
                ttk.Style(root).theme_use('clam')
                install_quiet(root,'Microsoft YaHei UI')
                check=ttk.Checkbutton(root,text='显示测试',style='Clean.TCheckbutton')
                check.pack(anchor='w',padx=20)
                root.update()
                y=check.winfo_height()//2
                positions=[x for x in range(check.winfo_width())
                           if check.identify(x,y)=='Checkbutton.indicator']
                self.assertTrue(positions)
                spans.append(max(positions)-min(positions)+1)
            finally:
                root.tk.call('tk','scaling',initial)
                root.destroy()
        self.assertLess(spans[0],spans[1])
        self.assertLess(spans[1],spans[2])

    def test_radio_indicator_scales_and_label_selects(self):
        spans=[]
        for dpi in (96,144,192):
            root=tk.Tk()
            initial=float(root.tk.call('tk','scaling'))
            try:
                root.tk.call('tk','scaling',dpi/72)
                ttk.Style(root).theme_use('clam')
                install_quiet(root,'Microsoft YaHei UI')
                value=tk.StringVar(root,value='first')
                radio=ttk.Radiobutton(root,text='读取已保存文件',variable=value,value='second')
                radio.pack(anchor='w',padx=20)
                root.update()
                y=radio.winfo_height()//2
                indicators=[x for x in range(radio.winfo_width()) if 'indicator' in radio.identify(x,y)]
                labels=[x for x in range(radio.winfo_width()) if 'label' in radio.identify(x,y)]
                self.assertTrue(indicators)
                self.assertTrue(labels)
                spans.append(max(indicators)-min(indicators)+1)
                x=labels[len(labels)//2]
                for event in ('<Enter>','<ButtonPress-1>','<ButtonRelease-1>'):
                    radio.event_generate(event,x=x,y=y)
                root.update()
                self.assertEqual(value.get(),'second')
            finally:
                root.tk.call('tk','scaling',initial)
                root.destroy()
        self.assertLess(spans[0],spans[1])
        self.assertLess(spans[1],spans[2])


if __name__=='__main__':unittest.main()
