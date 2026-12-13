"""A single self-contained HTML week map: no network, no libraries.

The schedule is embedded as JSON in a <script type="application/json"> tag and
drawn with plain DOM calls that only ever set textContent, so nothing from the
crontab is interpreted as markup.
"""

import html
import json
from datetime import timedelta

from .render_text import describe

TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>cron-map: __TITLE__</title>
<style>
:root{
  --bg:#f6f7f9; --panel:#ffffff; --fg:#16181d; --muted:#6a7080; --line:#dfe2e8; --chip:#eef0f4;
  --accent:#2563eb; --h0:#e8ebf1; --h1:#93c5fd; --h2:#f59e0b; --h3:#dc2626; --ok:#16a34a;
}
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]){
    --bg:#0f1115; --panel:#171a21; --fg:#e8eaf0; --muted:#8b93a5; --line:#262b36; --chip:#1f2430;
    --accent:#60a5fa; --h0:#1f2430; --h1:#2f5f9e; --h2:#d98a0b; --h3:#ef4444; --ok:#34d399; color-scheme:dark;
  }
}
:root[data-theme="dark"]{
  --bg:#0f1115; --panel:#171a21; --fg:#e8eaf0; --muted:#8b93a5; --line:#262b36; --chip:#1f2430;
  --accent:#60a5fa; --h0:#1f2430; --h1:#2f5f9e; --h2:#d98a0b; --h3:#ef4444; --ok:#34d399; color-scheme:dark;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
  font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
  padding-left:max(16px,env(safe-area-inset-left,0px));
  padding-right:max(16px,env(safe-area-inset-right,0px));
  padding-block:20px}
.wrap{max-width:1100px;margin:0 auto}
h1{font-size:20px;margin:0 0 4px;font-weight:650}
.sub{color:var(--muted);font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:13px;overflow-wrap:anywhere}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}
.chip{border:1px solid var(--line);background:var(--panel);border-radius:999px;padding:4px 12px;font-size:13px;display:inline-flex;gap:6px}
.chip b{font-variant-numeric:tabular-nums}
.chip.bad{border-color:var(--h3);color:var(--h3)}
.chip.good{border-color:var(--ok);color:var(--ok)}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px;margin-bottom:16px}
.card h2{font-size:14px;margin:0 0 10px}
.mapscroll{overflow-x:auto}
.map{min-width:640px;display:grid;grid-template-columns:78px repeat(96,minmax(5px,1fr));gap:1px;align-items:center}
.hl{font-size:11px;color:var(--muted);grid-column:span 12;padding-bottom:4px}
.dl{font-size:12px;color:var(--muted);padding-right:6px;white-space:nowrap}
.cell{height:24px;border:0;padding:0;border-radius:2px;cursor:pointer;background:var(--h0)}
.cell.l1{background:var(--h1)} .cell.l2{background:var(--h2)} .cell.l3{background:var(--h3)}
.cell.sel{outline:2px solid var(--fg);outline-offset:0}
.key{display:flex;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--muted);margin-top:10px}
.key i{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:4px;vertical-align:-2px}
.grid{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:16px;align-items:start}
@media (max-width:820px){.grid{grid-template-columns:minmax(0,1fr)}}
.job{display:grid;grid-template-columns:minmax(0,1fr) 190px;gap:8px 12px;padding:8px 0;border-top:1px solid var(--line)}
.job:first-of-type{border-top:0}
@media (max-width:520px){.job{grid-template-columns:minmax(0,1fr)}}
.jname{font-weight:600;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;overflow-wrap:anywhere}
.jdesc{color:var(--muted);font-size:12px}
.nudge{display:flex;align-items:center;gap:8px;min-width:0}
.nudge input[type=range]{flex:1;min-width:0}
.nudge output{font-size:12px;min-width:56px;text-align:right;font-variant-numeric:tabular-nums;color:var(--muted)}
label.on{display:flex;gap:8px;align-items:flex-start;cursor:pointer;min-width:0}
button.small{border:1px solid var(--line);background:var(--panel);color:var(--fg);border-radius:6px;padding:3px 9px;font:inherit;font-size:12px;cursor:pointer}
.empty{color:var(--muted)}
ul.plain{list-style:none;padding:0;margin:0}
ul.plain li{padding:6px 0;border-top:1px solid var(--line);overflow-wrap:anywhere}
ul.plain li:first-child{border-top:0}
code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px}
footer{color:var(--muted);font-size:12px;margin-top:6px}
</style>
</head>
<body>
<div class="wrap">
  <h1>Cron week map</h1>
  <div class="sub" id="labels"></div>
  <div class="chips" id="chips"></div>
  <div class="card">
    <h2>The week, in 15-minute slots</h2>
    <div class="mapscroll"><div class="map" id="map"></div></div>
    <div class="key">
      <span><i style="background:var(--h0)"></i>nothing running</span>
      <span><i style="background:var(--h1)"></i>one job</span>
      <span><i style="background:var(--h2)"></i>two at once</span>
      <span><i style="background:var(--h3)"></i>three or more</span>
      <span>Click a slot to see what runs in it.</span>
    </div>
  </div>
  <div class="grid">
    <div class="card">
      <h2>Jobs <span class="empty">(untick one to hide it, drag a slider to try a different start minute)</span></h2>
      <div id="jobs"></div>
    </div>
    <div>
      <div class="card"><h2>Selected slot</h2><div id="detail" class="empty">Click a slot on the map.</div></div>
      <div class="card"><h2>Suggested staggering</h2><div id="plan" class="empty"></div></div>
    </div>
  </div>
  <footer>Clock times are the server's local time. A job with no runs= note counts as running for one minute.
  Generated by cron-map.</footer>
