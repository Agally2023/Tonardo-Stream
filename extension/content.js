(() => {
  const button = document.createElement('button');
  button.id = 'vd-button';
  button.style.cssText = 'position:fixed;z-index:2147483647;display:none;background:#2563eb;color:#fff;' +
    'border:0;border-radius:6px;padding:8px 12px;font:600 13px system-ui,sans-serif;cursor:pointer;' +
    'box-shadow:0 2px 8px #0008';
  let video = null, busy = false;
  const label = '⬇ Download video';
  button.textContent = label;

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

  // Sites lay controls over the video, so check everything under the pointer.
  document.addEventListener('mousemove', e => {
    if (busy || e.target === button) return;
    const v = document.elementsFromPoint(e.clientX, e.clientY).find(el => el.tagName === 'VIDEO');
    const r = v && v.getBoundingClientRect();
    if (!r || r.width < 200 || r.height < 120) { button.style.display = 'none'; return; }
    if (v !== video) { video = v; button.textContent = label; }
    (document.fullscreenElement || document.documentElement).appendChild(button);
    button.style.display = 'block';
    button.style.top = Math.max(r.top + 8, 8) + 'px';
    button.style.left = Math.max(r.right - button.offsetWidth - 8, 8) + 'px';
  }, { passive: true, capture: true });

  addEventListener('scroll', () => { if (!busy) button.style.display = 'none'; }, { passive: true, capture: true });

  function finish(text) {
    button.textContent = text;
    button.title = text;
    setTimeout(() => { busy = false; button.textContent = label; button.style.display = 'none'; }, 5000);
  }

  button.addEventListener('click', async e => {
    e.preventDefault(); e.stopPropagation();
    if (busy || !e.isTrusted) return; // ignore clicks faked by the page
    busy = true;
    button.textContent = 'Starting…';
    try {
      const res = await chrome.runtime.sendMessage({ type: 'download', url: videoUrl(video) });
      if (res.error) return finish(res.error);
      follow(res.id, true);
    } catch { finish('Reload this page and try again'); }
  });

  function follow(id, mayRetry) {
    const timer = setInterval(async () => {
        const job = await chrome.runtime.sendMessage({ type: 'status', id });
        const failed = job.error || job.message.startsWith('Failed');
        button.textContent = job.error || (failed ? 'Download failed' : job.done ? '✔ Saved' : job.message);
        if (!job.done && !job.error) return;
        clearInterval(timer);
        // The page link did not work, so try the video stream the browser saw.
        if (failed && !job.error && mayRetry) {
          const res = await chrome.runtime.sendMessage({ type: 'downloadStream' });
          if (res.id) return follow(res.id, false);
        }
        finish(button.textContent);
        button.title = job.message || job.error;
      }, 1000);
  }
})();
