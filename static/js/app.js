/* SNAPGRAM — small progressive enhancement helpers (no external dependencies). */
(function () {
  "use strict";

  // Highlight the active navigation destination in desktop and mobile navs.
  var path = window.location.pathname || "/";
  var links = document.querySelectorAll(".sidebar-nav a[href], .mobile-tab[href]");
  links.forEach(function (link) {
    var href = link.getAttribute("href");
    if (!href || href.charAt(0) !== "/") {
      return;
    }
    var isHome = href === "/";
    var active = isHome
      ? path === "/"
      : path === href || path.indexOf(href + "/") === 0;
    if (active) {
      link.classList.add("is-active");
      link.setAttribute("aria-current", "page");
      var row = link.closest(".nav-item");
      if (row) {
        row.classList.add("is-active");
      }
    }
  });

  // Copy-link sharing for post cards (progressive enhancement).
  document.querySelectorAll("[data-share-url]").forEach(function (button) {
    button.addEventListener("click", function () {
      var url = button.getAttribute("data-share-url");
      if (!url) {
        return;
      }
      var absolute = new URL(url, window.location.origin).href;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(absolute).then(
          function () {
            showToast("Link copied to clipboard");
          },
          function () {
            showToast("Could not copy link");
          }
        );
      } else {
        showToast("Copy this link: " + absolute);
      }
    });
  });

  var toastElement = null;
  var toastTimer = null;
  function showToast(message) {
    if (!toastElement) {
      toastElement = document.createElement("div");
      toastElement.className = "app-toast";
      toastElement.setAttribute("role", "status");
      document.body.appendChild(toastElement);
    }
    toastElement.textContent = message;
    toastElement.classList.add("is-visible");
    if (toastTimer) {
      window.clearTimeout(toastTimer);
    }
    toastTimer = window.setTimeout(function () {
      toastElement.classList.remove("is-visible");
    }, 2600);
  }
})();
