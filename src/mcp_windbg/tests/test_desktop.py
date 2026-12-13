"""The desktop window, driven offscreen against a fake backend.

Skips where Qt cannot load (no PySide6, or no libEGL on a bare Linux box)."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
except ImportError as e:  # pragma: no cover - depends on the machine
    pytest.skip(f"Qt is not available here: {e}", allow_module_level=True)

from mcp_windbg import viewer
from mcp_windbg.desktop.window import MainWindow
from test_viewer import FakeBackend


class Backend(FakeBackend):
    def __init__(self, source_dirs=()):
        super().__init__(source_dirs)
        self.stacks = []

    def stack(self, thread, full=False):
        self.stacks.append((thread, full))
        return super().stack(thread)

    def registers(self, thread, frame):
        return ["rax=0000000000000001 rbx=0000000000000002"]

    def disassembly(self, thread, frame):
        return {"lines": ["app!TrimCache:", "00001000 90 nop", "00001001 c3 ret"], "current": 1, "note": ""}

    def code_at(self, address, count=32):
        return [f"{address:08x} 90 nop"]

    def pointers_at(self, address, count=32):
        return [f"{address:016x}  00000000`00002000 app!g_table"]

    def reports(self):
        return [{"id": "heap", "title": "Heap", "about": "!heap -s"}]

    def report(self, rid):
        return "heap report for " + rid

    def watch(self, thread, frame, exprs):
        return [{"expr": e, "value": "3"} if e == "n" else {"expr": e, "error": "no such name"} for e in exprs]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def make(app, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    (tmp_path / "app.cpp").write_text("\n".join(f"line {n}" for n in range(1, 200)), encoding="utf-8")
    opened = []

    def opener(path, *a):
        b = Backend([str(tmp_path)])
        b.dump = path
        opened.append(b)
        return b

    windows = []

    def build():
        ws = viewer.Workspace(opener=opener, recent_file=tmp_path / "recent.json")
        w = MainWindow(ws, QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat))
        w.resize(1400, 900)
        w.show()
        windows.append(w)
        return w

    yield build, opened, tmp_path
    for w in windows:
        w.jobs.wait(5000)
        w.close()


def settle(w, until=lambda: True, secs=5.0):
    end = time.time() + secs
    while time.time() < end:
        QApplication.processEvents()
        if not w.jobs.pending and until():
            return
        time.sleep(0.01)
    raise AssertionError("the window did not settle")


def test_it_starts_on_the_open_page_with_nothing_loaded(make):
    build, opened, _ = make
    w = build()
    settle(w)
    assert w.start.isVisible()
    assert w.backend is None and not opened
    assert not w.docks["analysis"].isFloating()


def test_opening_a_dump_fills_the_windows(make, tmp_path):
    build, opened, _ = make
    w = build()
    dump = tmp_path / "core"
    dump.write_bytes(b"x")
    w.open_dump(str(dump))
    settle(w, lambda: w.backend is not None and w.frame is not None)
    assert not w.start.isVisible()
    assert "SIGABRT" in w.analysis.toPlainText() or w.analysis.toPlainText()
    assert w.stack_tree.topLevelItemCount() == 1
    assert w.frame["n"] == 0
    assert opened[0].stacks[0] == ("1", False)   # the quick stack, not the whole one
    assert str(dump) in [r["path"] for r in w.ws.recent()]


def test_commands_run_in_the_background_and_print(make, tmp_path):
    build, opened, _ = make
    w = build()
    (tmp_path / "core").write_bytes(b"x")
    w.open_dump(str(tmp_path / "core"))
    settle(w, lambda: w.frame is not None)
    w.run_command("lm")
    settle(w, lambda: "ran lm" in w.console_out.toPlainText())
    assert opened[0].commands[-1] == "lm"
    assert w.history[-1] == "lm"


def test_watch_and_memory_follow_the_frame(make, tmp_path):
    build, opened, _ = make
    w = build()
    (tmp_path / "core").write_bytes(b"x")
    w.open_dump(str(tmp_path / "core"))
    settle(w, lambda: w.frame is not None)
    w.show_pane("watch")
    w.watch_in.setText("n")
    w._watch_add()
    w.watch_in.setText("ghost")
    w._watch_add()
    settle(w, lambda: w.watch_table.rowCount() == 2 and w.watch_table.item(0, 1) is not None)
    assert w.watch_table.item(0, 1).text() == "3"
    assert "no such name" in w.watch_table.item(1, 1).text()
    w.show_memory("0x1000")
    settle(w, lambda: "0000000000001000" in w.mem_view.toPlainText().replace("`", ""))


def test_closing_returns_to_the_open_page(make, tmp_path):
    build, opened, _ = make
    w = build()
    (tmp_path / "core").write_bytes(b"x")
    w.open_dump(str(tmp_path / "core"))
    settle(w, lambda: w.frame is not None)
    w.close_dump()
    settle(w, lambda: w.backend is None)
    assert opened[0].closed
    assert w.start.isVisible()
    assert w.stack_tree.topLevelItemCount() == 0


def test_the_layout_survives_a_restart(make, tmp_path):
    build, _, _ = make
    w = build()
    settle(w)
    w.docks["notes"].hide()
    w.close()
    w2 = build()
    settle(w2)
    assert not w2.docks["notes"].isVisible()
    w2.reset_layout()
    assert w2.docks["notes"].toggleViewAction().isChecked()


def test_a_failed_open_says_why_and_stays_on_the_open_page(make, tmp_path, monkeypatch):
    build, _, _ = make
    w = build()
    shown = []
    monkeypatch.setattr("mcp_windbg.desktop.window.QMessageBox.warning", lambda *a, **k: shown.append(a[2]))
    w.ws.opener = lambda *a: (_ for _ in ()).throw(RuntimeError("not a dump"))
    (tmp_path / "nothing.dmp").write_bytes(b"x")
    w.open_dump(str(tmp_path / "nothing.dmp"))
    settle(w, lambda: not w.opening)
    assert w.backend is None and w.start.isVisible()
    assert any("not a dump" in s for s in shown)


def opened_window(make, tmp_path):
    build, opened, _ = make
    w = build()
    (tmp_path / "core").write_bytes(b"x")
    w.open_dump(str(tmp_path / "core"))
    settle(w, lambda: w.frame is not None)
    return w, opened[0]


def test_every_frame_pane_draws_for_the_selected_frame(make, tmp_path):
    w, _ = opened_window(make, tmp_path)
    for name in ("locals", "registers", "disassembly", "source"):
        w.show_pane(name)
    settle(w, lambda: "rax" in w.regs_view.toPlainText() and "ret" in w.asm_view.toPlainText()
           and "line 120" in w.src_view.toPlainText() and "i = 1/0" in w.locals_view.toPlainText())
    w.asm_follow.setChecked(False)
    w.asm_addr.setText("0x4000")
    w._code_at()
    settle(w, lambda: "00004000" in w.asm_view.toPlainText())


def test_reports_modules_script_and_notes(make, tmp_path):
    w, backend = opened_window(make, tmp_path)
    w.show_pane("reports")
    settle(w, lambda: w.report_list.count() == 1)
    w.report_list.setCurrentRow(0)
    settle(w, lambda: "heap report for heap" in w.report_view.toPlainText())
    w.show_pane("modules")
    settle(w, lambda: w.mod_tree.topLevelItemCount() == 1)
    w.mod_filter.setText("nothing like it")
    assert all(w.mod_tree.topLevelItem(i).isHidden() for i in range(w.mod_tree.topLevelItemCount())) \
        or w.mod_tree.topLevelItemCount() == 0
    w.run_script("# a comment\nr\n\nlm")
    settle(w, lambda: backend.commands[-2:] == ["r", "lm"])
    w.show_pane("notes")
    w.notes.setPlainText("the cache is freed twice")
    w._save_notes()
    assert "freed twice" in str(w.ws.user_notes())


def test_memory_reads_as_pointers_and_steps(make, tmp_path):
    w, _ = opened_window(make, tmp_path)
    w.show_memory("0x1000")
    settle(w, lambda: "1000" in w.mem_view.toPlainText())
    w.mem_fmt.setCurrentIndex(w.mem_fmt.count() - 1)
    settle(w, lambda: "g_table" in w.mem_view.toPlainText())
    w._mem_step(1)
    settle(w)
    w._mem_back()
    settle(w)
    assert w.mem_at


def test_the_open_dialog_reads_its_fields(app):
    from mcp_windbg.desktop.window import OpenDialog
    d = OpenDialog(start={"path": "C:/d/app.dmp", "source_dirs": ["C:/src"], "kind": "cdb"})
    d.source.setText("C:/src; D:/lib")
    o = d.options()
    assert o["path"] == "C:/d/app.dmp" and o["kind"] == "cdb"
    assert o["source_dirs"] == ["C:/src", "D:/lib"]
    assert o["symbols"] is None


def test_the_smoke_check_builds_the_window_and_quits(app, tmp_path, monkeypatch):
    from mcp_windbg import desktop
    monkeypatch.setattr("PySide6.QtCore.QSettings", lambda *a: QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    assert desktop.main(["--smoke"]) == 0


def test_notes_typed_just_before_closing_are_kept(make, tmp_path):
    w, _ = opened_window(make, tmp_path)
    w.notes.setPlainText("typed a moment ago")   # the autosave has not fired yet
    assert w.notes_timer.isActive()
    dump = w.backend.dump
    w.close_dump()
    settle(w, lambda: w.backend is None)
    w.open_dump(dump)
    settle(w, lambda: w.frame is not None)
    assert w.ws.user_notes() == "typed a moment ago"


def test_nothing_is_asked_of_a_dump_while_it_is_being_replaced(make, tmp_path):
    w, first = opened_window(make, tmp_path)
    (tmp_path / "other").write_bytes(b"x")
    w.open_dump(str(tmp_path / "other"))
    w.run_command("k")                       # clicked while the new dump is opening
    settle(w, lambda: w.backend is not first and w.frame is not None)
    assert "k" not in first.commands


def test_the_dump_opens_before_the_analysis_and_the_analysis_follows(make, tmp_path):
    build, opened, _ = make
    w = build()
    (tmp_path / "core").write_bytes(b"x")
    order = []
    import threading
    gate = threading.Event()

    def opener(path, *a):
        b = Backend([str(tmp_path)])
        real = b.crash_map

        def slow_map():
            order.append("analysis started")
            gate.wait(5)
            return real()
        b.crash_map = slow_map
        return b
    w.ws.opener = opener
    w.open_dump(str(tmp_path / "core"))
    end = time.time() + 5
    while w.frame is None and time.time() < end:    # the stack shows while the analysis runs
        QApplication.processEvents()
        time.sleep(0.01)
    assert w.frame is not None and w.analysing
    assert "Analyzing in the background" in w.analysis.toPlainText()
    gate.set()
    settle(w, lambda: not w.analysing)
    assert "Analyzing" not in w.analysis.toPlainText() and w.model.get("title")


def test_memory_shows_bytes_first_and_the_region_only_when_asked(make, tmp_path):
    w, backend = opened_window(make, tmp_path)
    asked = []
    real = backend.describe
    backend.describe = lambda address, deep=False: asked.append(deep) or real(address, deep)
    w.show_memory("0x1000")
    settle(w, lambda: "about 0x1000" in w.mem_view.toPlainText())
    assert asked == [False] and "region" not in w.mem_view.toPlainText()
    w._mem_region()
    settle(w, lambda: "region: heap" in w.mem_view.toPlainText())
    assert asked == [False, True]


def test_what_the_person_asks_goes_ahead_of_queued_frame_panes(app):
    from mcp_windbg.desktop.jobs import Jobs
    import threading
    jobs, order, gate = Jobs(), [], threading.Event()
    jobs.submit(lambda: gate.wait(5), lambda r: None)          # the worker is busy
    for n in range(3):
        jobs.submit(lambda n=n: order.append(f"pane {n}"), lambda r: None)
    jobs.submit(lambda: order.append("memory"), lambda r: None, urgent=True)
    gate.set()
    jobs.wait(5000)
    assert order[0] == "memory"


def test_the_crash_map_opens_in_the_browser_once_analysed(make, tmp_path, monkeypatch):
    opened_urls = []
    monkeypatch.setattr("PySide6.QtGui.QDesktopServices.openUrl", lambda url: opened_urls.append(url))
    w, _ = opened_window(make, tmp_path)
    settle(w, lambda: not w.analysing)
    assert "Open the 3D crash map" in w.analysis.toPlainText()
    w._link("crashmap:")
    assert len(opened_urls) == 1 and w.crash_map_page.read_text(encoding="utf-8").startswith("<!")
