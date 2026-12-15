"""The main window, laid out like a download manager."""

PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="/icon.ico">
<title>Tornado Stream</title>
<style>
 *{box-sizing:border-box}
 body{font:13px "Segoe UI",system-ui,sans-serif;margin:0;height:100vh;display:flex;flex-direction:column;background:#f0f0f0;color:#111}
 header{display:flex;flex-wrap:wrap;gap:2px;padding:6px;border-bottom:1px solid #bbb}
 header button{border:1px solid transparent;background:none;width:86px;padding:4px;cursor:pointer;border-radius:3px}
 header button:hover:enabled{border-color:#8ab;background:#dcebfa}header button:disabled{opacity:.35;cursor:default}
 header span{display:block;font-size:24px;line-height:30px}
 #status{padding:3px 8px;background:#fff8d6;border-bottom:1px solid #e0d28a}
 main{flex:1;display:flex;min-height:0}
 aside{width:165px;background:#fff;border-right:1px solid #bbb;padding:6px;flex:none}
 aside div{padding:4px 8px;cursor:pointer;border-radius:3px}aside div.on{background:#cce4ff;font-weight:600}aside .sub{padding-left:22px}
 .list{flex:1;overflow:auto;background:#fff}
 table{border-collapse:collapse;width:100%;table-layout:fixed}
 th{position:sticky;top:0;background:#f7f7f7;text-align:left;font-weight:400;border-right:1px solid #ddd;border-bottom:1px solid #bbb}
 th,td{padding:3px 8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 tbody tr{cursor:default}tbody tr.on{background:#cce4ff}
 #empty{padding:24px;color:#666;text-align:center}
 dialog{width:440px;max-width:95vw;border:1px solid #888;border-radius:6px;padding:14px}
 dialog input,dialog select{width:100%;padding:7px;margin:4px 0;font:inherit}
 dialog button{padding:6px 14px;margin:4px 4px 0 0}
 fieldset{margin:8px 0;border:1px solid #ccc}code{word-break:break-all}[hidden]{display:none!important}
 @media(max-width:640px){aside{width:120px}.wide{display:none}}
</style>
<header>
 <button id="add"><span>🔗</span>Add URL</button>
 <button id="resume" disabled><span>▶️</span>Resume</button>
 <button id="stop" disabled><span>⏹️</span>Stop</button>
 <button id="stopall"><span>🛑</span>Stop All</button>
 <button id="shrink" disabled><span>🗜️</span>Make Smaller</button>
 <button id="delete" disabled><span>🗑️</span>Delete</button>
 <button id="clear"><span>🧹</span>Delete Completed</button>
 <button id="folder"><span>📂</span>Open Folder</button>
 <button id="opts"><span>⚙️</span>Options</button>
</header>
<div id="status"><span id="ext">Browser button: checking...</span> <span id="newversion"></span></div>
<main>
 <aside id="cats"></aside>
 <div class="list">
  <table><thead><tr><th style="width:34%">File Name</th><th style="width:11%">Size</th><th style="width:13%">Status</th>
   <th style="width:14%">Time left</th><th style="width:13%">Transfer rate</th><th class="wide" style="width:15%">Last Try</th></tr></thead>
  <tbody id="rows"></tbody></table>
  <div id="empty">No downloads yet. Click the green honeycomb on a video, or Add URL.</div>
 </div>
</main>
<dialog id="addbox">
 <b>Add URL</b>
 <input id="url" type="url" placeholder="Paste a video link">
 <select id="q">
  <option value="best">Best quality</option><option value="1080">Up to 1080p</option>
  <option value="720">Up to 720p</option><option value="480">Up to 480p</option>
  <option value="compact">Smaller file, 1080p (about 1.2 GB per hour)</option>
  <option value="small">Small file, 720p (about 600 MB per hour)</option>
  <option value="smallest">Smallest file, 480p (about 300 MB per hour)</option>
  <option value="audio">Audio only</option></select>
 <div id="sizenote" style="font-size:12px;color:#555;min-height:1.3em"></div>
 <button id="go">Start Download</button><button id="check">Check sizes</button><button onclick="addbox.close()">Cancel</button>
</dialog>
<dialog id="shrinkbox">
 <b>Make a smaller copy</b>
 <div id="shrinkname"></div>
 <select id="level">
  <option value="compact">1080p (about 1.2 GB per hour of video)</option>
  <option value="small" selected>720p (about 600 MB per hour of video)</option>
  <option value="smallest">480p (about 300 MB per hour of video)</option></select>
 <p>The original is kept. A long movie can take a while to convert.</p>
 <button id="doshrink">Start</button><button onclick="shrinkbox.close()">Cancel</button>
</dialog>
<dialog id="optbox">
 <fieldset><legend>Browser button</legend>
  <div id="setup"><ol><li>Open <code>chrome://extensions</code> (Edge: <code>edge://extensions</code>).</li>
  <li>Turn on <b>Developer mode</b>.</li><li>Click <b>Load unpacked</b> and choose this folder:<br><code id="extfolder"></code></li>
  <li>Reload your video pages.</li></ol></div>
  <button onclick="post('/folder')">Open the extension folder</button></fieldset>
 <fieldset><legend>Update</legend>
  <div id="version">Version</div>
  <button onclick="check()">Check for updates</button><button id="install" hidden onclick="install()">Download and install</button>
  <div id="upd"></div></fieldset>
 <fieldset id="account" hidden><legend>Account</legend>
  <div id="who"></div>
  <div id="login">
   <input id="email" type="email" placeholder="Email" autocomplete="username">
   <input id="password" type="password" placeholder="Password" autocomplete="current-password">
   <button onclick="auth('/login')">Sign in</button><button onclick="auth('/signup')">Create account</button></div>
  <button id="logout" onclick="auth('/logout')">Sign out</button>
  <div id="history"></div></fieldset>
 <button onclick="optbox.close()">Close</button><button onclick="post('/quit')">Exit Tornado Stream</button>
</dialog>
<script>
const $=id=>document.getElementById(id);
const post=(path,body={})=>fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(r=>r.json());
const size=b=>!b?'':b>=1e9?(b/1e9).toFixed(2)+' GB':b>=1e6?(b/1e6).toFixed(2)+' MB':Math.round(b/1e3)+' KB';
const time=s=>s>=3600?Math.floor(s/3600)+' h '+Math.floor(s%3600/60)+' min':s>=60?Math.floor(s/60)+' min '+Math.floor(s%60)+' s':s+' s';
const CATS=[['all','📁 All Downloads',j=>true],['video','🎬 Video',j=>j.quality!=='audio',1],['music','🎵 Music',j=>j.quality==='audio',1],
  ['open','⏳ Unfinished',j=>j.state!=='Complete'],['done','✅ Finished',j=>j.state==='Complete']];
let list=[], selected=null, category='all';
const current=()=>list.find(j=>j.id===selected);
const act=(action,id=selected)=>post('/control',{id,action}).then(refresh);
function draw(){
  $('cats').replaceChildren(...CATS.map(([key,label,test,sub])=>{
    const d=document.createElement('div'); d.textContent=label+' ('+list.filter(test).length+')';
    d.className=(sub?'sub ':'')+(key===category?'on':''); d.onclick=()=>{category=key;draw()}; return d}));
  const shown=list.filter(CATS.find(c=>c[0]===category)[2]);
  $('empty').hidden=shown.length>0;
  $('rows').replaceChildren(...shown.map(j=>{
    const tr=document.createElement('tr'); if(j.id===selected)tr.className='on';
    const percent=j.total_bytes?(j.done_bytes*100/j.total_bytes).toFixed(1)+'%':'';
    const status=j.state==='Downloading'&&percent?percent:j.state==='Converting'?'Converting '+Math.floor(j.convert)+'%':j.state;
    for(const [value,cls] of [[j.title||j.page],[(j.total_bytes&&!j.exact?'~':'')+size(j.total_bytes)],[status],
        [j.left!=null&&!j.done?time(j.left):''],[j.speed&&!j.done?size(j.speed)+'/sec':''],[new Date(j.tried*1000).toLocaleString([],{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}),'wide']]){
      const td=document.createElement('td'); td.textContent=td.title=value; if(cls)td.className=cls; tr.append(td)}
    tr.onclick=()=>{selected=j.id;draw()};
    tr.ondblclick=()=>post('/open-dialog',{id:j.id});
    return tr}));
  const j=current();
  $('resume').disabled=!j||!j.done||j.state==='Complete'; $('stop').disabled=!j||j.done; $('delete').disabled=!j;
  $('shrink').disabled=!j||j.state!=='Complete'||j.quality==='audio'||!j.file;
}
async function refresh(){
  try{list=(await (await fetch('/downloads.json')).json()).downloads}catch{return}
  if(!current())selected=null;
  draw();
}
$('add').onclick=()=>{$('addbox').showModal();$('url').focus()};
$('go').onclick=async()=>{
  const url=$('url').value.trim(); if(!url)return;
  const d=await post('/download',{url,quality:$('q').value});
  if(d.error){alert(d.error);return}
  $('url').value=''; $('addbox').close(); selected=d.id; refresh(); post('/open-dialog',{id:d.id});
};
// A movie can be many gigabytes. This measures each quality first, so the choice is an informed one.
const plainChoices=$('q').innerHTML;
$('url').addEventListener('input',()=>{$('q').innerHTML=plainChoices;$('sizenote').textContent=''});
$('check').onclick=async()=>{
  const url=$('url').value.trim(); if(!url)return;
  $('check').disabled=true; $('sizenote').textContent='Measuring sizes… this can take a few seconds.';
  try{
    const d=await post('/formats',{url});
    if(d.error){$('sizenote').textContent=d.error;return}
    const keep=$('q').value;
    $('q').innerHTML=d.choices.map(c=>'<option value="'+c.quality+'"'+(c.fits?'':' disabled')+'>'+c.label+
      (c.bytes?' - '+(c.exact?'':'about ')+size(c.bytes):'')+(c.download?'':' (converted after download)')+
      (c.recommended?' - recommended':'')+(c.fits?'':' - not enough disk space')+'</option>').join('')+
      '<option value="audio">Audio only</option>';
    const pick=d.choices.find(c=>c.recommended)||d.choices.find(c=>c.quality===keep&&c.fits)||d.choices.find(c=>c.fits);
    if(pick)$('q').value=pick.quality;
    $('sizenote').textContent=d.choices.some(c=>c.recommended)?'This is a large video. The recommended choice keeps it a reasonable size.':
      'Free space on this computer: '+size(d.free);
  }catch{$('sizenote').textContent='Could not measure the sizes.'}
  finally{$('check').disabled=false}
};
$('shrink').onclick=()=>{const j=current(); if(!j)return;
  $('shrinkname').textContent=(j.title||j.page)+' is '+size(j.total_bytes); $('shrinkbox').showModal()};
$('doshrink').onclick=()=>{$('shrinkbox').close(); act($('level').value)};
$('resume').onclick=()=>act('resume'); $('stop').onclick=()=>act('stop');
$('delete').onclick=()=>{const j=current(); if(j&&confirm('Remove "'+(j.title||j.page)+'" from the list? Unfinished data is deleted. A finished file is kept.'))act('delete')};
$('stopall').onclick=()=>act('stopall',''); $('clear').onclick=()=>act('clear','');
$('folder').onclick=()=>act('folder','');
$('opts').onclick=()=>{$('optbox').showModal(); me()};
async function check(){
  $('upd').textContent='Checking...';
  const u=await (await fetch('/update')).json();
  if(u.error){$('upd').textContent=u.error;return}
  $('version').textContent='Version '+u.current;
  $('upd').textContent=u.newer?'Version '+u.latest+' is available.':'You have the latest version.';
  $('newversion').textContent=u.newer?'Version '+u.latest+' is available: open Options to update.':'';
  $('install').hidden=!(u.newer&&u.install);
  if(u.newer&&!u.install)$('upd').textContent+=' Get it from '+u.page;
}
async function install(){
  $('install').hidden=true; await post('/update');
  const t=setInterval(async()=>{const s=await (await fetch('/progress')).json();
    $('upd').textContent=s.message; if(s.message.startsWith('Failed'))clearInterval(t)},1000);
}
async function me(){
  const m=await (await fetch('/me')).json(); if(!m.enabled)return;
  $('account').hidden=false; $('login').hidden=!!m.email; $('logout').hidden=!m.email;
  $('who').textContent=m.email?'Signed in as '+m.email:'Sign in to download';
  $('history').replaceChildren(...m.history.map(h=>{const d=document.createElement('div'); d.textContent=h.title; return d}));
}
async function auth(path){
  const d=await post(path,{email:$('email').value,password:$('password').value});
  $('password').value=''; if(d.error||d.message)alert(d.error||d.message); me();
}
async function extension(){
  const a=await (await fetch('/about')).json();
  $('ext').textContent=a.extension?'Browser button: connected':'Browser button: not connected yet (see Options)';
  $('setup').hidden=a.extension; $('extfolder').textContent=a.folder;
}
extension(); setInterval(extension,3000); check(); refresh(); setInterval(refresh,1000);
</script>"""
