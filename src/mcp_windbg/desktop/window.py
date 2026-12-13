"""The desktop app's main window: a ribbon over dockable windows, like a desktop debugger.

Every window is a ``QDockWidget``: it can be tabbed with others, split beside them, dragged
out to float, closed and reopened from View, and the arrangement is kept between runs. The
windows ask the open dump's :class:`~mcp_windbg.viewer.Backend` the same questions the
browser viewer does, always through :class:`Jobs`, so the window never waits on the debugger.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QFileDialog, QFormLayout,
    QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
    QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem,
    QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import viewer
from .jobs import Jobs
from .ui import ACCENT, BAD, EVIDENCE, HIT, Browser, hit_color, esc, icon, linkify, markdown_lite, mono, pre

#: Every window: name -> (title, icon). The name is the dock's objectName, so saved layouts find it.
PANES = {
    "analysis": ("Analysis", "map"), "command": ("Command", "command"), "threads": ("Threads", "thread"),
    "stack": ("Stack", "stack"), "locals": ("Locals", "locals"), "watch": ("Watch", "eye"),
    "registers": ("Registers", "regs"), "disassembly": ("Disassembly", "asm"), "source": ("Source", "source"),
    "memory": ("Memory", "memory"), "modules": ("Modules", "modules"), "reports": ("Reports", "report"),
    "script": ("Script", "script"), "notes": ("Notes", "notes"),
}
#: Windows that show the selected frame, read only while on screen.
FRAME_PANES = ("locals", "registers", "disassembly", "source", "watch")
#: WinDbg commands; on Linux dumps the console reads them as gdb or drgn.
QUICK = [("k", "Stack (k)"), ("r", "Registers (r)"), ("~", "Threads (~)"), ("lm", "Modules (lm)"),
         (".lastevent", "Last event"), ("!analyze -v", "!analyze -v")]
LAYOUT_VERSION = 1
MAX_OUTPUT = 400_000


def _tool(text: str, icon_name: str, slot: Callable, tip: str = "", big: bool = True) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setIcon(icon(icon_name))
    b.setIconSize(QSize(26, 26) if big else QSize(16, 16))
    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon if big else Qt.ToolButtonTextBesideIcon)
    b.setAutoRaise(True)
    b.setToolTip(tip or text.replace("\n", " "))
    b.clicked.connect(slot)
    return b


def _group(title: str, *columns) -> QWidget:
    """A ribbon group: buttons (or columns of small ones) over a caption."""
    box = QFrame()
    box.setFrameShape(QFrame.NoFrame)
    outer = QVBoxLayout(box)
    outer.setContentsMargins(6, 2, 6, 0)
    outer.setSpacing(0)
    row = QHBoxLayout()
    row.setSpacing(2)
    for col in columns:
        if isinstance(col, (list, tuple)):
            c = QVBoxLayout()
            c.setSpacing(0)
            for w in col:
                c.addWidget(w)
            c.addStretch(1)
            row.addLayout(c)
        else:
            row.addWidget(col, 0, Qt.AlignTop)
    outer.addLayout(row, 1)
    caption = QLabel(title)
    caption.setAlignment(Qt.AlignCenter)
    caption.setStyleSheet("color: gray; font-size: 11px;")
    outer.addWidget(caption)
    return box


def _ribbon_page(*groups) -> QWidget:
    page = QWidget()
    row = QHBoxLayout(page)
    row.setContentsMargins(4, 2, 4, 2)
    row.setSpacing(0)
    for i, g in enumerate(groups):
        if i:
            line = QFrame()
            line.setFrameShape(QFrame.VLine)
            line.setFrameShadow(QFrame.Sunken)
            row.addWidget(line)
        row.addWidget(g)
    row.addStretch(1)
    return page


class OpenDialog(QDialog):
    """File > Open with options: the dump, and where its source and symbols are."""

    def __init__(self, parent=None, start: Optional[Dict[str, Any]] = None):
        super().__init__(parent)
        self.setWindowTitle("Open a dump")
        self.setMinimumWidth(640)
        start = start or {}
        form = QFormLayout(self)
        self.path = QLineEdit(start.get("path", ""))
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        form.addRow("Dump", row)
        self.source = QLineEdit(";".join(start.get("source_dirs") or []))
        self.source.setPlaceholderText(r"C:\src\app;D:\src\lib  (default: the dump's folder)")
        form.addRow("Source folders", self.source)
        self.symbols = QLineEdit(start.get("symbols") or "")
        self.symbols.setPlaceholderText("Windows: ahead of Microsoft's symbol server. Linux: library folders")
        form.addRow("Symbols", self.symbols)
        self.kind = QComboBox()
        for value, label in (("", "Detect from the file"), ("cdb", "Windows user-mode (cdb)"),
                             ("kd", "Windows kernel (kd)"), ("gdb", "Linux core (gdb)"), ("drgn", "Linux vmcore (drgn)")):
            self.kind.addItem(label, value)
        self.kind.setCurrentIndex(max(0, self.kind.findData(start.get("kind") or "")))
        form.addRow("Dump kind", self.kind)
        self.executable = QLineEdit(start.get("executable") or "")
        self.executable.setPlaceholderText("Linux core: the program that crashed")
        form.addRow("Executable", self.executable)
        self.vmlinux = QLineEdit(start.get("vmlinux") or "")
        self.vmlinux.setPlaceholderText("Linux vmcore: the kernel image with debug info")
        form.addRow("vmlinux", self.vmlinux)
        buttons = QDialogButtonBox(QDialogButtonBox.Open | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open a dump", os.path.dirname(self.path.text()),
                                              "Dumps (*.dmp *.mdmp *.hdmp core* vmcore*);;All files (*)")
        if path:
            self.path.setText(path)

    def options(self) -> Dict[str, Any]:
        return {"path": self.path.text().strip().strip('"'), "kind": self.kind.currentData() or None,
                "source_dirs": [d.strip() for d in re.split(r"[;\n]", self.source.text()) if d.strip()],
                "symbols": self.symbols.text().strip() or None,
                "executable": self.executable.text().strip() or None, "vmlinux": self.vmlinux.text().strip() or None}


class MainWindow(QMainWindow):
    def __init__(self, workspace: Optional[viewer.Workspace] = None, settings: Optional[QSettings] = None):
        super().__init__()
        self.ws = workspace or viewer.Workspace()
        self.settings = settings or QSettings("crashwhy", "crashwhy")
        self.jobs = Jobs(self)
        self.jobs.busy_changed.connect(self._busy)
        self.gen = 0                      # bumps when the dump changes: older answers are dropped
        self.backend: Optional[viewer.Backend] = None
        self.model: Dict[str, Any] = {}
        self.threads: List[Dict[str, Any]] = []
        self.frames: List[Dict[str, Any]] = []
        self.thread: Optional[str] = None
        self.frame: Optional[Dict[str, Any]] = None
        self.cache: Dict[tuple, Any] = {}
        self.drawn: Dict[str, Any] = {}
        self.reports_list: List[Dict[str, str]] = []
        self.mem_at: Optional[str] = None
        self.mem_shown = None             # (address, bytes, marks, length) on screen in Memory
        self.mem_history: List[str] = []
        self.history: List[str] = []
        self.hpos = 0
        self.opening = False
        self.analysing = False

        self.setWindowTitle("crashwhy")
        self.setWindowIcon(icon("bolt", ACCENT))
        self.resize(1500, 920)
        self.setDockNestingEnabled(True)
        self.setDockOptions(QMainWindow.AllowTabbedDocks | QMainWindow.AllowNestedDocks |
                            QMainWindow.AnimatedDocks | QMainWindow.GroupedDragging)
        self.setTabPosition(Qt.AllDockWidgetAreas, QTabWidget.North)
        for corner, area in ((Qt.BottomLeftCorner, Qt.BottomDockWidgetArea),
                             (Qt.BottomRightCorner, Qt.BottomDockWidgetArea)):
            self.setCorner(corner, area)
        self.setAcceptDrops(True)

        self.docks: Dict[str, QDockWidget] = {}
        self._build_panes()
        self._build_start()
        self._build_ribbon()
        self._build_status()
        self.default_state = None
        self._default_layout()
        self.default_state = self.saveState(LAYOUT_VERSION)
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        state = self.settings.value("layout")
        if state is not None and self.restoreState(state, LAYOUT_VERSION):
            self.sized = self.custom_layout = True
        self._show_start(True)

        for seq, slot in ((QKeySequence.Open, self.open_dialog), ("F6", self._focus_command),
                          ("Ctrl+G", self._focus_memory), ("Ctrl+Shift+O", self.open_with_options)):
            QShortcut(QKeySequence(seq), self, activated=slot)
        self.ticker = QTimer(self, interval=1000, timeout=self._tick)
        self.ticker.start()

    # ---- building ---------------------------------------------------------------------

    def _dock(self, name: str, widget: QWidget) -> QDockWidget:
        title, ic = PANES[name]
        dock = QDockWidget(title, self)
        dock.setObjectName(name)
        dock.setWidget(widget)
        dock.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable |
                         QDockWidget.DockWidgetFloatable)
        action = dock.toggleViewAction()
        action.setIcon(icon(ic))
        if name in FRAME_PANES:
            dock.visibilityChanged.connect(lambda on, n=name: on and self._load_frame_pane(n))
        if name == "modules":
            dock.visibilityChanged.connect(lambda on: on and self._load_modules())
        self.docks[name] = dock
        return dock

    def _build_panes(self) -> None:
        link = self._link
        # Analysis: the triage's reading of the dump.
        self.analysis = Browser(link)
        self._dock("analysis", self.analysis)

        # Command: output, and a prompt under it.
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.console_out = Browser(link)
        self.console_out.setFont(mono())
        v.addWidget(self.console_out, 1)
        row = QHBoxLayout()
        row.setContentsMargins(6, 2, 6, 2)
        self.prompt = QLabel(">")
        self.prompt.setFont(mono())
        self.console_in = QLineEdit()
        self.console_in.setFont(mono())
        self.console_in.setPlaceholderText("Debugger command")
        self.console_in.returnPressed.connect(self._console_enter)
        self.console_in.installEventFilter(self)
        row.addWidget(self.prompt)
        row.addWidget(self.console_in, 1)
        v.addLayout(row)
        self._dock("command", w)

        # Threads.
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.thread_filter = QLineEdit(placeholderText="Filter threads")
        self.thread_filter.textChanged.connect(self._fill_threads)
        self.thread_tree = QTreeWidget()
        self.thread_tree.setHeaderLabels(["Thread", "What it is doing", "Top of stack"])
        self.thread_tree.setRootIsDecorated(False)
        self.thread_tree.itemActivated.connect(lambda it: self.open_thread(it.data(0, Qt.UserRole)))
        self.thread_tree.itemClicked.connect(lambda it: self.open_thread(it.data(0, Qt.UserRole)))
        v.addWidget(self.thread_filter)
        v.addWidget(self.thread_tree, 1)
        self._dock("threads", w)

        # Stack.
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.stack_title = QLabel("Pick a thread in Threads.")
        self.stack_title.setContentsMargins(6, 3, 6, 3)
        self.stack_tree = QTreeWidget()
        self.stack_tree.setHeaderLabels(["#", "Call site", "Source"])
        self.stack_tree.setRootIsDecorated(False)
        self.stack_tree.setFont(mono())
        self.stack_tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.stack_tree.currentItemChanged.connect(self._frame_item)
        self.stack_more = QPushButton("Read the whole stack")
        self.stack_more.hide()
        self.stack_more.clicked.connect(lambda: self.open_thread(self.thread, full=True))
        v.addWidget(self.stack_title)
        v.addWidget(self.stack_tree, 1)
        v.addWidget(self.stack_more)
        self._dock("stack", w)

        self.locals_view = Browser(link)
        self.locals_view.setFont(mono())
        self._dock("locals", self.locals_view)

        # Watch.
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.watch_in = QLineEdit(placeholderText="Add an expression: a local, this->m_count, @rsp...")
        self.watch_in.setFont(mono())
        self.watch_in.returnPressed.connect(self._watch_add)
        add = QPushButton("Add")
        add.clicked.connect(self._watch_add)
        row.addWidget(self.watch_in, 1)
        row.addWidget(add)
        self.watch_table = QTableWidget(0, 2)
        self.watch_table.setHorizontalHeaderLabels(["Expression", "Value in the selected frame"])
        self.watch_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.watch_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.watch_table.setWordWrap(False)
        self.watch_table.verticalHeader().hide()
        self.watch_table.setFont(mono())
        self.watch_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.watch_table.setContextMenuPolicy(Qt.ActionsContextMenu)
        remove = QAction("Remove", self.watch_table, shortcut=QKeySequence.Delete)
        remove.triggered.connect(self._watch_remove)
        self.watch_table.addAction(remove)
        v.addLayout(row)
        v.addWidget(self.watch_table, 1)
        self.watch_exprs: List[str] = list(self.settings.value("watch", []) or [])
        self._dock("watch", w)

        self.regs_view = Browser(link)
        self.regs_view.setFont(mono())
        self._dock("registers", self.regs_view)

        # Disassembly: the selected frame's code, or any address.
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(6, 3, 6, 0)
        self.asm_addr = QLineEdit(placeholderText="@$scopeip, 0x..., module!function")
        self.asm_addr.setFont(mono())
        self.asm_addr.returnPressed.connect(self._code_at)
        go = QPushButton("Show")
        go.clicked.connect(self._code_at)
        self.asm_follow = QCheckBox("Follow the selected frame")
        self.asm_follow.setChecked(True)
        self.asm_follow.toggled.connect(lambda on: on and self._load_frame_pane("disassembly", force=True))
        row.addWidget(QLabel("Address"))
        row.addWidget(self.asm_addr, 1)
        row.addWidget(go)
        row.addWidget(self.asm_follow)
        self.asm_note = QLabel("")
        self.asm_note.setContentsMargins(6, 0, 6, 0)
        self.asm_view = Browser(link)
        v.addLayout(row)
        v.addWidget(self.asm_note)
        v.addWidget(self.asm_view, 1)
        self._dock("disassembly", w)

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.src_title = QLabel("")
        self.src_title.setContentsMargins(6, 3, 6, 3)
        self.src_view = Browser(link)
        v.addWidget(self.src_title)
        v.addWidget(self.src_view, 1)
        self._dock("source", w)

        # Memory.
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(6, 3, 6, 0)
        self.mem_addr = QLineEdit(placeholderText="0x..., @rsp, a symbol")
        self.mem_addr.setFont(mono())
        self.mem_addr.returnPressed.connect(lambda: self.show_memory(self.mem_addr.text()))
        self.mem_len = QSpinBox(minimum=16, maximum=4096, singleStep=16, value=256)
        self.mem_fmt = QComboBox()
        self.mem_fmt.addItem("Bytes", "bytes")
        self.mem_fmt.addItem("Pointers + symbols", "pointers")
        self.mem_fmt.currentIndexChanged.connect(lambda: self.mem_at and self.show_memory(self.mem_at, keep=True))
        row.addWidget(QLabel("Address"))
        row.addWidget(self.mem_addr, 1)
        row.addWidget(QLabel("Bytes"))
        row.addWidget(self.mem_len)
        row.addWidget(self.mem_fmt)
        for text, slot in (("Show", lambda: self.show_memory(self.mem_addr.text())), ("Region", self._mem_region),
                           ("\u2190", self._mem_back),
                           ("\u2191", lambda: self._mem_step(-1)), ("\u2193", lambda: self._mem_step(1))):
            b = QPushButton(text)
            b.setMaximumWidth(60 if len(text) > 1 else 32)
            b.clicked.connect(slot)
            row.addWidget(b)
        self.mem_view = Browser(link)
        v.addLayout(row)
        v.addWidget(self.mem_view, 1)
        self._dock("memory", w)

        # Modules.
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.mod_filter = QLineEdit(placeholderText="Filter modules")
        self.mod_filter.textChanged.connect(self._fill_modules)
        self.mod_tree = QTreeWidget()
        self.mod_tree.setHeaderLabels(["Module", "Whose", "Start", "End", "Symbols"])
        self.mod_tree.setRootIsDecorated(False)
        self.mod_tree.setSortingEnabled(True)
        self.mod_tree.itemActivated.connect(lambda it, col: it.text(2) and self.show_memory(it.text(2)))
        v.addWidget(self.mod_filter)
        v.addWidget(self.mod_tree, 1)
        self.modules: Optional[List[Dict[str, Any]]] = None
        self._dock("modules", w)

        # Reports.
        split = QSplitter()
        self.report_list = QListWidget()
        self.report_list.currentItemChanged.connect(lambda it, _: it and self.open_report(it.data(Qt.UserRole)))
        self.report_view = Browser(link)
        split.addWidget(self.report_list)
        split.addWidget(self.report_view)
        split.setSizes([180, 500])
        self.report_cache: Dict[str, str] = {}
        self._dock("reports", split)

        # Script.
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(6, 3, 6, 0)
        run_all, run_sel = QPushButton("Run all"), QPushButton("Run selection")
        run_all.clicked.connect(lambda: self.run_script(self.script.toPlainText()))
        run_sel.clicked.connect(self._run_selection)
        row.addWidget(run_all)
        row.addWidget(run_sel)
        row.addWidget(QLabel("One command per line; # lines are skipped. Output goes to Command."), 1)
        self.script = QPlainTextEdit()
        self.script.setFont(mono())
        self.script.setPlaceholderText("# For example\nk\nr\nlm")
        self.script.setPlainText(self.settings.value("script", "") or "")
        self.script.textChanged.connect(lambda: self.settings.setValue("script", self.script.toPlainText()))
        v.addLayout(row)
        v.addWidget(self.script, 1)
        self._dock("script", w)

        # Notes.
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Your own notes on this dump. Saved as you type.")
        self.notes_timer = QTimer(self, singleShot=True, interval=700, timeout=self._save_notes)
        self.notes.textChanged.connect(self.notes_timer.start)
        self._dock("notes", self.notes)

    def _default_layout(self) -> None:
        d = self.docks
        for dock in d.values():
            self.removeDockWidget(dock)
            dock.setFloating(False)
        self.addDockWidget(Qt.LeftDockWidgetArea, d["analysis"])
        self.addDockWidget(Qt.RightDockWidgetArea, d["command"])
        self.splitDockWidget(d["command"], d["memory"], Qt.Horizontal)
        self.splitDockWidget(d["memory"], d["registers"], Qt.Vertical)
        self.addDockWidget(Qt.BottomDockWidgetArea, d["disassembly"])
        self.splitDockWidget(d["disassembly"], d["stack"], Qt.Horizontal)
        for host, guests in (("analysis", ["source", "script", "reports", "modules"]),
                             ("registers", ["notes"]), ("stack", ["threads", "locals", "watch"])):
            for g in guests:
                self.tabifyDockWidget(d[host], d[g])
        for dock in d.values():
            dock.show()
        for host in ("analysis", "command", "memory", "registers", "disassembly", "stack"):
            d[host].raise_()
        self.sized = False
        self.custom_layout = False
        if self.isVisible():
            self._size_docks()

    def _size_docks(self) -> None:
        """Share the window out in proportion. Done once the window has its real size: sizes
        given before that are squeezed by whatever space happens to be left over."""
        d = self.docks
        w, h = max(self.width(), 900), max(self.height(), 600)
        share = (.34, .30, .36)
        if self.start.isVisible():   # leave the start page room; Memory's toolbar needs its width
            w -= 520
            share = (.26, .22, .52)
        self.resizeDocks([d["analysis"], d["command"], d["memory"]], [int(w * f) for f in share], Qt.Horizontal)
        self.resizeDocks([d["disassembly"], d["stack"]], [int(w * .48), int(w * .52)], Qt.Horizontal)
        self.resizeDocks([d["command"], d["disassembly"]], [int(h * .58), int(h * .30)], Qt.Vertical)
        self.sized = True

    def showEvent(self, event):
        super().showEvent(event)
        if not self.sized:
            QTimer.singleShot(0, self._size_docks)

    def reset_layout(self) -> None:
        self._default_layout()

    def _build_start(self) -> None:
        """What shows in the middle before a dump is open."""
        self.start = QWidget()
        v = QVBoxLayout(self.start)
        v.setContentsMargins(40, 30, 40, 30)
        self.start.setMinimumWidth(460)
        title = QLabel("<h2>Open a dump</h2><p style='color:gray'>A Windows user-mode or kernel .dmp, a Linux core "
                       "or a Linux vmcore. Drop it on this window, or pick it below.</p>")
        title.setWordWrap(True)
        row = QHBoxLayout()
        b1 = QPushButton(icon("open"), " Open dump...")
        b1.clicked.connect(self.open_dialog)
        b2 = QPushButton("Open with source and symbols...")
        b2.clicked.connect(self.open_with_options)
        row.addWidget(b1)
        row.addWidget(b2)
        row.addStretch(1)
        self.recent_list = QListWidget()
        self.recent_list.itemActivated.connect(lambda it: self.open_dump(**it.data(Qt.UserRole)))
        self.recent_list.itemClicked.connect(lambda it: self.open_dump(**it.data(Qt.UserRole)))
        v.addWidget(title)
        v.addLayout(row)
        v.addSpacing(16)
        v.addWidget(QLabel("<b>Recent dumps</b>"))
        v.addWidget(self.recent_list, 1)
        self.setCentralWidget(self.start)

    def _show_start(self, on: bool) -> None:
        self.start.setVisible(on)
        if on:
            self._fill_recent()
            self.start.setMaximumSize(16777215, 16777215)
        else:
            self.start.setMaximumSize(0, 0)  # the docks take the whole window
            if not self.custom_layout:   # the start page's share goes back to the panes
                QTimer.singleShot(0, self._size_docks)

    def _fill_recent(self) -> None:
        self.recent_list.clear()
        for r in self.ws.recent():
            options = {k: r.get(k) for k in ("path", "kind", "source_dirs", "symbols", "executable", "vmlinux")}
            item = QListWidgetItem(icon("bolt", BAD if r.get("exists") else "gray"),
                                   f"{Path(r['path']).name}    {r['path']}")
            item.setData(Qt.UserRole, options)
            if not r.get("exists"):
                item.setFlags(Qt.NoItemFlags)
            self.recent_list.addItem(item)
        if not self.recent_list.count():
            self.recent_list.addItem(QListWidgetItem("Nothing yet. Dumps you open show here."))
        self._fill_recent_menu()

    def _build_ribbon(self) -> None:
        self.ribbon = QTabWidget()
        self.ribbon.setDocumentMode(True)
        self.ribbon.setMaximumHeight(118)
        file_btn = QToolButton(text="  File  ")
        file_btn.setPopupMode(QToolButton.InstantPopup)
        file_btn.setStyleSheet(f"QToolButton {{ background: {ACCENT}; color: white; font-weight: 600; "
                               "padding: 4px 12px; border: 0; } QToolButton::menu-indicator { image: none; }")
        menu = QMenu(file_btn)
        menu.addAction(icon("open"), "Open dump...", self.open_dialog, QKeySequence.Open)
        menu.addAction("Open with source and symbols...", self.open_with_options, QKeySequence("Ctrl+Shift+O"))
        self.recent_menu = menu.addMenu("Recent dumps")
        self.close_action = menu.addAction(icon("close"), "Close dump", self.close_dump)
        menu.addSeparator()
        menu.addAction(icon("layout"), "Reset window layout", self.reset_layout)
        if os.name == "nt":
            menu.addAction("Install Microsoft's debugger (WinDbg)...", self.install_debugger)
        menu.addSeparator()
        menu.addAction("Exit", self.close)
        file_btn.setMenu(menu)
        self.ribbon.setCornerWidget(file_btn, Qt.TopLeftCorner)

        self.needs_dump: List[QWidget] = []

        def dump_tool(*a, **k):
            b = _tool(*a, **k)
            self.needs_dump.append(b)
            return b

        home = _ribbon_page(
            _group("Dump", _tool("Open", "open", self.open_dialog, "Open a dump (Ctrl+O)"),
                   dump_tool("Close", "close", self.close_dump)),
            _group("Investigate", dump_tool("Faulting\nthread", "bolt", self.faulting_thread,
                                            "The thread the dump was written for"),
                   dump_tool("Crash\nmap", "map", self.show_crash_map,
                             "The 3D crash map of the analysis, in your browser"),
                   [dump_tool("Analysis", "map", lambda: self.show_pane("analysis"), big=False),
                    dump_tool("Automatic analysis", "analyze", lambda: self.open_report("analyze"), big=False),
                    dump_tool("Command", "command", self._focus_command, big=False)]),
            _group("Frame", *[[_tool(PANES[n][0], PANES[n][1], lambda _=False, n=n: self.show_pane(n), big=False)
                               for n in col] for col in (("stack", "locals", "registers"),
                                                         ("disassembly", "source", "memory"),
                                                         ("watch", "script", "notes"))]),
            _group("Quick commands", *[[dump_tool(label, "command", lambda _=False, c=cmd: self.run_command(c),
                                                  f"Run {cmd} in Command", big=False) for cmd, label in col]
                                       for col in (QUICK[:3], QUICK[3:])]),
            _group("Layout", _tool("Reset\nlayout", "layout", self.reset_layout)),
        )
        view_buttons = []
        for name in PANES:
            b = QToolButton()
            b.setDefaultAction(self.docks[name].toggleViewAction())
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(24, 24))
            b.setAutoRaise(True)
            view_buttons.append(b)
        view = _ribbon_page(_group("Windows", *view_buttons), _group("Layout", _tool("Reset\nlayout", "layout",
                                                                                      self.reset_layout)))
        self.rb_addr = QLineEdit(placeholderText="0x..., @rsp, a symbol")
        self.rb_addr.setFont(mono())
        self.rb_addr.setMinimumWidth(220)
        self.rb_addr.returnPressed.connect(lambda: self.show_memory(self.rb_addr.text()))
        memory = _ribbon_page(
            _group("Go to", [self.rb_addr], dump_tool("Show", "go", lambda: self.show_memory(self.rb_addr.text()))),
            _group("Move", [_tool("Back", "back", self._mem_back, big=False),
                            _tool("Earlier", "stack", lambda: self._mem_step(-1), big=False),
                            _tool("Later", "stack", lambda: self._mem_step(1), big=False)]),
            _group("Registers", [dump_tool(f"At @{r}", "memory", lambda _=False, r=r: self.show_memory("@" + r),
                                           big=False) for r in ("rsp", "rip", "rbp")]),
        )
        self.report_buttons = QWidget()
        self.report_row = QHBoxLayout(self.report_buttons)
        self.report_row.setContentsMargins(0, 0, 0, 0)
        analysis = _ribbon_page(
            _group("Overview", dump_tool("Analysis", "map", lambda: self.show_pane("analysis")),
                   dump_tool("Faulting\nthread", "bolt", self.faulting_thread)),
            _group("Reports", self.report_buttons),
            _group("More", dump_tool("Modules", "modules", lambda: self.show_pane("modules"))),
        )
        for page, title in ((home, "Home"), (view, "View"), (memory, "Memory"), (analysis, "Analysis")):
            self.ribbon.addTab(page, title)
        self.setMenuWidget(self.ribbon)
        self._enable_dump_actions()

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        for r in self.ws.recent()[:12]:
            options = {k: r.get(k) for k in ("path", "kind", "source_dirs", "symbols", "executable", "vmlinux")}
            act = self.recent_menu.addAction(r["path"], lambda o=options: self.open_dump(**o))
            act.setEnabled(bool(r.get("exists")))
        self.recent_menu.setEnabled(not self.recent_menu.isEmpty())

    def _build_status(self) -> None:
        bar = self.statusBar()
        self.st_dump = QLabel("No dump open")
        self.st_busy = QLabel("")
        self.st_sel = QLabel("")
        bar.addWidget(self.st_dump, 1)
        bar.addPermanentWidget(self.st_busy)
        bar.addPermanentWidget(self.st_sel)

    def _enable_dump_actions(self) -> None:
        on = self.backend is not None
        for w in self.needs_dump:
            w.setEnabled(on)
        if hasattr(self, "close_action"):
            self.close_action.setEnabled(on and self.ws.backend is not None and not self.ws.fixed)
        self.console_in.setEnabled(on)

    # ---- running things --------------------------------------------------------------------

    def run(self, fn: Callable[[], Any], done: Callable[[Any], None],
            error: Optional[Callable[[Exception], None]] = None, aside: bool = False,
            urgent: bool = False) -> None:
        """Ask the open dump something; drop the answer if the dump changed meanwhile.

        While a dump is being opened or closed nothing new is asked: it would queue behind the
        switch and run on a debugger that the switch has closed. A question queued before the
        switch is skipped on the worker, not only its answer dropped."""
        if self.opening:
            return
        gen = self.gen
        self.jobs.submit(lambda: fn() if gen == self.gen else None, lambda r: gen == self.gen and done(r),
                         lambda e: gen == self.gen and (error or self._error)(e), aside=aside, urgent=urgent)

    def _error(self, e: Exception) -> None:
        self.statusBar().showMessage(f"{type(e).__name__}: {e}", 8000)

    def _busy(self, count: int, oldest: float) -> None:
        self._tick()

    def _tick(self) -> None:
        parts = []
        n = self.jobs.waiting()
        if n:
            secs = self.jobs.oldest()
            text = f"Debugger working ({n})" + (f", {secs:.0f} s" if secs >= 2 else "")
            if secs >= 10:
                text += ": loading symbols, or a long command"
            parts.append(text)
        if self.jobs.waiting(aside=True):
            parts.append(f"Analyzing in the background, {self.jobs.oldest(aside=True):.0f} s")
        self.st_busy.setText("    ".join(parts))

    # ---- opening -----------------------------------------------------------------------------

    def open_dialog(self) -> None:
        start = os.path.dirname(self.ws.recent()[0]["path"]) if self.ws.recent() else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open a dump", start,
                                              "Dumps (*.dmp *.mdmp *.hdmp core* vmcore*);;All files (*)")
        if path:
            self.open_dump(path)

    def open_with_options(self) -> None:
        recent = self.ws.recent()
        dlg = OpenDialog(self, recent[0] if recent else None)
        if dlg.exec() == QDialog.Accepted and dlg.options()["path"]:
            self.open_dump(**dlg.options())

    def _leaving(self) -> None:
        """Before the open dump is replaced or closed: keep the notes typed into it (the
        autosave may not have fired yet), and stop every question still queued for it."""
        if self.notes_timer.isActive():
            self.notes_timer.stop()
            self._save_notes()
        self.gen += 1
        self.opening = True

    def open_dump(self, path: str, kind=None, source_dirs=(), symbols=None, executable=None, vmlinux=None) -> None:
        if self.opening or not path:
            return
        self._leaving()
        started = time.monotonic()
        name = Path(path).name
        self.st_dump.setText(f"Opening {name}...")
        box = QMessageBox(QMessageBox.Information, "Opening", f"Opening {name}...", QMessageBox.NoButton, self)
        box.setStandardButtons(QMessageBox.NoButton)
        box.setInformativeText("The debugger loads the dump. The analysis runs afterwards, in the background, "
                               "while you look around.")
        timer = QTimer(self, interval=1000)
        timer.timeout.connect(lambda: box.setText(f"Opening {name}... {time.monotonic() - started:.0f} s"))
        timer.start()
        box.setModal(False)
        box.show()

        def finish():
            timer.stop()
            box.done(0)
            box.deleteLater()
            self.opening = False

        def done(_):
            finish()
            self._opened()

        def failed(e: Exception):
            finish()
            self.st_dump.setText(self.backend.dump if self.backend else "No dump open")
            text = str(e)
            if os.name == "nt" and re.search(r"could not find (cdb|kd)", text, re.I):
                if QMessageBox.question(self, "Microsoft's debugger is missing",
                                        f"{text}\n\nInstall WinDbg from Microsoft now?") == QMessageBox.Yes:
                    self.install_debugger()
                return
            QMessageBox.warning(self, "Could not open the dump", text)

        # Like WinDbg: open the dump and show it. The triage (every thread's stack, the
        # analysis, symbol downloads) is what used to make opening take minutes; it now runs
        # after the window is filled, on a debugger of its own (_opened).
        self.jobs.submit(lambda: self.ws.open(path, kind, list(source_dirs or []), symbols, executable, vmlinux,
                                              triage=False), done, failed)

    def install_debugger(self) -> None:
        from .. import debugger_setup
        self.statusBar().showMessage("Installing WinDbg with winget...")
        self.jobs.submit(lambda: debugger_setup.install(ask=False),
                         lambda ok: QMessageBox.information(self, "WinDbg", "WinDbg is installed. Open the dump again."
                                                            if ok else "WinDbg was not installed. Get it from "
                                                            + debugger_setup.DOWNLOAD_PAGE))

    def close_dump(self) -> None:
        if self.ws.backend is None or self.ws.fixed or self.opening:
            return
        self._leaving()

        def done(_):
            self.opening = False
            self._opened()

        def failed(e: Exception):
            self.opening = False
            self._error(e)
        self.jobs.submit(self.ws.close, done, failed)

    def _clear(self) -> None:
        self.gen += 1
        self.model, self.threads, self.frames, self.cache, self.drawn = {}, [], [], {}, {}
        self.thread = self.frame = None
        self.modules, self.reports_list, self.report_cache = None, [], {}
        self.mem_at, self.mem_history, self.mem_shown = None, [], None
        for w in (self.analysis, self.locals_view, self.regs_view, self.asm_view, self.src_view, self.mem_view,
                  self.report_view):
            w.clear()
        self.console_out.clear()
        self.thread_tree.clear()
        self.stack_tree.clear()
        self.mod_tree.clear()
        self.report_list.clear()
        self.watch_table.setRowCount(0)
        self.stack_more.hide()
        while self.report_row.count():
            self.report_row.takeAt(0).widget().deleteLater()
        self.notes.blockSignals(True)
        self.notes.clear()
        self.notes.blockSignals(False)

    def _opened(self) -> None:
        """After a dump opened or closed: fill every window from the new one."""
        self._clear()
        self.backend = self.ws.backend
        self._enable_dump_actions()
        if self.backend is None:
            self.setWindowTitle("crashwhy")
            self.st_dump.setText("No dump open")
            self.st_sel.setText("")
            self._show_start(True)
            return
        b = self.backend
        self._show_start(False)
        self.setWindowTitle(f"crashwhy - {Path(b.dump).name}")
        info = b.info()
        self.st_dump.setText(f"{b.dump}    ({info['platform']}, {info['console']})")
        self.prompt.setText(f"{b.kind}>")
        self.console_in.setPlaceholderText(f"{info['console']} or WinDbg command")
        self.console_out.append(f'<span style="color:gray;white-space:pre-wrap">{esc(info.get("console_help", ""))}</span>')
        try:
            self.notes.blockSignals(True)
            self.notes.setPlainText(self.ws.user_notes())
        finally:
            self.notes.blockSignals(False)
        self.model = b.known_map()  # the triage's, if it has already run (a shared session)
        self.analysing = self.model.get("title") is None
        self._draw_analysis()
        self.run(b.reports, self._got_reports)
        self.run(b.threads, self._got_threads)
        if self.analysing:
            self.run(b.crash_map_aside, self._analysed, self._analysis_failed, aside=True)
        self._fill_recent_menu()

    def _analysed(self, model: Dict[str, Any]) -> None:
        """The triage finished: the Analysis pane, and thread labels from it."""
        self.analysing = False
        self.model = model or {}
        self._draw_analysis()
        b = self.backend
        self.run(b.threads, self._relabel_threads)

    def _relabel_threads(self, threads: List[Dict[str, Any]]) -> None:
        self.threads = threads
        self._fill_threads()
        if self.thread is None:
            self.faulting_thread()

    def _analysis_failed(self, e: Exception) -> None:
        self.analysing = False
        self.analysis.note(f"The analysis failed: {e}. Threads, stacks, memory and commands still work.", True)

    # ---- analysis ------------------------------------------------------------------------------

    def _draw_analysis(self) -> None:
        m = self.model
        if getattr(self, "analysing", False):
            self.analysis.show_html(
                "<h3>Analyzing in the background...</h3><p style='color:gray'>The dump is open: threads, stacks, "
                "memory and commands work now. This pane fills in when the analysis has read every thread "
                "(on a large dump, minutes the first time, while symbols download).</p>")
            return
        parts = [f"<h2 style='margin:4px 0'>{esc(m.get('title', ''))}</h2>",
                 "<div><a href='crashmap:'>Open the 3D crash map</a> "
                 "<span style='color:gray'>(in your browser)</span></div>",
                 f"<div style='color:gray'>{m.get('thread_count', '?')} threads in {m.get('group_count', '?')} "
                 f"groups. Your code: {esc(', '.join(m.get('user_modules') or []) or 'none found')}</div>",
                 "<div style='margin:6px 0'>" + "  ".join(
                     f"<span style='color:{c}'>&#9632; {esc(label)}</span>" for c, label in EVIDENCE.values()) + "</div>"]
        for f in m.get("findings") or []:
            parts.append(f"<p style='border-left:3px solid {BAD};padding-left:8px;margin:8px 0'>{markdown_lite(f)}</p>")
        for w in m.get("warnings") or []:
            parts.append(f"<p style='color:gray'>{markdown_lite(w)}</p>")
        steps = m.get("steps") or []
        if steps:
            parts.append("<h3>How it happened</h3><table cellspacing=0 cellpadding=3>")
            for i, st in enumerate(steps, 1):
                color, label = EVIDENCE.get(st.get("evidence", ""), ("gray", st.get("evidence", "")))
                src = f"<br><span style='color:gray'>{esc(st['source'])}</span>" if st.get("source") else ""
                parts.append(f"<tr><td valign=top><b>{i}.</b></td><td valign=top><span style='color:{color}'>"
                             f"[{esc(label)}]</span> {markdown_lite(st.get('text', ''))}{src}</td></tr>")
            parts.append("</table>")
        towers = m.get("towers") or []
        if towers:
            parts.append("<h3>Threads, grouped by what they were doing</h3><table cellspacing=0 cellpadding=3>")
            for tw in towers[:40]:
                ids = tw.get("threads") or []
                link = f"<a href='thread:{ids[0]}'>{esc(tw.get('title', ''))}</a>" if ids else esc(tw.get("title", ""))
                top = next((f["short"] for f in tw.get("frames", []) if f.get("user")),
                           (tw.get("frames") or [{}])[0].get("short", ""))
                style = f"color:{BAD};font-weight:bold" if tw.get("event") else ""
                parts.append(f"<tr><td style='{style}'>{link}</td><td>{esc(tw.get('label', ''))}</td>"
                             f"<td style='color:gray'>{esc(top)}</td></tr>")
            parts.append("</table>")
        self.analysis.show_html("".join(parts))

    # ---- threads and frames --------------------------------------------------------------------

    def _got_threads(self, threads: List[Dict[str, Any]]) -> None:
        self.threads = threads
        self._fill_threads()
        self.faulting_thread()

    def _fill_threads(self) -> None:
        f = self.thread_filter.text().lower()
        self.thread_tree.clear()
        for t in self.threads:
            if f and f not in f"{t['title']} {t.get('label', '')} {t.get('top', '')}".lower():
                continue
            it = QTreeWidgetItem([t["title"], t.get("label", ""), t.get("top", "")])
            it.setData(0, Qt.UserRole, t["id"])
            if t.get("event"):
                for c in range(3):
                    it.setForeground(c, Qt.red)
            self.thread_tree.addTopLevelItem(it)
            if t["id"] == self.thread:
                self.thread_tree.setCurrentItem(it)
        for c in range(2):
            self.thread_tree.resizeColumnToContents(c)

    def faulting_thread(self) -> None:
        t = next((t for t in self.threads if t.get("event")), self.threads[0] if self.threads else None)
        if t:
            self.open_thread(t["id"])

    def open_thread(self, thread_id, function: Optional[str] = None, frame_n: Optional[int] = None,
                    full: bool = False) -> None:
        if self.backend is None or thread_id is None:
            return
        thread_id = str(thread_id)
        self.thread = thread_id
        t = next((t for t in self.threads if t["id"] == thread_id), None)
        title = t["title"] if t else f"thread {thread_id}"
        self.stack_title.setText(f"<b>{esc(title)}</b>  <span style='color:gray'>{esc(t.get('label', '') if t else '')}</span>")
        self.stack_tree.clear()
        self.stack_tree.addTopLevelItem(QTreeWidgetItem(["", "Reading the stack...", ""]))
        self.stack_more.hide()
        self.show_pane("stack", focus=False)
        b = self.backend

        def got(frames):
            if self.thread != thread_id:
                return
            self.frames = frames
            self.stack_tree.blockSignals(True)
            self.stack_tree.clear()
            pick = None
            for f in frames:
                src = (f.get("source") or "").replace("\\", "/").split("/")[-1] or (f.get("module") or "")
                it = QTreeWidgetItem([str(f["n"]), f["name"], src])
                it.setData(0, Qt.UserRole, f["n"])
                if f.get("user"):
                    font = it.font(1)
                    font.setBold(True)
                    it.setFont(1, font)
                    it.setForeground(1, Qt.darkCyan)
                self.stack_tree.addTopLevelItem(it)
                want = (frame_n is not None and f["n"] == int(frame_n)) or (
                    frame_n is None and function and (f.get("function") == function or f["name"].startswith(function)))
                if pick is None and want:
                    pick = it
            self.stack_tree.resizeColumnToContents(0)
            self.stack_tree.blockSignals(False)
            self.stack_more.setVisible(bool(frames) and bool(frames[-1].get("more")))
            if pick is None:
                first = next((i for i, f in enumerate(frames) if f.get("user")),
                             next((i for i, f in enumerate(frames) if f.get("source")), 0))
                pick = self.stack_tree.topLevelItem(first) if frames else None
            if pick is not None:
                self.stack_tree.setCurrentItem(pick)
            self._fill_threads()

        def failed(e):
            if self.thread == thread_id:
                self.stack_tree.clear()
                self.stack_tree.addTopLevelItem(QTreeWidgetItem(["", f"{e}", ""]))
        self.run(lambda: b.stack(thread_id, full=True) if full else b.stack(thread_id), got, failed)

    def _frame_item(self, item, _prev=None) -> None:
        if item is None or item.data(0, Qt.UserRole) is None:
            return
        n = int(item.data(0, Qt.UserRole))
        self.frame = next((f for f in self.frames if f["n"] == n), None)
        if self.frame is None:
            return
        t = next((t for t in self.threads if t["id"] == self.thread), None)
        self.st_sel.setText(f"{t['title'] if t else 'thread ' + str(self.thread)}, frame {n}: "
                            f"{self.frame.get('function') or self.frame['name']}")
        self.drawn = {}
        for name in FRAME_PANES:
            self._load_frame_pane(name)

    def _visible(self, name: str) -> bool:
        dock = self.docks[name]
        return dock.isVisible() and not dock.visibleRegion().isEmpty() if not dock.isFloating() else dock.isVisible()

    def _cached(self, key: tuple, fn: Callable[[], Any], done: Callable[[Any], None], error=None,
                urgent: bool = False) -> None:
        if key in self.cache:
            done(self.cache[key])
            return

        def keep(r):
            self.cache[key] = r
            done(r)
        self.run(fn, keep, error, urgent=urgent)

    def _load_frame_pane(self, name: str, force: bool = False) -> None:
        if self.backend is None or self.frame is None:
            if name == "watch":
                self._draw_watch(None)
            return
        if not force and not self._visible(name):
            return
        thread, f, b = self.thread, self.frame, self.backend
        key = (thread, f["n"])
        if self.drawn.get(name) == key and not force:
            return
        self.drawn[name] = key
        fresh = lambda: (self.thread, self.frame and self.frame["n"]) == key  # noqa: E731
        fn_name = f.get("function") or f["name"]

        if name == "locals":
            self.locals_view.note("Reading locals...")
            self._cached(key + ("vars",), lambda: b.variables(thread, f["n"]),
                         lambda v: fresh() and self.locals_view.show_html(
                             pre(v) if v else "<i style='color:gray'>None the debugger can show (optimized out "
                                              "or no symbols).</i>"),
                         lambda e: self.locals_view.note(str(e), True))
        elif name == "registers":
            self.regs_view.note("Reading registers...")
            # Registers are one `r`: ahead of Locals, whose `dv` can wait on a symbol download.
            self._cached(key + ("regs",), lambda: b.registers(thread, f["n"]),
                         lambda r: fresh() and self._draw_registers(r), lambda e: self.regs_view.note(str(e), True),
                         urgent=True)
        elif name == "disassembly":
            if not self.asm_follow.isChecked():
                self.drawn.pop(name, None)
                return
            self.asm_view.note("Disassembling...")

            def draw(d):
                if fresh() and self.asm_follow.isChecked():
                    self.asm_note.setText(d.get("note") or f"Code around frame {f['n']}: {fn_name}")
                    self.asm_view.show_html(pre(d["lines"], d["current"] if d.get("current") is not None else -1))
                    self._scroll_to_current(self.asm_view)
            self._cached(key + ("asm",), lambda: b.disassembly(thread, f["n"]), draw,
                         lambda e: self.asm_view.note(str(e), True))
        elif name == "source":
            src = f.get("source")
            if not src:
                self.src_title.setText("")
                self.src_view.note("No line information for this frame.")
                return
            m = re.match(r"^(.*):(\d+)$", src)
            if not m:
                return
            self.src_title.setText(src)

            def draw(s):
                if not fresh():
                    return
                if not s.get("found"):
                    self.src_view.note(f"{src}: not found on this machine. Open the dump again with its source "
                                       "folder (File > Open with source and symbols).")
                    return
                hit = int(m.group(2))
                lines = list(s["lines"].items())
                self.src_title.setText(s["file"] + ("   (the call returns to this line; the call is usually the "
                                                     "line above)" if f["n"] > 0 else ""))
                self.src_view.show_html(pre([f"{int(n):5}  {t}" for n, t in lines],
                                            next((i for i, (n, _) in enumerate(lines) if int(n) == hit), -1)))
                self._scroll_to_current(self.src_view)
            self._cached(("src", src), lambda: b.source(m.group(1), int(m.group(2))), draw,
                         lambda e: self.src_view.note(str(e), True))
        elif name == "watch":
            self._draw_watch(None)
            if self.watch_exprs:
                exprs = list(self.watch_exprs)
                self.run(lambda: b.watch(thread, f["n"], exprs), lambda r: fresh() and self._draw_watch(r))

    @staticmethod
    def _scroll_to_current(view: Browser) -> None:
        doc = view.document()
        block = doc.begin()
        while block.isValid():
            if block.charFormat().fontWeight() > 500 or block.blockFormat().background().style() != Qt.NoBrush:
                cursor = view.textCursor()
                cursor.setPosition(block.position())
                view.setTextCursor(cursor)
                view.ensureCursorVisible()
                return
            block = block.next()

    def _draw_registers(self, lines: List[str]) -> None:
        if not lines:
            self.regs_view.note("The dump did not save registers for this frame.")
            return
        cells, rest = [], []
        for line in lines:
            pairs = re.findall(r"\b([a-z][a-z0-9]{0,6})=([0-9a-f`]{4,17})\b", line, re.I)
            gdb = re.match(r"^\s*([a-z][a-z0-9_.]{0,8})\s+(0x[0-9a-f]+)\b", line, re.I)
            if pairs:
                cells += pairs
            elif gdb:
                cells.append(gdb.groups())
            else:
                rest.append(line)
        rows, per = [], 3
        for i in range(0, len(cells), per):
            tds = "".join(f"<td style='color:gray;padding-right:6px'><b>{esc(n)}</b></td>"
                          f"<td style='padding-right:22px'><a href='mem:{esc(v.replace('`', ''))}'>{esc(v)}</a></td>"
                          for n, v in cells[i:i + per])
            rows.append(f"<tr>{tds}</tr>")
        self.regs_view.show_html(f"<table cellspacing=0 cellpadding=1 style='font-family:{mono().family()}'>"
                                 f"{''.join(rows)}</table>" + (pre(rest) if rest else ""))

    # ---- watch -----------------------------------------------------------------------------------

    def _watch_add(self) -> None:
        e = self.watch_in.text().strip()
        if not e:
            return
        self.watch_exprs.append(e)
        self.settings.setValue("watch", self.watch_exprs)
        self.watch_in.clear()
        self._load_frame_pane("watch", force=True)

    def _watch_remove(self) -> None:
        rows = sorted({i.row() for i in self.watch_table.selectedIndexes()}, reverse=True)
        for r in rows:
            if r < len(self.watch_exprs):
                del self.watch_exprs[r]
        self.settings.setValue("watch", self.watch_exprs)
        self._load_frame_pane("watch", force=True)

    def _draw_watch(self, results: Optional[List[Dict[str, str]]]) -> None:
        self.watch_table.setRowCount(len(self.watch_exprs))
        for i, e in enumerate(self.watch_exprs):
            self.watch_table.setItem(i, 0, QTableWidgetItem(e))
            r = results[i] if results and i < len(results) else None
            item = QTableWidgetItem("..." if r is None else (r.get("error") or "") if "error" in r else r.get("value", ""))
            if r is not None and "error" in r:
                item.setForeground(Qt.red)
            self.watch_table.setItem(i, 1, item)
        self.watch_table.resizeRowsToContents()

    # ---- disassembly at an address --------------------------------------------------------------

    def _code_at(self) -> None:
        text = self.asm_addr.text().strip()
        if not text or self.backend is None:
            return
        self.asm_follow.blockSignals(True)
        self.asm_follow.setChecked(False)
        self.asm_follow.blockSignals(False)
        b, thread, frame = self.backend, self.thread or "", self.frame["n"] if self.frame else 0
        self.asm_view.note("Disassembling...")

        def work():
            address = b.address_of(text, thread, frame)
            return address, b.code_at(address, 48)

        def draw(r):
            address, lines = r
            self.asm_note.setText(f"Code at 0x{address:x}" + (f" ({text})" if not text.startswith("0x") else ""))
            self.asm_view.show_html(pre(lines))
        self.run(work, draw, lambda e: self.asm_view.note(str(e), True))

    # ---- memory ------------------------------------------------------------------------------------

    def show_memory(self, text: str, keep: bool = False) -> None:
        text = str(text or "").strip()
        if not text or self.backend is None:
            return
        self.show_pane("memory", focus=False)
        if re.fullmatch(r"(0x)?[0-9a-fA-F`]+", text):
            text = "0x" + text.replace("`", "").removeprefix("0x").removeprefix("0X")
        b, thread, frame = self.backend, self.thread or "", self.frame["n"] if self.frame else 0
        length = self.mem_len.value()
        pointers = self.mem_fmt.currentData() == "pointers"
        model_memory = self.model.get("memory")
        self.mem_view.note("Reading memory...")

        # The bytes first, on their own: one `db`, answered at once. What the address is
        # (`ln`, `lm`) follows in a second, shorter question, and the region (`!address`, a
        # walk of the whole address space that takes a minute on a full dump) only from the
        # Region button.
        def work():
            address = b.address_of(text, thread, frame)
            if pointers:
                return address, b.pointers_at(address, max(1, length // 8)), None, None
            return address, b.memory(address, length), None, viewer.marks(model_memory, address, length)

        def draw(r):
            address, data, about, marks = r
            resolved = f"0x{address:x}"
            if self.mem_at and not keep and self.mem_at != resolved:
                self.mem_history.append(self.mem_at)
            self.mem_at = resolved
            shown = text if not text.startswith("0x") else resolved
            self.mem_addr.setText(shown)
            self.rb_addr.setText(shown)
            if pointers:
                self.mem_view.show_html(f"<div style='color:gray'>Pointer-sized values from {resolved}, with the "
                                        f"symbol each points at.</div>" + pre(data))
                return
            self.mem_shown = (address, bytes.fromhex(data["bytes"]), marks or [], length)
            self._draw_hex(*self.mem_shown[:2], [], self.mem_shown[2], length)
            self._mem_about(address, deep=False)
        self.run(work, draw, lambda e: self.mem_view.note(str(e), True), urgent=True)

    def _mem_about(self, address: int, deep: bool) -> None:
        b = self.backend

        def draw(about):
            if self.mem_shown and self.mem_shown[0] == address:
                a, data, marks, length = self.mem_shown
                self._draw_hex(a, data, about or [], marks, length)
        self.run(lambda: b.describe(address, deep=deep), draw, lambda e: None, urgent=True)

    def _mem_region(self) -> None:
        """What the debugger knows of the region (Windows `!address`): slow the first time on a
        full dump, so only on request."""
        if self.backend is None or not self.mem_shown:
            return
        self.statusBar().showMessage("Reading the region (!address): the first time on a full dump, this walks the "
                                     "whole address space", 8000)
        self._mem_about(self.mem_shown[0], deep=True)

    def _draw_hex(self, base: int, data: bytes, about: List[str], marks: List[Dict[str, Any]], length: int) -> None:
        dark = hit_color() != HIT
        colors = ({"block": "#163e4a", "header": "#4a1c22", "next": "#2a2c31"} if dark else
                  {"block": "#cfeaf2", "header": "#fde8ea", "next": "#eceef1"})
        role = [""] * len(data)
        wrote = [False] * len(data)
        for k in marks:
            for i in range(max(0, k["start"]), min(k["end"], len(data))):
                if k["role"] == "write":
                    wrote[i] = True
                else:
                    role[i] = k["role"]
        out = []
        if about:
            out.append("<div style='color:gray;white-space:pre-wrap'>" + "<br>".join(linkify(a) for a in about) + "</div>")
        if marks:
            out.append("<div>" + "  ".join(
                f"<span style='background:{colors.get(k['role'], hit_color())}'>&nbsp;{esc(k['label'])} "
                f"(+0x{k['start']:x}, {k['end'] - k['start']} bytes)&nbsp;</span>" for k in marks) + "</div>")
        rows = []
        for r in range(0, len(data), 16):
            cells = []
            for j, byte in enumerate(data[r:r + 16]):
                i = r + j
                style = []
                if role[i]:
                    style.append(f"background:{colors[role[i]]}")
                if role[i] == "header":
                    style.append(f"color:{BAD};font-weight:bold")
                if wrote[i]:
                    style.append("text-decoration:underline")
                if byte == 0 and not role[i]:
                    style.append("color:gray")
                gap = "&nbsp;" if j == 8 else ""
                cells.append(f"{gap}<span style='{';'.join(style)}'>{byte:02x}</span>")
            text = "".join(chr(c) if 32 <= c < 127 else "." for c in data[r:r + 16])
            rows.append(f"<a href='mem:0x{base + r:x}'>{base + r:016x}</a>  {' '.join(cells)}  {esc(text)}")
        if len(data) < length:
            rows.append(f"<span style='color:{BAD}'>{base + len(data):016x}  "
                        f"{'the rest is' if data else 'this address is'} not in the dump</span>")
        out.append(f"<div style='white-space:pre;font-family:{mono().family()}'>{'<br>'.join(rows)}</div>")
        ptrs = []
        for i in range(0, len(data) - 7, 8):
            v = int.from_bytes(data[i:i + 8], "little")
            if v > 0xFFFF and (v < 0x800000000000 or v >= 0xFFFF800000000000):
                ptrs.append(f"<a href='mem:0x{v:x}'>+{i:x}: 0x{v:x}</a>")
        if ptrs:
            out.append("<div><span style='color:gray'>Pointers in this range:</span> " + "  ".join(ptrs[:64]) + "</div>")
        self.mem_view.show_html("".join(out))

    def _mem_back(self) -> None:
        if self.mem_history:
            self.show_memory(self.mem_history.pop(), keep=True)

    def _mem_step(self, d: int) -> None:
        if self.mem_at:
            self.show_memory(f"0x{max(0, int(self.mem_at, 16) + d * self.mem_len.value()):x}")

    # ---- modules, reports ---------------------------------------------------------------------------

    def _load_modules(self) -> None:
        if self.backend is None or self.modules is not None:
            return
        self.modules = []
        self.run(self.backend.modules, lambda m: (setattr(self, "modules", m), self._fill_modules()))

    def _fill_modules(self) -> None:
        f = self.mod_filter.text().lower()
        whose = {"yours": "yours", "vendor": "other vendor", "system": "system"}
        self.mod_tree.setSortingEnabled(False)
        self.mod_tree.clear()
        for m in self.modules or []:
            if f and f not in m["name"].lower():
                continue
            it = QTreeWidgetItem([m["name"], whose.get(m.get("kind"), m.get("kind", "")), m.get("start", ""),
                                  m.get("end", ""), m.get("symbols") or m.get("path", "")])
            if m.get("kind") == "yours":
                it.setForeground(0, Qt.darkCyan)
            self.mod_tree.addTopLevelItem(it)
        self.mod_tree.setSortingEnabled(True)
        self.mod_tree.sortItems(1, Qt.DescendingOrder)
        self.mod_tree.resizeColumnToContents(0)

    def _got_reports(self, reports: List[Dict[str, str]]) -> None:
        self.reports_list = reports
        self.report_list.clear()
        for r in reports:
            it = QListWidgetItem(r["title"])
            it.setToolTip(r["about"])
            it.setData(Qt.UserRole, r["id"])
            self.report_list.addItem(it)
            self.report_row.addWidget(_tool(r["title"].replace(" ", "\n", 1), "report",
                                            lambda _=False, i=r["id"]: self.open_report(i), r["about"]))

    def open_report(self, rid: str) -> None:
        if self.backend is None:
            return
        r = next((r for r in self.reports_list if r["id"] == rid), None)
        if r is None:
            return
        self.show_pane("reports")
        for i in range(self.report_list.count()):
            if self.report_list.item(i).data(Qt.UserRole) == rid:
                self.report_list.blockSignals(True)
                self.report_list.setCurrentRow(i)
                self.report_list.blockSignals(False)
        head = f"<b>{esc(r['title'])}</b><div style='color:gray'>{esc(r['about'])}</div>"

        def draw(text):
            self.report_cache[rid] = text
            if self.report_list.currentItem() and self.report_list.currentItem().data(Qt.UserRole) == rid:
                self.report_view.show_html(head + f"<div style='white-space:pre-wrap;font-family:{mono().family()}'>"
                                           f"{linkify(text)}</div>")
        if rid in self.report_cache:
            draw(self.report_cache[rid])
            return
        self.report_view.show_html(head + "<p>Running... (the debugger's analysis can take a minute)</p>")
        b = self.backend
        self.run(lambda: b.report(rid), draw, lambda e: self.report_view.note(str(e), True))

    # ---- command, script, notes ---------------------------------------------------------------------

    def _console_enter(self) -> None:
        cmd = self.console_in.text().strip()
        if cmd:
            self.console_in.clear()
            self.run_command(cmd)

    def run_command(self, cmd: str, refresh: bool = True) -> None:
        if self.backend is None:
            return
        self.show_pane("command", focus=False)
        self.history.append(cmd)
        self.hpos = len(self.history)
        self.console_out.append(f"<b style='color:{ACCENT}'>{esc(self.prompt.text())} {esc(cmd)}</b>")
        b = self.backend

        def done(r):
            out = r.get("output", "") if isinstance(r, dict) else str(r)
            if len(out) > MAX_OUTPUT:
                out = out[:MAX_OUTPUT] + f"\n... ({len(out) - MAX_OUTPUT} more characters not shown)"
            ran = f"<span style='color:gray'>({esc(r['ran'])})</span><br>" if isinstance(r, dict) and r.get("ran") else ""
            self.console_out.append(f"{ran}<div style='white-space:pre-wrap;font-family:{mono().family()}'>"
                                    f"{linkify(out)}</div>")
            if refresh:
                self._frame_windows_stale()
        self.run(lambda: b.console(cmd), done,
                 lambda e: self.console_out.append(f"<span style='color:{BAD}'>{esc(e)}</span>"), urgent=True)

    def _frame_windows_stale(self) -> None:
        """A command can change what the frame windows show (.reload, .sympath): read them again."""
        self.cache = {k: v for k, v in self.cache.items() if k and k[0] == "src"}
        self.drawn = {}
        for name in FRAME_PANES:
            self._load_frame_pane(name)

    def run_script(self, text: str) -> None:
        cmds = [line.strip() for line in text.splitlines()
                if line.strip() and not line.strip().startswith(("#", "$$"))]
        for c in cmds:
            self.run_command(c, refresh=False)
        if cmds:
            self.run(lambda: None, lambda _: self._frame_windows_stale())

    def _run_selection(self) -> None:
        cursor = self.script.textCursor()
        text = cursor.selectedText().replace("\u2029", "\n") or cursor.block().text()
        self.run_script(text)

    def _save_notes(self) -> None:
        if self.ws.backend is not None:
            try:
                self.ws.save_user_notes(self.notes.toPlainText())
            except OSError as e:
                self._error(e)

    # ---- navigation ------------------------------------------------------------------------------

    def show_pane(self, name: str, focus: bool = True) -> None:
        dock = self.docks[name]
        dock.show()
        dock.raise_()
        if focus:
            dock.widget().setFocus()

    def _link(self, url: str) -> None:
        kind, _, value = url.partition(":")
        if kind == "mem":
            self.show_memory(value)
        elif kind == "thread":
            self.open_thread(value)
        elif kind == "report":
            self.open_report(value)
        elif kind == "crashmap":
            self.show_crash_map()

    def show_crash_map(self) -> None:
        """The 3D crash map, in the browser: it is a WebGL page, and drawing it in the window
        would mean shipping Qt's web engine (a browser of its own, ~150 MB) for one view. The
        page is written once per analysis and opened as a local file; nothing is served."""
        if self.backend is None:
            return
        if self.analysing or not self.model.get("title"):
            self.statusBar().showMessage("The crash map opens once the analysis has finished.", 6000)
            return
        import tempfile
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from .. import crash_map
        folder = Path(tempfile.gettempdir()) / "crashwhy"
        folder.mkdir(parents=True, exist_ok=True)
        page = folder / f"crash-map-{Path(self.backend.dump).stem}.html"
        page.write_text(crash_map.render_html(self.model), encoding="utf-8")
        self.crash_map_page = page
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(page)))

    def _focus_command(self) -> None:
        self.show_pane("command", focus=False)
        self.console_in.setFocus()

    def _focus_memory(self) -> None:
        self.show_pane("memory", focus=False)
        self.mem_addr.setFocus()
        self.mem_addr.selectAll()

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        if obj is self.console_in and event.type() == QEvent.KeyPress and self.history:
            if event.key() == Qt.Key_Up and self.hpos > 0:
                self.hpos -= 1
                self.console_in.setText(self.history[self.hpos])
                return True
            if event.key() == Qt.Key_Down:
                self.hpos = min(len(self.history), self.hpos + 1)
                self.console_in.setText(self.history[self.hpos] if self.hpos < len(self.history) else "")
                return True
        return super().eventFilter(obj, event)

    # ---- the window itself --------------------------------------------------------------------------

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if urls:
            self.open_dump(urls[0])

    def closeEvent(self, event):
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("layout", self.saveState(LAYOUT_VERSION))
        self._save_notes()
        if self.ws.backend is not None and not self.ws.fixed:
            try:
                self.ws.backend.close()
            except Exception:
                pass
        super().closeEvent(event)
