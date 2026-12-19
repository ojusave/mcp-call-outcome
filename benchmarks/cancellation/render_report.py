"""Compile the verified Streamable HTTP samples into one offline HTML file."""
from pathlib import Path
import json
from benchmark import verify

BASE = Path(__file__).resolve().parent
FILES = ("ts-1320", "ts-1323", "agno-330", "agno-335", "controls")


def read_reports():
    reports = []
    for name in FILES:
        report = json.loads((BASE / "examples" / (name + ".json")).read_text(encoding="utf8"))
        if verify(report) != 0:
            raise ValueError(f"Rejected sample {name}")
        reports.append(dict(file=name+".json", profile=report["profile"],
                            version=report["rows"][0]["version"], rows=report["rows"],
                            environment=report["environment"], started=report["started_utc"]))
    return reports


HTML = r'''<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Does cancellation reach the tool? | MCP HTTP lab</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#172e37;background:#f3f5f4;font:16px/1.5 system-ui,sans-serif;--teal:#006959;--muted:#47606a;--line:#d6e0df;font-variant-numeric:tabular-nums}
main{max-width:1050px;margin:auto;padding:30px 26px 52px}
header,.flex,.line{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
header{border-bottom:1px solid #b6c8c7;padding-bottom:17px}
small,.tag{font:600 12px/1.6 ui-monospace,monospace;letter-spacing:.07em;text-transform:uppercase;color:var(--teal)}
p{margin:8px 0 0;color:var(--muted);max-width:75ch}
h1{font-size:clamp(34px,5vw,52px);letter-spacing:-.045em;margin:34px 0 14px;line-height:1.08}
h2{margin:0;font-size:24px;letter-spacing:-.03em}
h3{margin:6px 0 15px;font-size:19px;letter-spacing:-.02em}
#cards{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:28px 0 14px}
article,.list{background:white;border:1px solid var(--line);border-radius:14px;overflow:hidden}
article{padding:22px}
.line{display:grid;grid-template-columns:1fr 58px;gap:10px;margin:11px 0;align-items:end}
.line strong{font-size:19px;text-align:right}
.track{height:8px;background:#dfe7e7;border-radius:3px;overflow:hidden;margin-top:5px}
.track i{display:block;background:var(--teal);height:100%}
article p,.note,footer{font-size:14px;color:var(--muted)}
#finding{padding:14px 18px;background:#dcece7;border-radius:9px;font-size:15px;color:#144d41;margin-bottom:35px}
.controls{display:flex;gap:10px;flex-wrap:wrap}
label{font-size:12px;font-weight:600;color:var(--muted)}
select{display:block;max-width:100%;font:inherit;font-size:14px;color:#163139;background:white;border:1px solid #b0c4c5;border-radius:7px;padding:9px 8px;margin-top:3px}
.list{margin:16px 0}
.grid{display:grid;grid-template-columns:minmax(0,1.6fr) repeat(3,1fr);padding:14px 18px;gap:8px;align-items:center;text-align:right;font-weight:600}
.grid span:first-child{text-align:left;overflow-wrap:anywhere}
.head{background:#e5ebeb;color:#304f56;font-size:13px}
summary{cursor:pointer;list-style:none}
summary::-webkit-details-marker{display:none}
summary:hover{background:#f2f8f7}
summary:focus-visible,select:focus-visible{outline:3px solid #137e70;outline-offset:-3px}
summary span:first-child:before{content:"+";color:var(--teal);display:inline-block;width:1em}
details[open] summary span:first-child:before{content:"−"}
details{border-top:1px solid var(--line)}
.group{background:#15353f;color:#fff;padding:10px 18px;font-size:14px}
.group span{color:#c7dfde;font-size:12px}
.low{color:#9d4013}.high{color:var(--teal)}
.view{padding:14px 18px 18px;background:#f2f8f7;overflow-wrap:anywhere}
.view select{font-size:14px}
ol{list-style:none;padding:0;display:flex;flex-wrap:wrap;gap:6px;margin:13px 0}
li{font:13px/1.5 monospace;background:white;border:1px solid #cdddda;padding:4px 8px;border-radius:6px}
li:before{content:attr(data-n);color:#567272;margin-right:6px}
li.match{background:#ccece1}li.write{background:#ffecd8}
footer{border-top:1px solid var(--line);margin-top:24px;padding-top:16px}
@media(max-width:720px){main{padding:20px 14px 32px}#cards{grid-template-columns:1fr}article{padding:17px}
.grid{grid-template-columns:minmax(0,1.55fr) repeat(3,1fr);gap:4px;font-size:13px;padding:12px 9px}
.head{font-size:12px}.group{padding:10px}.controls{gap:7px}
select{font-size:13px;padding:8px 4px}.view{padding:12px}header{gap:5px}.flex{gap:7px}}
@media print{body{background:white}main{padding:0}.controls{display:none}article,details{break-inside:avoid}}
</style>
<main>
<header><small>MCP &nbsp;/&nbsp; Streamable HTTP</small><small id="meta"></small></header>
<h1>Did cancellation reach the tool?</h1>
<p>Every client stopped waiting. The server sometimes kept working. These local tests count notifications that reached the server with the correct request ID, then check whether a temporary SQLite write survived.</p>
<noscript>This offline report needs JavaScript to display the embedded results.</noscript>
<div id="cards"></div>
<div id="finding"></div>
<section>
<div class="flex"><div><h2>Inspect the runs</h2><div id="count" class="note" aria-live="polite"></div></div>
<div class="controls"><label>Client version<select id="client"><option value="all">All versions</option></select></label>
<label>Session ID<select id="session"><option value="all">Both</option><option value="false">None</option><option value="true">Issued</option></select></label></div></div>
<p class="note">The two write columns count markers that remained when cancellation came before or after commit. Expand a row for the server event sequence. Filters apply to the runs below.</p>
<div class="list"><div class="grid head"><span>Mode</span><span>Matched</span><span>Writes<br>before</span><span>Writes<br>after</span></div><div id="runs"></div></div>
<p class="note">The Node controls test abort alone, a mismatched ID and an explicit notice. In observe mode the fixture records a matching notice and lets the write finish. In honor mode it stops pending work.</p>
</section>
<footer>Local simulations only · MCP 2025-11-25 · No live transactions<br>
The counts describe these client builds, timing and fixture policies. They do not establish production failure rates or guarantee that a ping will deliver cancellation. Each input was checked with benchmark.verify before rendering.</footer>
</main>
<script>
const reports=__REPORTS__;
const byId=id=>document.getElementById(id);
const add=(base,tag,txt='',cls='')=>{
 const el=document.createElement(tag);el.className=cls;el.textContent=txt;base.appendChild(el);return el;
};
const ratio=(rows,key)=>rows.length ? rows.filter(r=>r[key]).length+'/'+rows.length : '–';
const title=d=>({typescript:'TypeScript SDK',agno:'Agno',controls:'Node controls'})[d.profile]+' '+d.version;
const all=reports.flatMap(d=>d.rows);
const controls=reports.filter(d=>d.profile==='controls').flatMap(d=>d.rows);
byId('meta').textContent=reports[0].started.slice(0,10)+' · '+all.length+' trials · '+controls.length+' controls';
function card(name,heading,rows,lines,desc){
 const el=add(byId('cards'),'article');
 add(el,'small',name);add(el,'h3',heading);
 for (const [mode,label] of lines){
  const subset=rows.filter(r=>r.mode===mode);
  const line=add(el,'div','','line');
  const column=add(line,'div',label);
  const bar=add(add(column,'div','','track'),'i');
  bar.style.width=100*subset.filter(r=>r.matching).length/subset.length+'%';
  add(line,'strong',ratio(subset,'matching'));
 }
 add(el,'p',desc);
}
card('TypeScript SDK · No session ID','Matching notices at shutdown',
 all.filter(r=>r.driver==='ts-sdk'&&!r.session_id),[['close','Close immediately'],['ping','Ping before close'],['drain','Wait for receipt']],
 'The SDK attempted delivery in each run. With a session ID, immediate close also matched in '+ratio(all.filter(r=>r.driver==='ts-sdk'&&r.session_id&&r.mode==='close'),'matching')+' cases.');
card('Agno · Both session settings','Matching notices by call path',
 all.filter(r=>r.driver==='agno'),[['gather','Scope through gather'],['scope','Direct scope'],['gather-shield','Shielded gather']],
 'The follow-up ping succeeded even when gather lost the notice. Shielding also changes task timing.');
const stopped=all.filter(r=>r.handler==='stopped');
byId('finding').textContent='When the server stopped the handler, '+ratio(stopped.filter(r=>r.barrier==='before'),'marker_rows')+' pending writes survived. Already committed writes remained in '+ratio(stopped.filter(r=>r.barrier==='after'),'marker_rows')+' cases.';
const client=byId('client'),session=byId('session');
reports.forEach((d,i)=>client.add(new Option(title(d),String(i))));
function inspect(el,rows,d){
 const view=add(el,'div','','view');
 const label=add(view,'label','Trial');
 const select=add(label,'select');
 rows.forEach((r,i)=>select.add(new Option((r.session_id?'Session ID':'No session ID')+' · '+r.barrier+' commit · round '+r.round,String(i))));
 const state=add(view,'p','','note'), timeline=add(view,'ol');
 function update(){
  const r=rows[Number(select.value)];
  state.textContent='Client '+r.local+' · handler '+r.handler+' · '+r.marker_rows+' marker row(s) · '+r.elapsed_ms+' ms'+(r.attempted===undefined?'':' · '+r.attempted+' attempted · '+r.acknowledged+' acknowledged');
  timeline.replaceChildren();
  r.events.forEach((s,i)=>add(timeline,'li',s,s==='matching_notice'?'match':s==='marker_committed'?'write':'').dataset.n=i+1);
 }
 select.onchange=update;update();
 add(view,'p','examples/'+d.file+' · '+Object.entries(d.environment).map(([k,v])=>k+' '+v).join(' · '),'note');
}
function render(){
 const root=byId('runs');root.replaceChildren();let n=0;
 reports.forEach((d,i)=>{
  if(client.value!=='all'&&client.value!==String(i))return;
  const rows=d.rows.filter(r=>session.value==='all'||String(r.session_id)===session.value);
  n+=rows.length;
  const groups=new Map();
  rows.forEach(r=>{
   const k=r.mode+(r.mode==='explicit'?' / '+r.notice_policy:'');
   if(!groups.has(k))groups.set(k,[]);groups.get(k).push(r);
  });
  const head=add(root,'div',title(d),'group flex');add(head,'span',rows.length+' trials');
  for(const k of [...groups.keys()].sort()){
   const group=groups.get(k).sort((a,b)=>a.session_id-b.session_id||b.barrier.localeCompare(a.barrier)||a.round-b.round);
   const el=add(root,'details'),sum=add(el,'summary','','grid');
   add(sum,'span',k);add(sum,'span',ratio(group,'matching'),group.every(r=>r.matching)?'high':group.every(r=>!r.matching)?'low':'');
   for(const phase of ['before','after'])add(sum,'span',ratio(group.filter(r=>r.barrier===phase),'marker_rows'));
   el.addEventListener('toggle',()=>{if(el.open&&!el.querySelector('.view'))inspect(el,group,d)});
  }
 });
 byId('count').textContent=n+' of '+all.length+' trials shown';
}
client.onchange=render;session.onchange=render;render();
</script>
</html>'''


if __name__ == "__main__":
    data = json.dumps(read_reports(), separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    (BASE / "Results.html").write_text(HTML.replace("__REPORTS__", data), encoding="utf8")
