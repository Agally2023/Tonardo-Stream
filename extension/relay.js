// Passes what sniff.js saw to the extension.
addEventListener('message', e => {
  if (e.source !== window || typeof e.data?.tornadoStream !== 'string') return;
  if (!/^https?:/.test(e.data.tornadoStream)) return;
  try {
    chrome.runtime.sendMessage({ type: 'found', url: e.data.tornadoStream, master: e.data.master === true });
  } catch { /* the extension was reloaded */ }
});
