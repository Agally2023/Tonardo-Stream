const q = document.getElementById('q'), msg = document.getElementById('msg');
const currentTab = async () => (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
const report = res => { msg.textContent = res.error || 'Download started. Files go to Downloads/TornadoStream.'; };

chrome.storage.local.get('quality').then(s => { if (s.quality) q.value = s.quality; });
q.onchange = () => chrome.storage.local.set({ quality: q.value });
document.getElementById('go').onclick = async () => {
  const tab = await currentTab();
  report(await chrome.runtime.sendMessage({ type: 'download', url: tab.url, quality: q.value, title: '', tabId: tab.id }));
};

(async () => {
  const tab = await currentTab();
  const list = await chrome.runtime.sendMessage({ type: 'streams', tabId: tab.id });
  document.getElementById('found').hidden = !list.length;
  for (const s of list) {
    const b = document.createElement('button');
    b.textContent = `⬇ ${s.kind}: ${new URL(s.url).pathname.split('/').pop()}`;
    b.title = s.url;
    b.onclick = async () => report(await chrome.runtime.sendMessage(
      { type: 'downloadStream', tabId: tab.id, url: s.url, quality: q.value }));
    document.getElementById('streams').append(b);
  }
})();
