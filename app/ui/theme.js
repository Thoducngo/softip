/* Synchronize appearance across the independently hosted module frames. */
(() => {
  const root = document.documentElement;
  const dashboard = document.body.classList.contains('softip-dashboard');
  const button = document.getElementById('themeToggle');
  const status = document.getElementById('themeStatus');
  const valid = value => value === 'light' || value === 'dark';
  let theme = root.dataset.softipTheme === 'dark' ? 'dark' : 'light';
  let saveQueue = Promise.resolve();
  let saveSerial = 0;
  const moon = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.4 13.2A8.6 8.6 0 0 1 10.8 3.6a8.6 8.6 0 1 0 9.6 9.6Z"/></svg>';
  const sun = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></svg>';
  const frameOrigin = frame => frame.hasAttribute('src') ? new URL(frame.src).origin : null;
  const send = frame => {
    const origin = frameOrigin(frame);
    if (origin) frame.contentWindow?.postMessage({type: 'softip-color-theme', theme}, origin);
  };
  function apply(value) {
    theme = value;
    root.dataset.softipTheme = theme;
    document.querySelector('meta[name="color-scheme"]')?.setAttribute('content', theme);
    if (button) {
      const label = theme === 'dark' ? 'Chuyển giao diện sáng' : 'Chuyển giao diện tối';
      button.setAttribute('aria-label', label);
      button.setAttribute('aria-pressed', String(theme === 'dark'));
      button.title = label;
      button.innerHTML = theme === 'dark' ? sun : moon;
    }
    if (dashboard) document.querySelectorAll('iframe.frame').forEach(send);
  }
  apply(theme);
  if (dashboard) {
    document.querySelectorAll('iframe.frame').forEach(frame => frame.addEventListener('load', () => send(frame)));
    window.addEventListener('message', event => {
      if (event.data?.type !== 'softip-color-theme-ready') return;
      const frame = [...document.querySelectorAll('iframe.frame')].find(item =>
        item.contentWindow === event.source && frameOrigin(item) === event.origin);
      if (frame) send(frame);
    });
    button?.addEventListener('click', () => {
      const value = theme === 'dark' ? 'light' : 'dark';
      const serial = ++saveSerial;
      apply(value);
      if (status) {status.textContent = ''; status.classList.remove('error');}
      saveQueue = saveQueue.catch(() => {}).then(async () => {
        try {
          const response = await fetch('/api/ui-preferences', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({theme: value}),
          });
          if (!response.ok) throw Error('save');
          if (status && serial === saveSerial) status.textContent = value === 'dark' ? 'Đã lưu giao diện tối.' : 'Đã lưu giao diện sáng.';
        } catch (_) {
          if (status && serial === saveSerial) {
            status.textContent = 'Đã đổi giao diện nhưng chưa lưu được lựa chọn. Anh thử chuyển lại nhé.';
            status.classList.add('error');
          }
        }
      });
    });
  } else if (window.parent !== window) {
    let parentOrigin = null;
    try {parentOrigin = new URL(location.ancestorOrigins?.[0] || document.referrer).origin;} catch (_) {}
    if (parentOrigin) {
      window.addEventListener('message', event => {
        if (event.source === window.parent && event.origin === parentOrigin &&
            event.data?.type === 'softip-color-theme' && valid(event.data.theme)) apply(event.data.theme);
      });
      window.parent.postMessage({type: 'softip-color-theme-ready'}, parentOrigin);
    }
  }
})();
