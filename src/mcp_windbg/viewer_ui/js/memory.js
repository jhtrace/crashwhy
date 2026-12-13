// ---- Memory ----
let memHistory = [], memAt = null;
async function memAtRegister(reg) {
  if (!SEL) await faultingThread();
  showMemory("@" + reg);
}
async function showMemory(addr, keep, length) {
  addr = String(addr).trim();
  if (!addr) return;
  activate("memory");
  // Hex as typed; anything else (@rsp, a symbol, poi(...)) the debugger works out in the selected frame.
  if (/^(0x)?[0-9a-f`]+$/i.test(addr)) { addr = addr.replace(/`/g, ""); if (!/^0x/i.test(addr)) addr = "0x" + addr; }
  if (length) $("mem-len").value = length;
  const len = Math.max(16, Math.min(4096, +$("mem-len").value || 256));
  const where = `address=${encodeURIComponent(addr)}${SEL ? `&thread=${encodeURIComponent(SEL.id)}&frame=${SEL.f.n}` : ""}`;
  $("mem-hex").classList.add("busy");
  if ($("mem-fmt").value === "pointers") {
    let r;
    try { r = await api(`/api/pointers?${where}&count=${Math.ceil(len / 8)}`); }
    catch (e) { $("mem-about").innerHTML = `<span class="err">${esc(e.message)}</span>`; $("mem-hex").classList.remove("busy"); return; }
    $("mem-hex").classList.remove("busy");
    setMemAt(r.address, addr, keep);
    $("mem-about").innerHTML = `Pointer-sized values from ${esc(r.address)}${addr !== r.address ? ` (${esc(addr)})` : ""}, with the symbol each one points at.`;
    $("mem-layout").innerHTML = ""; $("mem-qw").innerHTML = "";
    $("mem-hex").innerHTML = `<pre class="mono" style="grid-column:1/-1">${r.lines.map(linkify).join("\n") || "<span class='muted'>Nothing readable here.</span>"}</pre>`;
    return;
  }
  let m;
  try { m = await api(`/api/memory?${where}&length=${len}`); }
  catch (e) { $("mem-about").innerHTML = `<span class="err">${esc(e.message)}</span>`; $("mem-hex").innerHTML = ""; $("mem-hex").classList.remove("busy"); return; }
  $("mem-hex").classList.remove("busy");
  setMemAt(m.address, addr, keep);
  $("mem-about").classList.remove("muted");
  $("mem-about").innerHTML = (m.about || []).map(linkify).join("\n") || "Nothing known about this address.";
  const bytes = []; for (let i = 0; i < m.bytes.length; i += 2) bytes.push(parseInt(m.bytes.slice(i, i + 2), 16));
  const base = BigInt(m.address);
  // What the triage found in this range: color each byte by the part it belongs to.
  const ROLE = { block: "blk", header: "hdr", next: "nxt" };
  const role = new Array(bytes.length).fill(""), wrote = new Array(bytes.length).fill(false);
  for (const k of m.marks || []) for (let i = k.start; i < k.end && i < bytes.length; i++) {
    if (k.role === "write") wrote[i] = true; else role[i] = ROLE[k.role];
  }
  const marks = m.marks || [];
  if (marks.length) {
    const sw = { block: "background:color-mix(in srgb, var(--accent) 18%, transparent)", header: "background:var(--bad-bg);outline:1px solid var(--bad)",
      next: "background:color-mix(in srgb, var(--muted) 15%, transparent)", write: "box-shadow:inset 0 -3px 0 var(--warn)" };
    const parts = marks.filter(k => k.role !== "write");
    const total = bytes.length || 1;
    $("mem-layout").innerHTML = `<div class="legend">${marks.map(k => `<span><i style="${sw[k.role]}"></i>${esc(k.label)} (+0x${k.start.toString(16)}, ${k.end - k.start} bytes${k.evidence === "dump" ? ", read from the dump" : ", inferred"})</span>`).join("")}</div>` +
      `<div class="strip">${(() => { let at = 0, out = ""; for (const k of parts.sort((a, b) => a.start - b.start)) { if (k.start > at) out += `<div style="flex:${k.start - at}"></div>`; out += `<div style="flex:${k.end - k.start};${sw[k.role]}" title="${esc(k.label)}">${esc(k.label)}</div>`; at = k.end; } if (at < total) out += `<div style="flex:${total - at}"></div>`; return out; })()}</div>`;
  } else $("mem-layout").innerHTML = "";
  let html = "";
  for (let r = 0; r < bytes.length; r += 16) {
    const row = bytes.slice(r, r + 16);
    html += `<span class="a">${(base + BigInt(r)).toString(16).padStart(16, "0")}</span><span class="b">${row.map((b, j) => `<span class="${[b === 0 ? "z" : "", role[r + j], wrote[r + j] ? "wr" : "", j === 8 ? "gap" : ""].join(" ")}">${b.toString(16).padStart(2, "0")}</span>`).join("")}</span><span class="c">${esc(row.map(b => b >= 32 && b < 127 ? String.fromCharCode(b) : ".").join(""))}</span>`;
  }
  if (bytes.length < len) html += `<span class="a">${(base + BigInt(bytes.length)).toString(16).padStart(16, "0")}</span><span class="b err">${bytes.length ? "the rest is" : "this address is"} not in the dump (not mapped, or not saved)</span><span></span>`;
  $("mem-hex").innerHTML = html;
  // As 8-byte values: the ones that look like pointers are links.
  const qws = [];
  for (let i = 0; i + 8 <= bytes.length && qws.length < 64; i += 8) {
    let v = 0n; for (let k = 7; k >= 0; k--) v = (v << 8n) | BigInt(bytes[i + k]);
    const text = bytes.slice(i, i + 8).filter(b => b >= 0x20 && b < 0x7f).length >= 6;
    if (!text && v > 0xffffn && (v < 0x800000000000n || v >= 0xffff800000000000n)) qws.push(`<a class="addr" data-addr="0x${v.toString(16)}">+${i.toString(16)}: 0x${v.toString(16)}</a>`);
  }
  $("mem-qw").innerHTML = qws.length ? `<span class="muted">Pointers in this range:</span> ${qws.join(" ")}` : "";
}
function setMemAt(resolved, typed, keep) {
  if (memAt && !keep && memAt !== resolved) memHistory.push(memAt);
  memAt = resolved;
  report({ view: "memory", address: resolved });
  $("mem-addr").value = typed && typed !== resolved && !/^0x/i.test(typed) ? typed : resolved;
  const ra = $("rb-addr"); if (ra) ra.value = $("mem-addr").value;
}
$("mem-fmt").onchange = () => memAt && showMemory(memAt, true);
$("mem-go").onclick = () => showMemory($("mem-addr").value);
$("mem-addr").onkeydown = e => { if (e.key === "Enter") showMemory($("mem-addr").value); };
$("mem-back").onclick = () => { const a = memHistory.pop(); if (a) showMemory(a, true); };
const step = d => { if (!memAt) return; const len = BigInt(Math.max(16, +$("mem-len").value || 256)); showMemory("0x" + (BigInt(memAt) + BigInt(d) * len).toString(16)); };
$("mem-prev").onclick = () => step(-1);
$("mem-next").onclick = () => step(1);
