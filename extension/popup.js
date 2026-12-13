const q = document.getElementById('q'), msg = document.getElementById('msg');
chrome.storage.local.get('quality').then(s => { if (s.quality) q.value = s.quality; });
q.onchange = () => chrome.storage.local.set({ quality: q.value });
document.getElementById('go').onclick = async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const res = await chrome.runtime.sendMessage({ type: 'download', url: tab.url, quality: q.value });
  msg.textContent = res.error || 'Download started. Files go to Downloads/VideoDownloader.';
};
