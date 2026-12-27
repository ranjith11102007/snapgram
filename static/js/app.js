/* SNAPGRAM — progressive enhancements and light/dark theme (no dependencies). */
(function () {
  "use strict";

  var root = document.documentElement;
  var THEME_KEY = "snapgram-theme";
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  function storedTheme() {
    try {
      var value = window.localStorage.getItem(THEME_KEY);
      return value === "light" || value === "dark" ? value : null;
    } catch (error) {
      return null;
    }
  }

  function currentThemePreference() {
    try {
      var value = window.localStorage.getItem(THEME_KEY);
      return value === "light" || value === "dark" ? value : "system";
    } catch (error) {
      return "system";
    }
  }

  function syncThemePreferenceUI() {
    var preference = currentThemePreference();
    document.querySelectorAll("[data-theme-choice]").forEach(function (button) {
      var active = button.getAttribute("data-theme-choice") === preference;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function systemTheme() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function currentTheme() {
    return root.getAttribute("data-theme") === "dark" ? "dark" : "light";
  }

  function updateThemeUI(theme) {
    var next = theme === "dark" ? "light" : "dark";
    var label = next === "dark" ? "Dark mode" : "Light mode";
    var meta = document.getElementById("theme-color-meta");
    if (meta) {
      meta.setAttribute("content", theme === "dark" ? "#000000" : "#faf9f7");
    }
    document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
      button.setAttribute("aria-label", "Switch to " + next + " theme");
      button.setAttribute("title", "Switch to " + next + " theme");
      button.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
    });
    document.querySelectorAll("[data-theme-label]").forEach(function (text) {
      text.textContent = label;
    });
  }

  function applyTheme(theme, persist) {
    var next = theme === "dark" ? "dark" : "light";
    root.setAttribute("data-theme", next);
    if (persist) {
      try {
        window.localStorage.setItem(THEME_KEY, next);
      } catch (error) {
        /* The theme still changes for this page even if storage is unavailable. */
      }
    }
    updateThemeUI(next);
    syncThemePreferenceUI();
  }

  // Theme toggle. The pre-paint inline script in base.html sets the first value.
  applyTheme(storedTheme() || root.getAttribute("data-theme") || systemTheme(), false);

  document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
    button.addEventListener("click", function () {
      applyTheme(currentTheme() === "dark" ? "light" : "dark", true);
    });
  });

  document.querySelectorAll("[data-theme-choice]").forEach(function (button) {
    button.addEventListener("click", function () {
      var choice = button.getAttribute("data-theme-choice");
      if (choice === "system") {
        try {
          window.localStorage.removeItem(THEME_KEY);
        } catch (error) {
          /* System preference still applies for this page. */
        }
        applyTheme(systemTheme(), false);
      } else if (choice === "light" || choice === "dark") {
        applyTheme(choice, true);
      }
    });
  });

  window.addEventListener("storage", function (event) {
    if (event.key === THEME_KEY) {
      if (event.newValue === "light" || event.newValue === "dark") {
        applyTheme(event.newValue, false);
      } else {
        applyTheme(systemTheme(), false);
      }
      syncThemePreferenceUI();
    }
  });

  // Keep the collapsed desktop rail from staying pinned open after a pointer
  // click (for example on the theme toggle) once the cursor leaves it.
  var sidebar = document.querySelector(".app-sidebar");
  if (sidebar) {
    var sidebarPointerDown = false;
    sidebar.addEventListener("pointerdown", function () {
      sidebarPointerDown = true;
    });
    sidebar.addEventListener("keydown", function (event) {
      sidebarPointerDown = false;
      if (event.key === "Escape" && sidebar.contains(document.activeElement)) {
        var focusedOnEscape = document.activeElement;
        if (focusedOnEscape && typeof focusedOnEscape.blur === "function") {
          focusedOnEscape.blur();
        }
      }
    });
    sidebar.addEventListener("mouseleave", function () {
      if (sidebarPointerDown) {
        var focused = document.activeElement;
        if (focused && sidebar.contains(focused) && typeof focused.blur === "function") {
          focused.blur();
        }
      }
      sidebarPointerDown = false;
    });
  }

  if (window.matchMedia) {
    var schemeQuery = window.matchMedia("(prefers-color-scheme: dark)");
    var onSchemeChange = function (event) {
      if (!storedTheme()) {
        applyTheme(event.matches ? "dark" : "light", false);
      }
    };
    if (schemeQuery.addEventListener) {
      schemeQuery.addEventListener("change", onSchemeChange);
    } else if (schemeQuery.addListener) {
      schemeQuery.addListener(onSchemeChange);
    }
  }

  // Highlight the active navigation destination in desktop and mobile navs.
  var path = window.location.pathname || "/";
  var links = document.querySelectorAll(".sidebar-nav a[href], .mobile-tab[href]");
  links.forEach(function (link) {
    var href = link.getAttribute("href");
    if (!href || href.charAt(0) !== "/") {
      return;
    }
    var isHome = href === "/";
    var base = href.length > 1 && href.charAt(href.length - 1) === "/" ? href : href + "/";
    var active = isHome
      ? path === "/"
      : path === href || path.indexOf(base) === 0;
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
  function legacyCopy(text) {
    var helper = document.createElement("textarea");
    helper.value = text;
    helper.setAttribute("readonly", "");
    helper.style.position = "fixed";
    helper.style.opacity = "0";
    helper.style.pointerEvents = "none";
    document.body.appendChild(helper);
    helper.select();
    var copied = false;
    try {
      copied = document.execCommand("copy");
    } catch (error) {
      copied = false;
    }
    helper.remove();
    return copied;
  }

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
    }, 2400);
  }

  window.SnapgramToast = showToast;

  document.querySelectorAll("[data-share-url]").forEach(function (button) {
    button.addEventListener("click", function () {
      if (button.hasAttribute("data-share-post-url")) {
        return;
      }
      var url = button.getAttribute("data-share-url");
      if (!url) {
        return;
      }
      var absolute = new URL(url, window.location.origin).href;
      function confirmCopy() {
        button.classList.add("is-copied");
        showToast("Link copied to clipboard");
        window.setTimeout(function () {
          button.classList.remove("is-copied");
        }, 1800);
      }
      function fallbackCopy() {
        if (legacyCopy(absolute)) {
          confirmCopy();
        } else {
          showToast("Copy this link: " + absolute);
        }
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(absolute).then(confirmCopy, fallbackCopy);
      } else {
        fallbackCopy();
      }
    });
  });

  // Like buttons give a springy pulse while the server confirms the toggle.
  document.querySelectorAll(".like-form").forEach(function (form) {
    form.addEventListener("submit", function () {
      var button = form.querySelector(".like-button");
      if (!button) {
        return;
      }
      button.classList.remove("is-pulsing");
      // Force a reflow so rapid repeated clicks restart the animation.
      void button.offsetWidth;
      button.classList.add("is-pulsing");
    });
  });

  // Subtle pointer spotlight that follows the cursor over feed cards.
  if (finePointer && !reduceMotion) {
    document.querySelectorAll(".post-card").forEach(function (card) {
      var frame = null;
      var nextX = 0;
      var nextY = 0;
      function paint() {
        frame = null;
        card.style.setProperty("--spot-x", nextX + "px");
        card.style.setProperty("--spot-y", nextY + "px");
      }
      card.addEventListener("pointermove", function (event) {
        var rect = card.getBoundingClientRect();
        nextX = Math.round(event.clientX - rect.left);
        nextY = Math.round(event.clientY - rect.top);
        if (frame === null) {
          frame = window.requestAnimationFrame(paint);
        }
      });
      card.addEventListener("pointerleave", function () {
        if (frame !== null) {
          window.cancelAnimationFrame(frame);
          frame = null;
        }
        card.style.removeProperty("--spot-x");
        card.style.removeProperty("--spot-y");
      });
    });
  }

  // Gentle scroll reveal for content below the fold (content is visible without JS).
  if (!reduceMotion && "IntersectionObserver" in window) {
    var candidates = document.querySelectorAll(
      ".feed-list > .post-card, .feed-list > .card, .notification-list > .notification-item, " +
      ".photo-grid > .photo-tile, .stories-strip, .profile-card, .discover-layout > .card, " +
      ".chat-section, .story-manage-row, .stories-gallery, .composer-card"
    );
    var pending = [];
    candidates.forEach(function (element, index) {
      var rect = element.getBoundingClientRect();
      if (rect.top <= window.innerHeight * 0.9) {
        return;
      }
      element.classList.add("reveal");
      element.style.setProperty("--reveal-delay", ((index % 4) * 55) + "ms");
      pending.push(element);
    });
    if (pending.length) {
      var observer = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-revealed");
            observer.unobserve(entry.target);
          }
        });
      }, { rootMargin: "0px 0px -6% 0px", threshold: 0.06 });
      pending.forEach(function (element) {
        observer.observe(element);
      });
    }
  }
})();
