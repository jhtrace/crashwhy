"""Crash map: the triage drawn as one offline HTML page.

Every thread group becomes a tower of its stack frames (outermost at the
bottom, the frame it is stopped in at the top). The variables, locks and
buffers the triage followed become objects above the towers, and lines join
each frame to the objects it reads, writes, holds or waits for. A story walks
through the evidence one step at a time.

Each step and each line says where it comes from, because a dump is a single
moment and only part of the story is read from it:

- ``dump``: read from the dump itself (a stack, a lock owner, an exception).
- ``code``: read from the program's machine code (this function stores 0 to
  that variable). True of the program, but says nothing about timing.
- ``inferred``: the triage's reasoning that joins the two (a likely order of
  events). This is the part to check against the source.
- ``ai``: steps the AI added from its own analysis, also to be checked.

:func:`build_model` turns a :class:`thread_triage.Triage` into plain data and
:func:`render_html` fills the page template with it.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import thread_triage as tt

#: Frames kept per tower. Deeper stacks keep the innermost frames, the outermost
#: one and a fold in between.
MAX_TOWER_FRAMES = 16

#: A run of this many system frames or more is folded into one box.
FOLD_RUN = 4

#: Lines of source shown on each side of a referenced line.
SOURCE_CONTEXT = 6

#: Background towers (ordinary waits, idle pools) drawn behind the main row.
MAX_BACKGROUND_TOWERS = 10

#: Source files read when embedding snippets are skipped above this size.
MAX_SOURCE_BYTES = 2_000_000

TEMPLATE = Path(__file__).parent / "crash_map.html"

_SOURCE_RE = re.compile(r"^(?P<path>.+?):(?P<line>\d+)$")


def _short(name: str) -> str:
    """module!function -> function; module+0x1234 stays as it is."""
    return name.split("!", 1)[1] if "!" in name else name


def _strip_offset(name: str) -> str:
    return re.sub(r"\+0x[0-9a-f]+$", "", name.strip(), flags=re.IGNORECASE)


def _ranges(indexes: Iterable[int]) -> str:
    return tt._ranges(indexes)


def _thread_word(indexes: Sequence[int]) -> str:
    if len(indexes) == 1:
        return f"thread {indexes[0]}"
    return f"threads {_ranges(indexes)}"


# --- Model -----------------------------------------------------------------------


class _Builder:
    def __init__(self, triage: tt.Triage, source_dirs: Sequence[str] = ()):
        self.t = triage
        self.user = {name.lower() for name in triage.user_modules}
        self.source_dirs = [Path(d) for d in source_dirs if d]
        self.towers: List[Dict[str, Any]] = []
        self.tower_of: Dict[int, Dict[str, Any]] = {}     # thread index -> tower
        self.objects: Dict[str, Dict[str, Any]] = {}
        self.links: List[Dict[str, Any]] = []
        self.steps: List[Dict[str, Any]] = []
        self.sources: Dict[str, Dict[str, Any]] = {}
        self.tid_index: Dict[str, int] = {}

    # Towers ---------------------------------------------------------------------

    def is_user(self, frame: str) -> bool:
        return tt._module(frame) in self.user

    def referenced_threads(self) -> set:
        refs = self.t.refs
        seen = set()
        if refs is not None:
            for report in refs.reports:
                seen.update(report.target.waiters)
                seen.update(report.holders)
                for toucher in report.touchers:
                    seen.update(toucher.threads)
                    for _, threads in toucher.callers:
                        seen.update(threads)
            for waiter, edges in refs.edges.items():
                seen.add(waiter)
                for _, _, releasers in edges:
                    seen.update(releasers)
            for cycle in refs.cycles:
                seen.update(cycle)
            for pool in refs.pools:
                seen.update(pool.threads)
        for cycle in self.t.deadlocks:
            seen.update(cycle)
        seen.update(self.t.waits_for)
        return seen

    def add_towers(self) -> None:
        t = self.t
        for group in t.groups:
            for thread in group.threads:
                self.tid_index[thread.tid.lower()] = thread.index
        referenced = self.referenced_threads()
        event_index = t.event_thread.index if t.event_thread else None
        background = 0
        for group in t.groups:
            indexes = [th.index for th in group.threads]
            is_event = event_index in indexes and group.score == 100
            important = (
                is_event or group.notes or group.score >= tt.MIN_DETAILED_SCORE
                or any(i in referenced for i in indexes)
            )
            if not important:
                if background >= MAX_BACKGROUND_TOWERS:
                    continue
                background += 1
            frames, detail, variables = group.frames, group.detail, group.variables
            if is_event and t.exception_frames:
                frames, detail, variables = t.exception_frames, t.exception_detail, t.exception_variables
            tower = {
                "id": f"t{len(self.towers)}",
                "threads": indexes,
                "title": _thread_word(indexes),
                "label": group.label,
                "state": group.state,
                "score": group.score,
                "event": is_event,
                "row": 0 if important else 1,
                "notes": list(group.notes),
                "frames": self._frames(frames, detail, variables),
            }
            cpu = [th.user_ms for th in group.threads if th.user_ms]
            if cpu:
                tower["cpu_ms"] = round(max(cpu))
            self.towers.append(tower)
            for i in indexes:
                self.tower_of[i] = tower
        # The crashing tower first, then by how suspicious, so the eye starts there.
        self.towers.sort(key=lambda tw: (tw["row"], not tw["event"], -tw["score"]))
        for n, tower in enumerate(self.towers):
            tower["id"] = f"t{n}"
            for frame in tower["frames"]:
                frame["id"] = f"t{n}f{frame['pos']}"

    def _frames(self, frames: Sequence[str], detail: Sequence[tt.Frame],
                variables: Dict[int, List[str]]) -> List[Dict[str, Any]]:
        by_pos = list(detail) if len(detail) == len(frames) else []
        out: List[Dict[str, Any]] = []
        i = 0
        while i < len(frames):
            name = frames[i]
            info = by_pos[i] if by_pos else None
            run = 1
            while i + run < len(frames) and frames[i + run] == name:
                run += 1
            user = self.is_user(name)
            if not user:
                # Fold a long run of system frames into its first frame plus a count.
                j = i
                while j < len(frames) and not self.is_user(frames[j]):
                    j += 1
                if j - i >= FOLD_RUN:
                    out.append(self._frame(i, name, info, variables, user=False))
                    out.append({"pos": i + 1, "name": f"{j - i - 1} system frames",
                                "short": f"{j - i - 1} system frames", "user": False,
                                "fold": [_short(f) for f in frames[i + 1:j]]})
                    i = j
                    continue
            entry = self._frame(i, name, info, variables, user)
            if run >= 3:
                entry["repeat"] = run
                i += run
            else:
                i += 1
            out.append(entry)
        if len(out) > MAX_TOWER_FRAMES:
            keep = MAX_TOWER_FRAMES - 2
            cut = out[keep:-1]
            fold = {"pos": cut[0]["pos"], "name": f"{len(cut)} more frames",
                    "short": f"{len(cut)} more frames", "user": False,
                    "fold": [f["short"] for f in cut]}
            out = out[:keep] + [fold] + out[-1:]
        return out

    def _frame(self, pos: int, name: str, info: Optional[tt.Frame],
               variables: Dict[int, List[str]], user: bool) -> Dict[str, Any]:
        entry: Dict[str, Any] = {"pos": pos, "name": name, "short": _short(name), "user": user,
                                 "module": name.split("!", 1)[0] if "!" in name else None}
        if info is not None and info.source:
            entry["source"] = info.source
            # Below the innermost frame, a stack line is a return point: the
            # call itself is usually on the line before.
            entry["ret"] = pos > 0
            self.want_source(info.source)
        if info is not None and variables and variables.get(info.number):
            entry["vars"] = variables[info.number][: tt.MAX_VARIABLES_PER_FRAME]
        return entry

    def find_frame(self, thread: int, function: str) -> Optional[Dict[str, Any]]:
        tower = self.tower_of.get(thread)
        if tower is None:
            return None
        want = _strip_offset(function).lower()
        for frame in tower["frames"]:
            if _strip_offset(frame["name"]).lower() == want:
                return frame
        return None

    def top_user_frame(self, tower: Dict[str, Any]) -> Dict[str, Any]:
        for frame in tower["frames"]:
            if frame.get("user"):
                return frame
        return tower["frames"][0] if tower["frames"] else {"id": tower["id"]}

    # Objects and links --------------------------------------------------------

    def obj(self, label: str, kind: str, **extra) -> Dict[str, Any]:
        key = label.lower()
        if key not in self.objects:
            self.objects[key] = {"id": f"o{len(self.objects)}", "label": label, "short": _short(label),
                                 "kind": kind, "facts": [], "touchers": []}
        found = self.objects[key]
        for k, v in extra.items():
            if v is not None:
                found[k] = v
        return found

    def link(self, frm: str, to: str, kind: str, text: str, evidence: str) -> str:
        for existing in self.links:
            if existing["from"] == frm and existing["to"] == to and existing["kind"] == kind:
                return existing["id"]
        link_id = f"l{len(self.links)}"
        self.links.append({"id": link_id, "from": frm, "to": to, "kind": kind,
                           "text": text, "evidence": evidence})
        return link_id

    def step(self, evidence: str, text: str, frames=(), objects=(), links=(), towers=(),
             source: Optional[str] = None, title: Optional[str] = None) -> None:
        if source:
            self.want_source(source)
        text = text[:1].upper() + text[1:] if text else text
        text = _ADDR_TICK_RE.sub(r"\1\2", text) if text else text
        self.steps.append({
            "evidence": evidence, "title": title, "text": text,
            "frames": list(dict.fromkeys(f for f in frames if f)), "objects": list(dict.fromkeys(objects)),
            "links": list(dict.fromkeys(links)), "towers": list(dict.fromkeys(towers)), "source": source,
        })

    # Sources ------------------------------------------------------------------

    def want_source(self, ref: str) -> None:
        m = _SOURCE_RE.match(ref.strip())
        if not m:
            return
        path, line = m.group("path"), int(m.group("line"))
        entry = self.sources.setdefault(path, {"lines": set()})
        entry["lines"].add(line)

    def resolve(self, path: str) -> Optional[Path]:
        candidates = [Path(path)]
        base = re.split(r"[\\/]", path)[-1]
        for directory in self.source_dirs:
            candidates.append(directory / base)
            parts = re.split(r"[\\/]", path)
            for k in range(1, len(parts)):
                candidates.append(directory.joinpath(*parts[k:]))
        for candidate in candidates:
            try:
                if candidate.is_file() and candidate.stat().st_size <= MAX_SOURCE_BYTES:
                    return candidate
            except OSError:
                continue
        return None

    def embed_sources(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for path, entry in self.sources.items():
            found = self.resolve(path)
            if found is None:
                continue
            try:
                text = found.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            keep: Dict[int, str] = {}
            for line in entry["lines"]:
                for n in range(max(1, line - SOURCE_CONTEXT), min(len(text), line + SOURCE_CONTEXT) + 1):
                    keep[n] = text[n - 1]
            out[path] = {str(n): keep[n] for n in sorted(keep)}
        return out

    # Story ----------------------------------------------------------------------

    def event_step(self) -> None:
        t = self.t
        if t.event_thread is None:
            return
        tower = self.tower_of.get(t.event_thread.index)
        if tower is None or not tower["event"]:
            return
        top = self.top_user_frame(tower)
        where = f" in {top['short']}" if top.get("user") else ""
        code = f" ({t.event_code})" if t.event_code else ""
        text = f"Thread {t.event_thread.index}: {t.event_description or 'the last event'}{code}{where}."
        if t.event_facts:
            text += " " + " ".join(t.event_facts[:2])
        tower["crash"] = top.get("id")
        self.step("dump", text, frames=[top.get("id")], towers=[tower["id"]],
                  source=top.get("source"), title="What the dump shows")

    def hang_step(self) -> None:
        t = self.t
        if t.event_thread is not None and any(tw["event"] for tw in self.towers):
            return
        busy = [tw for tw in self.towers if tw["row"] == 0]
        self.step("dump", f"No crash: the dump was taken while the program was stuck. "
                          f"{t.thread_count} threads; {len(busy)} groups are worth a look.",
                  towers=[tw["id"] for tw in busy], title="What the dump shows")

    def report_steps(self) -> None:
        refs = self.t.refs
        if refs is None:
            return
        for report in refs.reports:
            target = report.target
            if target.label.lower() in self.deadlock_objects:
                continue
            o = self.obj(target.label, target.kind, why=target.why, capacity=target.capacity)
            o["facts"].extend(report.facts)
            waiter_links, waiter_frames = [], []
            for waiter in target.waiters:
                tower = self.tower_of.get(waiter)
                if tower is None:
                    continue
                frame = self.top_user_frame(tower)
                crashed = self.t.event_thread is not None and waiter == self.t.event_thread.index
                kind = "crashed on" if crashed else ("waits for" if "lock" in target.kind or "section" in target.kind
                                                     or "handle" in target.kind else "uses")
                waiter_links.append(self.link(frame["id"], o["id"], kind,
                                              f"thread {waiter} {kind} {o['short']}", "dump"))
                waiter_frames.append(frame["id"])
            if target.waiters:
                waits = [w for w in target.waiters if w in self.tower_of]
                self.step("dump" if waiter_links else "code",
                          f"{_thread_word(waits) if waits else 'threads'}: {target.why} is `{target.label}` "
                          f"({target.kind}" + (f", {target.capacity} bytes" if target.capacity else "") + ").",
                          frames=waiter_frames, objects=[o["id"]], links=waiter_links)
            else:
                self.step("code", f"`{target.label}` ({target.kind}"
                          + (f", {target.capacity} bytes" if target.capacity else "") + f"): {target.why}.",
                          objects=[o["id"]])
            # The functions that touch it, the ones a thread is in now first.
            ranked = sorted(report.touchers, key=lambda tch: (
                not any("0" in a or "write" in a or "acquire" in a or "enter" in a or "call" in a
                        for a in tch.actions),
                not (tch.threads or any(th for _, th in tch.callers))))
            report_links = list(waiter_links)
            report_frames = list(waiter_frames)
            strong = [tch for tch in ranked if any(a != "read" and a != "write" for a in tch.actions)]
            plain = [tch for tch in ranked if tch not in strong and "write" in tch.actions]
            chosen = strong[:3] or plain[:1]
            beats: Dict[str, Any] = {"object": o, "report": report, "writers": []}
            for toucher in chosen:
                o["touchers"].append({"function": toucher.function, "actions": toucher.actions,
                                      "sources": toucher.sources, "threads": toucher.threads})
                for src in toucher.sources.values():
                    self.want_source(src)
                actions = ", ".join(toucher.actions)
                main_source = next(iter(toucher.sources.values()), None)
                for preferred in ("write 0", "call strcpy", "write", "acquire", "enter"):
                    if preferred in toucher.sources:
                        main_source = toucher.sources[preferred]
                        break
                inside, frames, links = [], [], []
                for thread in toucher.threads:
                    frame = self.find_frame(thread, toucher.function)
                    if frame is None or thread in target.waiters:
                        continue
                    inside.append(thread)
                    frames.append(frame["id"])
                    links.append(self.link(frame["id"], o["id"], actions,
                                           f"{_short(toucher.function)}: {actions}", "code"))
                via = []
                for caller, threads in toucher.callers:
                    for thread in threads:
                        frame = self.find_frame(thread, caller)
                        if frame is None or thread in inside:
                            continue
                        via.append((caller, thread))
                        frames.append(frame["id"])
                        links.append(self.link(frame["id"], o["id"], f"calls {_short(toucher.function)}",
                                               f"{_short(caller)} calls {_short(toucher.function)}: {actions}",
                                               "code"))
                if not (inside or via):
                    continue
                text = f"In the code, {_short(toucher.function)} does `{actions}` on {o['short']}"
                text += f" ({main_source})." if main_source else "."
                if inside:
                    text += f" Right now {_thread_word(inside)} {'is' if len(inside) == 1 else 'are'} inside it."
                for caller, thread in via[:2]:
                    text += f" Thread {thread} is in {_short(caller)}, which calls it."
                self.step("code", text, frames=frames, objects=[o["id"]], links=links, source=main_source)
                report_links += links
                report_frames += frames
                beats["writers"].append((toucher, inside, via, frames, links))
            self.sequence(beats, waiter_frames, waiter_links)
            if report.summary:
                self.step("inferred", report.summary, frames=report_frames, objects=[o["id"]],
                          links=report_links, title="Most likely cause")
                self.used_findings.add(report.summary)

    # Likely order of events --------------------------------------------------------

    def beat(self, n: int, total: int, text: str, **kw) -> None:
        self.step("inferred", text, title=f"Likely order, {n} of {total}", **kw)

    def sequence(self, beats: Dict[str, Any], crash_frames: List[str], crash_links: List[str]) -> None:
        """Play the report back as a short sequence when it fits a known shape.

        The dump holds only the last moment; these beats are the order the
        triage infers from it and from the code, and the page marks them so.
        """
        o, report = beats["object"], beats["report"]
        target = report.target
        event = self.t.event_thread.index if self.t.event_thread is not None else None
        crash_tower = self.tower_of.get(event) if event is not None else None
        crash_frame = self.top_user_frame(crash_tower) if crash_tower and crash_tower["event"] else None
        for toucher, inside, via, frames, links in beats["writers"]:
            src = toucher.sources
            if "write 0" in toucher.actions and crash_frame and event in target.waiters and inside:
                reader_src = next((s for f, s in ((t.function, t.sources.get("read")) for t in report.touchers)
                                   if s and _strip_offset(f).lower() == _strip_offset(crash_frame["name"]).lower()),
                                  None)
                self.beat(1, 3, f"Thread {inside[0]} runs {_short(toucher.function)} and stores null to "
                          f"{o['short']}" + (f" ({src['write 0']})" if src.get("write 0") else "") + ".",
                          frames=frames[:1], objects=[o["id"]], links=links[:1], source=src.get("write 0"))
                # The faulting frame's line is exact; the code search's line for
                # the read can be the function's first line.
                read_at = crash_frame.get("source") or reader_src
                self.beat(2, 3, f"Before thread {inside[0]} stores the new value, thread {event} reads "
                          f"{o['short']} in {crash_frame['short']}" + (f" ({read_at})" if read_at else "")
                          + " and gets the null.",
                          frames=[crash_frame["id"]], objects=[o["id"]], links=crash_links[:1], source=read_at)
                self.beat(3, 3, f"Thread {event} uses the null: it reads a field through it and crashes"
                          + (f" ({crash_frame['source']})" if crash_frame.get("source") else "") + ".",
                          frames=[crash_frame["id"]], source=crash_frame.get("source"))
                return
            copy = next((a for a in toucher.actions if a.startswith("call ")), None)
            if target.kind == "buffer" and copy and (inside or via):
                api = copy.split(" ", 1)[1]
                who = inside[0] if inside else via[0][1]
                size = f"a {target.capacity}-byte block" if target.capacity else "a heap block"
                runner = (f"Thread {who} runs {_short(toucher.function)}" if inside else
                          f"Thread {who}, in {_short(via[0][0])}, calls {_short(toucher.function)}")
                self.beat(1, 3, f"{runner}, which copies into {o['short']} "
                          f"({size}) with {api}" + (f" ({src[copy]})" if src.get(copy) else "") + ".",
                          frames=frames[:1], objects=[o["id"]], links=links[:1], source=src.get(copy))
                self.beat(2, 3, f"The copy is longer than the block, so it runs past the end and writes over "
                          f"the heap's header of the next block.", objects=[o["id"]])
                if crash_frame:
                    self.beat(3, 3, f"Later, thread {event} calls into the heap from {crash_frame['short']}; the "
                              "heap checks that header, finds it damaged and stops the program.",
                              frames=[crash_frame["id"]], source=crash_frame.get("source"))
                return

    def deadlock_sequence(self, cycle: List[int]) -> None:
        t = self.t
        held: Dict[int, Tuple[Dict[str, Any], Optional[str], Optional[Dict[str, Any]]]] = {}
        for index in cycle:
            for section in t.waits_for.values():
                owner = self.tid_index.get((section.owner_tid or "").lower())
                if owner == index:
                    o = self.obj(section.name, "critical section")
                    tower = self.tower_of.get(index)
                    frame = self.top_user_frame(tower) if tower else None
                    src = None
                    if t.refs is not None and frame is not None:
                        for report in t.refs.reports:
                            if report.target.label.lower() != section.name.lower():
                                continue
                            for toucher in report.touchers:
                                if _strip_offset(toucher.function).lower() == _strip_offset(frame["name"]).lower():
                                    src = toucher.sources.get("enter") or toucher.sources.get("acquire")
                    held[index] = (o, src, frame)
        if len(held) != len(cycle):
            return
        total = len(cycle) * 2
        n = 0
        for index in cycle:
            o, src, frame = held[index]
            n += 1
            self.beat(n, total, f"Thread {index} enters {o['short']} in {frame['short'] if frame else '?'}"
                      + (f" ({src})" if src else "") + ".",
                      frames=[frame["id"]] if frame else [], objects=[o["id"]],
                      links=[lk["id"] for lk in self.links if frame and lk["from"] == frame["id"]
                             and lk["to"] == o["id"] and lk["kind"] == "holds"], source=src)
        for k, index in enumerate(cycle):
            section = t.waits_for[index]
            o = self.obj(section.name, "critical section")
            frame = self.top_user_frame(self.tower_of[index])
            other = cycle[(k + 1) % len(cycle)]
            n += 1
            self.beat(n, total, f"Thread {index} then asks for {o['short']}"
                      + (f" ({frame['source']})" if frame.get("source") else "")
                      + f", but thread {other} holds it, so thread {index} waits.",
                      frames=[frame["id"]], objects=[o["id"]],
                      links=[lk["id"] for lk in self.links if lk["from"] == frame["id"]
                             and lk["to"] == o["id"] and lk["kind"] == "waits for"],
                      source=frame.get("source"))

    def deadlock_steps(self) -> None:
        t = self.t
        for cycle in t.deadlocks:
            frames, links, objects = [], [], []
            for index in cycle:
                section = t.waits_for.get(index)
                tower = self.tower_of.get(index)
                if section is None or tower is None:
                    continue
                o = self.obj(section.name, "critical section", address=section.address)
                self.deadlock_objects.add(section.name.lower())
                frame = self.top_user_frame(tower)
                links.append(self.link(frame["id"], o["id"], "waits for",
                                       f"thread {index} waits for {o['short']}", "dump"))
                owner = self.tid_index.get((section.owner_tid or "").lower())
                if owner is not None and owner in self.tower_of:
                    owner_frame = self.top_user_frame(self.tower_of[owner])
                    links.append(self.link(owner_frame["id"], o["id"], "holds",
                                           f"thread {owner} holds {o['short']}", "dump"))
                    frames.append(owner_frame["id"])
                frames.append(frame["id"])
                objects.append(o["id"])
                self.step("dump", f"Thread {index} waits for {o['short']}"
                          + (f", which thread {owner} holds." if owner is not None else "."),
                          frames=[frame["id"]], objects=[o["id"]], links=links[-2:],
                          source=frame.get("source"))
            self.deadlock_sequence(cycle)
            finding = next((f for f in t.findings if f.startswith("A deadlock")
                            and all(f"thread {i}" in f for i in cycle)), None)
            if finding:
                self.used_findings.add(finding)
            self.step("inferred", finding or "Each thread waits for a lock the next one holds, in a circle "
                      f"({' -> '.join(str(i) for i in cycle + cycle[:1])}), so none can move.",
                      frames=frames, objects=objects, links=links, title="Why it is stuck")

    def edge_steps(self) -> None:
        refs = self.t.refs
        if refs is None or not refs.cycles:
            return
        for cycle in refs.cycles:
            if any(set(cycle) <= set(d) for d in self.t.deadlocks):
                continue
            frames, links, objects = [], [], []
            for waiter in cycle:
                tower = self.tower_of.get(waiter)
                if tower is None:
                    continue
                frame = self.top_user_frame(tower)
                for label, kind, releasers in refs.edges.get(waiter, []):
                    o = self.obj(label, kind)
                    links.append(self.link(frame["id"], o["id"], "waits for",
                                           f"thread {waiter} waits for {o['short']}", "dump"))
                    for releaser in releasers:
                        if releaser in self.tower_of:
                            rf = self.top_user_frame(self.tower_of[releaser])
                            links.append(self.link(rf["id"], o["id"], "can release",
                                                   f"thread {releaser} can release {o['short']}", "code"))
                    objects.append(o["id"])
                    self.step("code", f"Thread {waiter} waits for {kind} {o['short']}; from the code, "
                              f"{_thread_word(releasers)} can release it.",
                              frames=[frame["id"]], objects=[o["id"]], links=links[-1 - len(releasers):])
                frames.append(frame["id"])
            finding = next((f for f in self.t.findings if f.startswith("A deadlock")
                            and all(f"thread {i}" in f for i in cycle)), None)
            if finding:
                self.used_findings.add(finding)
            self.step("inferred", finding or "These waits form a circle "
                      f"({' -> '.join(str(i) for i in cycle + cycle[:1])}): each thread waits for "
                      "something only the next one can release.",
                      frames=frames, objects=objects, links=links, title="Why it is stuck")

    def extra_steps(self) -> None:
        refs = self.t.refs
        if refs is not None:
            for pool in refs.pools:
                towers = sorted({self.tower_of[i]["id"] for i in pool.threads if i in self.tower_of})
                self.step("code", f"Every worker of a thread pool ({_thread_word(pool.threads)}) is blocked "
                          f"inside a task at {_short(pool.wait_site)}, so no worker is left to run "
                          "the work they wait for.", towers=towers)
            for note in refs.notes:
                self.step("code", note)

    def mentioned(self, text: str) -> Tuple[List[str], List[str], List[str]]:
        """Frames, objects and the links between them that a sentence names."""
        frames, objects = [], []
        lowered = text.lower()
        for o in self.objects.values():
            if o["label"].lower() in lowered:
                objects.append(o["id"])
        for tower in self.towers:
            if tower["row"] != 0:
                continue
            named = any(re.search(rf"\bthreads? {i}\b", lowered) for i in tower["threads"])
            for frame in tower["frames"]:
                if frame.get("fold"):
                    continue
                if (frame.get("source") and frame["source"].lower() in lowered) or \
                        (named and frame.get("user") and _strip_offset(frame["name"]).lower() in lowered) or \
                        (named and frame["name"].lower() in lowered):
                    frames.append(frame["id"])
        links = [lk["id"] for lk in self.links if lk["from"] in frames and lk["to"] in objects]
        return frames, objects, links

    def finding_steps(self) -> None:
        for finding in self.t.findings:
            if finding in self.used_findings:
                continue
            frames, objects, links = self.mentioned(finding)
            self.step("inferred", finding, frames=frames, objects=objects, links=links,
                      title="Most likely cause")
        if not self.t.findings and not any(s["evidence"] == "inferred" for s in self.steps):
            worth = [tw for tw in self.towers if tw["row"] == 0 and not tw["event"]]
            if worth:
                tw = worth[0]
                self.step("inferred", f"No single cause stands out. The most suspicious group is "
                          f"{tw['title']}: {tw['label']}.", towers=[tw["id"]],
                          frames=[self.top_user_frame(tw).get("id")], title="Where to look")

    def ai_steps(self, story: Sequence[Dict[str, Any]]) -> None:
        for item in story or []:
            text = str(item.get("text", "")).strip()
            if not text:
                continue
            frames, towers, objects = [], [], []
            functions = [str(f) for f in item.get("functions", []) or []]
            for thread in item.get("threads", []) or []:
                try:
                    thread = int(thread)
                except (TypeError, ValueError):
                    continue
                tower = self.tower_of.get(thread)
                if tower is None:
                    continue
                towers.append(tower["id"])
                matched = [self.find_frame(thread, f) for f in functions]
                matched = [m for m in matched if m]
                if not matched:
                    # A function given without its module still matches.
                    for frame in tower["frames"]:
                        if any(frame["short"].lower() == _short(f).lower() for f in functions):
                            matched.append(frame)
                frames += [m["id"] for m in matched] or [self.top_user_frame(tower).get("id")]
            for label in item.get("objects", []) or []:
                for key, o in self.objects.items():
                    if key == str(label).lower() or o["short"].lower() == str(label).lower():
                        objects.append(o["id"])
            links = [lk["id"] for lk in self.links if lk["from"] in frames and lk["to"] in objects]
            self.step("ai", text, frames=frames, objects=objects, links=links,
                      towers=sorted(set(towers)), source=item.get("source"),
                      title=item.get("title"))

    def build(self, story: Sequence[Dict[str, Any]] = (), title: Optional[str] = None) -> Dict[str, Any]:
        self.used_findings: set = set()
        self.deadlock_objects: set = set()
        self.add_towers()
        if self.t.headline:
            self.step("dump", self.t.headline, title="Read this first")
        self.event_step()
        self.hang_step()
        if self.t.refs is not None:
            for fact in self.t.refs.heap_facts:
                self.step("dump", fact, title="What the heap says")
        self.deadlock_steps()
        self.report_steps()
        self.edge_steps()
        self.extra_steps()
        self.finding_steps()
        self.ai_steps(story)
        for step in self.steps:
            # The towers each step lights, from its frames.
            for fid in step["frames"]:
                tower_id = fid.split("f", 1)[0]
                if tower_id not in step["towers"]:
                    step["towers"].append(tower_id)
        objects = list(self.objects.values())
        for o in objects:
            o["facts"] = list(dict.fromkeys(o["facts"]))
        t = self.t
        heading = title or (f"{t.event_description} on thread {t.event_thread.index}"
                            if t.event_thread is not None and t.event_description else "Hang (no crash)")
        return {
            "title": heading,
            "thread_count": t.thread_count,
            "group_count": len(t.groups),
            "user_modules": t.user_modules,
            "third_party": t.third_party,
            "findings": t.findings,
            "warnings": t.warnings,
            "towers": self.towers,
            "objects": objects,
            "links": self.links,
            "steps": self.steps,
            "sources": self.embed_sources(),
            "system": _system(self.towers, self.steps, "windows-user", self.process(),
                              [{"name": m, "kind": "yours"} for m in t.user_modules]
                              + [{"name": m, "kind": "vendor"} for m in t.third_party], t.findings),
            "memory": self.memory(),
        }

    def process(self) -> Optional[Dict[str, Any]]:
        for text in self.t.module_details.values():
            m = re.search(r"([^\\/\s]+\.exe)\s*$", text, re.I)
            if m:
                return {"name": m.group(1), "pid": None}
        return None

    def memory(self) -> Optional[Dict[str, Any]]:
        """What to draw as memory: the heap block a write ran past, or the null page a read hit."""
        facts = " ".join(self.t.event_facts)
        damaged = re.search(r"damaged block: (?:0x)?([0-9a-fA-F`]{6,})", facts)
        before = re.search(r"block before it starts at (?:0x)?([0-9a-fA-F`]{6,})", facts)
        crash_tower = next((tw for tw in self.towers if tw["event"]), None)
        crash = self.top_user_frame(crash_tower) if crash_tower else None
        if damaged and before:
            hi, lo = (int(x.group(1).replace("`", ""), 16) for x in (damaged, before))
            header = 2 * 8
            buffers = [r.target for r in (self.t.refs.reports if self.t.refs else []) if r.target.kind == "buffer"]
            cap = next((b.capacity for b in buffers if b.capacity), None) or hi - lo - header
            text = re.search(r'Text found across the damaged header: "([^"]+)"', facts)
            copy = None
            for r in self.t.refs.reports if self.t.refs else []:
                for tc in r.touchers:
                    call = next((a for a in tc.actions if a.startswith("call ")), None)
                    if r.target.kind == "buffer" and call:
                        copy = f"{call.split(' ', 1)[1]} in {_short(tc.function)}"
            return {
                "kind": "overrun", "base": f"0x{lo + header:x}",
                "block": {"offset": 0, "size": cap,
                          "label": (buffers[0].label.split("!")[-1] + "'s block") if buffers else "the block before"},
                "header": {"offset": cap, "size": header, "address": f"0x{hi:x}", "label": "next block's header",
                           "damaged": True},
                "next": {"offset": cap + header, "size": 32, "label": "next block"},
                "write": {"offset": 0, "size": cap + header, "text": text.group(1) if text else None,
                          "evidence": "inferred", "at_least": True,
                          "label": f"the copy ({copy})" if copy else "a write past the end"},
            }
        null = re.search(r"tried to (read|write|execute) address (?:0x)?([0-9a-fA-F`]+)", facts)
        if null:
            addr = int(null.group(2).replace("`", ""), 16)
            if addr < 0x10000:
                pointer = next((r.target.label for r in (self.t.refs.reports if self.t.refs else [])
                                if r.target.kind == "pointer"), None)
                return {"kind": "null", "base": "0x0", "address": f"0x{addr:x}",
                        "pointer": _short(pointer) if pointer else None,
                        "function": crash["short"] if crash else None, "access": null.group(1)}
        return None


def _system(towers: List[Dict[str, Any]], steps: List[Dict[str, Any]], platform: str,
            process: Optional[Dict[str, Any]], modules: Sequence[Dict[str, Any]],
            findings: Sequence[str]) -> Dict[str, Any]:
    """The whole-system strip at the top of the page: kernel and process side, the modules on
    them, the threads, and where the problem sits."""
    kernel_dump = platform.endswith("kernel")
    known = {m["name"].lower(): dict(m) for m in modules}
    used: Dict[str, Dict[str, Any]] = {}
    for tw in towers:
        for f in tw["frames"]:
            name = f.get("module")
            if not name:
                continue
            entry = used.setdefault(name.lower(), {"name": name, "towers": [], "user": False})
            entry["user"] = entry["user"] or bool(f.get("user"))
            if tw["id"] not in entry["towers"]:
                entry["towers"].append(tw["id"])
    out: Dict[str, Dict[str, Any]] = {}
    for key, m in list(known.items()) + [(k, v) for k, v in used.items() if k not in known]:
        u = used.get(key, {})
        kind = m.get("kind") or ("yours" if u.get("user") else "system")
        side = m.get("side") or ("kernel" if kernel_dump else "user")
        out[key] = {"name": m["name"], "kind": kind, "side": side, "towers": u.get("towers", []),
                    "hot": False, "involved": False}
    event = next((tw for tw in towers if tw["event"]), None)
    crash = None
    if event is not None:
        crash = next((f for f in event["frames"] if f["id"] == event.get("crash")), None) or \
            next((f for f in event["frames"] if f.get("user")), None) or (event["frames"][0] if event["frames"] else None)
    frame_by_id = {f["id"]: f for tw in towers for f in tw["frames"]}
    for step in steps:
        if step["evidence"] in ("inferred", "ai"):
            for fid in step["frames"]:
                mod = (frame_by_id.get(fid) or {}).get("module")
                if mod and mod.lower() in out:
                    out[mod.lower()]["involved"] = True
    hot_towers = [event["id"]] if event else []
    for step in steps:
        if (step["title"] or "").startswith(("Likely order", "Most likely cause")):
            hot_towers += [t for t in step["towers"] if t not in hot_towers]
    hot_module = crash.get("module") if crash else None
    crashed_in = None
    if event is not None and event["frames"]:
        # The innermost frame of a module that is not the system's: where it actually faulted.
        for f in event["frames"]:
            mod = (f.get("module") or "").lower()
            if mod and out.get(mod, {}).get("kind") in ("vendor", "yours"):
                crashed_in = f.get("module")
                break
    if crashed_in and hot_module and crashed_in.lower() != hot_module.lower():
        out[crashed_in.lower()]["crashed"] = True
    if hot_module and out.get(hot_module.lower(), {}).get("kind") == "system" and not (crash or {}).get("user"):
        hot_module = None
    if hot_module is None:
        # A hang: the module of the first frame of yours in the threads the cause names.
        for tid in hot_towers:
            tw = next((t for t in towers if t["id"] == tid), None)
            f = next((f for f in tw["frames"] if f.get("user") and f.get("module")), None) if tw else None
            if f:
                hot_module = f["module"]
                break
    if hot_module and hot_module.lower() in out:
        out[hot_module.lower()]["hot"] = True
    order = {"yours": 0, "vendor": 1, "system": 2}
    mods = sorted(out.values(), key=lambda m: (order.get(m["kind"], 3), not m["hot"], not m["towers"], m["name"].lower()))
    # A process loads dozens of system libraries: show the ones on the stacks.
    vendors = [m for m in mods if m["kind"] == "vendor"]
    mods = [m for m in mods if m["towers"] or m["hot"] or m["kind"] == "yours"
            or (m["kind"] == "vendor" and len(vendors) <= 6)][:24]
    verdict = (findings[0] if findings else None) or \
        next((s["text"] for s in steps if (s["title"] or "").startswith("Most likely cause")), None)
    return {
        "platform": platform,
        "process": process,
        "kernel_in_dump": kernel_dump,
        "user_in_dump": not kernel_dump,
        "modules": mods,
        "threads": [{"tower": tw["id"], "title": tw["title"], "label": tw["label"], "event": tw["event"],
                     "row": tw["row"], "count": max(1, len(tw["threads"]))} for tw in towers],
        "hot": {"tower": event["id"] if event else None, "frame": crash["id"] if crash else None,
                "module": hot_module, "side": "kernel" if kernel_dump else "user",
                "towers": hot_towers},
        "verdict": verdict,
    }


# --- Other dump kinds ----------------------------------------------------------------
#
# The Windows kernel, Linux core and Linux kernel triages each read different things, and
# none has the Windows user-mode triage's object list. They hand over a *picture* instead:
# plain data that names the stacks worth drawing and the report's sentences.
#
#   {"title", "platform", "thread_count", "user_modules": [...],
#    "facts": [...],      # read from the dump: the signal, the bug check, the kernel log line
#    "findings": [...],   # the triage's causes, inferred
#    "notes": [...],      # read from the code or the dump, not a conclusion
#    "warnings": [...],
#    "threads": [{"ids": [..], "aliases": ["lwp 1234", "pid 86", "cpu 2"], "title", "label",
#                 "event": bool, "important": bool, "note": str,
#                 "frames": [{"name", "source", "user", "vars": [...]}]}]}   # innermost first
#
# Objects and lines come from the sentences: a backquoted name that is not a frame becomes an
# object, joined to the frames the same sentence names.

_SENTENCE_RE = re.compile(r"(?<=[.;])\s+(?=[A-Z`(*])")
_TICK_RE = re.compile(r"`([^`]{1,80})`")
#: WinDbg writes 64-bit addresses as ffff9781`d55b4000: that backtick is not markup.
_ADDR_TICK_RE = re.compile(r"\b([0-9a-fA-F]{8})`([0-9a-fA-F]{8})\b")
_VERBS = (("frees", "frees"), ("free", "frees"), ("stores 0", "stores null"), ("null", "nulls"),
          ("clears", "clears"), ("writes", "writes"), ("stores", "writes"), ("copies", "copies into"),
          ("overr", "overruns"), ("unlock", "unlocks"), ("holds", "holds"), ("owns", "holds"),
          ("waits", "waits for"), ("locks", "locks"), ("takes", "takes"), ("registers", "registers"),
          ("reads", "reads"), ("calls", "calls"), ("loads", "reads"))
_THREAD_RE = re.compile(r"\b(?:threads?|lwp|pid|tid|task|cpu)\s*#?(\d+)", re.IGNORECASE)


def _plain(name: str) -> str:
    """A frame name as a sentence would write it: no module, no arguments, no offset."""
    name = _short(_strip_offset(name))
    name = re.sub(r"\s*\(.*$", "", name)
    return name.strip()


class _PictureBuilder(_Builder):
    def __init__(self, picture: Dict[str, Any], source_dirs: Sequence[str] = ()):
        self.p = picture
        self.user = {m.lower() for m in picture.get("user_modules", [])}
        self.source_dirs = [Path(d) for d in source_dirs if d]
        self.towers, self.tower_of, self.objects, self.links, self.steps = [], {}, {}, [], []
        self.sources: Dict[str, Dict[str, Any]] = {}
        self.aliases: Dict[str, Dict[str, Any]] = {}
        self.used_findings: set = set()

    def add_towers(self) -> None:
        threads = self.p.get("threads", [])
        background = 0
        for th in threads:
            important = th.get("event") or th.get("important")
            if not important:
                if background >= MAX_BACKGROUND_TOWERS:
                    continue
                background += 1
            frames = [f.get("name", "?") for f in th.get("frames", [])]
            detail = [tt.Frame(number=i, name=f.get("name", "?"), source=f.get("source"))
                      for i, f in enumerate(th.get("frames", []))]
            user_flags = [bool(f.get("user")) for f in th.get("frames", [])]
            variables = {i: f["vars"] for i, f in enumerate(th.get("frames", [])) if f.get("vars")}
            saved = self.is_user
            self.is_user = lambda name, _flags={n: u for n, u in zip(frames, user_flags)}: _flags.get(name, False)
            built = self._frames(frames, detail, variables)
            self.is_user = saved
            for entry in built:
                pf = th.get("frames", [])[entry["pos"]] if entry["pos"] < len(th.get("frames", [])) else {}
                if pf.get("module"):
                    entry["module"] = pf["module"]
            tower = {
                "id": "", "threads": list(th.get("ids", [])), "title": th.get("title", "?"),
                "label": th.get("label", ""), "state": th.get("label", ""), "score": 100 if th.get("event") else 50,
                "event": bool(th.get("event")), "row": 0 if important else 1,
                "notes": [th["note"]] if th.get("note") else [], "frames": built,
            }
            self.towers.append(tower)
            for i in tower["threads"]:
                self.tower_of[i] = tower
            for alias in th.get("aliases", []):
                self.aliases[str(alias).lower()] = tower
        self.towers.sort(key=lambda tw: (tw["row"], not tw["event"]))
        for n, tower in enumerate(self.towers):
            tower["id"] = f"t{n}"
            for frame in tower["frames"]:
                frame["id"] = f"t{n}f{frame['pos']}"

    # Which towers, frames and objects a sentence is about --------------------------------

    def towers_named(self, text: str) -> List[Dict[str, Any]]:
        lowered = text.lower()
        found = []
        for m in _THREAD_RE.finditer(text):
            n = int(m.group(1))
            word = m.group(0).split()[0].lower().rstrip("s")
            tower = self.aliases.get(f"{word} {n}") or (self.tower_of.get(n) if word == "thread" else None)
            if tower is not None and tower not in found:
                found.append(tower)
        for alias, tower in self.aliases.items():
            if alias in lowered and tower not in found:
                found.append(tower)
        return found

    def frames_named(self, text: str, towers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        lowered = text.lower()
        pool = towers or [tw for tw in self.towers if tw["row"] == 0]
        hits = []
        for tower in pool:
            for frame in tower["frames"]:
                if frame.get("fold"):
                    continue
                name = _plain(frame["name"]).lower()
                src = (frame.get("source") or "").lower()
                base = re.split(r"[\\/]", src)[-1] if src else ""
                if (frame.get("user") and len(name) > 2 and re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", lowered)) \
                        or (base and base in lowered):
                    hits.append(frame)
        return hits

    def objects_named(self, text: str, frames: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        frame_names = {_plain(f["name"]).lower() for tw in self.towers for f in tw["frames"]}
        found = []
        for m in _TICK_RE.finditer(text):
            token = m.group(1).strip()
            if " " in token or not re.match(r"^[A-Za-z_][\w:!.>\-+\[\]]*$", token):
                continue
            # Text quoted from memory (a banner, a log line), or a task's name: not an object.
            if len(token) > 48 or re.search(r"[A-Z]{3,}-[A-Z0-9]", token) or f"`{token.lower()}`" in self.aliases:
                continue
            if _plain(token).lower() in frame_names or re.match(r"^0x[0-9a-f]+$", token, re.I):
                continue
            plain = _plain(token)
            after = text[m.end():m.end() + 40]
            if re.match(r"\s*\([^)]*:\d+\)", after) or re.match(r"^\w+\(\)$", token) or \
                    re.search(r"\+0x[0-9a-fA-F]+$", token) or \
                    (re.match(r"^(?!g_)[A-Z][a-z]+[A-Z]\w*$", plain) and not re.search(r"lock$", plain, re.I)):
                kind = "function"
            elif re.search(r"(lock|mutex|spinlock|sem|section)$", plain, re.I):
                kind = "lock"
            else:
                kind = "variable"
            found.append(self.obj(token, kind))
        return found

    def sentence_step(self, evidence: str, sentence: str, title: Optional[str] = None) -> None:
        sentence = _ADDR_TICK_RE.sub(r"\1\2", sentence)
        towers = self.towers_named(sentence)
        frames = self.frames_named(sentence, towers)
        objects = self.objects_named(sentence, frames)
        links = []
        # Join a frame to an object only when one clause names both.
        for clause in re.split(r";\s+|,\s+and\s+|\s+and\s+", sentence):
            c_frames = self.frames_named(clause, towers)
            c_objects = [o for o in objects if f"`{o['label']}`" in clause]
            lowered = clause.lower()
            verb = next((label for word, label in _VERBS if word in lowered), "touches")
            for frame in c_frames:
                for o in c_objects:
                    links.append(self.link(frame["id"], o["id"], verb, f"{frame['short']} {verb} {o['short']}",
                                           "dump" if evidence == "dump" else "code"))
        for o in objects:
            if sentence not in o["facts"]:
                o["facts"].append(sentence)
        source = next((m.group(0) for m in re.finditer(r"[\w./\\-]+\.(?:c|cc|cpp|cxx|h|hpp|rs|go):\d+", sentence)), None)
        if source is None:
            source = next((f.get("source") for f in frames if f.get("source")), None)
        self.step(evidence, sentence, frames=[f["id"] for f in frames], objects=[o["id"] for o in objects],
                  links=links, towers=[tw["id"] for tw in towers], source=source, title=title)

    def picture_frame(self, thread: Any, function: Optional[str]) -> Optional[Dict[str, Any]]:
        """A frame named by a picture: the thread's index in its list, or an alias, and a function."""
        tower = None
        threads = self.p.get("threads", [])
        if isinstance(thread, int) and 0 <= thread < len(threads):
            aliases = threads[thread].get("aliases") or []
            ids = threads[thread].get("ids") or []
            tower = (self.aliases.get(str(aliases[0]).lower()) if aliases else None) or \
                (self.tower_of.get(ids[0]) if ids else None)
            if tower is None:
                title = threads[thread].get("title")
                tower = next((tw for tw in self.towers if tw["title"] == title), None)
        elif thread is not None:
            tower = self.aliases.get(str(thread).lower())
        if tower is None:
            return None
        if not function:
            return self.top_user_frame(tower)
        want = _plain(function).lower()
        return next((f for f in tower["frames"] if not f.get("fold") and _plain(f["name"]).lower() == want), None)

    def event_frame(self) -> Optional[Dict[str, Any]]:
        tower = next((tw for tw in self.towers if tw["event"]), None)
        if tower is None or not tower["frames"]:
            return None
        frame = self.top_user_frame(tower)
        tower["crash"] = frame.get("id")
        return frame

    def build_picture(self, story: Sequence[Dict[str, Any]] = (), title: Optional[str] = None) -> Dict[str, Any]:
        self.add_towers()
        crash = self.event_frame()
        facts = self.p.get("facts", [])
        for k, fact in enumerate(facts):
            if k == 0 and crash is not None:
                self.step("dump", fact, frames=[crash["id"]], source=crash.get("source"), title="What the dump shows")
            else:
                self.sentence_step("dump", fact, title="What the dump shows")
        for item in self.p.get("links", []):
            frame = self.picture_frame(item.get("thread"), item.get("function"))
            if frame is None:
                continue
            o = self.obj(item["object"], item.get("kind_of_object", "lock"))
            self.link(frame["id"], o["id"], item.get("kind", "touches"),
                      item.get("text") or f"{frame['short']} {item.get('kind', 'touches')} {o['short']}",
                      item.get("evidence", "dump"))
        sequence = self.p.get("sequence", [])
        for k, beat in enumerate(sequence):
            frames = [f for f in (self.picture_frame(t, fn) for t, fn in beat.get("frames", [])) if f]
            objects = [self.obj(label, "lock") for label in beat.get("objects", [])]
            ids = {f["id"] for f in frames}, {o["id"] for o in objects}
            links = [lk["id"] for lk in self.links if lk["from"] in ids[0] and lk["to"] in ids[1]
                     and (not beat.get("kinds") or lk["kind"] in beat["kinds"])]
            self.step("inferred", beat["text"], frames=[f["id"] for f in frames], objects=[o["id"] for o in objects],
                      links=links, source=beat.get("source") or next((f.get("source") for f in frames), None),
                      title=f"Likely order, {k + 1} of {len(sequence)}")
        parts = [x.strip() for finding in self.p.get("findings", []) for x in _SENTENCE_RE.split(finding) if x.strip()]
        for k, part in enumerate(parts):
            head = "Most likely cause" if len(parts) == 1 else f"Most likely cause, {k + 1} of {len(parts)}"
            self.sentence_step("inferred", part, title=head)
        for note in self.p.get("notes", []):
            self.sentence_step("code", note, title="Also found")
        if not self.p.get("findings"):
            worth = [tw for tw in self.towers if tw["row"] == 0]
            if worth:
                self.step("inferred", "No single cause stands out; these are the stacks the triage "
                          "found worth a look.", towers=[tw["id"] for tw in worth], title="Where to look")
        self.ai_steps(story)
        for step in self.steps:
            for fid in step["frames"]:
                tower_id = fid.split("f", 1)[0]
                if tower_id not in step["towers"]:
                    step["towers"].append(tower_id)
        for o in self.objects.values():
            o["facts"] = list(dict.fromkeys(o["facts"]))[:6]
        return {
            "title": title or self.p.get("title", "Crash map"),
            "platform": self.p.get("platform"),
            "thread_count": self.p.get("thread_count", len(self.p.get("threads", []))),
            "group_count": len(self.p.get("threads", [])),
            "user_modules": self.p.get("user_modules", []),
            "third_party": [], "findings": self.p.get("findings", []),
            "warnings": self.p.get("warnings", []),
            "towers": self.towers, "objects": list(self.objects.values()), "links": self.links,
            "steps": self.steps, "sources": self.embed_sources(),
            "system": _system(self.towers, self.steps, self.p.get("platform") or "", self.p.get("process"),
                              self.p.get("modules") or [{"name": m, "kind": "yours"} for m in self.p.get("user_modules", [])],
                              self.p.get("findings", [])),
            "memory": self.p.get("memory"),
        }


