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
  const found = list.filter(s => s.url !== url).slice(0, 3);
  if (page && page !== url) found.push({ url: page });
  return found;
}

async function download(url, quality, extra = {}, tabId, page, path = '/download') {
  quality = quality || (await chrome.storage.local.get('quality')).quality || 'best';
  const fallbacks = await fallbacksFor(tabId, url, page);
  const cookies = await cookiesFor([url, ...fallbacks.map(f => f.url)]);
  try {
    const r = await fetch(APP + path, {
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
  return ordered((await chrome.storage.session.get(key(tabId)))[key(tabId)] || []);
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

// Adds a stream to the tab's list, or notes that a known one is the main playlist.
function remember(tabId, stream) {
  enqueue(async () => {
    const list = (await chrome.storage.session.get(key(tabId)))[key(tabId)] || [];
    const known = list.find(s => s.url === stream.url);
    if (known) {
      if (stream.master) Object.assign(known, { kind: stream.kind, master: true });
    } else {
      // When full, a playlist is worth more than an old single file.
      if (list.length >= 20) {
        const spare = list.findIndex(s => s.kind === 'Video file');
        if (spare < 0 || stream.kind === 'Video file') return;
        list.splice(spare, 1);
      }
      list.push(stream);
    }
    await chrome.storage.session.set({ [key(tabId)]: list });
    await chrome.action.setBadgeText({ tabId, text: String(list.length) });
  });
}

// The player's own request details. Sites often refuse a download that lacks them.
const sent = new Map();
const web = { urls: ['http://*/*', 'https://*/*'], types: ['xmlhttprequest', 'media', 'other'] };
// Chrome hides Referer and Origin unless asked for them; Firefox has no such option.
const extra = chrome.webRequest.OnSendHeadersOptions?.EXTRA_HEADERS;
chrome.webRequest.onSendHeaders.addListener(d => {
  const header = name => d.requestHeaders.find(h => h.name.toLowerCase() === name)?.value || '';
  sent.set(d.url, { referer: header('referer'), origin: header('origin') });
  if (sent.size > 300) sent.delete(sent.keys().next().value);
}, web, extra ? ['requestHeaders', extra] : ['requestHeaders']);

chrome.webRequest.onHeadersReceived.addListener(d => {
  if (d.tabId < 0 || d.statusCode >= 300) return;
  const header = name => d.responseHeaders.find(h => h.name.toLowerCase() === name)?.value || '';
  // A partial response states the full size after the slash.
  const size = Number(header('content-range').split('/')[1] || header('content-length'));
  const kind = kindOf(d.url, header('content-type').toLowerCase(), size);
  if (!kind) return;
  remember(d.tabId, { url: d.url, kind, referer: sent.get(d.url)?.referer || pageOf(d), origin: sent.get(d.url)?.origin || '' });
}, web, ['responseHeaders']);

// Main playlists first, then other playlists, then single files.
const rank = s => s.master ? 0 : s.kind !== 'Video file' ? 1 : 2;
const ordered = list => [...list].sort((a, b) => rank(a) - rank(b));

function forget(tabId) {
  enqueue(() => chrome.storage.session.remove(key(tabId)));
}
chrome.webRequest.onBeforeRequest.addListener(d => {
  if (d.tabId < 0) return;
  forget(d.tabId);
  chrome.action.setBadgeText({ tabId: d.tabId, text: '' }).catch(() => {});
}, { urls: ['http://*/*', 'https://*/*'], types: ['main_frame'] });
chrome.tabs.onRemoved.addListener(forget);

async function downloadStream(tabId, url, quality, path) {
  const list = await streams(tabId);
  // Playlists (HLS, DASH) cover the whole video, so they come before single files.
  const s = url ? list.find(s => s.url === url) : list[0];
  if (!s) return { error: 'No video stream found. Play the video, then try again.' };
  const tab = await chrome.tabs.get(tabId);
  return download(s.url, quality, { referer: s.referer, origin: s.origin, title: tab.title, userAgent: navigator.userAgent }, undefined, undefined, path);
}

// Sites whose own page address is the one the app can read.
const SITES = /(^|\.)(youtube\.com|youtu\.be|vimeo\.com|dailymotion\.com|facebook\.com|instagram\.com|tiktok\.com|twitter\.com|x\.com|reddit\.com|twitch\.tv)$/;
const onSite = url => /^https?:/.test(url) && SITES.test(new URL(url).hostname);

// Use the detected playlist when there is one; it is the video the player is loading.
async function downloadVideo(m, tabId, frameId, tabUrl, path) {
  // The address of an embedded frame (an overlay, an advert) is often refused on its own.
  const page = frameId > 0 && /^https?:/.test(tabUrl) ? tabUrl : undefined;
  if (page && onSite(page) && !onSite(m.url)) return download(page, m.quality, {}, tabId, undefined, path);
  const stream = m.preferStream && (await streams(tabId)).find(s => s.kind !== 'Video file');
  if (!stream) return download(m.url, m.quality, { referer: m.referer, title: m.title }, tabId, page, path);
  const tab = await chrome.tabs.get(tabId);
  return download(stream.url, m.quality, { referer: stream.referer, origin: stream.origin, title: tab.title }, tabId, page, path);
}

// Lets the app show whether the extension is installed and talking to it. The app also
// says which version of the extension it has put on disk; reload to pick up a newer one.
let greeted = 0;
const newer = (a, b) => a.localeCompare(b, undefined, { numeric: true }) > 0;
async function greet() {
  if (Date.now() - greeted < 20000) return;
  greeted = Date.now();
  try {
    const about = await (await fetch(APP + '/about', { headers: { 'X-Tornado-Extension': '1' } })).json();
    const version = about.extensionVersion;
    if (!version || !newer(version, chrome.runtime.getManifest().version)) return;
    // At most every ten minutes, so a copy that was not updated does not keep reloading.
    const { reloaded = {} } = await chrome.storage.local.get('reloaded');
    if (reloaded.version === version && Date.now() - reloaded.at < 600000) return;
    await chrome.storage.local.set({ reloaded: { version, at: Date.now() } });
    chrome.runtime.reload();
  } catch { greeted = 0; }
}

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  greet();
  if (m.type === 'found') {
    if (sender.tab) remember(sender.tab.id, { url: m.url, kind: 'HLS stream', master: m.master,
      referer: sent.get(m.url)?.referer || (sender.url ? new URL(sender.url).origin + '/' : ''),
      origin: sent.get(m.url)?.origin || '' });
    return;
  }
  // "sizes" asks the app what each quality would weigh, for the same video and with the same fallbacks.
  if (m.type === 'download' || m.type === 'sizes') {
    downloadVideo(m, sender.tab?.id ?? m.tabId, sender.frameId, sender.tab?.url, m.type === 'sizes' ? '/formats' : '/download').then(reply);
  }
  else if (m.type === 'status') status(m.id).then(reply);
  else if (m.type === 'streams') streams(m.tabId ?? sender.tab.id).then(reply);
  else if (m.type === 'downloadStream' || m.type === 'streamSizes') {
    downloadStream(sender.tab?.id ?? m.tabId, m.url, m.quality, m.type === 'streamSizes' ? '/formats' : '/download').then(reply);
  }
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
