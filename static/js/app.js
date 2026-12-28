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

  // Global page-navigation loading indicator.
  var loaderResetTimer = null;
  var pageLoadingStatus = document.querySelector("[data-page-loading-status]");

  function startPageLoader() {
    if (loaderResetTimer) {
      window.clearTimeout(loaderResetTimer);
    }
    root.classList.add("is-navigating");
    if (pageLoadingStatus) {
      pageLoadingStatus.textContent = "Loading page...";
    }
    loaderResetTimer = window.setTimeout(stopPageLoader, 12000);
  }

  function stopPageLoader() {
    if (loaderResetTimer) {
      window.clearTimeout(loaderResetTimer);
      loaderResetTimer = null;
    }
    root.classList.remove("is-navigating");
    if (pageLoadingStatus) {
      pageLoadingStatus.textContent = "";
    }
  }

  window.SnapgramLoader = { start: startPageLoader, stop: stopPageLoader };

  document.addEventListener(
    "click",
    function (event) {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return;
      }
      var link = event.target && event.target.closest ? event.target.closest("a[href]") : null;
      if (
        !link ||
        link.hasAttribute("download") ||
        link.hasAttribute("data-no-loader") ||
        link.hasAttribute("data-reel-overlay-link") ||
        (link.closest && link.closest("[data-reel-overlay]"))
      ) {
        return;
      }
      var target = link.getAttribute("target");
      if (target && target !== "_self") {
        return;
      }
      var href = link.getAttribute("href");
      if (!href || href.charAt(0) === "#" || /^(javascript:|mailto:|tel:)/i.test(href)) {
        return;
      }
      var destination;
      try {
        destination = new URL(link.href, window.location.href);
      } catch (error) {
        return;
      }
      if (destination.origin !== window.location.origin) {
        return;
      }
      if (
        destination.pathname === window.location.pathname &&
        destination.search === window.location.search &&
        destination.hash
      ) {
        return;
      }
      if (destination.href === window.location.href) {
        return;
      }
      startPageLoader();
    },
    false
  );

  document.addEventListener(
    "submit",
    function (event) {
      if (event.defaultPrevented) {
        return;
      }
      var form = event.target;
      if (!form || !form.tagName || form.tagName.toLowerCase() !== "form") {
        return;
      }
      if (
        form.hasAttribute("data-no-loader") ||
        form.classList.contains("like-form") ||
        form.classList.contains("save-form") ||
        form.hasAttribute("data-comment-form") ||
        form.hasAttribute("data-comment-edit-form") ||
        form.hasAttribute("data-comment-delete-form")
      ) {
        return;
      }
      var target = form.getAttribute("target");
      if (target && target !== "_self") {
        return;
      }
      var method = (form.getAttribute("method") || "get").toLowerCase();
      if (method === "dialog") {
        return;
      }
      startPageLoader();
    },
    false
  );

  window.addEventListener("pageshow", stopPageLoader);

  document.addEventListener("click", function (event) {
    var button = event.target.closest
      ? event.target.closest("[data-share-url]")
      : null;
    if (!button || button.hasAttribute("data-share-post-url")) {
      return;
    }
    var url = button.getAttribute("data-share-url");
    if (!url) {
      return;
    }
    event.preventDefault();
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

  // Like buttons update without leaving the page; double-tap likes post images.
  var DOUBLE_TAP_WINDOW = 320;
  var likeQueues = {};
  var likeSequences = {};
  var confirmedLikeStates = {};

  function postLikeButtons(postId) {
    return document.querySelectorAll('.like-button[data-post-id="' + postId + '"]');
  }

  function postLikeCounts(postId) {
    return document.querySelectorAll('[data-like-count="' + postId + '"]');
  }

  function currentPostLikeState(postId) {
    var button = document.querySelector('.like-button[data-post-id="' + postId + '"]');
    var countElement = document.querySelector('[data-like-count="' + postId + '"]');
    return {
      liked: button ? button.getAttribute("data-action") === "unlike" : false,
      count: countElement ? parseInt(countElement.textContent, 10) || 0 : 0
    };
  }

  function setPostLikeUI(postId, liked, count) {
    postLikeButtons(postId).forEach(function (button) {
      button.setAttribute("data-action", liked ? "unlike" : "like");
      button.setAttribute("aria-pressed", liked ? "true" : "false");
      button.setAttribute("aria-label", (liked ? "Unlike" : "Like") + " post");
      button.setAttribute("title", liked ? "Unlike" : "Like");
      var label = button.querySelector(".like-label");
      if (label) {
        label.textContent = liked ? "Liked" : "Like";
      }
    });
    if (typeof count === "number" && !isNaN(count)) {
      postLikeCounts(postId).forEach(function (element) {
        element.textContent = String(count);
      });
    }
  }

  function pulseLikeButtons(postId) {
    postLikeButtons(postId).forEach(function (button) {
      button.classList.remove("is-pulsing");
      // Force a reflow so rapid repeated clicks restart the animation.
      void button.offsetWidth;
      button.classList.add("is-pulsing");
    });
  }

  function requestPostLike(postId, action) {
    var button = document.querySelector('.like-button[data-post-id="' + postId + '"]');
    var form = button ? button.form : null;
    if (!button || !form) {
      return Promise.reject(new Error("Like unavailable"));
    }
    var token = form.querySelector('input[name="csrfmiddlewaretoken"]');
    var body = new URLSearchParams();
    body.set("action", action);
    if (token) {
      body.set("csrfmiddlewaretoken", token.value);
    }
    return fetch(form.action, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "X-CSRFToken": token ? token.value : "",
        "X-Requested-With": "XMLHttpRequest"
      },
      body: body.toString()
    }).then(function (response) {
      if (!response.ok) {
        throw new Error("Like request failed");
      }
      var contentType = response.headers.get("content-type") || "";
      if (contentType.indexOf("application/json") === -1) {
        throw new Error("Unexpected like response");
      }
      return response.json();
    });
  }

  function performLikeAction(postId, action) {
    var previous = currentPostLikeState(postId);
    if (!confirmedLikeStates[postId]) {
      confirmedLikeStates[postId] = {
        liked: previous.liked,
        count: previous.count
      };
    }
    var nextLiked = action === "like" ? true : action === "unlike" ? false : !previous.liked;
    var nextCount = previous.count;
    if (nextLiked && !previous.liked) {
      nextCount += 1;
    }
    if (!nextLiked && previous.liked) {
      nextCount = Math.max(0, nextCount - 1);
    }

    setPostLikeUI(postId, nextLiked, nextCount);
    pulseLikeButtons(postId);

    var sequence = (likeSequences[postId] || 0) + 1;
    likeSequences[postId] = sequence;
    var previousRequest = likeQueues[postId] || Promise.resolve();
    var request = previousRequest.catch(function () {}).then(function () {
      return requestPostLike(postId, action);
    }).then(function (data) {
      var serverState = {
        liked: Boolean(data.liked),
        count: Number(data.like_count)
      };
      confirmedLikeStates[postId] = serverState;
      if (likeSequences[postId] !== sequence) {
        return;
      }
      setPostLikeUI(postId, serverState.liked, serverState.count);
    }).catch(function () {
      if (likeSequences[postId] !== sequence) {
        return;
      }
      var confirmed = confirmedLikeStates[postId] || previous;
      setPostLikeUI(postId, confirmed.liked, confirmed.count);
      showToast("Couldn't update like. Please try again.");
    });
    likeQueues[postId] = request;
    return request;
  }

  function showPostHeartBurst(link, clientX, clientY) {
    link.querySelectorAll(".post-heart-burst").forEach(function (node) {
      node.remove();
    });
    var heart = document.createElement("span");
    heart.className = "post-heart-burst";
    heart.setAttribute("aria-hidden", "true");
    heart.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z"/></svg>';
    if ((clientX || clientY) && typeof clientX === "number" && typeof clientY === "number") {
      var rect = link.getBoundingClientRect();
      heart.style.left = Math.round(clientX - rect.left) + "px";
      heart.style.top = Math.round(clientY - rect.top) + "px";
    }
    link.appendChild(heart);
    window.setTimeout(function () {
      heart.remove();
    }, 900);
  }

  document.querySelectorAll(".post-image-link[data-post-id]").forEach(function (link) {
    var postId = link.getAttribute("data-post-id");
    var lastTapTime = 0;
    var singleTapTimer = null;

    function hasLikeAction() {
      return document.querySelector('.like-button[data-post-id="' + postId + '"]') !== null;
    }

    function cancelSingleTap() {
      if (singleTapTimer) {
        window.clearTimeout(singleTapTimer);
        singleTapTimer = null;
      }
    }

    link.addEventListener("click", function (event) {
      if (
        event.defaultPrevented ||
        (event.button && event.button !== 0) ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey ||
        event.detail === 0 ||
        !hasLikeAction()
      ) {
        return;
      }

      var now = Date.now();
      if (lastTapTime && now - lastTapTime <= DOUBLE_TAP_WINDOW) {
        event.preventDefault();
        cancelSingleTap();
        lastTapTime = 0;
        showPostHeartBurst(link, event.clientX, event.clientY);
        performLikeAction(postId, "like");
        return;
      }

      event.preventDefault();
      lastTapTime = now;
      cancelSingleTap();
      var destination = link.href;
      singleTapTimer = window.setTimeout(function () {
        singleTapTimer = null;
        lastTapTime = 0;
        startPageLoader();
        window.location.href = destination;
      }, DOUBLE_TAP_WINDOW);
    });
  });

  document.addEventListener("submit", function (event) {
    var form = event.target.closest
      ? event.target.closest(".like-form")
      : null;
    if (!form) {
      return;
    }
    var button = form.querySelector(".like-button");
    if (!button || typeof window.fetch !== "function") {
      return;
    }
    var postId = button.getAttribute("data-post-id");
    if (!postId) {
      return;
    }
    event.preventDefault();
    var action = button.getAttribute("data-action") === "unlike" ? "unlike" : "like";
    performLikeAction(postId, action);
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
