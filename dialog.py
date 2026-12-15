"""The download window, and measuring what aria2 has downloaded."""
import struct

PAGE = """<!doctype html><meta charset="utf-8"><title>Tornado Stream download</title>
<style>
 body{font:13px "Segoe UI",system-ui,sans-serif;margin:0;padding:8px;background:#f0f0f0;color:#111}
 nav button{border:1px solid #bbb;border-bottom:0;background:#e1e1e1;padding:4px 12px}nav button.on{background:#fff;font-weight:600}
 section{background:#fff;border:1px solid #bbb;padding:10px}
 #url{color:#06c;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-bottom:6px}
 table{border-collapse:collapse;width:100%}td{padding:2px 0;vertical-align:top;word-break:break-word}td:first-child{width:120px}
 .blue{color:#00c}
 .bar{height:18px;border:1px solid #999;background:#fff;margin:8px 0;position:relative}
 .bar i{display:block;height:100%;width:0;background:linear-gradient(#7ee07e,#06b025)}
 .bar b{position:absolute;inset:0;text-align:center;font-weight:600;line-height:18px}
 canvas{width:100%;height:16px;border:1px solid #999;display:block}
 .buttons{display:flex;gap:8px;justify-content:flex-end;margin-top:10px;flex-wrap:wrap}
 .buttons button{min-width:96px;padding:5px 12px}
 small{color:#555}[hidden]{display:none!important}
</style>
<nav><button id="t1" class="on">Download status</button><button id="t2">Details</button></nav>
<section id="p1">
 <div id="url"></div>
 <table>
  <tr><td>Status</td><td id="state" class="blue">Finding the video...</td></tr>
  <tr><td>File size</td><td id="size">Measuring...</td></tr>
  <tr><td>Downloaded</td><td id="got">-</td></tr>
  <tr><td>Transfer rate</td><td id="rate">-</td></tr>
  <tr><td>Time left</td><td id="left">-</td></tr>
  <tr><td>Resume capability</td><td class="blue">Yes</td></tr>
 </table>
 <div class="bar"><i id="fill"></i><b id="percent">0%</b></div>
 <small id="partslabel">Parts of the file downloaded</small><canvas id="map" width="200" height="1"></canvas>
 <div id="convrow" hidden><small>Converting</small><div class="bar"><i id="conv"></i><b id="convtext"></b></div></div>
</section>
<section id="p2" hidden><table>
 <tr><td>Name</td><td id="name"></td></tr><tr><td>Page</td><td id="page"></td></tr>
 <tr><td>Saved as</td><td id="file">-</td></tr><tr><td>Last message</td><td id="msg"></td></tr></table></section>
<div class="buttons">
 <button id="copy" hidden>Copy report</button><button id="folder">Open folder</button>
 <button id="toggle">Stop</button><button id="close">Close</button>
</div>
<script>
const id=location.pathname.split('/').pop(), $=i=>document.getElementById(i);
const size=b=>b>=1e9?(b/1e9).toFixed(2)+' GB':b>=1e6?(b/1e6).toFixed(2)+' MB':Math.round(b/1e3)+' KB';
const time=s=>s>=3600?Math.floor(s/3600)+' h '+Math.floor(s%3600/60)+' min':s>=60?Math.floor(s/60)+' min '+Math.floor(s%60)+' s':s+' s';
const clock=t=>new Date(t*1000).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});
const post=(path,body)=>fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
const control=action=>post('/control',{id,action}).then(tick);
let job={}, timer;
for(const n of [1,2]) $('t'+n).onclick=()=>{for(const i of [1,2]){$('p'+i).hidden=i!==n;$('t'+i).className=i===n?'on':''}};
$('toggle').onclick=()=>control(job.done?'resume':'stop');
$('folder').onclick=()=>control('folder');
$('close').onclick=()=>post('/close',{id});
$('copy').onclick=()=>{
  const text=['Tornado Stream '+job.version,'Page: '+job.page,'Streams detected: '+job.streams,job.message,...job.log].join('\\n');
  const box=document.createElement('textarea'); box.value=text; document.body.append(box); box.select();
  document.execCommand('copy'); box.remove(); $('copy').textContent='Copied';
};
function drawMap(percent){
  const c=$('map').getContext('2d'); c.clearRect(0,0,200,1); c.fillStyle='#1e63d6';
  if(job.parts)[...job.parts].forEach((v,i)=>{if(v==='1')c.fillRect(i,0,1,1)});
  else c.fillRect(0,0,percent*2,1);
}
async function tick(){
  clearTimeout(timer);
  try{job=await (await fetch('/status/'+id)).json()}catch{$('state').textContent='Tornado Stream has closed.';return}
  if(job.error){$('state').textContent=job.error;return}
  const percent=job.state==='Complete'?100:job.total_bytes?Math.min(99.99,job.done_bytes*100/job.total_bytes):0;
  document.title=percent.toFixed(0)+'% '+(job.title||'download');
  $('url').textContent=$('page').textContent=job.page; $('name').textContent=job.title||job.page;
  $('state').textContent=job.state==='Downloading'&&job.done_bytes?'Receiving data...':job.state==='Failed'?job.message:job.message;
  $('size').textContent=job.total_bytes?(job.exact?'':'about ')+size(job.total_bytes):'Measuring...';
  if(job.final_bytes&&!job.done)$('size').textContent+=', smaller copy about '+size(job.final_bytes);
  $('got').textContent=job.done_bytes?size(job.done_bytes)+'  ( '+percent.toFixed(2)+' % )':'-';
  $('rate').textContent=job.speed&&!job.done?size(job.speed)+'/sec':'-';
  $('left').textContent=!job.done&&job.left!=null?time(job.left)+'  (finishes about '+clock(job.finish_at)+')':'-';
  $('fill').style.width=percent+'%'; $('percent').textContent=percent.toFixed(0)+'%'; drawMap(percent);
  $('convrow').hidden=!job.convert; $('conv').style.width=job.convert+'%'; $('convtext').textContent=Math.floor(job.convert)+'%';
  $('file').textContent=job.file||'-'; $('msg').textContent=job.message;
  $('toggle').textContent=job.done?'Resume':'Stop'; $('toggle').hidden=job.state==='Complete';
  $('copy').hidden=job.state!=='Failed';
  timer=setTimeout(tick,job.done?3000:700);
}
tick();
</script>"""


def aria2_progress(control):
    """Return (bytes done, total bytes, map of parts) from an aria2 control file, or None.

    Layout: https://aria2.github.io/manual/en/html/technical-notes.html (version 1)."""
    try:
        data = control.read_bytes()
        if data[:2] != b"\x00\x01":
            return None
        offset = 10 + struct.unpack_from(">I", data, 6)[0]  # skip the info hash
        piece, total, _, length = struct.unpack_from(">IQQI", data, offset)
        offset += 24
        bits = data[offset:offset + length]
        if len(bits) != length or not total or not piece:
            return None
        text = bin(int.from_bytes(bits, "big"))[2:].zfill(length * 8)[:-(-total // piece)]
        cells = "".join("1" if "1" in text[i * len(text) // 200:(i + 1) * len(text) // 200 or 1] else "0"
                        for i in range(200))
        return min(total, text.count("1") * piece), total, cells
    except (OSError, struct.error):
        return None
