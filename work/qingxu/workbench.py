"""Qingxu: task-oriented workspaces around the conservative 0.9 core.

The GUI does not send messages to Codex or assume its focused conversation.
I/O runs on one bounded worker; its results are discarded after a source switch.
"""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tkinter as tk
from tkinter import filedialog, font, messagebox, simpledialog, ttk

import core
from app import App, TITLE, VERSION, PRESETS, FILE_MODEL, MODEL_CHOICES, CONFIG_FIELDS, flash_taskbar
from chats import path_key
from config_store import ConfigStore
from context_usage import chat_metrics, file_limit
from handoff import HandoffStore, TemplateStore
from monitor import MonitorService
from preferences import PreferenceStore, relay_settings
from privacy import ensure_private
from relay import Relay
from sync import read_file, safe_path, sha
from ui_handoff import HandoffPanel
from ui_monitor import UsagePanel, FloatingMonitor
from ui_preferences import PreferencesPanel
from ui_brand import BrandMark, set_window_icon
from ui_controls import ChoiceButton, install_controls
from ui_quiet import install_quiet, decorate_panels, CANVAS as BG, SURFACE, INK, MUTED as SECONDARY, BLUE, LINE as BORDER, SIDEBAR




def final_models(parsed, selection):
    """Resolve the configuration that would exist, including inherited children."""
    main = selection.get(core.MODEL, core.config_value(parsed, core.MODEL))
    effort = selection.get("model_reasoning_effort", core.config_value(parsed, "model_reasoning_effort"))
    child = selection.get(core.AGENT_MODEL, core.config_value(parsed, core.AGENT_MODEL)) or main
    child_effort = selection.get(core.AGENT_EFFORT, core.config_value(parsed, core.AGENT_EFFORT))
    return main, effort, child, child_effort


DEFAULT_CHOICE = "使用默认"


def compact_today_cost(text):
    """Abbreviate a large sidebar estimate without losing the original value."""
    if not text.startswith("今日 $"):
        return text
    raw = text.removeprefix("今日 $")
    marker = "*" if raw.endswith("*") else ""
    try:
        amount = Decimal(raw.removesuffix("*").replace(",", ""))
        if not amount.is_finite() or amount < 1000:
            return text
        for divisor, unit in ((Decimal("1e12"), "T"), (Decimal("1e9"), "B"),
                              (Decimal("1e6"), "M"), (Decimal("1e3"), "K")):
            if amount >= divisor:
                scaled = amount / divisor
                short = (f"{amount:.1E}" if amount >= Decimal("1e15") else
                         (f"{scaled:.0f}" if scaled >= 100 else
                          f"{scaled:.1f}".rstrip("0").rstrip(".")) + unit)
                return "今日≈$" + short + marker
    except InvalidOperation:
        pass
    return text


