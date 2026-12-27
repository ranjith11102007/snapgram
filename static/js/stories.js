/* SNAPGRAM — full-screen story viewer (progressive enhancement, no dependencies). */
(function () {
  "use strict";

  var root = document.querySelector("[data-story-viewer]");
  if (!root) {
    return;
  }

  var slides = Array.prototype.slice.call(root.querySelectorAll(".story-slide"));
  var bars = Array.prototype.slice.call(root.querySelectorAll(".story-progress-bar"));
  var closeLink = root.querySelector(".story-viewer-close");
  var closeUrl = closeLink ? closeLink.getAttribute("href") : "/stories/";
  var SLIDE_MS = 5000;
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var index = 0;
  var paused = false;

  function render(nextIndex) {
    if (nextIndex >= slides.length) {
      window.location.href = closeUrl;
      return;
    }
    if (nextIndex < 0) {
      nextIndex = 0;
    }
    index = nextIndex;
    slides.forEach(function (slide, i) {
      slide.classList.toggle("is-current", i === index);
    });
    bars.forEach(function (bar, i) {
      bar.classList.remove("is-running", "is-done");
      bar.style.animationDuration = SLIDE_MS + "ms";
      if (i < index) {
        bar.classList.add("is-done");
      } else if (i === index && !reduceMotion && !paused) {
        // Restart the CSS animation cleanly.
        void bar.offsetWidth;
        bar.classList.add("is-running");
      }
    });
  }

  bars.forEach(function (bar) {
    bar.addEventListener("animationend", function () {
      if (!paused && !reduceMotion) {
        render(index + 1);
      }
    });
  });

  root.querySelectorAll("[data-story-prev]").forEach(function (button) {
    button.addEventListener("click", function () {
      render(index - 1);
    });
  });

  root.querySelectorAll("[data-story-next]").forEach(function (button) {
    button.addEventListener("click", function () {
      render(index + 1);
    });
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "ArrowRight") {
      render(index + 1);
    } else if (event.key === "ArrowLeft") {
      render(index - 1);
    } else if (event.key === "Escape") {
      window.location.href = closeUrl;
    }
  });

  // Pause while pressing/holding the story.
  var stage = root.querySelector(".story-slides");
  if (stage) {
    var pause = function () {
      paused = true;
      bars.forEach(function (bar) {
        bar.classList.remove("is-running");
      });
    };
    var resume = function () {
      paused = false;
      render(index);
    };
    stage.addEventListener("pointerdown", pause);
    stage.addEventListener("pointerup", resume);
    stage.addEventListener("pointercancel", resume);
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
