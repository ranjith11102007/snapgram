/* SNAPGRAM - Reels viewer: playback controls, comments, and fullscreen overlay. */
(function () {
  "use strict";

  var reduceMotion = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;

  function notify(message) {
    if (window.SnapgramToast) {
      window.SnapgramToast(message);
    }
  }

  function getCookie(name) {
    var cookies = document.cookie ? document.cookie.split(";") : [];
    for (var i = 0; i < cookies.length; i += 1) {
      var part = cookies[i].trim();
      if (part.indexOf(name + "=") === 0) {
        return decodeURIComponent(part.slice(name.length + 1));
      }
    }
    return "";
  }

  function isTypingTarget(target) {
    if (!target) {
      return false;
    }
    var tag = target.tagName ? target.tagName.toLowerCase() : "";
    return (
      target.isContentEditable ||
      tag === "input" ||
      tag === "textarea" ||
      tag === "select"
    );
  }

  // ------------------------------------------------------------------------
  // Single reel viewer instance (page viewer and overlay viewer share this)
  // ------------------------------------------------------------------------

  function initViewer(viewer, options) {
    options = options || {};
    if (!viewer) {
      return null;
    }
    if (viewer.__snapgramReel) {
      return viewer.__snapgramReel;
    }
    var video = viewer.querySelector("[data-reel-video]");
    if (!video) {
      return null;
    }

    var player = viewer.querySelector("[data-reel-player]") || video.parentElement;
    var toggleButton = viewer.querySelector("[data-reel-toggle]");
    var muteButton = viewer.querySelector("[data-reel-mute]");
    var userPaused = false;
    var isVisible = true;
    var observer = null;
    var listeners = [];

    function bind(target, type, handler, capture) {
      target.addEventListener(type, handler, capture);
      listeners.push({ target: target, type: type, handler: handler, capture: capture });
    }

    function updatePlayUI() {
      if (!player) {
        return;
      }
      player.classList.toggle("is-paused", video.paused);
      if (toggleButton) {
        var label = video.paused ? "Play reel" : "Pause reel";
        toggleButton.setAttribute("aria-label", label);
        toggleButton.setAttribute("title", label);
      }
    }

    function updateMuteUI() {
      if (!muteButton) {
        return;
      }
      var muted = video.muted || video.volume === 0;
      muteButton.classList.toggle("is-muted", muted);
      var label = muted ? "Unmute reel" : "Mute reel";
      muteButton.setAttribute("aria-label", label);
      muteButton.setAttribute("title", label);
      muteButton.setAttribute("aria-pressed", muted ? "true" : "false");
    }

    function attemptPlay() {
      if (!video.paused) {
        return;
      }
      var attempt = video.play();
      if (attempt && typeof attempt.catch === "function") {
        attempt.catch(function () {
          /* Autoplay may be blocked; the play overlay stays available. */
          updatePlayUI();
        });
      }
    }

    function playFromUser() {
      userPaused = false;
      attemptPlay();
    }

    function pauseFromUser() {
      userPaused = true;
      video.pause();
    }

    function toggleFromUser() {
      if (video.paused) {
        playFromUser();
      } else {
        pauseFromUser();
      }
    }

    function canAutoPlay() {
      return !reduceMotion && !userPaused && !document.hidden && isVisible;
    }

    function navigate(direction, href) {
      if (typeof options.onNavigate === "function") {
        options.onNavigate(direction, href);
      } else {
        window.location.assign(href);
      }
    }

    function handleKey(event) {
      if (event.key === "ArrowUp" || event.key === "ArrowDown") {
        var selector =
          event.key === "ArrowUp"
            ? 'a[data-reel-nav="newer"]'
            : 'a[data-reel-nav="older"]';
        var link = viewer.querySelector(selector);
        if (link) {
          event.preventDefault();
          navigate(event.key === "ArrowUp" ? "newer" : "older", link.href);
        }
        return;
      }

      if (
        (event.key === " " || event.key === "Spacebar") &&
        player &&
        player.classList.contains("is-enhanced") &&
        !(event.target && event.target.closest && event.target.closest("button, a, summary, input, textarea, select"))
      ) {
        event.preventDefault();
        toggleFromUser();
        return;
      }

      if (event.key === "m" || event.key === "M") {
        if (!event.repeat) {
          video.muted = !video.muted;
          updateMuteUI();
        }
      }
    }

    if (player && toggleButton && muteButton) {
      player.classList.add("is-enhanced");
      video.removeAttribute("controls");
      bind(video, "click", toggleFromUser);
      bind(toggleButton, "click", toggleFromUser);
      bind(muteButton, "click", function () {
        video.muted = !video.muted;
        updateMuteUI();
      });
    }

    bind(video, "play", updatePlayUI);
    bind(video, "playing", updatePlayUI);
    bind(video, "pause", updatePlayUI);
    bind(video, "ended", updatePlayUI);
    bind(video, "loadedmetadata", updatePlayUI);
    bind(video, "volumechange", updateMuteUI);

    updatePlayUI();
    updateMuteUI();

    if (typeof window.IntersectionObserver === "function") {
      observer = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (entry) {
            isVisible = entry.isIntersecting && entry.intersectionRatio >= 0.5;
            if (isVisible) {
              if (canAutoPlay()) {
                attemptPlay();
              }
            } else if (!video.paused) {
              video.pause();
            }
          });
        },
        { threshold: [0, 0.5, 0.8] }
      );
      observer.observe(player || video);
    } else if (canAutoPlay()) {
      attemptPlay();
    }

    if (options.autoplay && canAutoPlay()) {
      attemptPlay();
    }

    bind(document, "visibilitychange", function () {
      if (document.hidden) {
        if (!video.paused) {
          video.pause();
        }
      } else if (canAutoPlay()) {
        attemptPlay();
      }
    });

    bind(window, "pagehide", function () {
      if (!video.paused) {
        video.pause();
      }
    });

    bind(window, "pageshow", function (event) {
      if (event.persisted) {
        userPaused = false;
        if (canAutoPlay()) {
          attemptPlay();
        }
      }
    });

    var instance = {
      root: viewer,
      video: video,
      handleKey: handleKey,
      destroy: function () {
        if (observer) {
          observer.disconnect();
          observer = null;
        }
        listeners.forEach(function (entry) {
          entry.target.removeEventListener(entry.type, entry.handler, entry.capture);
        });
        listeners = [];
        if (!video.paused) {
          video.pause();
        }
        viewer.__snapgramReel = null;
      },
    };
    viewer.__snapgramReel = instance;
    return instance;
  }

  // ------------------------------------------------------------------------
  // AJAX comment helpers (works in the page viewer and overlay)
  // ------------------------------------------------------------------------

  function postForm(form) {
    var options = {
      method: "POST",
      credentials: "same-origin",
      body: new FormData(form),
      headers: {
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json",
      },
    };
    var token = form.querySelector('input[name="csrfmiddlewaretoken"]');
    if (token) {
      options.headers["X-CSRFToken"] = token.value;
    } else {
      var cookie = getCookie("csrftoken");
      if (cookie) {
        options.headers["X-CSRFToken"] = cookie;
      }
    }
    return fetch(form.action, options).then(function (response) {
      return response
        .json()
        .catch(function () {
          return {};
        })
        .then(function (data) {
          if (!response.ok || !data.ok) {
            throw new Error(
              data.error || data.detail || "Something went wrong. Please try again."
            );
          }
          return data;
        });
    });
  }

  function viewerRootFor(element) {
    return element && element.closest ? element.closest("[data-reel-viewer]") : null;
  }

  function updateCommentCount(root, count) {
    if (!root || typeof count !== "number") {
      return;
    }
    var postId = root.getAttribute("data-reel-id");
    if (postId) {
      document
        .querySelectorAll('[data-comment-count="' + postId + '"]')
        .forEach(function (el) {
          el.textContent = String(count);
        });
    }
    root.querySelectorAll("[data-reel-comments-count]").forEach(function (el) {
      el.textContent = String(count);
    });
  }

  function makeEmptyCommentsItem() {
    var li = document.createElement("li");
    li.className = "reel-comments-empty";
    li.setAttribute("data-reel-comments-empty", "");
    li.innerHTML =
      '<strong>No comments yet.</strong><span class="muted">Start the conversation.</span>';
    return li;
  }

  function setComposerError(root, message) {
    var error = root ? root.querySelector("[data-comment-error]") : null;
    if (!error) {
      if (message) {
        notify(message);
      }
      return;
    }
    error.textContent = message || "";
    error.hidden = !message;
  }

  function resetCommentInput(input) {
    if (!input) {
      return;
    }
    input.value = "";
    input.style.height = "";
  }

  function appendComment(root, data) {
    var list = root.querySelector("[data-reel-comment-list]");
    if (!list) {
      return;
    }
    list.querySelectorAll("[data-reel-comments-empty]").forEach(function (el) {
      el.remove();
    });
    var html = data.comment && data.comment.html ? data.comment.html : "";
    if (html) {
      list.insertAdjacentHTML("beforeend", html);
    }
    updateCommentCount(root, data.comment_count);
    var scroll = root.querySelector("[data-reel-comments-scroll]");
    if (scroll) {
      scroll.scrollTop = scroll.scrollHeight;
    }
  }

  function handleCommentSubmit(form, event) {
    event.preventDefault();
    var root = viewerRootFor(form);
    if (!root || form.getAttribute("data-busy") === "1") {
      return;
    }
    var isAdd = form.hasAttribute("data-comment-form");
    var isEdit = form.hasAttribute("data-comment-edit-form");
    var isDelete = form.hasAttribute("data-comment-delete-form");
    if (!isAdd && !isEdit && !isDelete) {
      return;
    }

    var submitButton = form.querySelector('button[type="submit"]');
    form.setAttribute("data-busy", "1");
    if (submitButton) {
      submitButton.disabled = true;
    }
    if (isAdd) {
      setComposerError(root, "");
    }

    postForm(form)
      .then(function (data) {
        if (isAdd) {
          appendComment(root, data);
          resetCommentInput(form.querySelector(".reel-comment-input"));
          notify(data.message || "Your comment has been posted.");
        } else if (isEdit) {
          var commentId = data.comment && data.comment.id;
          var existing = root.querySelector('[data-comment-id="' + commentId + '"]');
          if (existing && data.comment.html) {
            existing.outerHTML = data.comment.html;
          }
          updateCommentCount(root, data.comment_count);
          notify(data.message || "Your comment has been updated.");
        } else {
          var item = form.closest("[data-comment-id]");
          if (item) {
            item.remove();
          }
          var list = root.querySelector("[data-reel-comment-list]");
          if (list && !list.querySelector("[data-comment-id]")) {
            list.appendChild(makeEmptyCommentsItem());
          }
          updateCommentCount(root, data.comment_count);
          notify(data.message || "Your comment has been deleted.");
        }
      })
      .catch(function (error) {
        if (isAdd) {
          setComposerError(root, error.message || "Could not post your comment.");
        } else {
          notify(error.message || "Could not update your comment.");
        }
      })
      .finally(function () {
        form.removeAttribute("data-busy");
        if (submitButton && document.contains(submitButton)) {
          submitButton.disabled = false;
        }
      });
  }

  function closeCommentEdit(li) {
    if (!li) {
      return;
    }
    var form = li.querySelector("[data-comment-edit-form]");
    var text = li.querySelector(".reel-comment-text");
    var actions = li.querySelector("[data-comment-actions]");
    if (form) {
      form.hidden = true;
    }
    if (text) {
      text.hidden = false;
    }
    if (actions) {
      actions.hidden = false;
    }
  }

  function openCommentEdit(button) {
    var li = button.closest("[data-comment-id]");
    if (!li) {
      return;
    }
    var form = li.querySelector("[data-comment-edit-form]");
    var text = li.querySelector(".reel-comment-text");
    var actions = li.querySelector("[data-comment-actions]");
    if (!form) {
      return;
    }
    form.hidden = false;
    if (text) {
      text.hidden = true;
    }
    if (actions) {
      actions.hidden = true;
    }
    var input = form.querySelector('input[name="text"]');
    if (input) {
      input.focus();
      try {
        input.setSelectionRange(input.value.length, input.value.length);
      } catch (error) {
        /* Some input types do not support selection ranges. */
      }
    }
  }

  function setCommentsOpen(root, open, restoreFocus) {
    if (!root) {
      return;
    }
    root.classList.toggle("is-comments-open", open);
    var overlayRoot = root.closest("[data-reel-overlay]");
    if (overlayRoot) {
      overlayRoot.classList.toggle("is-comments-open", open);
    }
    var trigger = root.querySelector("[data-reel-comments-open]");
    if (trigger) {
      trigger.setAttribute("aria-expanded", open ? "true" : "false");
      if (!open && restoreFocus) {
        try {
          trigger.focus({ preventScroll: true });
        } catch (error) {
          trigger.focus();
        }
      }
    }
  }

  function closeComments(root, restoreFocus) {
    setCommentsOpen(root, false, restoreFocus);
  }

  function openComments(root) {
    setCommentsOpen(root, true, false);
    var input = root.querySelector(".reel-comment-input");
    if (input) {
      input.focus();
    } else {
      var scroller = root.querySelector("[data-reel-comments-scroll]");
      if (scroller) {
        scroller.scrollTop = scroller.scrollHeight;
      }
    }
  }

  // ------------------------------------------------------------------------
  // Fullscreen overlay state
  // ------------------------------------------------------------------------

  var overlay = document.querySelector("[data-reel-overlay]");
  var overlayContent = overlay ? overlay.querySelector("[data-reel-overlay-content]") : null;
  var overlayCloseButton = overlay ? overlay.querySelector(".reel-overlay-close") : null;
  var overlayOpen = false;
  var overlayViewer = null;
  var overlayTrigger = null;
  var overlayRequestId = 0;
  var overlayLoadingHTML =
    '<div class="reel-overlay-loading" data-reel-overlay-loading><span class="reel-overlay-spinner" aria-hidden="true"></span><p>Loading reel...</p></div>';

  function partialUrl(url) {
    try {
      var target = new URL(url, window.location.href);
      target.searchParams.set("viewer", "1");
      return target.href;
    } catch (error) {
      return url;
    }
  }

  function destroyOverlayViewer() {
    if (overlayViewer) {
      overlayViewer.destroy();
      overlayViewer = null;
    }
  }

  function showOverlayLoading() {
    if (!overlayContent) {
      return;
    }
    destroyOverlayViewer();
    overlayContent.innerHTML = overlayLoadingHTML;
  }

  function loadOverlay(url, initial) {
    if (!overlayContent) {
      return;
    }
    var requestId = overlayRequestId + 1;
    overlayRequestId = requestId;
    if (!initial) {
      showOverlayLoading();
    }
    fetch(partialUrl(url), {
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("Could not load reel.");
        }
        return response.text();
      })
      .then(function (html) {
        if (requestId !== overlayRequestId || !overlayOpen) {
          return;
        }
        destroyOverlayViewer();
        overlay.classList.remove("is-comments-open");
        overlayContent.innerHTML = html;
        var root = overlayContent.querySelector("[data-reel-viewer]");
        if (!root) {
          throw new Error("Reel viewer unavailable.");
        }
        overlayViewer = initViewer(root, {
          autoplay: true,
          onNavigate: function (direction, href) {
            if (history.state && history.state.reelOverlay) {
              history.replaceState({ reelOverlay: true }, "", href);
            }
            loadOverlay(href, false);
          },
        });
        if (initial) {
          try {
            root.focus({ preventScroll: true });
          } catch (error) {
            root.focus();
          }
        }
      })
      .catch(function () {
        if (requestId !== overlayRequestId || !overlayOpen) {
          return;
        }
        window.location.assign(url);
      });
  }

  function activateOverlay(url, initial) {
    if (!overlay) {
      return;
    }
    overlayOpen = true;
    overlay.hidden = false;
    document.body.classList.add("has-reel-overlay");
    var hoverCard = document.getElementById("profile-hover-card");
    if (hoverCard) {
      hoverCard.hidden = true;
    }
    loadOverlay(url, initial);
  }

  function openOverlay(url, trigger) {
    if (!overlay) {
      return false;
    }
    if (overlayOpen) {
      if (history.state && history.state.reelOverlay) {
        history.replaceState({ reelOverlay: true }, "", url);
      }
      loadOverlay(url, false);
      return true;
    }
    overlayTrigger = trigger || document.activeElement;
    if (history.state && history.state.reelOverlay) {
      history.replaceState({ reelOverlay: true }, "", url);
    } else {
      history.pushState({ reelOverlay: true }, "", url);
    }
    activateOverlay(url, true);
    return true;
  }

  function finalizeOverlayClose() {
    overlayRequestId += 1;
    destroyOverlayViewer();
    if (overlay) {
      overlay.hidden = true;
      overlay.classList.remove("is-comments-open");
    }
    if (overlayContent) {
      overlayContent.innerHTML = overlayLoadingHTML;
    }
    document.body.classList.remove("has-reel-overlay");
    overlayOpen = false;
    var trigger = overlayTrigger;
    overlayTrigger = null;
    if (trigger && document.contains(trigger) && typeof trigger.focus === "function") {
      try {
        trigger.focus({ preventScroll: true });
      } catch (error) {
        trigger.focus();
      }
    }
  }

  function closeOverlay(useHistory) {
    if (!overlayOpen) {
      return;
    }
    var shouldGoBack = Boolean(
      useHistory && history.state && history.state.reelOverlay
    );
    finalizeOverlayClose();
    if (shouldGoBack) {
      history.back();
    }
  }

  if (overlay) {
    window.addEventListener("popstate", function (event) {
      if (overlayOpen) {
        finalizeOverlayClose();
        return;
      }
      if (event.state && event.state.reelOverlay) {
        activateOverlay(window.location.href, true);
      }
    });
  }

  // ------------------------------------------------------------------------
  // Delegated click handling
  // ------------------------------------------------------------------------

  document.addEventListener("click", function (event) {
    if (event.defaultPrevented) {
      return;
    }
    var target = event.target;
    if (!target || !target.closest) {
      return;
    }

    // Close comments sheet / overlay.
    var overlayClose = target.closest("[data-reel-overlay-close]");
    if (overlayClose) {
      event.preventDefault();
      closeOverlay(true);
      return;
    }

    var commentsClose = target.closest("[data-reel-comments-close]");
    if (commentsClose) {
      event.preventDefault();
      closeComments(viewerRootFor(commentsClose), true);
      return;
    }

    // Comment edit toggle / cancel.
    var editToggle = target.closest("[data-comment-edit-toggle]");
    if (editToggle) {
      event.preventDefault();
      openCommentEdit(editToggle);
      return;
    }
    var editCancel = target.closest("[data-comment-edit-cancel]");
    if (editCancel) {
      event.preventDefault();
      closeCommentEdit(editCancel.closest("[data-comment-id]"));
      return;
    }

    // Comment button toggles the comments panel / sheet.
    var commentsOpen = target.closest("[data-reel-comments-open]");
    if (commentsOpen) {
      event.preventDefault();
      var root = viewerRootFor(commentsOpen);
      if (!root) {
        return;
      }
      if (root.classList.contains("is-comments-open")) {
        closeComments(root, false);
      } else {
        openComments(root);
      }
      return;
    }

    if (event.button && event.button !== 0) {
      return;
    }
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }

    // Navigation arrows inside the fullscreen overlay swap reels in place.
    var overlayNav = target.closest("a[data-reel-nav]");
    if (overlayNav && overlayNav.closest("[data-reel-overlay]")) {
      event.preventDefault();
      if (history.state && history.state.reelOverlay) {
        history.replaceState({ reelOverlay: true }, "", overlayNav.href);
      }
      loadOverlay(overlayNav.href, false);
      return;
    }

    // Feed / tiles / hover card reel links open the fullscreen overlay.
    var overlayLink = target.closest("[data-reel-overlay-link]");
    if (overlayLink && overlay && !overlayLink.hasAttribute("download")) {
      event.preventDefault();
      if (!openOverlay(overlayLink.href, overlayLink) && overlayLink.href) {
        window.location.assign(overlayLink.href);
      }
    }
  });

  // ------------------------------------------------------------------------
  // Delegated submits: comments and saves
  // ------------------------------------------------------------------------

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || !form.closest) {
      return;
    }
    if (
      form.hasAttribute("data-comment-form") ||
      form.hasAttribute("data-comment-edit-form") ||
      form.hasAttribute("data-comment-delete-form")
    ) {
      handleCommentSubmit(form, event);
      return;
    }

    if (form.hasAttribute("data-reel-save-form")) {
      event.preventDefault();
      var root = viewerRootFor(form);
      if (!root || form.getAttribute("data-busy") === "1") {
        return;
      }
      var button = form.querySelector(".save-button");
      form.setAttribute("data-busy", "1");
      if (button) {
        button.disabled = true;
      }
      postForm(form)
        .then(function (data) {
          var saved = Boolean(data.saved);
          if (button) {
            button.classList.toggle("is-saved", saved);
            button.setAttribute("aria-pressed", saved ? "true" : "false");
            button.setAttribute("aria-label", saved ? "Remove from saved posts" : "Save reel");
            button.setAttribute("title", saved ? "Remove from saved" : "Save reel");
            var path = button.querySelector("svg path");
            if (path) {
              path.setAttribute("fill", saved ? "currentColor" : "none");
            }
          }
          notify(saved ? "Post saved." : "Removed from saved posts.");
        })
        .catch(function (error) {
          notify(error.message || "Could not update saved posts.");
        })
        .finally(function () {
          form.removeAttribute("data-busy");
          if (button && document.contains(button)) {
            button.disabled = false;
          }
        });
    }
  });

  // ------------------------------------------------------------------------
  // Comment textarea behavior
  // ------------------------------------------------------------------------

  document.addEventListener("input", function (event) {
    var input = event.target;
    if (!input || !input.classList || !input.classList.contains("reel-comment-input")) {
      return;
    }
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 120) + "px";
  });

  document.addEventListener("keydown", function (event) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.isComposing &&
      !event.defaultPrevented
    ) {
      var input = event.target && event.target.closest
        ? event.target.closest(".reel-comment-input")
        : null;
      if (input && input.value.trim() && input.form) {
        event.preventDefault();
        var submit = input.form.querySelector('[data-comment-submit], button[type="submit"]');
        if (submit) {
          submit.click();
        } else if (input.form.requestSubmit) {
          input.form.requestSubmit();
        }
      }
    }
  });

  // ------------------------------------------------------------------------
  // Global keyboard handling for the active viewer
  // ------------------------------------------------------------------------

  var pageViewer = null;
  document.querySelectorAll("[data-reel-viewer]").forEach(function (root) {
    if (!root.closest("[data-reel-overlay]")) {
      pageViewer = initViewer(root, {});
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }

    if (overlayOpen) {
      if (event.key === "Escape") {
        if (overlayViewer && overlayViewer.root.classList.contains("is-comments-open")) {
          closeComments(overlayViewer.root, true);
        } else {
          closeOverlay(true);
        }
        event.preventDefault();
        return;
      }
      if (isTypingTarget(event.target)) {
        return;
      }
      if (overlayViewer) {
        overlayViewer.handleKey(event);
      }
      return;
    }

    if (!pageViewer) {
      return;
    }
    if (event.key === "Escape" && pageViewer.root.classList.contains("is-comments-open")) {
      closeComments(pageViewer.root, true);
      return;
    }
    if (isTypingTarget(event.target)) {
      return;
    }
    pageViewer.handleKey(event);
  });
})();
