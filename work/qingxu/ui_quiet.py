"""Quiet UI: one native ttk design system, with no mechanical press animation.

Flat native ttk elements keep state changes within the same geometry.
Commands, focus, navigation and accessibility remain native ttk.
"""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk

CANVAS = '#F4F6F9'
SURFACE = '#FFFFFF'
SIDEBAR = '#F8F9FC'
INK = '#17202F'
MUTED = '#626F83'
LINE = '#DEE4EE'
BLUE = '#2563EB'
TINT = '#EAF1FF'
GREEN = '#237653'
AMBER = '#966318'
RED = '#B83A4B'


def install_quiet(widget, family=None):
    """Install after the legacy base styles, once per Tcl interpreter/theme."""
    root = widget._root()
    root._qingxu_quiet = True
    style = ttk.Style(root)
    key = style.theme_use()
    if key in getattr(root, '_quiet_themes', {}):
        return
    family = family or 'TkDefaultFont'
    root._quiet_themes = getattr(root, '_quiet_themes', {})
    root._quiet_themes[key] = []
    def button(name, fill, edge, hover, hover_edge, *, text=INK, selected=None, padding=(14, 8)):
        # Clam's default pressed/selected relief is raised or sunken.
        children = [('Button.focus', {'sticky':'nsew', 'children':[
            ('Button.padding', {'sticky':'nsew', 'children':[
                ('Button.label', {'sticky':'nsew'})]})]})]
        style.layout(name, [('Button.border', {'sticky':'nsew', 'children':children})])
        style.configure(name, background=fill, bordercolor=edge, foreground=text, padding=padding,
                        relief='flat', shiftrelief=0, borderwidth=1, width=0,
                        font=(family, 10), anchor='center', focusthickness=1,
                        focuscolor='#FFFFFF' if fill==BLUE else BLUE)
        backgrounds=[('disabled','#F1F3F7'),('pressed',hover)]
        if selected is not None:
            backgrounds.append(('selected',selected))
        backgrounds.append(('active',hover))
        style.map(name, foreground=[('disabled','#94A0B1'),('!disabled',text)],
                  background=backgrounds,
                  bordercolor=[('disabled','#E5E9F0'),('focus',BLUE),('active',hover_edge)],
                  relief=[('pressed','flat'),('selected','flat'),('active','flat')])
        return 'Button.border'

    style.configure('.', background=CANVAS, foreground=INK, font=(family, 10))
    for name, color in [('TFrame', CANVAS), ('App.TFrame', CANVAS), ('Card.TFrame', SURFACE), ('Side.TFrame', SIDEBAR)]:
        style.configure(name, background=color, relief='flat', borderwidth=0)
    for name, bg, color, size, weight in (
        ('TLabel', CANVAS, INK, 10, 'normal'), ('Title.TLabel', CANVAS, INK, 14, 'bold'),
        ('Section.TLabel', CANVAS, INK, 13, 'bold'), ('Heading.TLabel', SURFACE, INK, 13, 'bold'),
        ('CardTitle.TLabel', SURFACE, INK, 12, 'bold'), ('Card.TLabel', SURFACE, INK, 10, 'normal'),
        ('Muted.TLabel', CANVAS, MUTED, 9, 'normal'), ('CardMuted.TLabel', SURFACE, MUTED, 9, 'normal'),
        ('Side.TLabel', SIDEBAR, MUTED, 9, 'normal'), ('Eyebrow.TLabel', CANVAS, MUTED, 9, 'bold'),
        ('SideSection.TLabel', SIDEBAR, '#8792A2', 9, 'normal'), ('Number.TLabel', SURFACE, INK, 19, 'bold')):
        style.configure(name, background=bg, foreground=color, font=(family, size, weight))

    button('TButton', SURFACE, LINE, '#F5F8FF', '#C8D6EC')
    button('Outline.TButton', SURFACE, LINE, '#F5F8FF', '#C8D6EC')
    button('Primary.TButton', BLUE, BLUE, '#3473EF', '#3473EF', text='white')
    button('Ghost.TButton', CANVAS, CANVAS, '#EAF0F9', '#EAF0F9', text=MUTED)
    button('Soft.TButton', TINT, TINT, '#E2ECFF', '#E2ECFF', text=BLUE)
    button('AlertCompact.TButton', '#FFF4E4', '#FFF4E4', '#FBEAD0', '#FBEAD0',
           text='#865716', padding=(10, 4))
    style.configure('AlertCompact.TButton', anchor='w')
    button('Sidebar.Ghost.TButton', SIDEBAR, SIDEBAR, '#EEF1F7', '#EEF1F7', padding=(15, 12))
    button('Sidebar.Soft.TButton', TINT, TINT, TINT, TINT, text=BLUE, padding=(15, 12))
    for name in ('Sidebar.Ghost.TButton', 'Sidebar.Soft.TButton'):
        style.configure(name, anchor='w', font=(family, 10, 'bold' if '.Soft.' in name else 'normal'))

    button('Drop.TButton', SURFACE, LINE, '#F5F8FF', '#C8D6EC', padding=(12, 7))
    style.layout('Drop.TButton', [('Button.border', {'sticky':'nsew', 'children':[
        ('Button.focus', {'sticky':'nsew', 'children':[
            ('Button.padding', {'sticky':'nsew', 'children':[
                ('QingxuDrop.chevron', {'side':'right','sticky':''}),
                ('Button.label', {'sticky':'nsew'})]})]})]})])
    style.configure('Drop.TButton', anchor='w')

    button('Toolbutton', '#EDF1F7', '#EDF1F7', '#E5EBF5', '#E5EBF5', selected=SURFACE, padding=(12, 7), text=MUTED)
    style.map('Toolbutton', foreground=[('disabled','#94A0B1'), ('selected', BLUE), ('!selected', MUTED)])
    button('HandoffStep.TButton', CANVAS, CANVAS, '#EAF0F9', '#EAF0F9', text=MUTED, padding=(12, 12))
    button('Selected.HandoffStep.TButton', TINT, TINT, TINT, TINT, text=BLUE, padding=(12, 12))
    button('MonitorMode.TButton', CANVAS, CANVAS, '#EAF0F9', '#EAF0F9', padding=(10, 6))
    button('Selected.MonitorMode.TButton', TINT, TINT, TINT, TINT, text=BLUE, padding=(10, 6))
    button('Mini.Monitor.TButton', SURFACE, SURFACE, '#F1F5FB', '#F1F5FB', padding=(4, 2), text=MUTED)
    button('MonitorLink.TButton', SURFACE, SURFACE, '#F5F8FF', '#F5F8FF', padding=(2, 3))
    style.configure('MonitorLink.TButton', anchor='w')
    style.configure('Compact.MonitorLink.TButton', padding=(2, 2), font=(family, 9))

    style.layout('Panel.TFrame', [('Frame.border', {'sticky':'nsew'})])
    style.configure('Panel.TFrame', background=CANVAS, padding=18, relief='flat', borderwidth=0)
    style.layout('Shell.TNotebook', [('Notebook.client', {'sticky':'nsew'})])
    style.configure('Shell.TNotebook', background=CANVAS, borderwidth=0,
                    bordercolor=CANVAS, lightcolor=CANVAS, darkcolor=CANVAS)
    style.layout('Shell.TNotebook.Tab', [])

    tab_layout=[('Notebook.tab', {'sticky':'nsew','children':[
        ('Notebook.padding', {'sticky':'nsew','children':[
            ('Notebook.focus', {'sticky':'nsew','children':[
                ('Notebook.label',{'sticky':'nsew'})]})]})]})]
    for name in ('TNotebook','Line.TNotebook'):
        style.layout(name, [('Notebook.client',{'sticky':'nsew'})])
        style.configure(name, background=CANVAS, borderwidth=0, tabmargins=(0, 0, 0, 12),
                        bordercolor=CANVAS, lightcolor=CANVAS, darkcolor=CANVAS)
        style.layout(name+'.Tab', tab_layout)
        style.configure(name+'.Tab', padding=(14,8), font=(family,10), foreground=MUTED,
                        background=CANVAS, borderwidth=0, relief='flat',
                        bordercolor=CANVAS, lightcolor=CANVAS, darkcolor=CANVAS,
                        focuscolor=BLUE, focusthickness=1)
        style.map(name+'.Tab', foreground=[('selected',BLUE),('!selected',MUTED)],
                  background=[('selected',TINT),('active','#E9EDF5')],
                  bordercolor=[('focus',BLUE),('selected',TINT)],
                  relief=[('selected','flat'),('active','flat')], padding=[])
    style.layout('Shell.TNotebook', [('Notebook.client', {'sticky':'nsew'})])
    style.layout('Shell.TNotebook.Tab', [])

    # Keep the native editing element for IME, text selection and clipboard.
    style.layout('TEntry',[('Entry.field',{'sticky':'nsew','children':[
        ('Entry.padding',{'sticky':'nsew','children':[('Entry.textarea',{'sticky':'nsew'})]})]})])
    style.configure('TEntry',fieldbackground=SURFACE,foreground=INK,padding=(10,7),
                    borderwidth=1,relief='flat',bordercolor=LINE)
    style.map('TEntry',bordercolor=[('focus',BLUE),('disabled',LINE)],
              fieldbackground=[('disabled','#F1F3F7'),('!disabled',SURFACE)])

    style.configure('Treeview',rowheight=36,background=SURFACE,fieldbackground=SURFACE,
                    foreground=INK,borderwidth=0,relief='flat')
    style.configure('Usage.Treeview',rowheight=36,background=SURFACE,fieldbackground=SURFACE)
    style.configure('Treeview.Heading',font=(family,9),background='#EEF2F8',foreground=MUTED,padding=(8,10),relief='flat')
    style.configure('Usage.Treeview.Heading',font=(family,9),foreground=MUTED,padding=(8,10))
    for name in ('Treeview','Usage.Treeview'):
        style.map(name,background=[('selected',TINT)],foreground=[('selected',INK)])

    # Keep the native indicator and label in one keyboard-focusable control.
    side = max(14, round(root.winfo_fpixels('11p')))
    gap = max(5, round(side * .3))
    check_layout = [('Checkbutton.padding', {'sticky': 'nsew', 'children': [
        ('Checkbutton.indicator', {'side': 'left', 'sticky': ''}),
        ('Checkbutton.focus', {'side': 'left', 'sticky': 'w', 'children': [
            ('Checkbutton.label', {'sticky': 'w'})]})]})]
    for name in ('TCheckbutton', 'Clean.TCheckbutton',
                 'Preferences.TCheckbutton', 'Popup.TCheckbutton'):
        style.layout(name, check_layout)
        style.configure(name, background=SURFACE, foreground=INK, padding=(7, 5),
                        font=(family, 10), focuscolor=BLUE, focusthickness=1,
                        indicatorsize=side, indicatormargin=(0, 0, gap, 0),
                        indicatorbackground=SURFACE, indicatorforeground=SURFACE,
                        upperbordercolor='#8491A4', lowerbordercolor='#8491A4')
        style.map(name, foreground=[('disabled', '#94A0B1'), ('!disabled', INK)],
                  indicatorbackground=[('disabled', '#E9EDF3'), ('selected', BLUE),
                                       ('!selected', SURFACE)],
                  indicatorforeground=[('disabled', '#9CA9B9'), ('selected', SURFACE)],
                  upperbordercolor=[('focus', BLUE), ('selected', BLUE)],
                  lowerbordercolor=[('focus', BLUE), ('selected', BLUE)])

    style.configure('TRadiobutton', background=SURFACE, foreground=INK, padding=(4, 3),
                    font=(family, 10), focuscolor=BLUE, focusthickness=1,
                    indicatorsize=side, indicatormargin=(0, 0, gap, 0),
                    indicatorbackground=SURFACE, indicatorforeground=BLUE,
                    upperbordercolor='#8491A4', lowerbordercolor='#8491A4')
    style.map('TRadiobutton', foreground=[('disabled', '#94A0B1'), ('!disabled', INK)],
              indicatorbackground=[('disabled', '#E9EDF3'), ('!disabled', SURFACE)],
              indicatorforeground=[('disabled', '#9CA9B9'), ('selected', BLUE)],
              upperbordercolor=[('focus', BLUE), ('selected', BLUE)],
              lowerbordercolor=[('focus', BLUE), ('selected', BLUE)])

    style.configure('Horizontal.TProgressbar',background=BLUE,troughcolor='#E8EDF5',borderwidth=0)
    style.configure('Notice.TLabel',background=TINT,foreground='#31548B',padding=(14,10))
    style.configure('Alert.TLabel',background='#FFF4E4',foreground='#865716',padding=(14,10))


