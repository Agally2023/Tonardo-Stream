const APP = 'http://127.0.0.1:8765';
const OFFLINE = 'Start the downloader app first (start.bat or video_downloader.py).';

async function download(url, quality) {
  quality = quality || (await chrome.storage.local.get('quality')).quality || 'best';
  try {
    const r = await fetch(APP + '/download', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, quality })
    });
    return await r.json();
  } catch { return { error: OFFLINE }; }
}

async function status(id) {
  try { return await (await fetch(APP + '/status/' + encodeURIComponent(id))).json(); }
  catch { return { error: OFFLINE }; }
}

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  if (m.type === 'download') download(m.url, m.quality).then(reply);
  else if (m.type === 'status') status(m.id).then(reply);
  else return;
  return true; // reply is sent later
});

chrome.runtime.onInstalled.addListener(() => chrome.contextMenus.create({
  id: 'dl', title: 'Download this video', contexts: ['link', 'video', 'page']
}));

chrome.contextMenus.onClicked.addListener(async info => {
  // A video's own source is often a blob: address, so fall back to the page.
  const url = [info.linkUrl, info.srcUrl, info.frameUrl, info.pageUrl].find(u => /^https?:/.test(u));
  const res = await download(url);
  chrome.action.setBadgeText({ text: res.error ? '!' : 'OK' });
  setTimeout(() => chrome.action.setBadgeText({ text: '' }), 4000);
});
