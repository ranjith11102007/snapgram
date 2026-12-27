/* SNAPGRAM - full-page Direct inbox: search, compose, and in-pane threads. */
(function () {
  "use strict";

  var shell = document.querySelector("[data-direct-inbox]");
  if (!shell) {
    return;
  }

  var emptyPane = shell.querySelector("[data-direct-empty]");
  var threadPane = shell.querySelector("[data-direct-thread-pane]");
  var threadBody = shell.querySelector("[data-direct-thread-body]");
  var compose = shell.querySelector("[data-direct-compose]");
  var composeInput = shell.querySelector("#chat-start-username");
  var searchInput = shell.querySelector("[data-direct-search]");
  var searchEmpty = shell.querySelector("[data-direct-search-empty]");
  var rows = Array.prototype.slice.call(
    shell.querySelectorAll("[data-direct-row]")
  );
  var links = Array.prototype.slice.call(
    shell.querySelectorAll("[data-direct-thread-link]")
  );
  var desktopQuery = window.matchMedia
    ? window.matchMedia("(min-width: 901px)")
    : null;
  var inboxUrl = shell.getAttribute("data-inbox-url") || "/chat/";
  var inboxPath = new URL(inboxUrl, window.location.origin).pathname;
  var currentPanelUrl = "";
  var requestId = 0;
  var linksByThreadPath = {};

  links.forEach(function (link) {
    var threadUrl = link.getAttribute("data-thread-url") || link.getAttribute("href");
    if (threadUrl) {
      var path = new URL(threadUrl, window.location.origin).pathname;
      linksByThreadPath[path] = link;
    }
  });

  function setActiveLink(activeLink) {
    links.forEach(function (link) {
      var active = link === activeLink;
      link.classList.toggle("is-active", active);
      if (active) {
        link.setAttribute("aria-current", "page");
      } else {
        link.removeAttribute("aria-current");
      }
    });
  }

  function markRowRead(link) {
    var row = link.closest ? link.closest("[data-direct-row]") : null;
    if (!row) {
      return;
    }
    row.classList.remove("direct-conversation--unread");
    var dot = row.querySelector(".direct-unread-dot");
    if (dot) {
      dot.remove();
    }
  }

  function destroyThread() {
    if (!threadBody) {
      return;
    }
    var existing = threadBody.querySelector("[data-chat-thread]");
    if (existing && window.SnapgramChat) {
      window.SnapgramChat.destroy(existing);
    }
    threadBody.innerHTML = "";
  }

  function closeThread(options) {
    var opts = options || {};
    requestId += 1;
    currentPanelUrl = "";
    destroyThread();
    if (threadPane) {
      threadPane.hidden = true;
    }
    if (emptyPane) {
      emptyPane.hidden = false;
    }
    shell.classList.remove("is-thread-open");
    shell.classList.remove("is-composing");
    setActiveLink(null);
    if (opts.replaceUrl && window.history && window.history.replaceState) {
      try {
        window.history.replaceState({}, "", inboxUrl);
      } catch (error) {
        /* Ignore history failures and keep the current page usable. */
      }
    }
  }

  function showThread(link, options) {
    if (!threadPane || !threadBody) {
      return;
    }
    var opts = options || {};
    var panelUrl = link.getAttribute("data-chat-panel-url");
    var threadUrl = link.getAttribute("data-thread-url") || link.getAttribute("href");
    if (!panelUrl) {
      if (threadUrl) {
        window.location.href = threadUrl;
      }
      return;
    }
    if (currentPanelUrl === panelUrl && !threadPane.hidden) {
      if (opts.pushUrl) {
        return;
      }
      return;
    }

    requestId += 1;
    var thisRequest = requestId;
    currentPanelUrl = panelUrl;
    destroyThread();
    shell.classList.remove("is-composing");
    shell.classList.add("is-thread-open");
    if (emptyPane) {
      emptyPane.hidden = true;
    }
    threadPane.hidden = false;
    setActiveLink(link);
    markRowRead(link);

    if (opts.pushUrl && window.history && window.history.pushState) {
      try {
        window.history.pushState({ directThread: threadUrl }, "", threadUrl);
      } catch (error) {
        /* Ignore history failures; the conversation still loads in-pane. */
      }
    }

    threadBody.innerHTML =
      '<p class="direct-thread-loading muted" role="status">Loading conversation...</p>';

    fetch(panelUrl, {
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("Could not load conversation.");
        }
        return response.text();
      })
      .then(function (html) {
        if (thisRequest !== requestId) {
          return;
        }
        threadBody.innerHTML = html;
        var root = threadBody.querySelector("[data-chat-thread]");
        if (root && window.SnapgramChat) {
          window.SnapgramChat.init(root);
        }
      })
      .catch(function () {
        if (thisRequest !== requestId) {
          return;
        }
        threadBody.innerHTML = "";
        var error = document.createElement("p");
        error.className = "direct-thread-error muted";
        error.setAttribute("role", "alert");
        error.appendChild(document.createTextNode("Could not load this conversation. "));
        var fallback = document.createElement("a");
        fallback.href = threadUrl || inboxUrl;
        fallback.textContent = "Open the full page";
        error.appendChild(fallback);
        error.appendChild(document.createTextNode("."));
        threadBody.appendChild(error);
      });
  }

  function openCompose(focusInput) {
    closeThread({ replaceUrl: true });
    shell.classList.add("is-composing");
    if (compose) {
      compose.open = true;
    }
    if (focusInput && composeInput) {
      window.setTimeout(function () {
        composeInput.focus();
      }, 0);
    }
  }

  links.forEach(function (link) {
    link.addEventListener("click", function (event) {
      if (
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey ||
        event.button > 0
      ) {
        return;
      }
      if (!threadPane || !threadBody) {
        return;
      }
      event.preventDefault();
      showThread(link, { pushUrl: true });
    });
  });

  if (threadPane) {
    threadPane.addEventListener("click", function (event) {
      var back = event.target.closest
        ? event.target.closest("[data-chat-panel-back]")
        : null;
      if (!back) {
        return;
      }
      event.preventDefault();
      if (
        window.history &&
        window.history.state &&
        window.history.state.directThread
      ) {
        window.history.back();
      } else {
        closeThread({ replaceUrl: true });
      }
    });
  }

  var paneBack = shell.querySelector("[data-direct-pane-back]");
  if (paneBack) {
    paneBack.addEventListener("click", function () {
      closeThread({ replaceUrl: true });
    });
  }

  document.querySelectorAll("[data-direct-compose-open]").forEach(function (trigger) {
    trigger.addEventListener("click", function (event) {
      if (!compose) {
        return;
      }
      event.preventDefault();
      openCompose(true);
    });
  });

  function filterConversations() {
    if (!searchInput) {
      return;
    }
    var query = searchInput.value.trim().toLowerCase();
    var visibleCount = 0;
    rows.forEach(function (row) {
      var haystack = (row.getAttribute("data-search-text") || row.textContent || "").toLowerCase();
      var matches = !query || haystack.indexOf(query) !== -1;
      row.hidden = !matches;
      if (matches) {
        visibleCount += 1;
      }
    });
    if (searchEmpty) {
      searchEmpty.hidden = !(query && visibleCount === 0);
    }
  }

  if (searchInput) {
    searchInput.addEventListener("input", filterConversations);
  }

  window.addEventListener("popstate", function () {
    var path = window.location.pathname;
    if (path === inboxPath) {
      closeThread();
      return;
    }
    var link = linksByThreadPath[path];
    if (link) {
      showThread(link, { pushUrl: false });
    } else {
      closeThread();
    }
  });

  if (window.location.hash === "#start-chat") {
    openCompose(true);
  }

  window.addEventListener("hashchange", function () {
    if (window.location.hash === "#start-chat") {
      openCompose(true);
    }
  });
})();
