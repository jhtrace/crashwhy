"""Find Microsoft's debugger, and install it when it is missing.

Windows dumps are read by ``cdb.exe`` and ``kd.exe``. Microsoft lets programs
redistribute the debug engine DLLs but not the extensions that carry ``!analyze``
and the kernel commands, so mcp-windbg cannot ship a full debugger inside itself.
What it can do is install WinDbg from Microsoft, with the person's say-so, the first
time a Windows dump needs it: ``winget install Microsoft.WinDbg``, after which the
``cdbX64.exe`` and ``kdX64.exe`` aliases are on the default search paths.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Optional

DOWNLOAD_PAGE = "https://aka.ms/windbg/download"

INSTALL_HINT = ("Windows dumps need Microsoft's debugger (WinDbg). Install it once with "
                "`mcp-windbg install-debugger` (or double-click mcp-windbg.exe), or "
                "`winget install Microsoft.WinDbg`.")


def debugger_path(kernel: bool = False) -> Optional[str]:
    """The cdb.exe (or kd.exe) mcp-windbg would use, or None."""
    from .debug_session import find_executable
    if kernel:
        from .kd_session import DEFAULT_KD_PATHS
        return find_executable(DEFAULT_KD_PATHS)
    from .cdb_session import DEFAULT_CDB_PATHS
    return find_executable(DEFAULT_CDB_PATHS)


def _winget() -> Optional[str]:
    found = shutil.which("winget")
    if found:
        return found
    alias = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe")
    return alias if os.path.isfile(alias) else None


def install(ask: bool = True) -> bool:
    """Install WinDbg from Microsoft with winget. True once cdb.exe is found."""
    if os.name != "nt":
        print("Microsoft's debugger runs on Windows only. Linux dumps need gdb or drgn instead.")
        return False
    if debugger_path():
        print(f"Microsoft's debugger is installed: {debugger_path()}")
        return True
    print("Windows dumps are read by Microsoft's debugger (WinDbg), which is not installed.\n"
          "mcp-windbg can install it now from Microsoft with winget. It takes a minute or two\n"
          "and needs the internet. Installing it means accepting Microsoft's license terms for\n"
          "WinDbg, which winget shows.", flush=True)
    if ask:
        try:
            answer = input("Install WinDbg now? [Y/n] ").strip().lower()
        except EOFError:
            answer = "n"
        if answer in ("n", "no"):
            print(f"Not installed. You can install it later from {DOWNLOAD_PAGE}")
            return False
    winget = _winget()
    if not winget:
        print(f"winget is not available on this PC. Install WinDbg from {DOWNLOAD_PAGE}, "
              "then open the dump again.", flush=True)
        try:
            os.startfile(DOWNLOAD_PAGE)  # type: ignore[attr-defined]
        except Exception:
            pass
        return False
    print("Installing WinDbg ...", flush=True)
    code = subprocess.call([winget, "install", "--id", "Microsoft.WinDbg", "--exact",
                            "--source", "winget", "--accept-package-agreements",
                            "--accept-source-agreements", "--disable-interactivity"])
    path = debugger_path()
    if path:
        print(f"WinDbg is installed: {path}", flush=True)
        return True
    print(f"winget finished with code {code}, but cdb.exe was not found. Install WinDbg from "
          f"{DOWNLOAD_PAGE}, then open the dump again.", flush=True)
    return False


def main(argv=None) -> int:
    """`mcp-windbg install-debugger [--yes]`."""
    argv = list(sys.argv[2:] if argv is None else argv)
    return 0 if install(ask="--yes" not in argv and "-y" not in argv) else 1