def build_picture_model(picture: Dict[str, Any], story: Sequence[Dict[str, Any]] = (),
                        source_dirs: Sequence[str] = (), title: Optional[str] = None) -> Dict[str, Any]:
    """The page's data from a picture (Windows kernel, Linux core, Linux kernel)."""
    return _PictureBuilder(picture, source_dirs).build_picture(story, title)


def write_model(model: Dict[str, Any], path: str) -> str:
    target = Path(path)
    if target.parent and not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_html(model), encoding="utf-8")
    return os.fspath(target.resolve())


def build_model(triage: tt.Triage, story: Sequence[Dict[str, Any]] = (),
                source_dirs: Sequence[str] = (), title: Optional[str] = None) -> Dict[str, Any]:
    """Plain data for the page: towers, objects, links, story steps, sources."""
    return _Builder(triage, source_dirs).build(story, title)


def render_html(model: Dict[str, Any]) -> str:
    data = json.dumps(model, ensure_ascii=False)
    # Keep the JSON from closing the script element it sits in.
    data = data.replace("</", "<\\/").replace("<!--", "<\\!--")
    return TEMPLATE.read_text(encoding="utf-8").replace("__CRASH_MAP_DATA__", data)


def write_map(triage: tt.Triage, path: str, story: Sequence[Dict[str, Any]] = (),
              source_dirs: Sequence[str] = (), title: Optional[str] = None) -> Tuple[str, Dict[str, Any]]:
    model = build_model(triage, story, source_dirs, title)
    target = Path(path)
    if target.parent and not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_html(model), encoding="utf-8")
    return os.fspath(target.resolve()), model
