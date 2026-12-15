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
    #hex { background: none; padding: 0; line-height: 0; filter: drop-shadow(0 2px 4px #000a) }
    #hex:hover { transform: scale(1.1) }
    #menu, #note { background: #111; color: #fff; border: 1px solid #16a34a; border-radius: 8px; box-shadow: 0 4px 14px #0009 }
    #menu { display: flex; flex-direction: column; min-width: 180px; overflow: hidden }
    #menu button { background: none; text-align: left; padding: 9px 14px }
    #menu button:hover { background: #166534 }
    #note { padding: 6px 10px; max-width: 240px }
    [hidden] { display: none !important }
  </style>
  <div class="wrap">
    <button id="hex" title="Download with Tornado Stream">${TORNADO_ICON}</button>
    <div id="note" hidden></div>
    <div id="menu" hidden></div>
  </div>`;
  const hex = root.getElementById('hex'), menu = root.getElementById('menu'), note = root.getElementById('note');

  let video = null, busy = false;
  // The button can be dragged off the part of the picture it covers, and stays there.
  let offset = { x: 0, y: 0 }, dragging = false, justDragged = false;
  try { chrome.storage.local.get('hexOffset').then(r => { if (r.hexOffset) offset = r.hexOffset; }); } catch { /* reloaded */ }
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

  // The name of the video: the page's own heading when it has one, as the tab title is often
  // full of advertising. Frames inside a page only know their own, unhelpful, title.
  function pageTitle() {
    if (window !== top) return '';
    const meta = document.querySelector('meta[property="og:title"], meta[name="twitter:title"]');
    const heading = document.querySelector('h1');
    return [meta && meta.content, heading && heading.textContent, document.title]
      .map(t => (t || '').trim()).find(t => t.length > 2 && t.length < 200) || '';
  }

  function target(v) {
    if (!SITES.test(location.hostname) && /^https?:/.test(v.currentSrc)) {
      return { url: v.currentSrc, referer: location.origin + '/', title: pageTitle() };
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
    const wide = document.documentElement.clientWidth;
    const top = (r ? Math.max(r.top + 8, 8) : 8) + offset.y;
    const right = (r ? Math.max(wide - r.right + 8, 8) : 8) - offset.x;
    host.style.top = Math.min(Math.max(top, 0), innerHeight - 48) + 'px';
    host.style.right = Math.min(Math.max(right, 0), wide - 48) + 'px';
  }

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

  async function start(quality, stream) {
    menu.hidden = true;
    busy = true;
    say('Starting…');
    try {
      // A player fed from memory (blob:) has no address of its own, so use its stream.
      const request = stream || !video ? { type: 'downloadStream', url: stream } : {
        type: 'download', title: pageTitle(), ...target(video),
        preferStream: !SITES.test(location.hostname) && !/^https?:/.test(video.currentSrc)
      };
      const res = await chrome.runtime.sendMessage({ ...request, quality });
      if (res.error) return finish(res.error);
      follow(res.id);
    } catch { finish('Reload this page and try again'); }
  }

  function item(label, action, box = menu) {
    const b = document.createElement('button');
    b.textContent = label;
    b.addEventListener('click', e => { if (e.isTrusted) action(); }); // ignore clicks faked by the page
    box.append(b);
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
  item('⬇ Download (the size set in the app)', () => start('default'));
  for (const [value, label] of QUALITIES) item(label, () => start(value));
  item('✕ Hide on this video', () => {
    if (video) dismissed.add(video); else cornerHidden = true;
    menu.hidden = true; video = null; place();
  });
  menu.append(found);

  hex.addEventListener('pointerdown', e => {
    if (!e.isTrusted || e.button !== 0) return;
    const from = { x: e.clientX, y: e.clientY, was: { ...offset } };
    hex.setPointerCapture(e.pointerId);
    const move = m => {
      const dx = m.clientX - from.x, dy = m.clientY - from.y;
      if (!dragging && Math.hypot(dx, dy) < 5) return; // a click, not a drag
      dragging = true;
      menu.hidden = true;
      offset = { x: from.was.x + dx, y: from.was.y + dy };
      place();
    };
    const up = () => {
      hex.removeEventListener('pointermove', move);
      hex.removeEventListener('pointerup', up);
      if (!dragging) return;
      dragging = false;
      justDragged = true; // the click that ends a drag must not open the menu
      setTimeout(() => { justDragged = false; }, 0);
      try { chrome.storage.local.set({ hexOffset: offset }); } catch { /* reloaded */ }
    };
    hex.addEventListener('pointermove', move);
    hex.addEventListener('pointerup', up);
  });
  hex.addEventListener('click', e => {
    if (!e.isTrusted || busy || justDragged) return;
    menu.hidden = !menu.hidden;
    if (!menu.hidden) listStreams();
  });
  // Keep clicks on the button from also pausing or opening the video underneath.
  for (const event of ['click', 'dblclick', 'mousedown', 'mouseup', 'pointerdown', 'pointerup']) {
    host.addEventListener(event, e => e.stopPropagation());
  }
  addEventListener('click', e => { if (e.target !== host) menu.hidden = true; }, true);
})();
