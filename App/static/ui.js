// Small UI settings kept in this browser (localStorage): the navbar's collapsed state and the theme.
// The <head> applies both before the page paints; this file wires the controls that change them.
(function () {
  const root = document.documentElement;
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: (k, v) => { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
  };

  // navbar collapse
  const toggle = document.getElementById("nav-toggle");
  function showNav(collapsed) {
    if (collapsed) root.dataset.nav = "collapsed"; else delete root.dataset.nav;
    if (toggle) {
      toggle.setAttribute("aria-expanded", String(!collapsed));
      toggle.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
      toggle.title = collapsed ? "Expand" : "Collapse";
    }
  }
  const navRadios = document.querySelectorAll('input[name="nav"]');
  function setNav(collapsed) {
    showNav(collapsed);
    store.set("nav", collapsed ? "collapsed" : null);
    navRadios.forEach((r) => { r.checked = (r.value === "collapsed") === collapsed; });
  }
  showNav(root.dataset.nav === "collapsed");
  navRadios.forEach((r) => {
    r.checked = (r.value === "collapsed") === (root.dataset.nav === "collapsed");
    r.addEventListener("change", () => setNav(r.value === "collapsed"));
  });
  if (toggle) toggle.addEventListener("click", () => setNav(root.dataset.nav !== "collapsed"));

  // theme (Settings page)
  const radios = document.querySelectorAll('input[name="theme"]');
  const saved = store.get("theme") || "system";
  radios.forEach((r) => {
    r.checked = r.value === saved;
    r.addEventListener("change", () => {
      if (r.value === "system") { delete root.dataset.theme; store.set("theme", null); }
      else { root.dataset.theme = r.value; store.set("theme", r.value); }
    });
  });
})();
