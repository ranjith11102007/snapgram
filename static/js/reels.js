/* SNAPGRAM - Reels viewport autoplay/pause (progressive enhancement, no dependencies). */
(function () {
  "use strict";

  var videos = Array.prototype.slice.call(
    document.querySelectorAll("[data-reel-video]")
  );
  if (!videos.length) {
    return;
  }

  var reduceMotion = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;
  var autoPaused = [];
  var activeVideo = null;

  function markAutoPause(video) {
    if (autoPaused.indexOf(video) === -1) {
      autoPaused.push(video);
    }
  }

  function clearAutoPause(video) {
    var index = autoPaused.indexOf(video);
    if (index !== -1) {
      autoPaused.splice(index, 1);
    }
  }

  function pauseAutomatically(video) {
    if (!video || video.paused) {
      return;
    }
    markAutoPause(video);
    video.pause();
  }

  function playVideo(video) {
    if (!video || !video.paused) {
      return;
    }
    var attempt = video.play();
    if (attempt && typeof attempt.catch === "function") {
      attempt.catch(function () {
        /* Autoplay may be blocked; the native controls remain available. */
      });
    }
  }

  function pauseOthers(except) {
    videos.forEach(function (video) {
      if (video !== except) {
        pauseAutomatically(video);
      }
    });
  }

  videos.forEach(function (video) {
    video.addEventListener("pause", function () {
      if (autoPaused.indexOf(video) !== -1) {
        clearAutoPause(video);
        return;
      }
      if (!video.ended) {
        video.setAttribute("data-user-paused", "1");
      }
    });
    video.addEventListener("play", function () {
      video.removeAttribute("data-user-paused");
      clearAutoPause(video);
      activeVideo = video;
      pauseOthers(video);
    });
  });

  if (reduceMotion || typeof window.IntersectionObserver !== "function") {
    /* Respect reduced motion and keep native controls when unsupported. */
    return;
  }

  var observer = new IntersectionObserver(
    function (entries) {
      entries.forEach(function (entry) {
        var video = entry.target;
        if (entry.isIntersecting && entry.intersectionRatio >= 0.55) {
          activeVideo = video;
          if (!video.hasAttribute("data-user-paused")) {
            pauseOthers(video);
            playVideo(video);
          }
        } else {
          if (activeVideo === video) {
            activeVideo = null;
          }
          pauseAutomatically(video);
          if (!entry.isIntersecting) {
            video.removeAttribute("data-user-paused");
          }
        }
      });
    },
    { threshold: [0, 0.55, 0.85] }
  );

  videos.forEach(function (video) {
    observer.observe(video);
  });

  document.addEventListener("visibilitychange", function () {
    if (document.hidden) {
      videos.forEach(pauseAutomatically);
    } else if (
      activeVideo &&
      !activeVideo.hasAttribute("data-user-paused")
    ) {
      pauseOthers(activeVideo);
      playVideo(activeVideo);
    }
  });

  window.addEventListener("pagehide", function () {
    videos.forEach(pauseAutomatically);
  });
})();
