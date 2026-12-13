"""Small pieces the desktop windows share: fonts, colors, icons, and text with links."""

from __future__ import annotations

import html
import re
from typing import Iterable

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QTextBrowser

ADDR_RE = re.compile(r"\b(?:0x)?([0-9a-fA-F]{8}`[0-9a-fA-F]{8}|0x[0-9a-fA-F]{6,16}|[0-9a-fA-F]{12,16})\b")

ACCENT = "#0a7fa3"
BAD = "#c8364a"
WARN = "#c8690b"
CODE = "#7b61d9"
HIT = "#fff1b8"
HIT_DARK = "#5a4a12"


def hit_color() -> str:
    """The highlight behind the current line: pale yellow, or a dark amber on a dark palette,
    where light text on pale yellow cannot be read."""
    app = QApplication.instance()
    return HIT_DARK if app is not None and app.palette().color(QPalette.Base).lightness() < 128 else HIT
EVIDENCE = {"dump": (ACCENT, "read from the dump"), "code": (CODE, "read from the code"),
            "inferred": (WARN, "inferred, check it"), "ai": ("#c2338c", "AI's reasoning")}


def mono() -> QFont:
    font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    for family in ("Cascadia Mono", "Consolas", "DejaVu Sans Mono"):
        if family in QFontDatabase.families():
            font = QFont(family)
            break
    font.setPointSizeF(9.5)
    return font


def esc(text) -> str:
    return html.escape("" if text is None else str(text), quote=True)


def linkify(text: str) -> str:
    """Escaped text in which every address is a link that opens Memory (``mem:<addr>``)."""
    def link(m: re.Match) -> str:
        raw = m.group(0)
        target = raw.replace("`", "")
        return f'<a href="mem:{target}">{raw}</a>'
    return ADDR_RE.sub(link, esc(text))


def pre(lines: Iterable[str], current: int = -1) -> str:
    """Lines as a monospace HTML block, addresses linked, line ``current`` highlighted."""
    out = []
    for i, line in enumerate(lines):
        body = linkify(line) or "&nbsp;"
        out.append(f'<div style="background:{hit_color()};font-weight:bold">{body}</div>' if i == current else
                   f"<div>{body}</div>")
    return f'<div style="white-space:pre;font-family:{mono().family()}">{"".join(out)}</div>'


def markdown_lite(text: str) -> str:
    """The triage's **bold** and `code`, as HTML."""
    out = esc(text)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"`([^`]+)`", rf'<code style="font-family:{mono().family()}">\1</code>', out)
    return ADDR_RE.sub(lambda m: f'<a href="mem:{m.group(0).replace("`", "")}">{m.group(0)}</a>', out)


class Browser(QTextBrowser):
    """Read-only rich text whose links the window handles (memory, threads, reports)."""

    def __init__(self, on_link, parent=None):
        super().__init__(parent)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.anchorClicked.connect(lambda url: on_link(url.toString()))
        self.document().setDefaultStyleSheet(f"a {{ color: {ACCENT}; text-decoration: none; }}")

    def show_html(self, body: str, keep_scroll: bool = False) -> None:
        bar = self.verticalScrollBar()
        at = bar.value()
        self.setHtml(body)
        if keep_scroll:
            bar.setValue(at)

    def note(self, text: str, error: bool = False) -> None:
        color = BAD if error else "#6a6f7a"
        self.setHtml(f'<div style="color:{color};white-space:pre-wrap">{esc(text)}</div>')


# Line drawings, the same set the browser viewer uses.
ICONS = {
    "open": '<path d="M3 7h6l2 2h10v10H3z"/><path d="M3 7V5h6l2 2"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "map": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9h4v4H7zM14 9h3M14 13h3M7 16h10"/>',
    "bolt": '<path d="M13 3L5 14h6l-1 7 8-11h-6z"/>',
    "thread": '<path d="M5 4v16M12 4v16M19 4v16"/><circle cx="12" cy="9" r="2"/>',
    "stack": '<rect x="4" y="4" width="16" height="4"/><rect x="4" y="10" width="16" height="4"/>'
             '<rect x="4" y="16" width="16" height="4"/>',
    "memory": '<rect x="3" y="6" width="18" height="12" rx="1"/><path d="M7 6V3M12 6V3M17 6V3M7 21v-3M12 21v-3M17 21v-3"/>',
    "report": '<path d="M6 3h9l4 4v14H6z"/><path d="M9 11h7M9 15h7M9 7h4"/>',
    "command": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 10l3 2-3 2M12 15h5"/>',
    "locals": '<path d="M5 7h14M5 12h14M5 17h9"/>',
    "regs": '<rect x="4" y="4" width="7" height="7"/><rect x="13" y="4" width="7" height="7"/>'
            '<rect x="4" y="13" width="7" height="7"/><rect x="13" y="13" width="7" height="7"/>',
    "asm": '<path d="M8 6l-5 6 5 6M16 6l5 6-5 6"/>',
    "source": '<path d="M6 3h9l4 4v14H6z"/><path d="M10 12l-2 2 2 2M14 12l2 2-2 2"/>',
    "modules": '<path d="M12 3l8 4v10l-8 4-8-4V7z"/><path d="M4 7l8 4 8-4M12 11v10"/>',
    "notes": '<path d="M5 4h14v16H5z"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "script": '<path d="M6 3h9l4 4v14H6z"/><path d="M9 10h7M9 14h7M9 18h4"/>',
    "layout": '<rect x="3" y="4" width="18" height="16"/><path d="M3 10h18M10 10v10"/>',
    "analyze": '<circle cx="10" cy="10" r="6"/><path d="M15 15l6 6"/>',
    "back": '<path d="M10 6l-6 6 6 6M4 12h16"/>',
    "go": '<path d="M5 12h14M13 6l6 6-6 6"/>',
}


def icon(name: str, color: str = "") -> QIcon:
    if not color:
        app = QApplication.instance()
        color = app.palette().color(QPalette.WindowText).name() if app else "#1b1d22"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{ICONS.get(name, "")}</svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    result = QIcon()
    for size in (16, 24, 32, 48):
        pix = QPixmap(size, size)
        pix.fill(Qt.transparent)
        painter = QPainter(pix)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        result.addPixmap(pix)
    return result


def dark_palette() -> QPalette:
    p = QPalette()
    base, window, text = QColor("#191a1e"), QColor("#16171b"), QColor("#e6e7ea")
    for role, color in ((QPalette.Window, window), (QPalette.WindowText, text), (QPalette.Base, base),
                        (QPalette.AlternateBase, QColor("#212228")), (QPalette.Text, text),
                        (QPalette.Button, QColor("#23252b")), (QPalette.ButtonText, text),
                        (QPalette.Highlight, QColor("#14607a")), (QPalette.HighlightedText, QColor("#ffffff")),
                        (QPalette.ToolTipBase, base), (QPalette.ToolTipText, text),
                        (QPalette.Link, QColor("#3cc8e6")), (QPalette.PlaceholderText, QColor("#7d828c"))):
        p.setColor(role, color)
    return p
