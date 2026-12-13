const APP = 'http://127.0.0.1:8765';
const OFFLINE = 'Start the Tornado Stream app first.';

// Like IDM, send the site's cookies so the app is treated like this browser.
async function cookiesFor(urls) {
  const lists = await Promise.all(urls.map(url => chrome.cookies.getAll({ url }).catch(() => [])));
  return lists.flat().slice(0, 200);
}

// Streams seen on the tab, tried if the page link cannot be read. Playlists come first.
// A button inside an embedded player also tries the address of the page around it.
async function fallbacksFor(tabId, url, page) {
  if (tabId === undefined) return [];
  const list = await streams(tabId);
  const found = [...list.filter(s => s.kind !== 'Video file'), ...list.filter(s => s.kind === 'Video file')]
    .filter(s => s.url !== url).slice(0, 3);
  if (page && page !== url) found.push({ url: page });
  return found;
}

async function download(url, quality, extra = {}, tabId, page) {
  quality = quality || (await chrome.storage.local.get('quality')).quality || 'best';
  const fallbacks = await fallbacksFor(tabId, url, page);
  const cookies = await cookiesFor([url, ...fallbacks.map(f => f.url)]);
  try {
    const r = await fetch(APP + '/download', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ userAgent: navigator.userAgent, ...extra, url, quality, fallbacks, cookies })
    });
    return await r.json();
  } catch { return { error: OFFLINE }; }
}

async function status(id) {
  try { return await (await fetch(APP + '/status/' + encodeURIComponent(id))).json(); }
  catch { return { error: OFFLINE }; }
}

// Like IDM, note the video streams each tab loads so they can be saved directly.
const key = tabId => 'tab' + tabId;
let queue = Promise.resolve(); // storage updates must not overlap
const enqueue = task => (queue = queue.then(task).catch(console.error));

async function streams(tabId) {
  await queue;
  return (await chrome.storage.session.get(key(tabId)))[key(tabId)] || [];
}

function kindOf(url, type, size) {
  const path = new URL(url).pathname.toLowerCase();
  if (path.endsWith('.m3u8') || type.includes('mpegurl')) return 'HLS stream';
  if (path.endsWith('.mpd') || type.includes('dash+xml')) return 'DASH stream';
  // Skip the small pieces a stream is made of.
  if (/\.(ts|m4s)$/.test(path) || type.includes('mp2t')) return;
  if ((type.startsWith('video/') || /\.(mp4|webm|mkv|mov|flv)$/.test(path)) && size > 1e6) return 'Video file';
}

// The site that asked for the stream. Chrome calls it initiator, Firefox originUrl.
function pageOf(d) {
  try {
    const { origin } = new URL(d.initiator || d.originUrl);
    return origin.startsWith('http') ? origin + '/' : '';
  } catch { return ''; }
}

chrome.webRequest.onHeadersReceived.addListener(d => {
  if (d.tabId < 0 || d.statusCode >= 300) return;
  const header = name => d.responseHeaders.find(h => h.name.toLowerCase() === name)?.value || '';
  // A partial response states the full size after the slash.
  const size = Number(header('content-range').split('/')[1] || header('content-length'));
  const kind = kindOf(d.url, header('content-type').toLowerCase(), size);
  if (!kind) return;
  enqueue(async () => {
    const list = (await chrome.storage.session.get(key(d.tabId)))[key(d.tabId)] || [];
    if (list.length >= 20 || list.some(s => s.url === d.url)) return;
    list.push({ url: d.url, kind, referer: pageOf(d) });
    await chrome.storage.session.set({ [key(d.tabId)]: list });
    await chrome.action.setBadgeText({ tabId: d.tabId, text: String(list.length) });
  });
}, { urls: ['http://*/*', 'https://*/*'], types: ['xmlhttprequest', 'media', 'other'] }, ['responseHeaders']);

function forget(tabId) {
  enqueue(() => chrome.storage.session.remove(key(tabId)));
}
chrome.webRequest.onBeforeRequest.addListener(d => {
  if (d.tabId < 0) return;
  forget(d.tabId);
  chrome.action.setBadgeText({ tabId: d.tabId, text: '' }).catch(() => {});
}, { urls: ['http://*/*', 'https://*/*'], types: ['main_frame'] });
chrome.tabs.onRemoved.addListener(forget);

async function downloadStream(tabId, url, quality) {
  const list = await streams(tabId);
  // Playlists (HLS, DASH) cover the whole video, so they come before single files.
  const s = url ? list.find(s => s.url === url)
    : list.find(s => s.kind !== 'Video file') || list[0];
  if (!s) return { error: 'No video stream found. Play the video, then try again.' };
  const tab = await chrome.tabs.get(tabId);
  return download(s.url, quality, { referer: s.referer, title: tab.title, userAgent: navigator.userAgent });
}

// Sites whose own page address is the one the app can read.
const SITES = /(^|\.)(youtube\.com|youtu\.be|vimeo\.com|dailymotion\.com|facebook\.com|instagram\.com|tiktok\.com|twitter\.com|x\.com|reddit\.com|twitch\.tv)$/;
const onSite = url => /^https?:/.test(url) && SITES.test(new URL(url).hostname);

// Use the detected playlist when there is one; it is the video the player is loading.
async function downloadVideo(m, tabId, frameId, tabUrl) {
  // The address of an embedded frame (an overlay, an advert) is often refused on its own.
  const page = frameId > 0 && /^https?:/.test(tabUrl) ? tabUrl : undefined;
  if (page && onSite(page) && !onSite(m.url)) return download(page, m.quality, {}, tabId);
  const stream = m.preferStream && (await streams(tabId)).find(s => s.kind !== 'Video file');
  if (!stream) return download(m.url, m.quality, { referer: m.referer, title: m.title }, tabId, page);
  const tab = await chrome.tabs.get(tabId);
  return download(stream.url, m.quality, { referer: stream.referer, title: tab.title }, tabId, page);
}

// Lets the app show whether the extension is installed and talking to it.
let greeted = 0;
function greet() {
  if (Date.now() - greeted < 20000) return;
  greeted = Date.now();
  fetch(APP + '/about', { headers: { 'X-Tornado-Extension': '1' } }).catch(() => { greeted = 0; });
}

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  greet();
  if (m.type === 'download') downloadVideo(m, sender.tab?.id ?? m.tabId, sender.frameId, sender.tab?.url).then(reply);
  else if (m.type === 'status') status(m.id).then(reply);
  else if (m.type === 'streams') streams(m.tabId ?? sender.tab.id).then(reply);
  else if (m.type === 'downloadStream') downloadStream(sender.tab?.id ?? m.tabId, m.url, m.quality).then(reply);
  else return;
  return true; // reply is sent later
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: 'dl', title: 'Download this video', contexts: ['link', 'video', 'page'] });
  greet();
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  // A video's own source is often a blob: address, so fall back to the page.
  const url = [info.linkUrl, info.srcUrl, info.frameUrl, info.pageUrl].find(u => /^https?:/.test(u));
  const res = await download(url, undefined, {}, info.linkUrl ? undefined : tab?.id);
  chrome.action.setBadgeText({ text: res.error ? '!' : 'OK' });
  setTimeout(() => chrome.action.setBadgeText({ text: '' }), 4000);
});