def attach_quiet_clicks(button):
    """Cancel pointer releases outside; keep native in-bounds/keyboard actions."""
    if not isinstance(button, ttk.Button) or hasattr(button, '_quiet_release_guard'):
        return button
    def release(event):
        if button.instate(['disabled']):
            return 'break'
        if not (0 <= event.x < button.winfo_width() and 0 <= event.y < button.winfo_height()):
            button.state(['!pressed', '!active'])
            return 'break'
    button._quiet_release_guard=button.bind('<ButtonRelease-1>',release,add='+')
    return button


def decorate_panels(widget):
    """Paint rounded surfaces without participating in Tk geometry negotiation.

    The decorative canvas uses place, never pack/grid. Native controls remain
    the foreground children, with their existing parent and focus semantics.
    """
    attach_quiet_clicks(widget)
    if isinstance(widget, ttk.Frame) and widget.cget('style') == 'Panel.TFrame' and not hasattr(widget, '_quiet_surface'):
        canvas = tk.Canvas(widget, background=CANVAS, borderwidth=0, highlightthickness=0, takefocus=False)
        canvas.place(x=0,y=0,relwidth=1,relheight=1,bordermode='ignore')
        canvas.tk.call('lower', canvas._w)
        widget._quiet_surface = canvas
        def draw(e):
            w,h=e.width,e.height
            r=min(16,max(2,w/4),max(2,h/4))
            canvas.delete('surface')
            canvas.create_polygon(1,r,1,1,r,1,w-r,1,w-1,1,w-1,r,w-1,h-r,w-1,h-1,w-r,h-1,
                                  r,h-1,1,h-1,1,h-r,smooth=True,splinesteps=20,
                                  fill=SURFACE,outline=LINE,tags='surface')
        canvas.bind('<Configure>',draw)
    for child in widget.winfo_children():
        if child is not getattr(widget, '_quiet_surface', None):
            decorate_panels(child)
