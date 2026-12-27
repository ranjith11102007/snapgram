/* SNAPGRAM - progressive enhancements for the landing page navigation. */
(function () {
  "use strict";

  var menus = document.querySelectorAll("[data-landing-menu]");

  menus.forEach(function (menu) {
    var summary = menu.querySelector("summary");
    if (!summary) {
      return;
    }

    function syncExpanded() {
      summary.setAttribute("aria-expanded", menu.open ? "true" : "false");
    }

    syncExpanded();
    menu.addEventListener("toggle", syncExpanded);

    menu.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        menu.open = false;
      });
    });

    document.addEventListener("click", function (event) {
      if (menu.open && !menu.contains(event.target)) {
        menu.open = false;
      }
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && menu.open) {
        menu.open = false;
        summary.focus();
      }
    });

    window.addEventListener("resize", function () {
      if (window.innerWidth > 980 && menu.open) {
        menu.open = false;
      }
    });
  });
})();