</div>
<script type="application/json" id="data">__DATA__</script>
<script>
(function(){
  var data = JSON.parse(document.getElementById('data').textContent);
  var DAYS = data.days, TOTAL = DAYS * 1440, B = 15, NB = TOTAL / B;
  var jobs = data.jobs;
  var on = jobs.map(function(){ return true; });
  var nudge = jobs.map(function(){ return 0; });
  var selected = -1, vals = [];

  function el(tag, cls, text){
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function hhmm(m){
    var d = Math.floor(m / 1440), w = m % 1440;
    var h = Math.floor(w / 60), mi = w % 60;
    return data.dayLabels[d] + ' ' + (h < 10 ? '0' : '') + h + ':' + (mi < 10 ? '0' : '') + mi;
  }

  function compute(){
    var diff = new Int32Array(TOTAL + 1);
    jobs.forEach(function(j, i){
      if (!on[i]) return;
      j.starts.forEach(function(s){
        var a = s + nudge[i], b = a + j.dur;
        if (b <= 0 || a >= TOTAL) return;
        diff[Math.max(a, 0)] += 1;
        diff[Math.min(b, TOTAL)] -= 1;
      });
    });
    vals = new Array(NB);
    var level = 0, peak = 0, peakAt = -1;
    for (var k = 0; k < NB; k++) vals[k] = 0;
    for (var m = 0; m < TOTAL; m++){
      level += diff[m];
      var b = Math.floor(m / B);
      if (level > vals[b]) vals[b] = level;
      if (level > peak){ peak = level; peakAt = m; }
    }
    return {peak: peak, peakAt: peakAt};
  }

  function drawChips(info){
    var chips = document.getElementById('chips');
    chips.textContent = '';
    function chip(label, n, cls){
      var c = el('span', 'chip' + (cls ? ' ' + cls : ''));
      c.appendChild(el('b', '', String(n)));
      c.appendChild(document.createTextNode(label));
      chips.appendChild(c);
    }
    var crowded = vals.filter(function(v){ return v >= 2; }).length;
    chip(' jobs shown', on.filter(Boolean).length);
    chip(' crowded slots (2+ at once)', crowded, crowded ? 'bad' : 'good');
    chip(info.peak ? ' at once at the busiest moment (' + hhmm(info.peakAt) + ')' : ' at once', info.peak);
  }

  function level(v){ return v >= 3 ? 'l3' : v === 2 ? 'l2' : v === 1 ? 'l1' : ''; }

  function drawMap(){
    var map = document.getElementById('map');
    map.textContent = '';
    map.appendChild(el('div'));
    for (var h = 0; h < 8; h++) map.appendChild(el('div', 'hl', (h * 3 < 10 ? '0' : '') + (h * 3) + ':00'));
    for (var d = 0; d < DAYS; d++){
      map.appendChild(el('div', 'dl', data.dayLabels[d]));
      for (var s = 0; s < 96; s++){
        var idx = d * 96 + s;
        var cell = el('button', 'cell ' + level(vals[idx]) + (idx === selected ? ' sel' : ''));
        cell.type = 'button';
        cell.setAttribute('aria-label', hhmm(idx * B) + ', ' + vals[idx] + ' running');
        cell.title = hhmm(idx * B) + ' (' + vals[idx] + ')';
        (function(i){ cell.addEventListener('click', function(){ selected = i; drawMap(); drawDetail(); }); })(idx);
        map.appendChild(cell);
      }
    }
  }

  function drawDetail(){
    var box = document.getElementById('detail');
    box.textContent = '';
    if (selected < 0){ box.className = 'empty'; box.textContent = 'Click a slot on the map.'; return; }
    box.className = '';
    var lo = selected * B, hi = lo + B;
    box.appendChild(el('div', '', hhmm(lo) + ' to ' + hhmm(hi - 1)));
    var ul = el('ul', 'plain'), any = false;
    jobs.forEach(function(j, i){
      if (!on[i]) return;
      j.starts.forEach(function(s){
        var a = s + nudge[i], b = a + j.dur;
        if (b > lo && a < hi){
          any = true;
          ul.appendChild(el('li', '', j.name + '  starts ' + hhmm(a) + (j.known ? ', runs ' + j.dur + 'm' : '')));
        }
      });
    });
    if (any) box.appendChild(ul);
    else box.appendChild(el('div', 'empty', 'Nothing runs in this slot.'));
  }

  function drawJobs(){
    var box = document.getElementById('jobs');
    box.textContent = '';
    jobs.forEach(function(j, i){
      var row = el('div', 'job');
      var left = el('label', 'on');
      var cb = el('input'); cb.type = 'checkbox'; cb.checked = on[i];
      cb.addEventListener('change', function(){ on[i] = cb.checked; refresh(false); });
      left.appendChild(cb);
      var t = el('div');
      t.appendChild(el('div', 'jname', j.name));
      t.appendChild(el('div', 'jdesc', j.desc + (j.known ? '  ·  runs ' + j.dur + 'm' : '  ·  runtime not given') + '  ·  line ' + j.line));
      left.appendChild(t);
      row.appendChild(left);
      var nd = el('div', 'nudge');
      var rg = el('input'); rg.type = 'range'; rg.min = -60; rg.max = 60; rg.step = 1; rg.value = nudge[i];
      rg.setAttribute('aria-label', 'Shift ' + j.name + ' by minutes');
      var out = el('output', '', label(nudge[i]));
      rg.addEventListener('input', function(){ nudge[i] = parseInt(rg.value, 10); out.textContent = label(nudge[i]); refresh(true); });
      var rs = el('button', 'small', 'reset');
      rs.type = 'button';
      rs.addEventListener('click', function(){ nudge[i] = 0; refresh(false); });
      nd.appendChild(rg); nd.appendChild(out); nd.appendChild(rs);
      row.appendChild(nd);
      box.appendChild(row);
    });
  }
  function label(n){ return n === 0 ? 'as is' : (n > 0 ? '+' : '') + n + ' min'; }

  function drawPlan(){
    var box = document.getElementById('plan');
    box.textContent = '';
    var plan = data.plan;
    if (!plan.changes.length && !plan.unresolved.length){
      box.className = 'empty'; box.textContent = 'Nothing to stagger.'; return;
    }
    box.className = '';
    var ul = el('ul', 'plain');
    plan.changes.forEach(function(c){
      var li = el('li');
      li.appendChild(el('div', '', jobs[c.job].name));
      var code = el('code', '', c.old_spec + '  →  ' + c.new_spec);
      li.appendChild(code);
      var b = el('button', 'small', 'try it');
      b.type = 'button';
      b.style.marginLeft = '8px';
      b.addEventListener('click', function(){ nudge[c.job] = c.to_minute - c.from_minute; refresh(false); });
      li.appendChild(b);
      ul.appendChild(li);
    });
    plan.unresolved.forEach(function(u){
      ul.appendChild(el('li', 'empty', jobs[u.job].name + ': ' + u.why));
    });
    box.appendChild(ul);
  }

  function refresh(keepJobs){
    var info = compute();
    drawChips(info); drawMap(); drawDetail();
    if (!keepJobs) drawJobs();
  }

  document.getElementById('labels').textContent = data.label + '  ·  ' + DAYS + ' days from ' + data.start;
  drawPlan();
  refresh(false);
})();
</script>
</body>
</html>
"""


def _data_json(payload):
    text = json.dumps(payload, sort_keys=True)
    # Write every "<" as <: still valid JSON that decodes to the same text,
    # but the data can never close its own script tag or open an HTML comment.
    return text.replace("<", "\\u003c")


def to_html(jobs, result, plan, label):
    start = result["start"]
    days = result["days"]
    payload = {
        "label": label,
        "start": start.isoformat(),
        "days": days,
        "dayLabels": [(start + timedelta(days=i)).strftime("%a %m/%d") for i in range(days)],
        "jobs": [
            {
                "name": j.name,
                "desc": describe(j),
                "line": j.line,
                "dur": j.runs or 1,
                "known": bool(j.runs),
                "starts": result["firings"][j.index],
            }
            for j in jobs
        ],
        "plan": plan,
    }
    return TEMPLATE.replace("__TITLE__", html.escape(label)).replace("__DATA__", _data_json(payload))