class Workbench(App):
    def __init__(self, root, relay=None, data_root=None):
        self.root, self.relay = root, relay or Relay()
        self.data_root = ensure_private(Path(data_root or Path(__file__).parent / "data").absolute())
        self.pref_store = PreferenceStore(self.data_root, legacy_settings=self.relay.settings)
        self.preferences_error = None
        try:
            self.prefs = self.pref_store.load()
        except (OSError, ValueError) as exc:
            self.prefs = dict(self.pref_store.defaults)
            self.preferences_error = str(exc)
        self.relay.settings = relay_settings(self.prefs, self.relay.settings)
        self.handoff_store = HandoffStore(self.prefs["handoff_dir"])
        self.template_store = TemplateStore(self.data_root)
        self.config_store = ConfigStore(self.data_root / "config-backups")
        self.monitor = MonitorService(self.relay.settings["chat_db"], self.prefs["monitor"])
        self.pid, self.chat, self.catalog, self.snapshot = None, None, None, {}
        self.metric_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="qingxu-reader")
        self.metric_job = self.metric_timer = None
        self.metric_generation, self.request_cache, self.rows = 0, {}, []
        self.closed = False
        self.status = tk.StringVar(root, value="选择项目和聊天，查看用量或准备接续。")
        self.context_notice = tk.StringVar(root, value="监测跟随轻续所选聊天；可打开悬浮窗查看最近活动。")
        self.selection_info = tk.StringVar(root)
        self.page_title = tk.StringVar(root)
        self.context_attention = False
        self.configure_theme()
        root.title(f"{TITLE} {VERSION}")
        root.geometry("1320x880")
        root.minsize(980, 680)
        root.configure(bg=BG)
        icon = Path(__file__).with_name("qingxu.ico")
        if os.name == "nt" and icon.is_file():
            root.iconbitmap(str(icon))
        # Original vector brand; the bundled ICO is rebuilt by tools/build-windows.py.
        try:
            set_window_icon(root)
        except tk.TclError:
            pass
        self.build_shell()
        decorate_panels(self.root)
        self.floating = FloatingMonitor(self)
        self.root.report_callback_exception = self.callback_error
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Destroy>", self.stop_metrics, add="+")
        self.root.bind("<Control-1>", lambda _: self.show_page("usage"))
        self.root.bind("<Control-2>", lambda _: self.show_page("handoff"))
        self.root.bind("<Control-3>", lambda _: self.show_page("settings"))
        self.root.bind("<Control-4>", lambda _: self.show_page("statistics"))
        self.show_page("usage")
        try:
            self.reload_choices()
            self.recall_chat()
            if not self.chat and self.catalog and self.catalog.get("chats"):
                self.choose_record(self.catalog["chats"][0])
        except Exception as exc:
            self.set_status("尚未连接 Codex 数据。可在设置选择目录，或手动选择项目目录接续。" + str(exc))
        if self.preferences_error:
            self.set_status("偏好读取失败；已保留原文件。" + self.preferences_error)
        self._activate_cached_statistics()
        self.schedule_metrics()

    def configure_theme(self):
        if getattr(self.root, "_qingxu_quiet", False):
            return
        families = set(font.families(self.root))
        self.font_family = next((name for name in ("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans") if name in families), "TkDefaultFont")
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
            font.nametofont(name).configure(family=self.font_family, size=10)
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=(self.font_family, 10), background=BG, foreground=INK)
        style.configure("App.TFrame", background=BG)
        style.configure("Side.TFrame", background=SURFACE)
        style.configure("Card.TFrame", background=SURFACE, relief="flat")
        for name, background, foreground, size, weight in (
            ("TLabel", BG, INK, 10, "normal"), ("Title.TLabel", BG, INK, 14, "bold"),
            ("Heading.TLabel", SURFACE, INK, 12, "bold"), ("Section.TLabel", BG, INK, 12, "bold"),
            ("CardTitle.TLabel", SURFACE, INK, 12, "bold"), ("Card.TLabel", SURFACE, INK, 10, "normal"),
            ("Muted.TLabel", BG, SECONDARY, 9, "normal"), ("CardMuted.TLabel", SURFACE, SECONDARY, 9, "normal"),
            ("Number.TLabel", SURFACE, INK, 19, "bold"), ("Side.TLabel", SURFACE, SECONDARY, 9, "normal")):
            style.configure(name, background=background, foreground=foreground, font=(self.font_family, size, weight))
        # Pressed never shifts, scales or appears recessed: only a soft light tint.
        style.configure("TButton", padding=(10, 5), background="#F0F1F4", relief="flat", borderwidth=0, width=0,
                        shiftrelief=0, focusthickness=2, focuscolor=BLUE)
        style.map("TButton", background=[("disabled", "#EFF0F2"), ("pressed", "#EAF4FF"), ("active", "#E2EEFB")],
                  relief=[("pressed", "flat"), ("!disabled", "flat")], foreground=[("disabled", "#9A9CA1")])
        style.configure("Primary.TButton", background=BLUE, foreground="white", font=(self.font_family, 10, "bold"), shiftrelief=0)
        style.map("Primary.TButton", background=[("disabled", "#BDD9F5"), ("pressed", "#3B9BFF"), ("active", "#238CFF")],
                  relief=[("pressed", "flat"), ("!disabled", "flat")], foreground=[("disabled", "#F7FAFF"), ("!disabled", "white")])
        style.configure("Sidebar.Ghost.TButton", anchor="w", padding=(9, 7), font=(self.font_family, 10))
        style.configure("Sidebar.Soft.TButton", anchor="w", padding=(9, 7), font=(self.font_family, 10))
        style.configure("TEntry", padding=(7, 4), fieldbackground=SURFACE, bordercolor=BORDER, lightcolor=SURFACE, darkcolor=SURFACE)
        style.layout("Shell.TNotebook.Tab", [])
        style.configure("Shell.TNotebook", tabmargins=0, borderwidth=0, background=BG)
        style.configure("Horizontal.TProgressbar", troughcolor="#E7EBF1", background=BLUE, thickness=9, borderwidth=0)
        style.configure("Treeview", rowheight=30, fieldbackground=SURFACE, background=SURFACE, borderwidth=0)
        style.configure("Treeview.Heading", font=(self.font_family, 10, "bold"), background="#EDF0F4", relief="flat")
        style.configure("Metrics.Treeview", rowheight=25)
        style.configure("Notice.TLabel", background="#EDF4FA", foreground="#245078", padding=(9, 4))
        style.configure("Alert.TLabel", background="#FFF4E4", foreground="#794705", padding=(9, 4))
        install_controls(self.root)
        self.configure_checks(style)
        install_quiet(self.root, self.font_family)

    def build_shell(self):
        shell = ttk.Frame(self.root, style="App.TFrame")
        shell.pack(fill="both", expand=True)
        side = ttk.Frame(shell, style="Side.TFrame", width=202, padding=(14, 24))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self.sidebar = side
        tk.Frame(shell, background=BORDER, width=1).pack(side="left", fill="y")
        brand_row = ttk.Frame(side, style="Side.TFrame")
        brand_row.pack(fill="x", padx=4, pady=(0, 7))
        BrandMark(brand_row, size=34, background=SIDEBAR).pack(side="left", padx=(0, 7))
        tk.Label(brand_row, text="轻续", bg=SIDEBAR, fg=INK,
                 font=(self.font_family, 17, "bold"), anchor="w").pack(side="left")
        ttk.Label(side, text="本地工作台", style="SideSection.TLabel").pack(anchor="w", padx=5, pady=(0, 26))
        ttk.Label(side, text="工作空间", style="SideSection.TLabel").pack(anchor="w", padx=9, pady=(0, 9))
        self.nav = {}
        self.today_cost = tk.StringVar(self.root, value="今日 —")
        self.today_cost_full = tk.StringVar(self.root, value="今日 —")

        def add_navigation(key, label, side_mode="top"):
            button = ttk.Button(side, text=label, style="Sidebar.Ghost.TButton",
                                command=lambda k=key: self.show_page(k))
            button.pack(side=side_mode, fill="x", pady=4)
            self.nav[key] = button

        for key, label in (("handoff", "会话接续"), ("usage", "用量概览"), ("statistics", "用量统计")):
            add_navigation(key, label)
        self.floating_button = ttk.Button(side, text="打开悬浮监测", style="Outline.TButton",
                                          command=lambda: self.floating.show())
        self.floating_button.pack(side="bottom", fill="x", pady=2)
        add_navigation("settings", "设置", "bottom")
        ttk.Separator(side).pack(side="bottom", fill="x", pady=5)
        self.today_label = ttk.Button(side, textvariable=self.today_cost, style="Sidebar.Ghost.TButton",
                                      command=self.show_today_usage)
        self.today_label.pack(side="bottom", fill="x", pady=(3, 6))
        self.today_tip = tk.Label(self.root, textvariable=self.today_cost_full,
                                  background=SURFACE, foreground=INK, font=(self.font_family, 9),
                                  padx=8, pady=5, highlightthickness=1, highlightbackground=BORDER,
                                  takefocus=False)
        self.today_label.bind("<Enter>", self._show_today_tip, add="+")
        self.today_label.bind("<FocusIn>", self._show_today_tip, add="+")
        self.today_label.bind("<Leave>", self._hide_today_tip, add="+")
        self.today_label.bind("<FocusOut>", self._hide_today_tip, add="+")
        self.today_label.bind("<Unmap>", self._hide_today_tip, add="+")
        self.version_label = ttk.Label(side, text=VERSION, style="SideSection.TLabel")
        self.version_label.pack(side="bottom", anchor="w", padx=9, pady=(0, 2))
        main = ttk.Frame(shell, style="App.TFrame", padding=(24, 22, 22, 14))
        main.pack(side="left", fill="both", expand=True)
        self.titlebar = ttk.Frame(main)
        self.titlebar.pack(fill="x", pady=(0, 18))
        headings = ttk.Frame(self.titlebar, style="App.TFrame")
        headings.pack(side="left", fill="x", expand=True)
        ttk.Label(headings, textvariable=self.page_title, style="Title.TLabel").pack(anchor="w")
        self.page_caption = tk.StringVar(self.root)
        self.caption_label = ttk.Label(headings, textvariable=self.page_caption, style="Muted.TLabel")
        self.caption_label.pack(anchor="w", pady=(4, 0))
        self.manual_project_button = self.button(self.titlebar, "选择项目目录…", self.choose_manual_project,
                                                 style="Outline.TButton", feedback=self.status)
        self.manual_project_button.pack(side="right")
        self.picker = ttk.Frame(main, style="Panel.TFrame", padding=(16, 12))
        self.picker.pack(fill="x", pady=(0, 16))
        self.source_kind = tk.StringVar(value="按项目选聊天")
        modes = ttk.Frame(self.picker, style="Card.TFrame")
        modes.grid(row=0, column=0, padx=(0, 12))
        for label, mode in (("按项目", "按项目选聊天"), ("最近聊天", "Codex 最近聊天")):
            ttk.Radiobutton(modes, text=label, value=mode, variable=self.source_kind, style="Toolbutton", command=lambda: self.guarded(self.reload_choices, self.status)).pack(side="left", padx=2)
        self.project_label = ttk.Label(self.picker, text="项目", style="Card.TLabel")
        self.project_label.grid(row=0, column=1)
        self.category_choice = ChoiceButton(self.picker, state="readonly", width=15)
        self.category_choice.grid(row=0, column=2, sticky="ew", padx=(7, 12))
        self.category_choice.bind("<<ComboboxSelected>>", lambda _: self.guarded(self.filter_chats, self.status))
        chat_label = ttk.Label(self.picker, text="聊天", style="Card.TLabel")
        chat_label.grid(row=0, column=3)
        self.project_choice = ChoiceButton(self.picker, state="disabled", width=21)
        self.project_choice.grid(row=0, column=4, sticky="ew", padx=(7, 10))
        self.project_choice.bind("<<ComboboxSelected>>", lambda _: self.guarded(self.select_project, self.status))
        refresh = self.button(self.picker, "刷新", self.refresh_catalog, style="Ghost.TButton", feedback=self.status)
        refresh.grid(row=0, column=5)
        self.picker.columnconfigure(2, weight=1)
        self.picker.columnconfigure(4, weight=2)
        detail = self.picker_detail = ttk.Button(
            self.picker, text="聊天详情", style="Ghost.TButton",
            command=lambda: messagebox.showinfo("所选聊天和工作目录",
                                                self.selection_info.get(), parent=self.root))
        detail.grid(row=1, column=0, columnspan=6, sticky="w", pady=(2, 0))
        self._compact_picker = False

        def fit_picker(event):
            controls = (modes, self.project_label, chat_label, refresh)
            face = font.nametofont("TkDefaultFont", root=self.root)
            minimum_choices = max(120, face.measure("中" * 6)) + max(150, face.measure("中" * 8))
            required = sum(control.winfo_reqwidth() for control in controls) + minimum_choices + 46
            narrow = event.width < required
            if narrow == self._compact_picker:
                return
            self._compact_picker = narrow
            if narrow:
                chat_label.grid_configure(row=1, column=0, sticky="w", pady=(6, 0))
                self.project_choice.grid_configure(row=1, column=1, columnspan=4, pady=(6, 0))
                refresh.grid_configure(row=1, pady=(6, 0))
            else:
                chat_label.grid_configure(row=0, column=3, sticky="", pady=0)
                self.project_choice.grid_configure(row=0, column=4, columnspan=1, pady=0)
                refresh.grid_configure(row=0, pady=0)
            if detail.winfo_manager():
                detail.grid_configure(row=0 if narrow else 1, column=5 if narrow else 0,
                                      columnspan=1 if narrow else 6)

        self.picker.bind("<Configure>", fit_picker)
        self.choice_records, self.category_map, self.loaded_category = {}, {}, ""
        self.loaded_source = self.source_kind.get()
        self.context_banner = ttk.Label(main, textvariable=self.context_notice, style="Notice.TLabel", wraplength=920)
        self.context_compact = ttk.Button(
            main, text="聊天状态提醒 · 查看详情", style="AlertCompact.TButton",
            command=lambda: messagebox.showinfo("所选聊天状态", self.context_notice.get(), parent=self.root))
        # Normal progress belongs in the overview card; global banner appears
        # only when there is an actionable warning or a read failure.
        self.context_banner.bind("<Configure>", lambda e: self.context_banner.configure(wraplength=max(300, e.width - 30)))
        self.footer = ttk.Label(main, textvariable=self.status, style="Muted.TLabel", wraplength=950)
        self.footer.pack(side="bottom", fill="x", pady=(4, 0))
        self.footer.bind("<Configure>", lambda e: self.footer.configure(wraplength=max(300, e.width - 10)))
        self.tabs = ttk.Notebook(main, style="Shell.TNotebook")
        self.tabs.pack(fill="both", expand=True)
        self.frames = [ttk.Frame(self.tabs) for _ in range(4)]
        for frame, name in zip(self.frames, ("会话接续", "用量概览", "设置", "用量统计")):
            self.tabs.add(frame, text=name)
        self.handoff_panel = HandoffPanel(self.frames[0], self)
        self.handoff_panel.pack(fill="both", expand=True)
        self.usage_panel = UsagePanel(self.frames[1], self, billing_parent=self.frames[3])
        self.usage_panel.pack(fill="both", expand=True)
        self.chat_usage = self.usage_panel.chat_usage
        self.settings_tabs = ttk.Notebook(self.frames[2], style="Line.TNotebook")
        self.settings_tabs.enable_traversal()
        self.settings_tabs.pack(fill="both", expand=True)
        self.preferences_page, self.config_page = ttk.Frame(self.settings_tabs), ttk.Frame(self.settings_tabs)
        self.settings_tabs.add(self.preferences_page, text="目录与提醒")
        self.settings_tabs.add(self.config_page, text="Codex 配置")
        self.preferences_panel = PreferencesPanel(self.preferences_page, self)
        self.preferences_panel.pack(fill="both", expand=True)
        self.build_config(self.config_page)
        self.settings_tabs.bind("<<NotebookTabChanged>>", self.config_tab_changed)
        self._compact_shell = False
        self.root.bind("<Configure>", self._fit_shell, add="+")

    def show_page(self, key):
        index = {"handoff": 0, "usage": 1, "settings": 2, "statistics": 3}[key]
        previous = getattr(self, "page", None)
        if previous is not None and previous != key:
            self.status.set(self.handoff_panel.feedback.get() if key == "handoff" else "")
        self.tabs.select(self.frames[index])
        self.page = key
        self.page_title.set(self.nav[key].cget("text").removeprefix("⚙ "))
        captions = {"usage": "掌握上下文余量，适时整理，再轻松继续。", "handoff": "把旧聊的任务进度带到同项目的新聊。", "settings": "把目录、提醒和模型调整成你的工作方式。", "statistics": "看清消耗，把每一次请求放在同一口径下比较。"}
        self.page_caption.set(captions[key])
        if key == "settings":
            self.picker_detail.grid_remove()
        else:
            self.picker_detail.grid(row=0 if self._compact_picker else 1,
                                    column=5 if self._compact_picker else 0,
                                    columnspan=1 if self._compact_picker else 6)
        if key == "statistics":
            self.picker.pack_forget()
            self.manual_project_button.pack_forget()
            self.titlebar.pack_forget()
            self.footer.pack_forget()
            self.usage_panel.billing_panel.activate()
        else:
            if not self.titlebar.winfo_manager():
                self.titlebar.pack(fill="x", pady=(0, 6 if self._compact_shell else 18), before=self.tabs)
            if not self.picker.winfo_manager():
                before = (self.context_compact if self.context_compact.winfo_manager() else
                          self.context_banner if self.context_banner.winfo_manager() else self.tabs)
                self.picker.pack(fill="x", pady=(0, 6 if self._compact_shell else 16), before=before)
            if not self.manual_project_button.winfo_manager():
                self.manual_project_button.pack(side="right")
            if not self.footer.winfo_manager():
                self.footer.pack(side="bottom", fill="x", pady=(4, 0), before=self.tabs)
        self.sync_context_banner()
        for name, button in self.nav.items():
            button.configure(style="Sidebar.Soft.TButton" if name == key else "Sidebar.Ghost.TButton")
        self._fit_sidebar()

    def sync_context_banner(self):
        self.usage_panel.set_compact_alert(
            self.context_attention and self._compact_shell and self.page == "usage")
        if self.context_attention and self.page in ("usage", "handoff"):
            if self._compact_shell:
                self.context_banner.pack_forget()
                if self.handoff_panel.binding_warning:
                    label = "项目身份已变化 · 查看详情"
                elif self.context_notice.get().startswith("监测暂不可读"):
                    label = "监测暂不可读 · 查看详情"
                else:
                    label = "聊天状态提醒 · 查看详情"
                self.context_compact.configure(text=label)
                self.context_compact.pack(fill="x", pady=(0, 3), before=self.tabs)
            else:
                self.context_compact.pack_forget()
                self.context_banner.pack(fill="x", pady=(0, 5), before=self.tabs)
        else:
            self.context_banner.pack_forget()
            self.context_compact.pack_forget()

    def _fit_shell(self, event):
        if event.widget is not self.root:
            return
        compact = event.height <= 740 and float(self.root.tk.call("tk", "scaling")) >= 2.0
        if compact == self._compact_shell:
            return
        self._compact_shell = compact
        if compact:
            self.caption_label.pack_forget()
            self.version_label.pack_forget()
        else:
            self.caption_label.pack(anchor="w", pady=(4, 0))
            self.version_label.pack(side="bottom", anchor="w", padx=9, pady=(0, 2))
        if self.titlebar.winfo_manager():
            self.titlebar.pack_configure(pady=(0, 6 if compact else 18))
        if self.picker.winfo_manager():
            self.picker.pack_configure(pady=(0, 6 if compact else 16))
        self.picker.configure(padding=(10, 6) if compact else (16, 12))
        self.sync_context_banner()

    def show_today_usage(self):
        panel = self.usage_panel.billing_panel
        if panel.period.get() != "今天":
            panel.period.set("今天")
            panel.changed(panel.period)
        if self.page != "statistics":
            self.show_page("statistics")

    def set_today_cost(self, text):
        full = text or "今日 —"
        self.today_cost_full.set(full)
        self.today_cost.set(compact_today_cost(full))
        self._hide_today_tip()
        self._fit_sidebar()

    def _show_today_tip(self, _event=None):
        if self.today_cost_full.get() == self.today_cost.get() or not self.today_label.winfo_ismapped():
            return
        x = self.today_label.winfo_rootx() - self.root.winfo_rootx()
        y = self.today_label.winfo_rooty() - self.root.winfo_rooty()
        self.today_tip.place(x=max(0, x), y=max(0, y - 3), anchor="sw")
        self.today_tip.lift()

    def _hide_today_tip(self, _event=None):
        self.today_tip.place_forget()

    def _fit_sidebar(self):
        required = 30 + max(self.floating_button.winfo_reqwidth(), self.today_label.winfo_reqwidth(),
                            *(button.winfo_reqwidth() for button in self.nav.values()))
        self.sidebar.configure(width=max(202, required))

    def _activate_cached_statistics(self):
        panel = self.usage_panel.billing_panel
        home, _ = panel._source()
        cache = panel._index_directory(home) / "requests.sqlite3"
        if cache.is_file() and not cache.is_symlink():
            panel.activate()

    def set_status(self, text):
        self.status.set(text)

    def show_knowledge_settings(self):
        self.show_page("settings")
        self.settings_tabs.select(self.preferences_page)
        self.root.after_idle(self.preferences_panel.show_knowledge)

    def chat_catalog(self, result):
        self.catalog = result
        self.usage_panel.render_catalog(result)

    def clear_project(self):
        self.snapshot = {}
        self.handoff_panel.set_record(self.chat)
        self.preferences_panel.refresh_project()
        self.usage_panel.set_record(self.chat)
        self.watch_chat()

    def unsaved(self):
        return self.handoff_panel.has_unsaved()

    def discard_ok(self):
        return not self.unsaved() or messagebox.askyesno(TITLE, "当前摘要有未保存的编辑。放弃后切换？", parent=self.root)

    def choose_record(self, record):
        if record and str(record.get("chat_id", "")).startswith("manual-"):
            if not self.same_chat(record) and not self.discard_ok():
                return
            self.apply_selection(record)
            return
        self.choose_usage_chat(record)

    def choose_manual_project(self):
        if not self.discard_ok():
            return
        selected = filedialog.askdirectory(parent=self.root, title="选择接续项目的工作目录")
        if not selected:
            return
        folder = Path(selected).absolute()
        label = simpledialog.askstring("手动接续", "给这次旧聊天起一个名称（方便再次找到它）：", initialvalue="手动接续", parent=self.root)
        if not label:
            return
        identity = "manual-" + hashlib.sha256((path_key(str(folder)) + "\0" + label).encode()).hexdigest()[:16]
        record = {"chat_id": identity, "path": str(folder), "label": label, "app_project_id": None,
                  "app_project_name": folder.name, "project_id": None, "updated_at": 0}
        self.apply_selection(record)
        self.category_choice.set(folder.name)
        self.project_choice.set(label)
        self.set_status("手动接续已选定；没有绑定 Codex 日志，用量显示未知。")
        self.show_page("handoff")

    def open_path(self, path):
        value = Path(path).expanduser().absolute()
        if not value.exists():
            raise ValueError("目录尚未创建。请先保存摘要，或在设置中保存目录。")
        if os.name == "nt":
            os.startfile(str(value))
        elif os.sys.platform == "darwin":
            subprocess.Popen(["open", str(value)])
        else:
            subprocess.Popen(["xdg-open", str(value)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def apply_preferences(self, updates, create_dirs=False):
        changing_source = updates.get("codex_home", self.prefs.get("codex_home")) != self.prefs.get("codex_home")
        if changing_source and not self.discard_ok():
            raise ValueError("已取消切换数据目录；原配置、聊天和未保存摘要均已保留。")
        candidate = self.pref_store.save(updates, expected=self.prefs, create_dirs=create_dirs)
        settings = relay_settings(candidate, self.relay.settings)
        source_changed = settings["chat_db"] != self.relay.settings["chat_db"]
        old_config = self.relay.settings["config"]
        self.prefs, self.relay.settings = candidate, settings
        self.handoff_store = HandoffStore(candidate["handoff_dir"])
        self.template_store = TemplateStore(self.data_root)
        self.metric_generation += 1
        self.monitor = MonitorService(settings["chat_db"], candidate["monitor"])
        self.rows = []
        self.floating.render([])
        self.usage_panel.render([])
        self.handoff_panel.refresh_preferences()
        if settings["config"] != old_config:
            self.config_path.set(settings["config"])
            self.config_auto_read = False
        if source_changed:
            self.usage_panel.billing_panel.source_changed()
            self._activate_cached_statistics()
            self.request_cache = {}
            self.pid, self.chat = None, None
            self.catalog = {"app_projects": [], "chats": [], "total": 0}
            self.chat_catalog(self.catalog)
            self.clear_project()
            self.project_choice.set("")
            self.category_choice.set("")
            self.selection_info.set("数据目录已切换；请从新目录选择聊天。")
            self.guarded(self.reload_choices, self.status)
        self.refresh_usage()
        self.refresh_metrics()
        return candidate

    def close(self):
        if not self.discard_ok():
            return
        if self.preferences_panel.has_unsaved() and not messagebox.askyesno(TITLE, "目录或提醒设置尚未保存。放弃这些设置并退出？", parent=self.root):
            return
        self.closed = True
        self.root.destroy()

    def watch_chat(self):
        self.metric_generation += 1
        self.request_cache = {}
        self.rows = []
        self.context_notice.set("正在读取所选聊天…" if self.chat else "选择聊天后显示上下文参考；没有 Codex 数据也可手动接续。")
        self.context_banner.configure(style="Notice.TLabel")
        self.context_attention = False
        self.sync_context_banner()
        if hasattr(self, "floating"):
            self.floating.render([])
        self.schedule_metrics()

    def refresh_metrics(self):
        self.metric_generation += 1
        self.schedule_metrics()

    def refresh_catalog(self):
        if self.reload_choices():
            self.refresh_metrics()
            self.set_status("列表已刷新。监测只跟随轻续选择，不读取 Codex 窗口焦点。")

    @staticmethod
    def collect_metrics(settings, service, records, identity, cache):
        # Avoid full history totals on every background tick.
        config = file_limit(settings["config"])
        catalog = None
        try:
            catalog = Relay(settings).chats(limit=None)
            records = catalog["chats"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        rows = service.poll(records, selected_id=identity, config_limit=config, official_limit=None, limit=5)
        detail = None
        if identity and not identity.startswith("manual-"):
            try:
                detail = chat_metrics(settings["chat_db"], identity, include_totals=True, request_cache=cache)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                detail = {"sample": None, "requests": None, "sources": None,
                          "requests_error": str(exc), "sources_error": str(exc)}
        return rows, detail, catalog

    def update_metrics(self):
        self.metric_timer = None
        if self.closed:
            return
        if self.metric_job is not None:
            generation, identity, job = self.metric_job
            if not job.done():
                self.schedule_metrics(150)
                return
            self.metric_job = None
            if generation == self.metric_generation:
                try:
                    rows, detail, catalog = job.result()
                    self.render_metrics(rows, detail, catalog)
                except Exception as exc:
                    self.context_notice.set("监测暂不可读 · " + str(exc))
                    self.context_banner.configure(style="Notice.TLabel")
                    self.context_attention = True
                    self.sync_context_banner()
                    self.usage_panel.render([])
                    self.floating.render([])
                self.schedule_metrics(15000)
                return
        identity = self.chat.get("chat_id") if self.chat else None
        records = list((self.catalog or {}).get("chats", []))
        if self.chat and identity.startswith("manual-"):
            records.insert(0, self.chat)
        self.metric_job = self.metric_generation, identity, self.metric_worker.submit(
            self.collect_metrics, dict(self.relay.settings), self.monitor, records, identity, self.request_cache)
        self.schedule_metrics(150)

    def render_metrics(self, rows, detail, catalog):
        identity_warning = None
        current = next((r for r in (catalog or {}).get("chats", []) if self.chat and r["chat_id"] == self.chat["chat_id"]), None)
        if current and not self.same_chat(current):
            identity_warning = "此聊天的工作目录或项目归属已变化。请重新选择该聊天并核对；当前草稿已保留。"
            rows = [row for row in rows if row.get("chat_id") != current["chat_id"]]
            detail = {"sample": None, "requests": None, "sources": None, "requests_error": identity_warning}
        self.handoff_panel.binding_warning = identity_warning
        self.rows = rows
        if catalog:
            self.chat_catalog(catalog)
            # Refresh the choices without changing the current draft/selection.
            self.set_categories(catalog.get("app_projects", []))
            recent = self.source_kind.get() == "Codex 最近聊天"
            records = [r for r in catalog["chats"] if recent or r.get("app_project_id") == (self.chat or {}).get("app_project_id")]
            self.choice_records = self.chat_records(records)
            self.project_choice.configure(values=list(self.choice_records), state="readonly" if self.choice_records else "disabled")
            selected_label = next((name for name, r in self.choice_records.items() if self.chat and r["chat_id"] == self.chat["chat_id"]), None)
            if selected_label:
                self.project_choice.set(selected_label)
        self.usage_panel.render(rows)
        self.floating.render(rows)
        selected = next((row for row in rows if row.get("selected")), None)
        self.context_attention = bool(selected and selected["level"] in ("warning", "alert"))
        if selected:
            self.context_notice.set(selected["message"])
            self.context_banner.configure(style="Alert.TLabel" if self.context_attention else "Notice.TLabel")
        elif not self.chat:
            self.context_notice.set("可选择一个聊天，或打开悬浮窗查看最近活动。")
        else:
            self.context_notice.set("当前聊天没有可用监测样本。可使用会话接续，不会把未知数值当作零。")
        if identity_warning:
            self.context_notice.set(identity_warning)
            self.context_banner.configure(style="Alert.TLabel")
            self.context_attention = True
            self.handoff_panel.feedback.set(identity_warning)
        self.sync_context_banner()
        if detail:
            self.chat_usage.show_sample(detail.get("sample"), (selected or {}).get("message"))
            self.chat_usage.show_requests(detail.get("requests"), detail.get("requests_error"))
            self.chat_usage.show_sources(detail.get("sources"), detail.get("sources_error"))
            self.chat_usage.show_context_diagnosis((selected or {}).get("level", "unknown"), (selected or {}).get("message", "暂无参考"))
        targets = [selected] if selected else rows[:1] if not self.chat else []
        for row in targets:
            if row and self.monitor.should_notify(row):
                flash_taskbar(self.root)
                # Bring up the small monitor as the visible, non-modal warning.
                self.floating.show()
                self.set_status("换聊提醒 · " + row.get("title", "聊天") + "：" + row["message"])

    def stop_metrics(self, event):
        if event.widget is self.root:
            self.closed = True
            if self.metric_timer is not None:
                try:
                    self.root.after_cancel(self.metric_timer)
                except tk.TclError:
                    pass
            self.metric_worker.shutdown(wait=False, cancel_futures=True)

    def refresh_usage(self):
        if not self.relay.settings.get("snapshot_enabled"):
            self.usage_panel.snapshot_disabled()
            return
        try:
            self.usage_panel.render_snapshot(self.relay.status())
        except Exception as exc:
            self.usage_panel.snapshot_disabled()
            self.set_status("ccusage 快照读取失败 · " + str(exc))

    def config_tab_changed(self, _event=None):
        if self.settings_tabs.select() == str(self.config_page) and not self.config_auto_read:
            self.config_auto_read = True
            self.guarded(self.load_config, self.config_status)

    def build_config(self, frame):
        self.original_config = self.original_config_path = self.config_preview = None
        self.setting_preset, self.use_file_catalog, self.config_auto_read = False, False, False
        self.file_model = self.file_agent_model = None
        self.config_status = tk.StringVar(value="读取配置，勾选需要修改的项。所有写入均先预览、备份和读回。")
        self.config_source, self.config_scope, self.agent_effort_note = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.config_path = tk.StringVar(value=self.relay.settings["config"])
        self.model_view, self.preset = tk.StringVar(value=FILE_MODEL), tk.StringVar(value=PRESETS[2])
        footer = ttk.Frame(frame, style="Card.TFrame", padding=(8, 6))
        footer.pack(side="bottom", fill="x", pady=(4, 0))
        actions = ttk.Frame(footer, style="Card.TFrame")
        actions.pack(fill="x")
        self.button(actions, "预览修改", self.preview_config, style="Outline.TButton",
                    feedback=self.config_status).pack(side="left")
        self.config_apply = self.button(actions, "备份并应用", self.apply_config, style="Primary.TButton", feedback=self.config_status)
        self.config_apply.pack(side="left", padx=8)
        self.config_apply.configure(state="disabled")
        self.button(actions, "恢复配置备份…", self.restore_config, style="Ghost.TButton",
                    feedback=self.config_status).pack(side="right")
        feedback = ttk.Label(footer, textvariable=self.config_status, style="CardMuted.TLabel", wraplength=900)
        feedback.pack(anchor="w", pady=(6, 0))
        footer.bind("<Configure>", lambda event: feedback.configure(wraplength=max(140, event.width - 24)))
        self.config_canvas, body = self.scroll_page(frame)
        notes = []
        source = ttk.Frame(body, style="Card.TFrame", padding=(8, 6))
        source.pack(fill="x", pady=(4, 3))
        ttk.Label(source, text="目标配置文件", style="Heading.TLabel").pack(anchor="w")
        row = ttk.Frame(source, style="Card.TFrame")
        row.pack(fill="x", pady=4)
        ttk.Entry(row, textvariable=self.config_path).pack(side="left", fill="x", expand=True)
        self.button(row, "选择…", self.choose_config, style="Outline.TButton",
                    feedback=self.config_status).pack(side="left", padx=5)
        self.button(row, "读取", self.load_config, style="Ghost.TButton",
                    feedback=self.config_status).pack(side="left")
        scope = ttk.Label(source, textvariable=self.config_scope, style="CardMuted.TLabel", wraplength=880)
        scope.pack(anchor="w")
        notes.append(scope)
        self.config_items, self.config_entries, self.config_cells = {}, {}, {}

        def section(title, keys, hint, *, numeric_scheme=False):
            ttk.Separator(body).pack(fill="x", padx=8, pady=(2, 0))
            card = ttk.Frame(body, style="Card.TFrame", padding=(8, 7))
            card.pack(fill="x", pady=(0, 4))
            ttk.Label(card, text=title, style="Heading.TLabel").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 5))
            if numeric_scheme:
                modes = ttk.Frame(card, style="Card.TFrame")
                modes.grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 6))
                ttk.Label(modes, text="数值方案", style="CardMuted.TLabel").pack(side="left", padx=(0, 8))
                for mode, label in ((PRESETS[1], "推荐 · 模型默认"), (PRESETS[2], "自定义")):
                    ttk.Radiobutton(modes, text=label, value=mode, variable=self.preset, style="Toolbutton",
                                    command=lambda: self.guarded(self.select_preset, self.config_status)).pack(side="left", padx=(0, 4))
                self.save_custom_button = self.button(modes, "记住数值", lambda: self.save_custom(core.TOKEN_KEYS),
                                                      style="Ghost.TButton", feedback=self.config_status)
                self.save_custom_button.pack(side="left")
            for col, text in enumerate(("勾选修改项", "模型参考", "文件值", "准备写入")):
                ttk.Label(card, text=text, style="CardMuted.TLabel").grid(row=2, column=col, sticky="w", padx=(0, 8), pady=(0, 3))
            for i, key in enumerate(keys, 3):
                initial = "" if key in core.TOKEN_KEYS or key == "compact_prompt" else DEFAULT_CHOICE
                enabled, value = tk.BooleanVar(value=False), tk.StringVar(value=initial)
                self.config_items[key] = enabled, value
                ttk.Checkbutton(card, text=CONFIG_FIELDS[key][0], variable=enabled,
                                style="Clean.TCheckbutton").grid(row=i, column=0, sticky="w", padx=(0, 9), pady=3)
                official, current = tk.StringVar(value="待读取"), tk.StringVar(value="待读取")
                self.config_cells[key] = official, current
                reference = ttk.Label(card, textvariable=official, style="CardMuted.TLabel", wraplength=132)
                reference.grid(row=i, column=1, sticky="w", padx=(0, 8))
                file_value = ttk.Label(card, textvariable=current, style="Card.TLabel", wraplength=154)
                file_value.grid(row=i, column=2, sticky="w", padx=(0, 8))
                field = ttk.Frame(card, style="Card.TFrame")
                field.grid(row=i, column=3, sticky="ew", pady=3)
                if key in (core.MODEL, core.AGENT_MODEL):
                    entry = ttk.Entry(field, textvariable=value, width=15)
                    entry.pack(side="left", fill="x", expand=True)
                    options = ChoiceButton(field, caption="选项", values=(DEFAULT_CHOICE, *MODEL_CHOICES.values(), "gpt-6-luna"))
                    options.bind("<<ComboboxSelected>>", lambda _, picker=options, var=value: var.set(picker.get()))
                    options.pack(side="left", padx=(4, 0))
                elif key in ("model_reasoning_effort", core.AGENT_EFFORT):
                    entry = ChoiceButton(field, textvariable=value, values=(DEFAULT_CHOICE, *core.EFFORTS), width=15)
                    entry.pack(side="left")
                else:
                    entry = ttk.Entry(field, textvariable=value, width=13 if key in core.TOKEN_KEYS else 18)
                    entry.pack(side="left", fill="x", expand=key == "compact_prompt")
                self.config_entries[key] = entry
                value.trace_add("write", self.config_value_edited)
                enabled.trace_add("write", self.config_selection_edited)
            card.columnconfigure(3, weight=1)
            note = ttk.Label(card, text=hint, style="CardMuted.TLabel", wraplength=850)
            note.grid(row=len(keys) + 3, column=0, columnspan=4, sticky="w", pady=(5, 0))
            notes.append(note)
            return card

        section("Codex 压缩与输出",
                ("model_context_window", "model_auto_compact_token_limit", "tool_output_token_limit", "compact_prompt"),
                "推荐方案采用模型默认。自定义可输入数字，勾选后留空则恢复默认。",
                numeric_scheme=True)
        self.config_advanced = section("主 Agent 与子 Agent",
                                       (core.MODEL, "model_reasoning_effort", core.AGENT_MODEL, core.AGENT_EFFORT),
                                       "选择模型和推理档位，勾选后预览。使用默认会清除所选文件的覆盖。")
        self.agent_panel = self.config_advanced
        agent_note = ttk.Label(self.config_advanced, textvariable=self.agent_effort_note, style="CardMuted.TLabel", wraplength=850)
        agent_note.grid(row=8, column=0, columnspan=4, sticky="w", pady=(4, 0))
        notes.append(agent_note)
        for key in (core.MODEL, core.AGENT_MODEL):
            for variable in self.config_items[key]:
                variable.trace_add("write", lambda *_: self.show_model_defaults() if not self.setting_preset else None)
        reference = ttk.Label(body, textvariable=self.config_source, style="Muted.TLabel", wraplength=870)
        reference.pack(anchor="w", pady=(0, 8))
        notes.append(reference)
        def resize_notes(event):
            for note in notes:
                note.configure(wraplength=max(140, event.width - 36))
        body.bind("<Configure>", resize_notes, add="+")
        self.config_preview_area = ttk.Frame(body, style="Card.TFrame", padding=14)
        self.config_result_title = tk.StringVar(value="应用预览")
        ttk.Label(self.config_preview_area, textvariable=self.config_result_title, style="Heading.TLabel").pack(anchor="w")
        self.config_text = self.text(self.config_preview_area, 7)
        self.config_text.configure(state="disabled", font=(self.font_family, 10))
        self.config_path.trace_add("write", self.config_path_edited)
        self.show_config_scope()
        self.show_model_defaults()

    def config_value_edited(self, *_):
        if not self.setting_preset:
            self.invalidate_config("已修改准备写入的值。请预览勾选项。")

    @staticmethod
    def config_edit_value(key, value):
        if value is not None:
            return str(value)
        return "" if key in core.TOKEN_KEYS or key == "compact_prompt" else DEFAULT_CHOICE

    def config_input_value(self, key, entered):
        if key in core.TOKEN_KEYS or key == "compact_prompt":
            return entered if entered.strip() else None
        return None if entered == DEFAULT_CHOICE else entered

    @staticmethod
    def config_display_value(key, value):
        return DEFAULT_CHOICE if value is None else App.config_display_value(key, value)

    def prospective(self, key, old=None):
        if key not in self.config_items:
            return old
        enabled, value = self.config_items[key]
        if not enabled.get():
            return old
        return self.config_input_value(key, value.get())

    def show_model_defaults(self):
        if not self.config_items or core.AGENT_EFFORT not in self.config_entries:
            return
        main = self.prospective(core.MODEL, self.file_model)
        defaults = self.model_reference(main) if self.use_file_catalog else {}
        self.config_source.set((f"本机模型目录 · {main} · {defaults.get('version') or '版本未知'}" if defaults else "本机模型默认值尚未核实。") + "  ·  文件值与当前会话实际采用值分开核对。")
        for key, (official, _) in self.config_cells.items():
            val = defaults.get(key)
            official.set(self.config_display_value(key, val) if val is not None else "待核实")
        self.config_cells[core.MODEL][0].set("客户端默认")
        efforts = defaults.get("efforts")
        self.config_entries["model_reasoning_effort"].configure(values=(DEFAULT_CHOICE, *(core.EFFORTS if efforts is None else efforts)))
        self.show_agent_efforts()

    def show_agent_efforts(self, *_):
        if self.setting_preset or core.AGENT_MODEL not in self.config_items:
            return
        main = self.prospective(core.MODEL, self.file_model)
        child_explicit = self.prospective(core.AGENT_MODEL, self.file_agent_model)
        child = child_explicit or main
        reference = self.model_reference(child) if self.use_file_catalog else {}
        efforts = reference.get("efforts")
        self.config_entries[core.AGENT_EFFORT].configure(values=(DEFAULT_CHOICE, *(core.EFFORTS if efforts is None else efforts)))
        self.config_cells[core.AGENT_MODEL][0].set("随主 Agent")
        self.config_cells[core.AGENT_EFFORT][0].set(reference.get("model_reasoning_effort") or "待核实")
        self.agent_effort_note.set(f"子 Agent 预计模型：{child or '客户端默认'}。" + ("推理档位按本机模型目录列出。" if reference.get("efforts") else "本机支持档位未核实；显示通用选项。"))

    def config_entry_states(self):
        custom = self.preset.get() == PRESETS[2]
        for key, entry in self.config_entries.items():
            if key in core.TOKEN_KEYS:
                visible = self.config_items[key][1] if custom else self.config_cells[key][0]
                entry.configure(textvariable=visible, state="normal" if custom else "readonly")
            else:
                entry.configure(state="readonly" if key in ("model_reasoning_effort", core.AGENT_EFFORT) else "normal")
        self.save_custom_button.configure(state="normal" if custom else "disabled")

    def select_preset(self):
        custom = self.preset.get() == PRESETS[2]
        values = dict.fromkeys(core.TOKEN_KEYS)
        original = core.parse(self.original_config) if self.original_config is not None else {}
        hint = "已显示模型参考。应用后，勾选的数值会采用模型默认。改数字请选自定义。"
        self.invalidate_config(hint)
        if custom:
            values = {}
            hint = "可编辑数字。勾选要写入的项后预览。"
            try:
                path = self.custom_path()
                if not path.exists():
                    path = safe_path(self.data_root / "custom-preset.json")
                if path.exists():
                    saved = json.loads(read_file(path, 65536).decode("utf-8"))
                    if not isinstance(saved, dict):
                        raise ValueError("数值方案需要对象格式。")
                    values = {key: saved[key] for key in core.TOKEN_KEYS if key in saved}
                    if values:
                        core.validate(values)
                        hint = "已载入记住的数值。勾选要写入的项后预览。"
            except (OSError, ValueError):
                values = {}
                hint = "保存的数值方案暂不可读，已显示文件当前值。"
        self.setting_preset = True
        try:
            for key in core.TOKEN_KEYS:
                enabled, value = self.config_items[key]
                target = values.get(key, core.config_value(original, key))
                enabled.set(key in values)
                value.set(self.config_edit_value(key, target))
            self.config_entry_states()
        finally:
            self.setting_preset = False
        self.config_status.set(hint)

    def preview_config(self):
        self.invalidate_config("请核对文件和勾选项。")
        if self.original_config is None or Path(self.config_path.get()) != self.original_config_path:
            raise ValueError("请先读取所选配置。")
        selection = self.config_changes()
        if read_file(self.original_config_path) != self.original_config:
            raise ValueError("配置文件已被其他程序改动。请重新读取，再预览。")
        parsed = core.parse(self.original_config)
        changes = {key: value for key, value in selection.items() if core.config_value(parsed, key) != value}
        if not changes:
            self.config_status.set("文件已经是这些值，当前无需写入。")
            return
        if self.use_file_catalog:
            main, effort, child, child_effort = final_models(parsed, selection)
            self.check_model_effort(main, effort)
            self.check_model_effort(child, child_effort)
        candidate = core.propose(self.original_config, changes)
        self.config_preview = (self.original_config_path, self.original_config, selection, changes, sha(candidate))
        text = f"{self.original_config_path}\n\n" + "\n\n".join(CONFIG_FIELDS[key][0] + "\n" + self.config_display_value(key, core.config_value(parsed, key)) + "  →  " + self.config_display_value(key, value) for key, value in changes.items())
        self.show_config_result(text)
        self.config_apply.configure(state="normal")
        self.config_status.set("预览已就绪。应用会先备份，只修改勾选项，并读回核验；本会话采用情况仍未知。")

    def scroll_page(self, frame):
        canvas, form = super().scroll_page(frame)
        canvas.configure(background=BG)
        for child in frame.winfo_children():
            if isinstance(child, ttk.Scrollbar):
                child.configure(style="Slim.Vertical.TScrollbar")
        def wheel(event, direction):
            if event.widget is canvas or str(event.widget).startswith(str(form) + "."):
                if not isinstance(event.widget, (tk.Text, ttk.Treeview, ttk.Combobox)):
                    canvas.yview_scroll(direction, "units")
        self.root.bind("<Button-4>", lambda e: wheel(e, -2), add="+")
        self.root.bind("<Button-5>", lambda e: wheel(e, 2), add="+")
        return canvas, form
