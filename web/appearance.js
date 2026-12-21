(() => {
  const key = 'openquest.theme';
  const root = document.documentElement;
  const preference = matchMedia('(prefers-color-scheme: dark)');
  let saved;
  try { saved = localStorage.getItem(key); } catch {}
  function apply() {
    const dark = saved === 'dark' || (saved !== 'light' && preference.matches);
    root.dataset.theme = dark ? 'dark' : 'light';
    document.querySelector('meta[name="theme-color"]').content = dark ? '#101115' : '#fafafc';
    const button = document.getElementById('theme-toggle');
    if (!button) return;
    button.title = dark ? 'Switch to light theme' : 'Switch to dark theme';
    button.setAttribute('aria-label', button.title);
    button.querySelector('span').textContent = dark ? 'Light' : 'Dark';
    window.dispatchEvent(new Event('appearancechange'));
  }
  apply();
  preference.addEventListener('change', apply);
  window.addEventListener('storage', event => {
    if (event.key === key) { saved = event.newValue; apply(); }
  });
  document.addEventListener('DOMContentLoaded', () => {
    const button = document.createElement('button');
    button.type = 'button';
    button.id = 'theme-toggle';
    button.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><g class="sun"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></g><path class="moon" d="M20.5 14A9 9 0 0 1 10 3.5 9 9 0 1 0 20.5 14Z"/></svg><span></span>`;
    document.querySelector('.sidebar nav').after(button);
    button.onclick = () => {
      saved = root.dataset.theme === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem(key, saved); } catch {}
      apply();
    };
    apply();
  });
})();
