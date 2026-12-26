/* Applied before first paint so the chosen theme never flashes. */
(function () {
  var stored = null;
  try {
    stored = localStorage.getItem("qs-theme");
  } catch (error) {
    stored = null;
  }
  var prefersDark =
    window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = stored || (prefersDark ? "dark" : "light");
})();
