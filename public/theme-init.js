// Apply the saved or system theme before React mounts, so there is no flash.
// A separate file (not inline) so the Content-Security-Policy can stay
// script-src 'self'.
(function () {
  try {
    var saved = localStorage.getItem("ganshield_theme");
    var theme = saved || (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    document.documentElement.dataset.theme = theme;
  } catch {
    // Storage or matchMedia unavailable: keep the default dark theme.
  }
})();
