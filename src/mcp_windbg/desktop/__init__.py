"""crashwhy's desktop app: the dump viewer as a native window, no browser.

    crashwhy gui [dump] [--source-dir DIR] [--symbols PATH] [--kind KIND] ...

Same backends as the browser viewer (cdb, kd, gdb, drgn) and the same recent list, notes
and settings folder; the windows are Qt's own, so they dock, tab, float and remember where
they were.
"""

from __future__ import annotations

import os
import sys
from typing import Optional, Sequence


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="crashwhy gui", description="Open the crashwhy desktop app.")
    p.add_argument("dump", nargs="?", help="A dump to open straight away")
    p.add_argument("--kind", choices=["cdb", "kd", "gdb", "drgn"])
    p.add_argument("--source-dir", action="append", default=[])
    p.add_argument("--symbols")
    p.add_argument("--executable")
    p.add_argument("--vmlinux")
    # For the build check: build the whole window, draw it once, and quit with 0. A frozen
    # build that is missing a Qt plugin or a module fails here instead of on a user's desk.
    p.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)
    a = p.parse_args(argv)

    # A windowed build has no console: anything printed would fail, so print nowhere.
    windowed = sys.stdout is None
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    if windowed and os.name == "nt":  # pragma: no cover - Windows windowed build only
        _hidden_console()

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from .ui import dark_palette
    from .window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("crashwhy")
    app.setOrganizationName("crashwhy")
    app.setStyle("Fusion")
    if app.styleHints().colorScheme() == Qt.ColorScheme.Dark:
        app.setPalette(dark_palette())
    if a.smoke:
        from PySide6.QtCore import QSettings, QTimer
        window = MainWindow(settings=QSettings())
        window.show()
        QTimer.singleShot(300, app.quit)
        app.exec()
        window.jobs.wait(5000)
        return 0
    window = MainWindow()
    window.show()
    if a.dump:
        window.open_dump(a.dump, a.kind, a.source_dir, a.symbols, a.executable, a.vmlinux)
    return app.exec()


def _hidden_console() -> None:  # pragma: no cover - Windows windowed build only
    """Give the app a console of its own, hidden. cdb.exe and kd.exe are console programs:
    started from a windowed app they would each open a console window on screen. Sharing a
    hidden one keeps them out of sight, and lets CTRL+BREAK reach their process group to
    cancel a command, as it does from crashwhy.exe."""
    import ctypes
    kernel32 = ctypes.windll.kernel32
    if kernel32.GetConsoleWindow() or not kernel32.AllocConsole():
        return
    window = kernel32.GetConsoleWindow()
    if window:
        ctypes.windll.user32.ShowWindow(window, 0)  # SW_HIDE


if __name__ == "__main__":  # pragma: no cover - the frozen desktop exe's entry
    raise SystemExit(main())
