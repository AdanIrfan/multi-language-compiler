// Applied before first paint to avoid a theme flash (CSP forbids inline scripts).
(function () {
  var theme = null;
  try { theme = localStorage.getItem("cs.theme"); } catch (e) { /* storage unavailable */ }
  if (theme !== "light" && theme !== "dark") {
    theme = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }
  document.documentElement.setAttribute("data-theme", theme);
})();
