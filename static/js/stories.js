/* SNAPGRAM - full-screen photo/video story viewer (progressive enhancement, no dependencies). */
(function () {
  "use strict";

  var root = document.querySelector("[data-story-viewer]");
  if (!root) {
    return;
  }

  var slides = Array.prototype.slice.call(root.querySelectorAll(".story-slide"));
  var bars = Array.prototype.slice.call(root.querySelectorAll(".story-progress-bar"));
  var stage = root.querySelector("[data-story-stage]");
  var videoControls = root.querySelector("[data-story-video-controls]");
  var closeLink = root.querySelector(".story-viewer-close");
  var closeUrl = closeLink ? closeLink.getAttribute("href") : "/stories/";
  var SLIDE_MS = 5000;
  var MAX_CLIP_SECONDS = 60;
  var SEEK_STEP_SECONDS = 5;
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var index = 0;
  var paused = false;
  var currentVideo = null;
  var userMuted = true;
  var photoFrame = null;
  var photoStart = 0;
  var photoElapsed = 0;

  function setBarProgress(barIndex, value) {
    var bar = bars[barIndex];
    if (!bar) {
      return;
    }
    var clamped = Math.max(0, Math.min(1, value));
    bar.style.transform = "scaleX(" + clamped + ")";
  }

  function fullscreenElement() {
    return (
      document.fullscreenElement ||
      document.webkitFullscreenElement ||
      document.msFullscreenElement ||
      null
    );
  }

  function updateFullscreenUI() {
    if (!videoControls) {
      return;
    }
    var active = Boolean(fullscreenElement());
    videoControls.classList.toggle("is-fullscreen", active);
    var button = videoControls.querySelector("[data-story-video-fullscreen]");
    if (button) {
      var label = active ? "Exit fullscreen" : "Enter fullscreen";
      button.setAttribute("aria-label", label);
      button.setAttribute("title", label);
    }
  }

  function updateVideoUI() {
    if (!videoControls) {
      return;
    }
    var slide = slides[index];
    var videoActive = Boolean(currentVideo);
    videoControls.hidden = !videoActive;
    if (!videoActive) {
      videoControls.classList.remove("is-playing", "is-muted");
      return;
    }
    var playing = !currentVideo.paused && !currentVideo.ended;
    videoControls.classList.toggle("is-playing", playing);
    videoControls.classList.toggle("is-muted", userMuted);

    var toggle = videoControls.querySelector("[data-story-video-toggle]");
    if (toggle) {
      var toggleLabel = playing ? "Pause video" : "Play video";
      toggle.setAttribute("aria-label", toggleLabel);
      toggle.setAttribute("title", toggleLabel);
    }
    var mute = videoControls.querySelector("[data-story-video-mute]");
    if (mute) {
      var muteLabel = userMuted ? "Unmute video" : "Mute video";
      mute.setAttribute("aria-label", muteLabel);
      mute.setAttribute("title", muteLabel);
    }
    if (slide) {
      slide.classList.toggle("is-video-paused", !playing);
    }
  }

  function trimRange(video) {
    var start = Math.max(0, parseFloat(video.getAttribute("data-trim-start")) || 0) / 1000;
    var endMs = parseFloat(video.getAttribute("data-trim-end")) || 0;
    var duration = isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
    var end;
    if (endMs > 0) {
      end = endMs / 1000;
    } else if (duration > 0) {
      end = Math.min(duration, start + MAX_CLIP_SECONDS);
    } else {
      end = start + MAX_CLIP_SECONDS;
    }
    if (duration > 0) {
      start = Math.min(start, Math.max(0, duration - 0.2));
      end = Math.min(end, duration);
    }
    if (end <= start + 0.08) {
      end = duration > start ? duration : start + 0.1;
    }
    return { start: start, end: end };
  }

  function startCurrentVideo(video) {
    if (currentVideo !== video) {
      return;
    }
    var range = trimRange(video);
    try {
      if (Math.abs(video.currentTime - range.start) > 0.05) {
        video.currentTime = range.start;
      }
    } catch (error) {
      /* Metadata may still be settling; the next timeupdate corrects it. */
    }
    video.muted = userMuted;
    if (reduceMotion) {
      updateVideoUI();
      return;
    }
    var promise = video.play();
    if (promise && typeof promise.catch === "function") {
      promise.catch(function () {
        if (currentVideo === video) {
          updateVideoUI();
        }
      });
    }
  }

  function toggleVideoPlay() {
    if (!currentVideo) {
      return;
    }
    if (currentVideo.paused) {
      var range = trimRange(currentVideo);
      if (currentVideo.currentTime >= range.end - 0.08) {
        try {
          currentVideo.currentTime = range.start;
        } catch (error) {
          /* Ignore seek failures; play still works from the current point. */
        }
      }
      var promise = currentVideo.play();
      if (promise && typeof promise.catch === "function") {
        promise.catch(function () {
          if (currentVideo) {
            updateVideoUI();
          }
        });
      }
    } else {
      currentVideo.pause();
    }
  }

  function pausePhoto() {
    if (photoFrame !== null) {
      window.cancelAnimationFrame(photoFrame);
      photoFrame = null;
      photoElapsed += performance.now() - photoStart;
    }
  }

  function photoTick(now) {
    if (paused) {
      photoFrame = null;
      return;
    }
    var total = photoElapsed + (now - photoStart);
    setBarProgress(index, total / SLIDE_MS);
    if (total >= SLIDE_MS) {
      photoFrame = null;
      photoElapsed = 0;
      render(index + 1);
      return;
    }
    photoFrame = window.requestAnimationFrame(photoTick);
  }

  function resumePhoto() {
    if (
      photoFrame !== null ||
      paused ||
      reduceMotion ||
      !slides[index] ||
      slides[index].getAttribute("data-slide-type") === "video"
    ) {
      return;
    }
    photoStart = performance.now();
    photoFrame = window.requestAnimationFrame(photoTick);
  }

  function startPhoto(restart) {
    if (photoFrame !== null) {
      window.cancelAnimationFrame(photoFrame);
      photoFrame = null;
    }
    if (restart) {
      photoElapsed = 0;
    }
    setBarProgress(index, photoElapsed / SLIDE_MS);
    if (reduceMotion || paused) {
      return;
    }
    photoStart = performance.now();
    photoFrame = window.requestAnimationFrame(photoTick);
  }

  function render(nextIndex) {
    if (nextIndex >= slides.length) {
      if (currentVideo) {
        var finished = currentVideo;
        currentVideo = null;
        finished.pause();
      }
      window.location.href = closeUrl;
      return;
    }
    if (nextIndex < 0) {
      nextIndex = 0;
    }

    if (photoFrame !== null) {
      window.cancelAnimationFrame(photoFrame);
      photoFrame = null;
    }
    photoElapsed = 0;

    if (currentVideo) {
      var previousVideo = currentVideo;
      currentVideo = null;
      previousVideo.pause();
    }

    index = nextIndex;
    slides.forEach(function (slide, i) {
      var current = i === index;
      slide.classList.toggle("is-current", current);
      if (!current) {
        slide.classList.remove("is-video-paused");
      }
    });
    if (videoControls) {
      videoControls.hidden = true;
    }

    bars.forEach(function (bar, i) {
      bar.classList.remove("is-running", "is-done");
      bar.style.transform = i < index ? "scaleX(1)" : "scaleX(0)";
    });

    var slide = slides[index];
    if (!slide) {
      return;
    }
    var video = slide.querySelector("[data-story-video]");
    if (video) {
      currentVideo = video;
      slide.classList.add("is-video-paused");
      updateVideoUI();
      if (video.readyState >= 1) {
        startCurrentVideo(video);
      }
    } else {
      startPhoto(true);
    }
  }

  function setupVideo(video) {
    video.addEventListener("loadedmetadata", function () {
      if (currentVideo === video) {
        startCurrentVideo(video);
      }
    });
    video.addEventListener("timeupdate", function () {
      if (currentVideo !== video) {
        return;
      }
      var range = trimRange(video);
      if (video.currentTime < range.start - 0.25 && !video.seeking) {
        try {
          video.currentTime = range.start;
        } catch (error) {
          /* Ignore transient seek errors. */
        }
        return;
      }
      var total = range.end - range.start;
      var progress = total > 0 ? (video.currentTime - range.start) / total : 1;
      setBarProgress(index, progress);
      if (video.currentTime >= range.end - 0.03) {
        video.pause();
        render(index + 1);
      }
    });
    video.addEventListener("play", function () {
      if (currentVideo === video) {
        updateVideoUI();
      }
    });
    video.addEventListener("pause", function () {
      if (currentVideo === video) {
        updateVideoUI();
      }
    });
    video.addEventListener("ended", function () {
      if (currentVideo === video) {
        render(index + 1);
      }
    });
    video.addEventListener("click", function (event) {
      if (currentVideo === video) {
        event.preventDefault();
        toggleVideoPlay();
      }
    });
  }

  slides.forEach(function (slide) {
    var video = slide.querySelector("[data-story-video]");
    if (video) {
      setupVideo(video);
      var bigPlay = slide.querySelector("[data-story-video-big-play]");
      if (bigPlay) {
        bigPlay.addEventListener("click", function (event) {
          event.preventDefault();
          event.stopPropagation();
          if (currentVideo && slides[index] === slide) {
            toggleVideoPlay();
          }
        });
      }
    }
  });

  if (videoControls) {
    var toggleButton = videoControls.querySelector("[data-story-video-toggle]");
    var backButton = videoControls.querySelector("[data-story-video-back]");
    var forwardButton = videoControls.querySelector("[data-story-video-forward]");
    var muteButton = videoControls.querySelector("[data-story-video-mute]");
    var fullscreenButton = videoControls.querySelector("[data-story-video-fullscreen]");

    if (toggleButton) {
      toggleButton.addEventListener("click", toggleVideoPlay);
    }
    if (backButton) {
      backButton.addEventListener("click", function () {
        if (!currentVideo) {
          return;
        }
        var range = trimRange(currentVideo);
        currentVideo.currentTime = Math.max(range.start, currentVideo.currentTime - SEEK_STEP_SECONDS);
      });
    }
    if (forwardButton) {
      forwardButton.addEventListener("click", function () {
        if (!currentVideo) {
          return;
        }
        var range = trimRange(currentVideo);
        var target = currentVideo.currentTime + SEEK_STEP_SECONDS;
        if (target >= range.end - 0.05) {
          render(index + 1);
        } else {
          currentVideo.currentTime = target;
        }
      });
    }
    if (muteButton) {
      muteButton.addEventListener("click", function () {
        userMuted = !userMuted;
        if (currentVideo) {
          currentVideo.muted = userMuted;
        }
        updateVideoUI();
      });
    }
    if (fullscreenButton) {
      fullscreenButton.addEventListener("click", function () {
        if (fullscreenElement()) {
          if (document.exitFullscreen) {
            document.exitFullscreen();
          } else if (document.webkitExitFullscreen) {
            document.webkitExitFullscreen();
          } else if (document.msExitFullscreen) {
            document.msExitFullscreen();
          }
          return;
        }
        if (root.requestFullscreen) {
          var promise = root.requestFullscreen();
          if (promise && typeof promise.catch === "function") {
            promise.catch(function () {});
          }
        } else if (root.webkitRequestFullscreen) {
          root.webkitRequestFullscreen();
        } else if (currentVideo && currentVideo.webkitEnterFullscreen) {
          currentVideo.webkitEnterFullscreen();
        }
      });
    }
    document.addEventListener("fullscreenchange", updateFullscreenUI);
    document.addEventListener("webkitfullscreenchange", updateFullscreenUI);
    updateFullscreenUI();
  }

  root.querySelectorAll("[data-story-next]").forEach(function (button) {
    button.addEventListener("click", function () {
      render(index + 1);
    });
  });
  root.querySelectorAll("[data-story-prev]").forEach(function (button) {
    button.addEventListener("click", function () {
      render(index - 1);
    });
  });

  document.addEventListener("keydown", function (event) {
    var target = event.target;
    var tagName = target && target.tagName ? target.tagName.toLowerCase() : "";
    if (
      tagName === "input" ||
      tagName === "textarea" ||
      tagName === "select" ||
      (target && target.isContentEditable)
    ) {
      return;
    }
    if (event.key === "ArrowRight") {
      event.preventDefault();
      render(index + 1);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      render(index - 1);
    } else if (event.key === " " && currentVideo) {
      event.preventDefault();
      toggleVideoPlay();
    } else if (event.key === "Escape") {
      if (fullscreenElement()) {
        return;
      }
      window.location.href = closeUrl;
    }
  });

  // Pause photos while pressing/holding the story (videos use tap-to-pause).
  if (stage) {
    var pauseForHold = function (event) {
      if (
        event.target.closest &&
        event.target.closest("button, a, video, [data-story-video-controls]")
      ) {
        return;
      }
      var slide = slides[index];
      if (!slide || slide.getAttribute("data-slide-type") === "video") {
        return;
      }
      paused = true;
      pausePhoto();
    };
    var resumeFromHold = function () {
      if (!paused) {
        return;
      }
      paused = false;
      resumePhoto();
    };
    stage.addEventListener("pointerdown", pauseForHold);
    window.addEventListener("pointerup", resumeFromHold);
    window.addEventListener("pointercancel", resumeFromHold);
    stage.addEventListener("pointerleave", resumeFromHold);
  }

  // AJAX emoji reactions keep the viewer open.
  var csrfInput = root.querySelector("[name=csrfmiddlewaretoken]");
  var csrfToken = csrfInput ? csrfInput.value : "";
  root.querySelectorAll(".story-react-form").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      fetch(form.getAttribute("action"), {
        method: "POST",
        headers: {
          "X-CSRFToken": csrfToken,
          "X-Requested-With": "XMLHttpRequest",
        },
        body: new FormData(form),
      })
        .then(function (response) {
          if (!response.ok) {
            throw new Error("Reaction failed");
          }
          return response.json();
        })
        .then(function () {
          root.querySelectorAll(".story-emoji-btn").forEach(function (btn) {
            btn.classList.remove("is-selected");
          });
          var active = form.querySelector(".story-emoji-btn");
          if (active) {
            active.classList.add("is-selected");
          }
        })
        .catch(function (error) {
          console.error("Error:", error);
        });
    });
  });

  render(0);
})();
