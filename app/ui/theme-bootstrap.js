/* Run before styles/paint so a saved dark workspace never flashes white. */
(() => {
  const root = document.documentElement;
  const saved = root.dataset.softipTheme;
  const requested = new URLSearchParams(location.search).get('softip_theme');
  root.dataset.softipTheme = ['light', 'dark'].includes(saved) ? saved : requested === 'dark' ? 'dark' : 'light';
})();
