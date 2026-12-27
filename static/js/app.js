/* SNAPGRAM — Nocturne Gallery progressive enhancements (no dependencies). */
(function () {
  "use strict";

  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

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

  document.querySelectorAll("[data-share-url]").forEach(function (button) {
    button.addEventListener("click", function () {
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

  // Like buttons give a springy ember pulse while the server confirms the toggle.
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

  // Warm pointer spotlight that follows the cursor over gallery post cards.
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
      ".chat-section, .story-manage-row, .stories-gallery"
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
