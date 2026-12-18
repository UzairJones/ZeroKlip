// Applies the saved light/dark choice before the app renders, so the page
// does not flash the wrong theme. Loaded as a file because the CSP forbids
// inline scripts.
(function () {
  try {
    var mode = localStorage.getItem("zeroklip-theme") || "system";
    var dark = mode === "dark" || (mode === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
    if (dark) document.documentElement.classList.add("dark");
  } catch (e) { /* storage blocked: stay light */ }
})();
