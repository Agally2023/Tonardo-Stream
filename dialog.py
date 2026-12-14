"""The download window: the page it shows, and measuring what aria2 has downloaded."""
import struct

PAGE = """<!doctype html><meta charset="utf-8"><title>Tornado Stream download</title>
<style>
 body{font:14px system-ui,sans-serif;margin:0;padding:16px;background:#111;color:#eee}
 h1{font-size:15px;margin:0 0 10px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 table{border-collapse:collapse;width:100%;margin-bottom:10px}td{padding:2px 0}td:first-child{color:#9ca3af;width:110px}
 label{display:block;margin:8px 0 3px;color:#9ca3af}progress{width:100%;height:14px;accent-color:#22c55e}
 #msg{margin:10px 0;min-height:20px;word-break:break-word;max-height:110px;overflow:auto}
 button{font:inherit;padding:7px 14px;margin-right:6px;border:0;border-radius:6px;background:#166534;color:#fff;cursor:pointer}
 [hidden]{display:none}
</style>
<h1 id="title">Starting...</h1>
<table>
 <tr><td>Status</td><td id="state">Finding the video</td></tr>
 <tr><td>Downloaded</td><td id="size">-</td></tr>
 <tr><td>Speed</td><td id="speed">-</td></tr>
 <tr><td>Time left</td><td id="left">-</td></tr>
</table>
<label>1. Download <span id="p1"></span></label><progress id="down" max="100" value="0"></progress>
<label>2. Convert <span id="p2"></span></label><progress id="conv" max="100" value="0"></progress>
<div id="msg"></div>
<button id="cancel">Cancel</button><button id="folder" hidden>Open folder</button><button id="copy" hidden>Copy report</button>
<script>
const id=location.pathname.split('/').pop(), $=i=>document.getElementById(i);
const size=b=>b>=1e9?(b/1e9).toFixed(2)+' GB':(b/1e6).toFixed(1)+' MB';
const time=s=>s>=3600?Math.floor(s/3600)+' h '+Math.floor(s%3600/60)+' min':s>=60?Math.floor(s/60)+' min '+Math.floor(s%60)+' s':Math.ceil(s)+' s';
const post=path=>fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
let samples=[], job={};
$('cancel').onclick=()=>post('/cancel/'+id);
$('folder').onclick=()=>post('/downloads');
$('copy').onclick=()=>{
  const text=['Tornado Stream '+job.version,'Page: '+job.page,'Streams detected: '+job.streams,job.message,...job.log].join('\\n');
  const box=document.createElement('textarea'); box.value=text; document.body.append(box); box.select();
  document.execCommand('copy'); box.remove(); $('copy').textContent='Copied';
};
async function tick(){
  try{job=await (await fetch('/status/'+id)).json()}catch{$('msg').textContent='Tornado Stream has closed.';return}
  if(job.error){$('msg').textContent=job.error;return}
  const failed=job.message.startsWith('Failed'), stopped=job.message==='Cancelled';
  $('title').textContent=$('title').title=job.title||job.page;
  $('down').value=job.download; $('conv').value=job.convert;
  $('p1').textContent=Math.floor(job.download)+'%'; $('p2').textContent=Math.floor(job.convert)+'%';
  $('state').textContent=failed?'Failed':stopped?'Cancelled':job.done?'Complete':job.message;
  const now=Date.now()/1000, got=job.done_bytes||0;
  if(samples.length&&got<samples.at(-1)[1])samples=[];
  samples.push([now,got]); samples=samples.filter(s=>now-s[0]<=6);
  const rate=samples.length>1?(got-samples[0][1])/(now-samples[0][0]):0;
  if(got)$('size').textContent=size(got)+(job.total_bytes?' of about '+size(job.total_bytes):'');
  const loading=!job.done&&job.download<100;
  $('speed').textContent=loading&&rate>0?size(rate)+'/s':'-';
  $('left').textContent=loading&&rate>0&&job.total_bytes>got?time((job.total_bytes-got)/rate):'-';
  $('msg').textContent=job.done?job.message:'';
  $('cancel').hidden=job.done; $('folder').hidden=!job.done||failed||stopped; $('copy').hidden=!failed;
  if(!job.done)setTimeout(tick,700);
}
tick();
</script>"""


def aria2_progress(control):
    """Return (bytes done, total bytes) from an aria2 control file, or None.

    Layout: https://aria2.github.io/manual/en/html/technical-notes.html (version 1)."""
    try:
        data = control.read_bytes()
        if data[:2] != b"\x00\x01":
            return None
        offset = 10 + struct.unpack_from(">I", data, 6)[0]  # skip the info hash
        piece, total, _, length = struct.unpack_from(">IQQI", data, offset)
        offset += 24
        bits = data[offset:offset + length]
        if len(bits) != length or not total:
            return None
        return min(total, int.from_bytes(bits, "big").bit_count() * piece), total
    except (OSError, struct.error):
        return None
