/* Runs before the page paints so dark mode never flashes. */
(function () {
  try {
    var t = localStorage.getItem("pp-theme");
    if (t === "dark" || t === "light") document.documentElement.setAttribute("data-theme", t);
  } catch (e) { /* storage blocked: follow the phone's setting */ }
})();
