"""WinDbg commands for the dump viewer's console on Linux dumps.

People who know WinDbg type `k`, `r`, `db`, `dt` and `lm`. On a Windows dump those go to
cdb or kd as they are. On a Linux core (gdb) or vmcore (drgn) the console reads them here
first: `parse` turns a WinDbg command into a small, debugger-neutral request, and
`to_gdb` writes that request as gdb commands. The drgn backend answers the same requests
in Python. Anything that is not a WinDbg command is left alone and goes to the debugger
as typed, so native gdb commands and drgn Python keep working.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

# Counts in WinDbg are hex unless written 0n...; addresses are hex with or without 0x.
_HEXTOK = re.compile(r"^(?:0x)?[0-9a-fA-F`]+$")

_REGISTER = re.compile(r"^([re]?(ax|bx|cx|dx|si|di|sp|bp|ip)|r(8|9|1[0-5])[dwb]?|pc|sp|lr|fp|x\d{1,2})$",
                       re.IGNORECASE)

LIVE_ONLY = ("This is a dump: the program is not running, so going, stepping and breakpoints "
             "do not apply. Everything that can be read from the dump (stacks, registers, "
             "memory, variables) is in the views and the console.")


@dataclass
class Request:
    verb: str                     # stack, all_stacks, threads, switch, regs, disasm, disasm_func,
                                  # dump, type, eval, locals, modules, symbol, frame, find_symbols,
                                  # report, address, search, live_only, none
    thread: Optional[str] = None
    count: Optional[int] = None
    address: Optional[str] = None
    unit: str = ""
    names: List[str] = field(default_factory=list)
    text: str = ""
    full: bool = False


def number(tok: str) -> int:
    tok = tok.replace("`", "")
    if tok.lower().startswith("0n"):
        return int(tok[2:], 10)
    if tok.lower().startswith("0x"):
        return int(tok[2:], 16)
    return int(tok, 16)


def address(tok: str) -> str:
    """A WinDbg address expression as a C expression: hex gets 0x, @reg becomes $reg."""
    tok = tok.strip().replace("`", "")
    if _REGISTER.match(tok):
        return "$" + tok.lower()
    if re.match(r"^[0-9a-fA-F]+$", tok) and re.search(r"\d", tok):
        return "0x" + tok.lower()
    return re.sub(r"@\$?(\w+)", r"$\1", tok)


def _range(args: List[str]) -> Tuple[Optional[str], Optional[int]]:
    """`addr [Lcount]` or `addr L?count`, as WinDbg reads it."""
    addr, count = None, None
    for a in args:
        if re.match(r"^[lL]\??(0n\d+|(0x)?[0-9a-fA-F]+)$", a):
            count = number(a[1:].lstrip("?"))
        elif addr is None:
            addr = address(a)
    return addr, count


def parse(text: str) -> Optional[Request]:
    """The request a WinDbg command makes, or None when it is not a WinDbg command."""
    text = text.strip()
    if not text:
        return None
    m = re.match(r"^~\s*\*\s*e?\s*k\w*", text)
    if m or text in ("!uniqstack",):
        return Request("all_stacks")
    if text == "~":
        return Request("threads")
    m = re.match(r"^~\s*(\d+)\s*s$", text)
    if m:
        return Request("switch", thread=m.group(1))
    m = re.match(r"^~\s*(\d+)\s*(k\w*)(?:\s+(\S+))?$", text)
    if m:
        return Request("stack", thread=m.group(1), count=number(m.group(3)) if m.group(3) else None,
                       full=m.group(2).lower() in ("kv", "kp", "kb"))
    m = re.match(r"^k([bcdfhimnpPsv]*)(?:\s+(?:=\s*\S+\s+)?(\S+))?$", text)
    if m and (m.group(2) is None or _HEXTOK.match(m.group(2)) or m.group(2).lower().startswith("0n")):
        return Request("stack", count=number(m.group(2)) if m.group(2) else None,
                       full=any(c in m.group(1) for c in "pPv"))
    m = re.match(r"^r(?:\s+(.+))?$", text)
    if m:
        names = [n.strip().lstrip("@$") for n in re.split(r"[,\s]+", m.group(1) or "") if n.strip()]
        if not any("=" in n for n in names):  # `r rax=0` writes a register: not in a dump
            return Request("regs", names=names)
        return Request("live_only")
    m = re.match(r"^u(b?)(?:\s+(.*))?$", text)
    if m:
        addr, count = _range((m.group(2) or "").split())
        return Request("disasm", address=addr, count=count, full=bool(m.group(1)))
    m = re.match(r"^uf\s+(.+)$", text)
    if m:
        return Request("disasm_func", address=address(m.group(1).split()[-1]))
    m = re.match(r"^d([abcdpqwu]|ps|qs|ds)(?:\s+(.*))?$", text)
    if m:
        addr, count = _range((m.group(2) or "").split())
        return Request("dump", unit=m.group(1), address=addr, count=count)
    m = re.match(r"^dt\s+(.+)$", text)
    if m:
        args = [a for a in m.group(1).split() if not a.startswith("-")]
        type_name = next((a for a in args if not _HEXTOK.match(a) or "!" in a), None)
        addr = next((address(a) for a in args if a is not type_name and _HEXTOK.match(a)), None)
        if type_name and "!" in type_name:
            type_name = type_name.split("!", 1)[1]
        return Request("type", text=type_name or "", address=addr)
    m = re.match(r"^(?:dx|\?\?)\s+(.+)$", text)
    if m:
        return Request("eval", text=re.sub(r"@\$?(\w+)", r"$\1", m.group(1).strip()))
    m = re.match(r"^\?\s+(.+)$", text)
    if m:
        return Request("eval", text=address(m.group(1).strip()), unit="x")
    if re.match(r"^dv\b", text):
        return Request("locals")
    if re.match(r"^lm\w*\b", text):
        mm = re.search(r"\bm\s+(\S+)", text)
        return Request("modules", text=mm.group(1) if mm else "")
    m = re.match(r"^ln\s+(\S+)$", text)
    if m:
        return Request("symbol", address=address(m.group(1)))
    m = re.match(r"^\.frame(?:\s+/\w+)*\s+(\S+)$", text)
    if m:
        return Request("frame", count=number(m.group(1)))
    m = re.match(r"^x\s+(?:/\w+\s+)*(\S*!\S+)$", text)
    if m:
        return Request("find_symbols", text=m.group(1).split("!", 1)[1])
    if re.match(r"^(!analyze\b|\.lastevent$|\.ecxr$|\.exr\b|\.bugcheck$)", text):
        return Request("report", text="analyze")
    m = re.match(r"^!address\s+(\S+)$", text)
    if m:
        return Request("address", address=address(m.group(1)))
    m = re.match(r"^!(process|running|vm|locks|irql|heap|pool|peb|teb|handle|runaway|cs)\b", text)
    if m:
        return Request("report", text={"process": "processes", "running": "running", "locks": "locks",
                                       "heap": "heap", "pool": "heap"}.get(m.group(1), m.group(1)))
    m = re.match(r"^s\s+-([abdqu])\s+(\S+)\s+[lL]\??(\S+)\s+(.+)$", text)
    if m:
        return Request("search", unit=m.group(1), address=address(m.group(2)), count=number(m.group(3)),
                       text=m.group(4).strip())
    # gdb's own `p expr` prints, so only the bare WinDbg forms count as stepping.
    if re.match(r"^(g|gu|gh|gn|p|pa|pc|t|ta|tc|wt|q|qd|bl)$", text) or \
            re.match(r"^(bp|bu|bm|ba|bc|bd|be|\.restart|\.kill)(\s|$)", text):
        return Request("live_only")
    if re.match(r"^(vertarget|\|)$", text):
        return Request("report", text="target")
    return None


_UNIT = {"b": ("xb", 128), "w": ("xh", 64), "d": ("xw", 32), "c": ("xw", 32), "q": ("xg", 16),
         "p": ("xg", 16), "ps": ("a", 16), "qs": ("a", 16), "ds": ("a", 16), "a": ("s", 1), "u": ("s", 1)}


def to_gdb(req: Request) -> List[str]:
    """gdb commands for a request; [] when the backend answers it itself (reports, !address)."""
    v = req.verb
    if v == "stack":
        n = f" {req.count}" if req.count else ""
        cmd = f"bt{' full' if req.full else ''}{n}"
        return [f"thread apply {req.thread} {cmd}"] if req.thread else [cmd]
    if v == "all_stacks":
        return ["thread apply all bt"]
    if v == "threads":
        return ["info threads"]
    if v == "switch":
        return [f"thread {req.thread}"]
    if v == "regs":
        return [f"p/x ${n}" for n in req.names] or ["info registers"]
    if v == "disasm":
        if req.full:  # ub: the instructions before; gdb cannot walk back, so show the function
            return [f"disassemble {req.address}" if req.address else "disassemble"]
        return [f"x/{req.count or 10}i {req.address or '$pc'}"]
    if v == "disasm_func":
        return [f"disassemble {req.address}"]
    if v == "dump":
        fmt, default = _UNIT[req.unit]
        if fmt == "s":
            return [f"x/{'w' if req.unit == 'u' else ''}s {req.address or '$sp'}"]
        return [f"x/{req.count or default}{fmt} {req.address or '$sp'}"]
    if v == "type":
        if req.address:
            return [f"p *({req.text} *){req.address}"]
        return [f"ptype {req.text}"]
    if v == "eval":
        return [f"p/{req.unit} {req.text}" if req.unit else f"p {req.text}"]
    if v == "locals":
        return ["info args", "info locals"]
    if v == "modules":
        return [f"info sharedlibrary {req.text}".strip()]
    if v == "symbol":
        return [f"info symbol {req.address}", f"info line *{req.address}"]
    if v == "frame":
        return [f"frame {req.count}"]
    if v == "find_symbols":
        rx = "^" + re.escape(req.text).replace(r"\*", ".*").replace(r"\?", ".") + "$"
        return [f"info functions {rx}", f"info variables {rx}"]
    if v == "search":
        end = f"+{req.count}"
        if req.unit == "a":
            return [f"find {req.address}, {end}, {req.text}"]
        size = {"b": "/b", "d": "/w", "q": "/g", "u": "/h"}[req.unit]
        values = ", ".join(address(t) for t in req.text.split())
        return [f"find {size} {req.address}, {end}, {values}"]
    return []


HELP = """WinDbg commands work here too; they are read and run as this debugger's own:
  k, kn, kv [count]      stack of the current thread       ~*k        every thread's stack
  ~                      list threads                      ~Ns        switch to thread N
  .frame N               pick a frame                      dv         its locals
  r [reg]                registers                         u, ub, uf  disassembly
  db dw dd dq dps da du  memory                            dt T addr  a structure at an address
  dx expr, ?? expr       evaluate                          ? expr     evaluate as a number
  lm, ln addr            modules, nearest symbol           x mod!pat  find symbols
  !address addr          what an address is                !analyze   automatic analysis
  s -a addr Lsize "txt"  search memory
Anything else goes to the debugger as typed."""
