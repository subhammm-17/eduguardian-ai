// Doodle mode: a second look for the workspace (styles in doodle.css).
// This file loads in <head>, before the page is drawn, so the saved look
// is applied straight away instead of flashing the classic look first.
(function () {
  var KEY = "eduguardian_look"; // "doodle" or "classic"
  var root = document.documentElement;

  function saved() {
    try { return localStorage.getItem(KEY); } catch (e) { return null; }
  }

  // Classic stays the default until a student turns Doodle mode on.
  function apply(look) {
    if (look === "doodle") root.setAttribute("data-look", "doodle");
    else root.removeAttribute("data-look");
    var btn = document.getElementById("look-switch");
    if (btn) btn.setAttribute("aria-checked", String(look === "doodle"));
  }

  apply(saved());

  // Wire up the switch in the top bar once the page has loaded.
  document.addEventListener("DOMContentLoaded", function () {
    var btn = document.getElementById("look-switch");
    if (!btn) return;
    apply(saved());
    btn.addEventListener("click", function () {
      var look = root.getAttribute("data-look") === "doodle" ? "classic" : "doodle";
      try { localStorage.setItem(KEY, look); } catch (e) { /* private window: still switches for now */ }
      apply(look);
      // Let other code (e.g. Mermaid diagrams) know the colours changed.
      window.dispatchEvent(new CustomEvent("lookchange", { detail: look }));
    });
  });
})();
