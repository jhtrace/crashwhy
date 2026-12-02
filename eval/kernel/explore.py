"""Run a set of kd commands on each kernel case and save what they print, to design the kernel triage.

    python eval/kernel/explore.py <cases dir> <out dir>
"""
import json
import re
import sys
import traceback
from pathlib import Path

from mcp_windbg.kd_session import KDSession

MS = r"srv*C:\symcache*https://msdl.microsoft.com/download/symbols"
COMMON = [".bugcheck", "!analyze -v", "lm", "lmv m fabnet", "lmv m contosoflt", "lmv m nt", "kv", "!irql",
          ".exepath", "!chkimg -d -v fabnet", "!chkimg -d -v contosoflt", "x fabnet!g_*"]


def hexes(text):
    return re.findall(r"\b(?:[0-9a-f]{8}`[0-9a-f]{8})\b", text, re.IGNORECASE)


def main():
    cases, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for case in sorted(p for p in cases.iterdir() if p.is_dir()):
        print(f"== {case.name}", flush=True)
        calls = []
        session = None

        def run(command):
            try:
                lines = session.send_command(command, timeout=600)
            except Exception as e:  # keep going: the point is to see what works
                lines = [f"EXPLORE ERROR: {e!r}"]
            calls.append({"command": command, "output": lines})
            return "\n".join(lines)

        try:
            session = KDSession(dump_path=str(case / f"{case.name}.dmp"), symbols_path=f"{case};{MS}", timeout=900)
            texts = {c: run(c) for c in COMMON}
            analyze = texts["!analyze -v"]
            trap = re.search(r"TRAP_FRAME:\s+([0-9a-f`]+)", analyze)
            if trap:
                regs = run(f".trap {trap.group(1)}")
                run("kn")
                run(".trap")
                for value in dict.fromkeys(hexes(regs)):
                    if value.lower().startswith("ffff") and not value.lower().startswith("fffff8"):
                        run(f"!pool {value} 2")
            # Every frame's registers, and the code before each return address.
            stack = run("kn 20")
            for n in range(0, 12):
                run(f".frame /r {n:x}")
            for m in re.finditer(r"\b((?:fabnet|contosoflt)!\w+\+0x[0-9a-f]+)", stack):
                run(f"ub {m.group(1)} L8")
                run(f"uf {m.group(1).split('+')[0]}")
            # Our driver's globals that hold pointers, and pool around them.
            for name in ("g_meta", "g_frames"):
                dump = run(f"dq fabnet!{name} L8")
                for value in hexes(dump)[1:5]:
                    if value != "00000000`00000000":
                        run(f"!pool {value} 2")
                        run(f"db {value}-0x60 L0xc0")
            ring = run("dq fabnet!g_ring L1")
            for value in hexes(ring)[1:2]:
                run(f"!pte {value}")
                run(f"!address {value}")
            for f in ("ResetRing", "MapRing", "DrainQueue", "LogEvent", "ComputeFee", "RateFor", "BuildFrame",
                      "TrimCache", "UpdateRoutes", "PublishStats"):
                run(f"uf fabnet!{f}")
            run('s -a fabnet L?0x8000 "FABNET"')
            locks = run("!locks")
            for thread in dict.fromkeys(re.findall(r"\b([0-9a-f]{16})(?:-01)?", locks)):
                if thread.startswith("ffff"):
                    run(f"!thread {thread}")
            run("!running -it")
            run("!stacks 2 fabnet")
            run("!ready")
            run("!vm 1")
            run("!poolused 2")
        except Exception:
            calls.append({"command": "EXPLORE FAILED", "output": traceback.format_exc().splitlines()})
        finally:
            (out / f"{case.name}.explore.json").write_text(json.dumps(calls, indent=1), encoding="utf-8")
            if session is not None:
                try:
                    session.shutdown()
                except Exception:
                    pass


if __name__ == "__main__":
    main()
