// Runs inside the page, before the player starts. Many movie sites disguise their
// playlist as a .txt or .jpg file, so look at what comes back rather than at its name.
(() => {
  function check(url, start) {
    if (!start.startsWith('#EXTM3U')) return;
    window.postMessage({ tornadoStream: new URL(url, location.href).href,
      master: start.includes('#EXT-X-STREAM-INF') }, '*');
  }
  const text = bytes => new TextDecoder().decode(bytes.slice(0, 2000));

  const realFetch = window.fetch;
  window.fetch = async function (...args) {
    const response = await realFetch.apply(this, args);
    try {
      // Read only the first piece of a copy; the player gets the original.
      const reader = response.clone().body.getReader();
      reader.read().then(({ value }) => { if (value) check(response.url, text(value)); reader.cancel(); })
        .catch(() => {});
    } catch { /* no body to look at */ }
    return response;
  };

  const realSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (...args) {
    this.addEventListener('load', () => {
      try {
        if (this.responseType === '' || this.responseType === 'text') check(this.responseURL, this.responseText.slice(0, 2000));
        else if (this.responseType === 'arraybuffer') check(this.responseURL, text(this.response));
      } catch { /* not readable */ }
    });
    return realSend.apply(this, args);
  };
})();
