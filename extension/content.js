// A green honeycomb floats on the active video. Clicking it offers the download choices.
(() => {
  const QUALITIES = [['best', 'Best quality'], ['1080', 'Up to 1080p'], ['720', 'Up to 720p'],
    ['480', 'Up to 480p'], ['compact', 'Smaller file, 1080p'], ['small', 'Small file, 720p'],
    ['smallest', 'Smallest file, 480p'], ['audio', 'Audio only (MP3)']];

  // A shadow root keeps the page's styles away from the button.
  const host = document.createElement('tornado-stream'); // own tag, so page styles miss it
  host.id = 'tornado-stream';
  host.style.cssText = 'all:initial;position:fixed;z-index:2147483647;display:none';
  const root = host.attachShadow({ mode: 'closed' });
  root.innerHTML = `<style>
    .wrap { font: 600 13px system-ui, sans-serif; display: flex; flex-direction: column; align-items: flex-end; gap: 4px }
    button { border: 0; cursor: pointer; font: inherit; color: #fff }
    #hex { background: none; padding: 0; line-height: 0; filter: drop-shadow(0 2px 4px #000a);
      cursor: grab; touch-action: none; user-select: none }
    #hex:hover { transform: scale(1.1) }
    #hex.drag { cursor: grabbing; transform: scale(1.15) }
    #menu, #note { background: #111; color: #fff; border: 1px solid #16a34a; border-radius: 8px; box-shadow: 0 4px 14px #0009 }
    #menu { display: flex; flex-direction: column; min-width: 180px; max-width: 300px; overflow: hidden }
    #menu button { background: none; text-align: left; padding: 9px 14px }
    #menu button:hover { background: #166534 }
    #note { padding: 6px 10px; max-width: 240px }
    [hidden] { display: none !important }
  </style>
  <div class="wrap">
    <button id="hex" title="Download with Tornado Stream (drag to move)">${TORNADO_ICON}</button>
    <div id="note" hidden></div>
    <div id="menu" hidden></div>
  </div>`;
  const hex = root.getElementById('hex'), menu = root.getElementById('menu'), note = root.getElementById('note');

  let video = null, busy = false;
  const dismissed = new WeakSet();
  let cornerHidden = false;

  // In feeds the page address is not the video's, so look for the post's own link.
  function videoUrl(v) {
    const permalink = /\/(status|video|reel|reels|shorts|videos)\/[\w-]+|\/watch\?v=|\/p\/[\w-]+/;
    if (!permalink.test(location.pathname + location.search)) {
      for (let el = v.parentElement, i = 0; el && el !== document.body && i < 12; el = el.parentElement, i++) {
        const a = [...el.querySelectorAll('a[href]')].find(a => permalink.test(a.href));
        if (a) return a.href;
      }
    }
    return location.href;
  }

  // These sites need the post's address. Elsewhere the video's own file is the sure way
  // to get the one the button is on, even when the page holds several.
  const SITES = /(^|\.)(youtube\.com|youtu\.be|vimeo\.com|dailymotion\.com|facebook\.com|instagram\.com|tiktok\.com|twitter\.com|x\.com|reddit\.com|twitch\.tv)$/;

  function target(v) {
    if (!SITES.test(location.hostname) && /^https?:/.test(v.currentSrc)) {
      return { url: v.currentSrc, referer: location.origin + '/', title: document.title };
    }
    return { url: videoUrl(v) };
  }

  // How much of a video is on screen. Small or hidden ones do not count.
  function visibleArea(v) {
    const r = v.getBoundingClientRect();
    if (r.width < 200 || r.height < 120 || getComputedStyle(v).visibility === 'hidden') return 0;
    return Math.max(0, Math.min(r.right, innerWidth) - Math.max(r.left, 0)) *
      Math.max(0, Math.min(r.bottom, innerHeight) - Math.max(r.top, 0));
  }

  // Many players keep their video inside a shadow root, which a plain search misses.
  let roots = [document], searched = 0;
  function videos() {
    if (Date.now() - searched > 2000) {
      searched = Date.now();
      roots = [document];
      for (let i = 0; i < roots.length; i++) {
        for (const el of roots[i].querySelectorAll('*')) if (el.shadowRoot) roots.push(el.shadowRoot);
      }
    }
    return roots.flatMap(r => [...r.querySelectorAll('video')]);
  }

  // Like IDM: if a stream was detected but no video can be seen, still offer the button.
  let streamSeen = false;
  if (window === top) {
    setInterval(async () => {
      try { streamSeen = (await chrome.runtime.sendMessage({ type: 'streams' })).length > 0; }
      catch { streamSeen = false; } // the extension was reloaded
    }, 2000);
  }
  // A large frame probably holds the player, which gets its own button.
  const hasPlayerFrame = () => [...document.querySelectorAll('iframe')].some(f => visibleArea(f) > 0);

  // The active video is the one playing, or failing that the largest on screen.
  function activeVideo() {
    let best = null, bestScore = 0;
    for (const v of videos()) {
      const area = dismissed.has(v) ? 0 : visibleArea(v);
      const score = area && area + (v.paused ? 0 : 1e9);
      if (score > bestScore) { best = v; bestScore = score; }
    }
    return best;
  }

  function place() {
    // Stay with the same video while its menu or download is showing.
    if (!((busy || !menu.hidden) && video?.isConnected)) {
      const next = activeVideo();
      if (next !== video && !busy) { menu.hidden = note.hidden = true; }
      video = next || (busy ? video : null);
    }
    const r = video?.isConnected && visibleArea(video) && video.getBoundingClientRect();
    // Nothing can be drawn over a video element that is itself full screen.
    const full = document.fullscreenElement;
    const corner = !r && streamSeen && !cornerHidden && !hasPlayerFrame();
    if ((!r && !corner) || full?.tagName === 'VIDEO') { host.style.display = 'none'; return; }
    const parent = full || document.documentElement;
    if (host.parentNode !== parent) parent.appendChild(host);
    host.style.display = 'block';
    if (!dragging) put(r || null);
  }

  // Where the button sits, as a share of the video (or of the window when there is none), so it
  // stays in the same spot when the video is resized. Remembered per website.
  let pos = null; // { x: from the right edge, y: from the top }, both as fractions
  const area = r => r || { top: 0, right: document.documentElement.clientWidth,
    width: document.documentElement.clientWidth, height: innerHeight };
  function put(r) {
    const a = area(r), w = host.offsetWidth, h = host.offsetHeight, cw = document.documentElement.clientWidth;
    let top = pos ? a.top + pos.y * a.height : Math.max(a.top + 8, 8);
    let right = pos ? cw - a.right + pos.x * a.width : Math.max(cw - a.right + 8, 8);
    // Keep the button, and its menu below it, inside the window.
    top = Math.min(Math.max(top, 0), Math.max(innerHeight - h, 0));
    right = Math.min(Math.max(right, 0), Math.max(cw - w, 0));
    host.style.top = top + 'px';
    host.style.right = right + 'px';
  }

  let dragging = false, justDragged = false;
  const KEY = 'hexPos';
  try {
    chrome.storage.local.get(KEY, v => { pos = v?.[KEY]?.[location.hostname] || null; });
  } catch { /* storage not available */ }
  function remember() {
    try {
      chrome.storage.local.get(KEY, v => {
        const all = { ...(v?.[KEY] || {}) };
        if (pos) all[location.hostname] = pos; else delete all[location.hostname];
        chrome.storage.local.set({ [KEY]: all });
      });
    } catch { /* the position just is not kept */ }
  }

  hex.addEventListener('pointerdown', e => {
    if (!e.isTrusted || e.button > 0) return;
    const box = host.getBoundingClientRect(), cw = document.documentElement.clientWidth;
    const start = { x: e.clientX, y: e.clientY, top: box.top, right: cw - box.right };
    let moved = false;
    hex.setPointerCapture(e.pointerId);
    const move = ev => {
      const dx = ev.clientX - start.x, dy = ev.clientY - start.y;
      if (!moved && Math.hypot(dx, dy) < 5) return; // a click, not a drag
      moved = dragging = true;
      hex.classList.add('drag');
      const r = video?.isConnected && visibleArea(video) ? video.getBoundingClientRect() : null, a = area(r);
      const top = Math.min(Math.max(start.top + dy, 0), Math.max(innerHeight - host.offsetHeight, 0));
      const right = Math.min(Math.max(start.right - dx, 0), Math.max(cw - host.offsetWidth, 0));
      host.style.top = top + 'px';
      host.style.right = right + 'px';
      pos = { x: (right - (cw - a.right)) / a.width, y: (top - a.top) / a.height };
    };
    const up = () => {
      hex.removeEventListener('pointermove', move);
      hex.removeEventListener('pointerup', up);
      hex.removeEventListener('pointercancel', up);
      hex.classList.remove('drag');
      if (moved) { justDragged = true; setTimeout(() => { justDragged = false; }, 50); remember(); }
      dragging = false;
    };
    hex.addEventListener('pointermove', move);
    hex.addEventListener('pointerup', up);
    hex.addEventListener('pointercancel', up);
  });

  setInterval(place, 500);
  for (const event of ['scroll', 'resize', 'play', 'fullscreenchange']) {
    addEventListener(event, place, { passive: true, capture: true });
  }

  function say(text) {
    note.textContent = note.title = text;
    note.hidden = !text;
  }

  function finish(text) {
    say(text);
    setTimeout(() => { busy = false; say(''); }, 6000);
  }

  function follow(id) {
    const timer = setInterval(async () => {
      let job;
      try { job = await chrome.runtime.sendMessage({ type: 'status', id }); }
      catch { job = { error: 'Reload this page and try again' }; }
      say(job.error || (job.done && job.state === 'Complete' ? '✔ Saved' : job.message));
      if (!job.done && !job.error) return;
      clearInterval(timer);
      finish(note.textContent);
    }, 1000);
  }

  // The request for the video the button is on. type "download" starts it; "sizes" only measures.
  function requestFor(stream, sizes) {
    // A player fed from memory (blob:) has no address of its own, so use its stream.
    if (stream || !video) return { type: sizes ? 'streamSizes' : 'downloadStream', url: stream };
    return { type: sizes ? 'sizes' : 'download', ...target(video),
      preferStream: !SITES.test(location.hostname) && !/^https?:/.test(video.currentSrc) };
  }

  async function start(quality, stream) {
    menu.hidden = true;
    busy = true;
    say('Starting…');
    try {
      const res = await chrome.runtime.sendMessage({ ...requestFor(stream), quality });
      if (res.error) return finish(res.error);
      follow(res.id);
    } catch { finish('Reload this page and try again'); }
  }

  function item(label, action, box = menu) {
    const b = document.createElement('button');
    b.textContent = label;
    b.addEventListener('click', e => { if (e.isTrusted) action(); }); // ignore clicks faked by the page
    box.append(b);
    return b;
  }
  // Every stream the browser saw, in case the automatic choice is an advert or a trailer.
  const found = document.createElement('div');
  found.style.cssText = 'display:flex;flex-direction:column';
  async function listStreams() {
    let list = [];
    try { list = await chrome.runtime.sendMessage({ type: 'streams' }); } catch { /* reloaded */ }
    found.textContent = '';
    list.slice(0, 5).forEach((s, i) => {
      const name = new URL(s.url).pathname.split('/').pop().slice(-24);
      item(`⬇ Stream ${i + 1}: ${s.master ? 'main ' : ''}${s.kind.split(' ')[0]} ${name}`,
        () => start(undefined, s.url), found);
    });
  }
  // Movies can be many gigabytes, so each choice shows what it will really weigh.
  const sizeLine = document.createElement('div');
  sizeLine.style.cssText = 'padding:6px 14px;font-weight:400;font-size:12px;color:#9ca3af;white-space:normal;overflow-wrap:anywhere';
  menu.append(sizeLine);
  const buttons = {};
  for (const [value, label] of QUALITIES) buttons[value] = item(label, () => start(value));
  const human = n => n >= 1e9 ? (n / 1e9).toFixed(2) + ' GB' : n >= 1e6 ? Math.round(n / 1e6) + ' MB' : Math.round(n / 1e3) + ' KB';

  const measured = new WeakMap(); // video -> { at, res }
  let measuring = 0;
  function showSizes(res) {
    if (!res || res.error || !res.choices) {
      sizeLine.textContent = res?.error ? 'Size unknown: ' + res.error : '';
      return;
    }
    const byKey = Object.fromEntries(res.choices.map(c => [c.quality, c]));
    for (const [value, label] of QUALITIES) {
      const c = byKey[value], b = buttons[value];
      b.hidden = !c; // hidden when it is the same picture as another choice
      if (!c) continue;
      const size = c.bytes ? ' · ' + (c.exact ? '' : '≈ ') + human(c.bytes) : '';
      const convert = !c.download ? ' (converted after download)' : '';
      b.textContent = (c.label || label) + size + convert + (c.recommended ? ' ★ recommended' : '');
      b.disabled = !c.fits;
      b.title = c.fits ? '' : 'Not enough free disk space for this one';
    }
    const big = res.choices.find(c => c.recommended);
    sizeLine.textContent = big ? 'This is a large video. The ★ choice keeps it a reasonable size.' : 'Sizes are measured before downloading.';
  }
  async function measure(stream) {
    const cached = !stream && video && measured.get(video);
    if (cached && Date.now() - cached.at < 600000) return showSizes(cached.res);
    const mine = ++measuring, forVideo = video;
    sizeLine.textContent = 'Measuring sizes…';
    let res;
    try { res = await chrome.runtime.sendMessage({ ...requestFor(stream, true), quality: 'best' }); }
    catch { res = null; }
    if (mine !== measuring) return; // the menu was opened again meanwhile
    if (forVideo && res?.choices) measured.set(forVideo, { at: Date.now(), res });
    showSizes(res);
  }
  item('↺ Reset button position', () => { pos = null; remember(); menu.hidden = true; place(); });
  item('✕ Hide on this video', () => {
    if (video) dismissed.add(video); else cornerHidden = true;
    menu.hidden = true; video = null; place();
  });
  menu.append(found);

  hex.addEventListener('click', e => {
    if (!e.isTrusted || busy || justDragged) return;
    menu.hidden = !menu.hidden;
    if (!menu.hidden) { listStreams(); measure(); }
  });
  // Keep clicks on the button from also pausing or opening the video underneath.
  for (const event of ['click', 'dblclick', 'mousedown', 'mouseup', 'pointerdown', 'pointerup']) {
    host.addEventListener(event, e => e.stopPropagation());
  }
  addEventListener('click', e => { if (e.target !== host) menu.hidden = true; }, true);
})();
