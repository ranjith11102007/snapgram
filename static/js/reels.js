/* SNAPGRAM - Reels viewer: autoplay, play/pause, mute, and keyboard navigation. */
(function () {
  "use strict";

  var viewer = document.querySelector("[data-reel-viewer]");
  var video = viewer ? viewer.querySelector("[data-reel-video]") : null;
  if (!viewer || !video) {
    return;
  }

  var player = viewer.querySelector("[data-reel-player]") || video.parentElement;
  var toggleButton = viewer.querySelector("[data-reel-toggle]");
  var muteButton = viewer.querySelector("[data-reel-mute]");
  var reduceMotion = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;
  var userPaused = false;
  var isVisible = true;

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

  if (player && toggleButton && muteButton) {
    /* Enhance the native video into the Instagram-style custom controls. */
    player.classList.add("is-enhanced");
    video.removeAttribute("controls");

    video.addEventListener("click", toggleFromUser);
    toggleButton.addEventListener("click", toggleFromUser);
    muteButton.addEventListener("click", function () {
      video.muted = !video.muted;
      updateMuteUI();
    });
  }

  video.addEventListener("play", updatePlayUI);
  video.addEventListener("playing", updatePlayUI);
  video.addEventListener("pause", updatePlayUI);
  video.addEventListener("ended", updatePlayUI);
  video.addEventListener("loadedmetadata", updatePlayUI);
  video.addEventListener("volumechange", updateMuteUI);

  updatePlayUI();
  updateMuteUI();

  if (typeof window.IntersectionObserver === "function") {
    var observer = new IntersectionObserver(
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

  document.addEventListener("visibilitychange", function () {
    if (document.hidden) {
      if (!video.paused) {
        video.pause();
      }
    } else if (canAutoPlay()) {
      attemptPlay();
    }
  });

  window.addEventListener("pagehide", function () {
    if (!video.paused) {
      video.pause();
    }
  });

  window.addEventListener("pageshow", function (event) {
    if (event.persisted) {
      userPaused = false;
      if (canAutoPlay()) {
        attemptPlay();
      }
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }
    var target = event.target;
    var tag = target && target.tagName ? target.tagName.toLowerCase() : "";
    if (
      target &&
      (target.isContentEditable ||
        tag === "input" ||
        tag === "textarea" ||
        tag === "select")
    ) {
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
        window.location.assign(link.href);
      }
      return;
    }

    if (
      (event.key === " " || event.key === "Spacebar") &&
      player &&
      player.classList.contains("is-enhanced") &&
      !(target && target.closest && target.closest("button, a, summary, input, textarea, select"))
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
  });
})();
