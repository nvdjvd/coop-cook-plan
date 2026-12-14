"""Fry-station screen: one big "next drop" card, a ✓ button, and a "case is low" button.

Rendered as a self-contained HTML page (works in a tablet browser). The clock runs
in the browser; check-offs and run-outs are kept on the tablet (localStorage) and
can be downloaded as a CSV so the owner can send them back to us.
"""
import json

import cook_plan as cp


def kitchen_html(plan, location, day, demo_start=None):
    drops = [{"start": d.start.strftime("%H:%M"), "ready": d.ready.strftime("%H:%M"), "pieces": int(d.pieces)}
             for d in cp.drops(plan).itertuples()]
    cfg = {"store": location, "day": day.strftime("%Y-%m-%d"), "dayLabel": day.strftime("%A, %B %-d"),
           "drops": drops, "rescue": cp.FRYER_MAX, "low": cp.LOW_CASE, "cookMin": cp.COOK_MINUTES,
           "demoStart": demo_start}
    return """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box} body{margin:0;font-family:-apple-system,Helvetica,Arial,sans-serif;background:#111;color:#fff}
.top{display:flex;justify-content:space-between;align-items:baseline;padding:14px 20px;font-size:20px;color:#bbb}
.top b{color:#fff;font-size:24px} #clock{font-size:28px;color:#fff;font-weight:700}
.card{margin:0 20px;border-radius:18px;padding:22px 26px;background:#1f3d2b;display:flex;justify-content:space-between;align-items:center;gap:16px}
.card.now{background:#b3261e;animation:pulse 1s infinite alternate}
.card.late{background:#b3261e}
@keyframes pulse{to{filter:brightness(1.35)}}
.card .lbl{font-size:20px;letter-spacing:.08em;opacity:.85}
.card .pcs{font-size:110px;font-weight:900;line-height:1}
.card .pcs small{font-size:32px;font-weight:600}
.card .when{font-size:30px;margin-top:6px}
.btn{border:0;border-radius:14px;font-size:30px;font-weight:800;padding:26px 30px;cursor:pointer}
.done{background:#fff;color:#111;min-width:220px}
.row{display:flex;gap:14px;margin:16px 20px}
.out{flex:1;background:#f2b705;color:#111;font-size:24px;padding:18px}
.msg{margin:0 20px;padding:14px 18px;border-radius:12px;background:#f2b705;color:#111;font-size:24px;font-weight:700;display:none}
ul{list-style:none;margin:10px 20px 20px;padding:0}
li{display:flex;justify-content:space-between;padding:10px 14px;font-size:24px;border-bottom:1px solid #333}
li.d{color:#666;text-decoration:line-through} li.n{background:#2a2a2a;font-weight:800}
.foot{display:flex;justify-content:space-between;padding:6px 20px 20px;color:#888;font-size:16px}
.foot a{color:#aaa;cursor:pointer;text-decoration:underline}
</style></head><body>
<div class="top"><div><b id="store"></b> &middot; <span id="day"></span></div><div id="clock"></div></div>
<div class="card" id="card"><div><div class="lbl" id="lbl">NEXT DROP</div>
  <div class="pcs" id="pcs"></div><div class="when" id="when"></div></div>
  <button class="btn done" id="doneBtn">✓ Dropped</button></div>
<div class="row"><button class="btn out" id="outBtn">Case is low — <span id="lowN"></span> or fewer left</button></div>
<div class="msg" id="msg"></div>
<ul id="list"></ul>
<div class="foot"><span id="prog"></span><a id="dl">Download today's log</a></div>
<script>
const C = __CFG__;
const KEY = "coop:" + C.store + ":" + C.day;
let st = {done: [], outs: []};
try { st = JSON.parse(localStorage.getItem(KEY)) || st; } catch (e) {}
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {} };
const t0 = Date.now();
const mins = s => { const [h, m] = s.split(":").map(Number); return h * 60 + m; };
const nowMin = () => C.demoStart != null ? C.demoStart + (Date.now() - t0) / 60000
                                         : (d => d.getHours() * 60 + d.getMinutes() + d.getSeconds() / 60)(new Date());
const fmt = m => { m = Math.floor(m); let h = Math.floor(m / 60) % 24, mm = String(m % 60).padStart(2, "0");
                   return ((h + 11) % 12 + 1) + ":" + mm + (h < 12 ? " AM" : " PM"); };
document.getElementById("store").textContent = C.store;
document.getElementById("day").textContent = C.dayLabel;
document.getElementById("lowN").textContent = C.low;

const LATE_MIN = 10;  // a drop more than this overdue is treated as past, not nagged about
const isPast = (d, now) => mins(d.start) < now - LATE_MIN;
function next() { const now = nowMin(); return C.drops.findIndex((d, i) => !st.done.includes(i) && !isPast(d, now)); }

function render() {
  const now = nowMin(), i = next(), card = document.getElementById("card");
  document.getElementById("clock").textContent = fmt(now) + (C.demoStart != null ? " (demo)" : "");
  card.className = "card";
  if (i < 0) {
    document.getElementById("lbl").textContent = "ALL DONE";
    document.getElementById("pcs").innerHTML = "✓";
    document.getElementById("when").textContent = "No more drops today. Count what's left at close.";
    document.getElementById("doneBtn").style.display = "none";
  } else {
    const d = C.drops[i], until = mins(d.start) - now;
    document.getElementById("doneBtn").style.display = "";
    document.getElementById("pcs").innerHTML = d.pieces + " <small>pieces</small>";
    if (until > 2) {
      document.getElementById("lbl").textContent = "NEXT DROP";
      document.getElementById("when").textContent = "Start at " + fmt(mins(d.start)) + " · in " + Math.ceil(until) + " min";
    } else if (until > -5) {
      card.className = "card now";
      document.getElementById("lbl").textContent = "DROP NOW";
      document.getElementById("when").textContent = "Ready at " + fmt(mins(d.ready));
    } else {
      card.className = "card late";
      document.getElementById("lbl").textContent = "LATE — DROP NOW";
      document.getElementById("when").textContent = "Was due at " + fmt(mins(d.start));
    }
  }
  document.getElementById("list").innerHTML = C.drops.map((d, k) =>
    `<li class="${st.done.includes(k) || isPast(d, now) ? "d" : k === i ? "n" : ""}"><span>${fmt(mins(d.start))}</span><span>${d.pieces} pcs</span></li>`).join("");
  const cooked = st.done.reduce((a, k) => a + C.drops[k].pieces, 0) + st.outs.length * C.rescue;
  const total = C.drops.reduce((a, d) => a + d.pieces, 0);
  document.getElementById("prog").textContent =
    `${st.done.length} of ${C.drops.length} drops · ${cooked} of ${total} pieces cooked` +
    (st.outs.length ? ` · ran low ${st.outs.length}×` : "");
}

document.getElementById("doneBtn").onclick = () => { const i = next(); if (i >= 0) { st.done.push(i); save(); render(); } };
document.getElementById("outBtn").onclick = () => {
  st.outs.push(fmt(nowMin())); save();
  const m = document.getElementById("msg");
  m.textContent = `Start a full ${C.rescue} right now. Same ${C.cookMin} minutes as a small drop. (Logged: low at ${fmt(nowMin())})`;
  m.style.display = "block"; setTimeout(() => m.style.display = "none", 15000); render();
};
document.getElementById("dl").onclick = () => {
  const rows = [["store", "date", "event", "time", "pieces"]];
  st.done.forEach(k => rows.push([C.store, C.day, "dropped", C.drops[k].start, C.drops[k].pieces]));
  st.outs.forEach(t => rows.push([C.store, C.day, "ran_low", t, C.rescue]));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([rows.map(r => r.join(",")).join("\\n")], {type: "text/csv"}));
  a.download = `coop_log_${C.store}_${C.day}.csv`.replace(/ /g, "_"); a.click();
};
render(); setInterval(render, 1000);
</script></body></html>""".replace("__CFG__", json.dumps(cfg))
