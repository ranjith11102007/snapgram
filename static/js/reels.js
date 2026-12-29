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
    var stage = viewer.querySelector("[data-reel-stage]") || player;
    var toggleButton = viewer.querySelector("[data-reel-toggle]");
    var muteButton = viewer.querySelector("[data-reel-mute]");
    var promptButton = viewer.querySelector("[data-reel-unmute-prompt]");
    var userPaused = false;
    var isVisible = true;
    var observer = null;
    var listeners = [];
    // Every reel starts with sound on. If the browser blocks audible autoplay
    // on a cold load, playback falls back to muted and this flag keeps the
    // unmute prompt visible until the first user gesture enables sound.
    var needsSoundUnlock = false;
    // Markup defaults to unmuted; enforce that for refreshed/replaced cards.
    video.muted = false;
    video.defaultMuted = false;
    video.removeAttribute("muted");

    var NAV_COOLDOWN = 650;
    var WHEEL_WINDOW = 180;
    var WHEEL_THRESHOLD = 50;
    var DOUBLE_TAP_WINDOW = 320;
    var DOUBLE_TAP_DISTANCE = 48;
    var TAP_SLOP = 10;
    var lastNavAt = -Infinity;
    var wheelAccum = 0;
    var wheelLastAt = 0;
    var touchState = null;
    var lastTap = null;
    var singleTapTimer = null;
    var suppressVideoClickUntil = 0;

    function timeNow() {
      return window.performance && typeof window.performance.now === "function"
        ? window.performance.now()
        : Date.now();
    }

    function bind(target, type, handler, options) {
      target.addEventListener(type, handler, options);
      listeners.push({ target: target, type: type, handler: handler, options: options });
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

    function updatePromptUI() {
      if (!promptButton) {
        return;
      }
      promptButton.hidden = !(needsSoundUnlock && video.muted);
    }

    function requestPlayback() {
      var attempt;
      try {
        attempt = video.play();
      } catch (error) {
        updatePlayUI();
        return;
      }
      if (attempt && typeof attempt.catch === "function") {
        attempt.catch(function (error) {
          updatePlayUI();
          if (
            error &&
            error.name === "NotAllowedError" &&
            !video.muted &&
            !needsSoundUnlock
          ) {
            // Playback with sound was blocked by the browser's autoplay
            // policy. Fall back to muted autoplay and invite the user to
            // enable sound with a tap.
            needsSoundUnlock = true;
            video.muted = true;
            updateMuteUI();
            updatePromptUI();
            requestPlayback();
          }
        });
      }
    }

    function attemptPlay() {
      if (!video.paused) {
        return;
      }
      requestPlayback();
    }

    function enableSoundFromGesture() {
      needsSoundUnlock = false;
      if (video.muted) {
        video.muted = false;
      }
      updateMuteUI();
      updatePromptUI();
      if (video.paused) {
        userPaused = false;
        attemptPlay();
      }
    }

    function setMuted(muted) {
      if (!muted) {
        needsSoundUnlock = false;
      }
      video.muted = Boolean(muted);
      updateMuteUI();
      updatePromptUI();
    }

    function playFromUser() {
      userPaused = false;
      if (needsSoundUnlock) {
        enableSoundFromGesture();
        return;
      }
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

    function handleVideoClick() {
      if (needsSoundUnlock) {
        enableSoundFromGesture();
        return;
      }
      toggleFromUser();
    }

    function canAutoPlay() {
      return !reduceMotion && !userPaused && !document.hidden && isVisible;
    }

    function navigate(direction, href) {
      if (typeof options.onNavigate === "function") {
        return options.onNavigate(direction, href);
      }
      window.location.assign(href);
      return true;
    }

    // ----------------------------------------------------------------------
    // Swipe navigation (touch, two-finger trackpad/wheel) and mobile
    // double-tap to like (never unlike).
    // ----------------------------------------------------------------------

    function commentsAreOpen() {
      return viewer.classList.contains("is-comments-open");
    }

    function menuIsOpen() {
      return Boolean(viewer.querySelector("details[open]"));
    }

    function navLinkFor(direction) {
      return viewer.querySelector('a[data-reel-nav="' + direction + '"]');
    }

    function gesturesBlocked() {
      return commentsAreOpen() || menuIsOpen();
    }

    function tryNavigate(direction, href, force) {
      if (!direction) {
        return false;
      }
      if (!force && gesturesBlocked()) {
        return false;
      }
      var link = navLinkFor(direction);
      var targetHref = href || (link ? link.href : "");
      if (!targetHref) {
        return false;
      }
      var current = timeNow();
      if (!force && current - lastNavAt < NAV_COOLDOWN) {
        return false;
      }
      var started = navigate(direction, targetHref) !== false;
      if (started) {
        lastNavAt = current;
      }
      return started;
    }

    function handleWheel(event) {
      if (event.ctrlKey || event.metaKey || event.altKey) {
        return;
      }
      if (gesturesBlocked() || isTypingTarget(event.target)) {
        return;
      }
      var dx = event.deltaX || 0;
      var dy = event.deltaY || 0;
      if (event.deltaMode === 1) {
        dx *= 16;
        dy *= 16;
      } else if (event.deltaMode === 2) {
        dx *= window.innerHeight || 800;
        dy *= window.innerHeight || 800;
      }
      if (Math.abs(dy) < 1) {
        return;
      }
      // Ignore horizontal swipes / pinch-like diagonal gestures.
      if (Math.abs(dx) > Math.abs(dy) * 0.85) {
        return;
      }
      var current = timeNow();
      if (current - wheelLastAt > WHEEL_WINDOW) {
        wheelAccum = 0;
      }
      if ((wheelAccum > 0 && dy < 0) || (wheelAccum < 0 && dy > 0)) {
        wheelAccum = 0;
      }
      wheelAccum += dy;
      wheelLastAt = current;
      if (Math.abs(wheelAccum) < WHEEL_THRESHOLD) {
        return;
      }
      // Wheel/scroll down (positive deltaY) moves to the older reel;
      // scrolling up moves to the newer reel.
      var direction = wheelAccum > 0 ? "older" : "newer";
      var link = navLinkFor(direction);
      if (!link) {
        wheelAccum = 0;
        return;
      }
      event.preventDefault();
      wheelAccum = 0;
      if (gesturesBlocked()) {
        return;
      }
      if (current - lastNavAt < NAV_COOLDOWN) {
        return;
      }
      lastNavAt = current;
      navigate(direction, link.href);
    }

    function isInteractiveTarget(target) {
      return Boolean(
        target &&
          target.closest &&
          target.closest("button, a, summary, input, textarea, select, label, [role='button']")
      );
    }

    function touchCentroid(touches) {
      var x = 0;
      var y = 0;
      for (var i = 0; i < touches.length; i += 1) {
        x += touches[i].clientX;
        y += touches[i].clientY;
      }
      return { x: x / touches.length, y: y / touches.length };
    }

    function clearSingleTapTimer() {
      if (singleTapTimer) {
        window.clearTimeout(singleTapTimer);
        singleTapTimer = null;
      }
    }

    function resetSwipeVisual() {
      if (!stage) {
        return;
      }
      stage.classList.remove("is-reel-dragging");
      stage.style.removeProperty("--reel-swipe-y");
    }

    function showReelHeart(x, y) {
      if (!player) {
        return;
      }
      player.querySelectorAll(".post-heart-burst").forEach(function (node) {
        node.remove();
      });
      var heart = document.createElement("span");
      heart.className = "post-heart-burst";
      heart.setAttribute("aria-hidden", "true");
      heart.innerHTML =
        '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z"/></svg>';
      if (typeof x === "number" && typeof y === "number") {
        var rect = player.getBoundingClientRect();
        heart.style.left = Math.round(x - rect.left) + "px";
        heart.style.top = Math.round(y - rect.top) + "px";
      }
      player.appendChild(heart);
      window.setTimeout(function () {
        heart.remove();
      }, 900);
    }

    function likeReelFromDoubleTap() {
      var button = viewer.querySelector(".like-button[data-post-id]");
      if (!button || button.disabled) {
        return;
      }
      // Double-tap only ever likes; it never removes an existing like.
      if (button.getAttribute("data-action") === "unlike") {
        return;
      }
      button.click();
    }

    function handleReelTap(x, y) {
      var mobile =
        typeof window.matchMedia === "function" &&
        window.matchMedia("(max-width: 760px)").matches;
      if (!mobile) {
        handleVideoClick();
        return;
      }
      var current = Date.now();
      if (
        lastTap &&
        current - lastTap.time <= DOUBLE_TAP_WINDOW &&
        Math.hypot(x - lastTap.x, y - lastTap.y) <= DOUBLE_TAP_DISTANCE
      ) {
        clearSingleTapTimer();
        lastTap = null;
        showReelHeart(x, y);
        likeReelFromDoubleTap();
        if (needsSoundUnlock) {
          enableSoundFromGesture();
        }
        return;
      }
      lastTap = { x: x, y: y, time: current };
      clearSingleTapTimer();
      singleTapTimer = window.setTimeout(function () {
        singleTapTimer = null;
        lastTap = null;
        if (needsSoundUnlock) {
          enableSoundFromGesture();
        } else {
          toggleFromUser();
        }
      }, DOUBLE_TAP_WINDOW);
    }

    function handleTouchStart(event) {
      if (event.touches.length === 0) {
        return;
      }
      if (isInteractiveTarget(event.target)) {
        touchState = null;
        return;
      }
      suppressVideoClickUntil = timeNow() + 600;
      if (gesturesBlocked()) {
        touchState = null;
        return;
      }
      // If a two-finger gesture is forming before the drag locks in,
      // re-anchor the start point at the new centroid.
      if (touchState && touchState.locked) {
        return;
      }
      if (event.touches.length > 2) {
        touchState = null;
        resetSwipeVisual();
        return;
      }
      var center = touchCentroid(event.touches);
      touchState = {
        startX: center.x,
        startY: center.y,
        lastX: center.x,
        lastY: center.y,
        startTime: timeNow(),
        moved: false,
        horizontal: false,
        tracked: false,
        locked: false,
        multi: event.touches.length > 1,
      };
    }

    function handleTouchMove(event) {
      if (!touchState || event.touches.length === 0) {
        return;
      }
      if (gesturesBlocked()) {
        touchState = null;
        resetSwipeVisual();
        return;
      }
      if (event.touches.length > 2) {
        touchState = null;
        resetSwipeVisual();
        return;
      }
      var center = touchCentroid(event.touches);
      var dx = center.x - touchState.startX;
      var dy = center.y - touchState.startY;
      touchState.lastX = center.x;
      touchState.lastY = center.y;
      if (event.touches.length > 1) {
        touchState.multi = true;
      }
      if (!touchState.locked) {
        if (Math.abs(dx) < 8 && Math.abs(dy) < 8) {
          return;
        }
        touchState.moved = true;
        clearSingleTapTimer();
        lastTap = null;
        if (Math.abs(dx) > Math.abs(dy) * 1.15) {
          touchState.horizontal = true;
          touchState.locked = true;
          touchState.tracked = false;
          resetSwipeVisual();
          return;
        }
        if (Math.abs(dy) > Math.abs(dx) * 1.15) {
          touchState.locked = true;
          touchState.tracked = true;
        } else {
          return;
        }
      }
      if (!touchState.tracked) {
        return;
      }
      // Slide animation only: keep the current reel still while tracking the
      // gesture, then slide after release.
      event.preventDefault();
    }

    function finishTouch(event, cancelled) {
      if (!touchState) {
        return;
      }
      // Wait until every finger has lifted before completing a touch gesture.
      if (!cancelled && event.type === "touchend" && event.touches.length > 0) {
        return;
      }
      var state = touchState;
      touchState = null;
      var dx = state.lastX - state.startX;
      var dy = state.lastY - state.startY;
      if (state.tracked) {
        var threshold = Math.min(96, Math.max(56, (player ? player.clientHeight : 480) * 0.12));
        var direction = dy < 0 ? "older" : "newer";
        var shouldNavigate =
          !cancelled &&
          Math.abs(dy) >= threshold &&
          (dy < 0 ? dy <= -threshold : dy >= threshold) &&
          timeNow() - state.startTime <= 1200;
        resetSwipeVisual();
        if (shouldNavigate) {
          // Navigate after the browser finishes dispatching the touch sequence
          // so multi-touch state is cleaned up before the page unloads.
          window.setTimeout(function () {
            tryNavigate(direction);
          }, 0);
        }
        return;
      }
      if (cancelled || state.horizontal || state.moved || state.multi) {
        resetSwipeVisual();
        return;
      }
      if (event.type !== "touchend" || event.touches.length > 0) {
        return;
      }
      var endPoint = event.changedTouches && event.changedTouches[0];
      if (!endPoint) {
        return;
      }
      if (timeNow() - state.startTime > 600) {
        return;
      }
      handleReelTap(endPoint.clientX, endPoint.clientY);
    }

    bind(viewer, "wheel", handleWheel, { passive: false });
    if (player) {
      bind(player, "touchstart", handleTouchStart, { passive: true });
      bind(player, "touchmove", handleTouchMove, { passive: false });
      bind(player, "touchend", function (event) {
        finishTouch(event, false);
      }, { passive: true });
      bind(player, "touchcancel", function (event) {
        finishTouch(event, true);
      }, { passive: true });
    }

    function handleKey(event) {
      if (gesturesBlocked()) {
        return;
      }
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
          setMuted(!video.muted);
        }
      }
    }

    if (player && toggleButton && muteButton) {
      player.classList.add("is-enhanced");
      video.removeAttribute("controls");
      bind(video, "click", function (event) {
        if (timeNow() < suppressVideoClickUntil) {
          event.preventDefault();
          return;
        }
        handleVideoClick();
      });
      bind(toggleButton, "click", toggleFromUser);
      bind(muteButton, "click", function () {
        setMuted(!video.muted);
      });
    }
    if (promptButton) {
      bind(promptButton, "click", function (event) {
        event.preventDefault();
        enableSoundFromGesture();
      });
    }

    bind(video, "play", updatePlayUI);
    bind(video, "playing", updatePlayUI);
    bind(video, "pause", updatePlayUI);
    bind(video, "ended", updatePlayUI);
    bind(video, "loadedmetadata", updatePlayUI);
    bind(video, "volumechange", function () {
      updateMuteUI();
      updatePromptUI();
    });

    updatePlayUI();
    updateMuteUI();
    updatePromptUI();

    function startObserving() {
      if (observer || typeof window.IntersectionObserver !== "function") {
        return;
      }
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
    }

    if (!options.deferVisibility) {
      startObserving();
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
      navigate: function (direction, href, force) {
        return tryNavigate(direction, href, force);
      },
      startObserving: function () {
        startObserving();
        if (canAutoPlay()) {
          attemptPlay();
        }
      },
      destroy: function () {
        if (observer) {
          observer.disconnect();
          observer = null;
        }
        clearSingleTapTimer();
        touchState = null;
        lastTap = null;
        resetSwipeVisual();
        listeners.forEach(function (entry) {
          entry.target.removeEventListener(entry.type, entry.handler, entry.options);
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
  // In-place reel slide transitions (page viewer and overlay viewer)
  // ------------------------------------------------------------------------

  var SLIDE_DURATION = 360;
  var slideCache = {};
  var slidePending = {};
  var pageViewer = null;
  var pageHost = document.querySelector(".reels-page");
  var pageCurrentUrl = window.location.href;
  var pageHistoryIndex =
    history.state && typeof history.state.reelIndex === "number"
      ? history.state.reelIndex
      : 0;
  var pageSlideState = { transitioning: false, token: 0 };
  var overlaySlideState = { transitioning: false, token: 0 };

  function absoluteUrl(url) {
    try {
      return new URL(url, window.location.href).href;
    } catch (error) {
      return url;
    }
  }

  function samePageUrl(a, b) {
    return absoluteUrl(a) === absoluteUrl(b);
  }

  function rememberReelHtml(key, html) {
    slideCache[key] = html;
    var keys = Object.keys(slideCache);
    while (keys.length > 12) {
      delete slideCache[keys.shift()];
    }
  }

  function fetchReelHtml(url) {
    var key = absoluteUrl(url);
    if (Object.prototype.hasOwnProperty.call(slideCache, key)) {
      return Promise.resolve(slideCache[key]);
    }
    if (slidePending[key]) {
      return slidePending[key];
    }
    var request = fetch(partialUrl(key), {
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
        if (!html || html.indexOf("data-reel-viewer") === -1) {
          throw new Error("Reel viewer unavailable.");
        }
        rememberReelHtml(key, html);
        delete slidePending[key];
        return html;
      })
      .catch(function (error) {
        delete slidePending[key];
        throw error;
      });
    slidePending[key] = request;
    return request;
  }

  function prefetchReel(url) {
    if (!url) {
      return;
    }
    var key = absoluteUrl(url);
    if (
      Object.prototype.hasOwnProperty.call(slideCache, key) ||
      slidePending[key]
    ) {
      return;
    }
    fetchReelHtml(key).catch(function () {
      /* The target will be fetched on demand if prefetching fails. */
    });
  }

  function prefetchAdjacent(root) {
    if (!root) {
      return;
    }
    window.setTimeout(function () {
      if (!document.contains(root) || !root.__snapgramReel) {
        return;
      }
      root.querySelectorAll("a[data-reel-nav]").forEach(function (link) {
        prefetchReel(link.href);
      });
    }, 80);
  }

  function makeViewerOptions(kind, opts) {
    opts = opts || {};
    return {
      autoplay: Boolean(opts.autoplay),
      deferVisibility: Boolean(opts.deferVisibility),
      onNavigate: function (direction, href) {
        return startReelSlide(kind, direction, href, { fromHistory: false });
      },
    };
  }

  function createPageViewer(root, opts) {
    var instance = initViewer(root, makeViewerOptions("page", opts));
    pageViewer = instance;
    if (instance) {
      prefetchAdjacent(root);
    }
    return instance;
  }

  function createOverlayViewer(root, opts) {
    var instance = initViewer(root, makeViewerOptions("overlay", opts));
    overlayViewer = instance;
    if (instance) {
      prefetchAdjacent(root);
    }
    return instance;
  }

  function slideStateFor(kind) {
    return kind === "overlay" ? overlaySlideState : pageSlideState;
  }

  function slideHostFor(kind) {
    return kind === "overlay" ? overlayContent : pageHost;
  }

  function cancelSlide(kind) {
    var state = slideStateFor(kind);
    state.token += 1;
    state.transitioning = false;
    var host = slideHostFor(kind);
    if (host) {
      host.classList.remove("is-reel-sliding");
    }
    if (typeof state.cleanup === "function") {
      var cleanup = state.cleanup;
      state.cleanup = null;
      try {
        cleanup();
      } catch (error) {
        /* Ignore cleanup errors while cancelling a transition. */
      }
    }
  }

  function parseReelRoot(html) {
    var template = document.createElement("template");
    if ("content" in template) {
      template.innerHTML = html.trim();
      return template.content.querySelector("[data-reel-viewer]");
    }
    var wrapper = document.createElement("div");
    wrapper.innerHTML = html;
    return wrapper.querySelector("[data-reel-viewer]");
  }

  function startReelSlide(kind, direction, href, opts) {
    opts = opts || {};
    if (!direction || !href) {
      return false;
    }
    var state = slideStateFor(kind);
    if (state.transitioning) {
      if (!opts.fromHistory) {
        return false;
      }
      // A browser Back/Forward during an animation supersedes the transition
      // in progress and returns cleanly to the latest active viewer.
      cancelSlide(kind);
    }
    if (kind === "overlay" && (!overlayOpen || !overlayContent)) {
      return false;
    }
    var host = slideHostFor(kind);
    if (!host) {
      if (!opts.fromHistory) {
        window.location.assign(href);
      }
      return false;
    }
    var currentViewer = kind === "overlay" ? overlayViewer : pageViewer;
    var oldRoot = currentViewer ? currentViewer.root : host.querySelector("[data-reel-viewer]");
    if (!oldRoot || oldRoot.parentNode !== host) {
      if (!opts.fromHistory) {
        window.location.assign(href);
      }
      return false;
    }
    state.transitioning = true;
    var token = ++state.token;
    var targetUrl = absoluteUrl(href);

    function fail() {
      if (token !== state.token) {
        return;
      }
      state.transitioning = false;
      if (opts.fromHistory) {
        window.location.reload();
      } else {
        window.location.assign(targetUrl);
      }
    }

    if (Object.prototype.hasOwnProperty.call(slideCache, targetUrl)) {
      try {
        performReelSlide(
          kind,
          direction,
          targetUrl,
          slideCache[targetUrl],
          opts,
          state,
          token,
          currentViewer,
          oldRoot
        );
      } catch (error) {
        fail();
      }
      return true;
    }

    fetchReelHtml(targetUrl)
      .then(function (html) {
        if (token !== state.token || !state.transitioning) {
          return;
        }
        try {
          performReelSlide(
            kind,
            direction,
            targetUrl,
            html,
            opts,
            state,
            token,
            currentViewer,
            oldRoot
          );
        } catch (error) {
          fail();
        }
      })
      .catch(function () {
        fail();
      });
    return true;
  }

  function performReelSlide(
    kind,
    direction,
    href,
    html,
    opts,
    state,
    token,
    oldInstance,
    oldRoot
  ) {
    var host = slideHostFor(kind);
    var newRoot = parseReelRoot(html);
    if (
      !host ||
      !newRoot ||
      !oldRoot ||
      oldRoot.parentNode !== host ||
      token !== state.token
    ) {
      throw new Error("Reel viewer unavailable.");
    }

    // Start loading the incoming reel's media while it slides in.
    var incomingVideo = newRoot.querySelector("[data-reel-video]");
    if (incomingVideo) {
      incomingVideo.preload = "auto";
    }

    if (kind === "overlay") {
      if (!overlayOpen) {
        throw new Error("Reel overlay unavailable.");
      }
      history.replaceState({ reelOverlay: true }, "", href);
      overlay.classList.remove("is-comments-open");
    } else if (!opts.fromHistory) {
      pageHistoryIndex += 1;
      history.pushState(
        { reelViewer: true, reelIndex: pageHistoryIndex },
        "",
        href
      );
      pageCurrentUrl = absoluteUrl(href);
    } else {
      pageCurrentUrl = absoluteUrl(href);
    }

    function replaceInstantly() {
      if (oldInstance) {
        oldInstance.destroy();
      }
      oldRoot.replaceWith(newRoot);
      var instance =
        kind === "overlay"
          ? createOverlayViewer(newRoot, { autoplay: true })
          : createPageViewer(newRoot, { autoplay: true });
      state.transitioning = false;
      if (kind === "page") {
        try {
          window.scrollTo(0, 0);
        } catch (error) {
          /* Ignore scroll failures in restricted contexts. */
        }
      }
      return instance;
    }

    var canAnimate =
      !reduceMotion &&
      typeof oldRoot.animate === "function" &&
      typeof newRoot.animate === "function";
    if (!canAnimate) {
      replaceInstantly();
      return;
    }

    var oldRect = oldRoot.getBoundingClientRect();
    var hostRect = host.getBoundingClientRect();
    host.classList.add("is-reel-sliding");

    oldRoot.style.position = "absolute";
    oldRoot.style.top = oldRect.top - hostRect.top + "px";
    oldRoot.style.left = oldRect.left - hostRect.left + "px";
    oldRoot.style.width = oldRect.width + "px";
    oldRoot.style.height = oldRect.height + "px";
    oldRoot.style.margin = "0";
    oldRoot.style.zIndex = "2";
    oldRoot.style.pointerEvents = "none";
    oldRoot.setAttribute("aria-hidden", "true");
    if ("inert" in oldRoot) {
      oldRoot.inert = true;
    }
    if (oldInstance) {
      oldInstance.destroy();
    }
    oldRoot.parentNode.insertBefore(newRoot, oldRoot.nextSibling);

    var newInstance =
      kind === "overlay"
        ? createOverlayViewer(newRoot, {
            autoplay: true,
            deferVisibility: true,
          })
        : createPageViewer(newRoot, {
            autoplay: true,
            deferVisibility: true,
          });
    if (kind === "overlay") {
      overlay.classList.remove("is-comments-open");
    }

    var distance = Math.max(
      oldRect.height,
      newRoot.getBoundingClientRect().height,
      320
    );
    var exitY = direction === "older" ? -distance : distance;
    var enterY = direction === "older" ? distance : -distance;
    var oldAnim = null;
    var newAnim = null;
    var finished = false;

    function cleanup() {
      if (finished) {
        return;
      }
      finished = true;
      if (state.cleanup === cleanup) {
        state.cleanup = null;
      }
      host.classList.remove("is-reel-sliding");
      try {
        if (oldAnim) {
          oldAnim.cancel();
        }
        if (newAnim) {
          newAnim.cancel();
        }
      } catch (error) {
        /* Ignore already-finished animations. */
      }
      if (oldRoot.parentNode) {
        oldRoot.parentNode.removeChild(oldRoot);
      }
      if (token === state.token) {
        state.transitioning = false;
        if (
          newInstance &&
          newRoot.isConnected &&
          newRoot.__snapgramReel === newInstance
        ) {
          newInstance.startObserving();
        } else if (newInstance) {
          newInstance.destroy();
        }
        if (kind === "page") {
          try {
            window.scrollTo(0, 0);
          } catch (error) {
            /* Ignore scroll failures in restricted contexts. */
          }
        }
      } else if (newInstance && newRoot.__snapgramReel === newInstance) {
        newInstance.destroy();
      }
    }
    state.cleanup = cleanup;

    try {
      oldAnim = oldRoot.animate(
        [
          { transform: "translateY(0)" },
          { transform: "translateY(" + exitY + "px)" },
        ],
        {
          duration: SLIDE_DURATION,
          easing: "cubic-bezier(0.22, 0.61, 0.36, 1)",
          fill: "forwards",
        }
      );
      newAnim = newRoot.animate(
        [
          { transform: "translateY(" + enterY + "px)" },
          { transform: "translateY(0)" },
        ],
        {
          duration: SLIDE_DURATION,
          easing: "cubic-bezier(0.22, 0.61, 0.36, 1)",
          fill: "backwards",
        }
      );
    } catch (error) {
      cleanup();
      return;
    }

    var remaining = 2;
    var timer = window.setTimeout(cleanup, SLIDE_DURATION + 120);
    function animationDone() {
      remaining -= 1;
      if (remaining <= 0) {
        window.clearTimeout(timer);
        cleanup();
      }
    }
    if (oldAnim && oldAnim.finished && typeof oldAnim.finished.then === "function") {
      oldAnim.finished.then(animationDone, animationDone);
    } else {
      window.setTimeout(animationDone, SLIDE_DURATION);
    }
    if (newAnim && newAnim.finished && typeof newAnim.finished.then === "function") {
      newAnim.finished.then(animationDone, animationDone);
    } else {
      window.setTimeout(animationDone, SLIDE_DURATION);
    }
  }

  function pageDirectionForHistory() {
    var target = window.location.href;
    var state = history.state;
    if (samePageUrl(target, pageCurrentUrl)) {
      return null;
    }
    if (state && typeof state.reelIndex === "number") {
      var previousIndex = pageHistoryIndex;
      pageHistoryIndex = state.reelIndex;
      return state.reelIndex < previousIndex ? "newer" : "older";
    }
    pageHistoryIndex = 0;
    var root = pageViewer
      ? pageViewer.root
      : pageHost
        ? pageHost.querySelector("[data-reel-viewer]")
        : null;
    if (root) {
      var newerLink = root.querySelector('a[data-reel-nav="newer"]');
      if (newerLink && samePageUrl(newerLink.href, target)) {
        return "newer";
      }
      var olderLink = root.querySelector('a[data-reel-nav="older"]');
      if (olderLink && samePageUrl(olderLink.href, target)) {
        return "older";
      }
    }
    return "newer";
  }

  function handlePagePopstate() {
    if (!pageHost || (!pageViewer && !pageHost.querySelector("[data-reel-viewer]"))) {
      return;
    }
    var direction = pageDirectionForHistory();
    if (!direction) {
      return;
    }
    startReelSlide("page", direction, window.location.href, {
      fromHistory: true,
    });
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
    cancelSlide("overlay");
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
        cancelSlide("overlay");
        destroyOverlayViewer();
        overlay.classList.remove("is-comments-open");
        overlayContent.innerHTML = html;
        var root = overlayContent.querySelector("[data-reel-viewer]");
        if (!root) {
          throw new Error("Reel viewer unavailable.");
        }
        overlayViewer = createOverlayViewer(root, { autoplay: true });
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
    cancelSlide("overlay");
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

  window.addEventListener("popstate", function (event) {
    if (overlayOpen) {
      finalizeOverlayClose();
      return;
    }
    if (event.state && event.state.reelOverlay && overlay) {
      activateOverlay(window.location.href, true);
      return;
    }
    handlePagePopstate();
  });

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

    // Navigation arrows slide to the next/previous reel in place, both in
    // the fullscreen overlay and on the direct reel page.
    var reelNav = target.closest("a[data-reel-nav]");
    if (reelNav) {
      var navRoot = reelNav.closest("[data-reel-viewer]");
      var navViewer = navRoot ? navRoot.__snapgramReel : null;
      if (navViewer && typeof navViewer.navigate === "function") {
        event.preventDefault();
        navViewer.navigate(reelNav.getAttribute("data-reel-nav"), reelNav.href, true);
        return;
      }
      if (reelNav.closest("[data-reel-overlay]")) {
        event.preventDefault();
        startReelSlide(
          "overlay",
          reelNav.getAttribute("data-reel-nav"),
          reelNav.href,
          { fromHistory: false }
        );
        return;
      }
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

  document.querySelectorAll("[data-reel-viewer]").forEach(function (root) {
    if (!root.closest("[data-reel-overlay]")) {
      createPageViewer(root, { autoplay: true });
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
