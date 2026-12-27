/* SNAPGRAM - social UI enhancements: hover profile cards, follow actions, post menus, messages drawer. */
(function () {
  "use strict";

  var finePointer = window.matchMedia
    ? window.matchMedia("(hover: hover) and (pointer: fine)").matches
    : true;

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

  function csrfToken(root) {
    var scope = root || document;
    var input = scope.querySelector("input[name=csrfmiddlewaretoken]");
    if (input && input.value) {
      return input.value;
    }
    return getCookie("csrftoken");
  }

  function setFollowButtonState(button, following) {
    if (!button) {
      return;
    }
    button.setAttribute("data-action", following ? "unfollow" : "follow");
    button.textContent = following ? "Unfollow" : "Follow";
    button.classList.toggle("btn--secondary", Boolean(following));
  }

  function applyFollowState(username, data) {
    var following = Boolean(data.following || data.type === "follow");
    document.querySelectorAll(".follow-button").forEach(function (button) {
      if (button.getAttribute("data-user") === username) {
        setFollowButtonState(button, following);
      }
    });
    document.querySelectorAll("[data-hover-follow]").forEach(function (form) {
      var body = form.closest("[data-profile-card-user]");
      if (!body || body.getAttribute("data-profile-card-user") !== username) {
        return;
      }
      var button = form.querySelector("button");
      if (button) {
        setFollowButtonState(button, following);
      }
    });
    if (typeof data.followers_count !== "undefined") {
      document.querySelectorAll("[data-profile-card-user]").forEach(function (body) {
        if (body.getAttribute("data-profile-card-user") !== username) {
          return;
        }
        var count = body.querySelector("[data-card-followers]");
        if (count) {
          count.textContent = data.followers_count;
        }
      });
      document.querySelectorAll(".follow-count").forEach(function (el) {
        el.textContent = data.followers_count + " followers";
      });
      document.querySelectorAll("[data-followers-stat]").forEach(function (el) {
        el.textContent = data.followers_count;
      });
    }
  }

  // Profile follow buttons (AJAX, keeps the page in place).
  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest(".follow-button") : null;
    if (!button) {
      return;
    }
    event.preventDefault();
    if (button.getAttribute("data-busy") === "1") {
      return;
    }
    var username = button.getAttribute("data-user");
    if (!username) {
      return;
    }
    button.setAttribute("data-busy", "1");
    button.disabled = true;
    var followUrl =
      button.getAttribute("data-follow-url") ||
      "/u/u/" + encodeURIComponent(username) + "/follow/";
    fetch(followUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "X-CSRFToken": csrfToken(button.closest("form") || document),
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ action: button.getAttribute("data-action") || "follow" })
    })
      .then(function (response) {
        return response.json().then(function (data) {
          if (!response.ok) {
            throw new Error(data.detail || "Could not update follow.");
          }
          return data;
        });
      })
      .then(function (data) {
        applyFollowState(username, data);
        hoverCardCache[username] = null;
      })
      .catch(function () {
        /* Leave the button state untouched when the request fails. */
      })
      .finally(function () {
        button.removeAttribute("data-busy");
        button.disabled = false;
      });
  });

  // ------------------------------------------------------------------------
  // Post "..." menus
  // ------------------------------------------------------------------------

  function closeOpenMenus(except) {
    document.querySelectorAll(".post-menu[open]").forEach(function (details) {
      if (details !== except) {
        details.removeAttribute("open");
        var card = details.closest(".post-card");
        if (card) {
          card.classList.remove("is-menu-open");
        }
      }
    });
  }

  document.querySelectorAll(".post-menu").forEach(function (details) {
    details.addEventListener("toggle", function () {
      var card = details.closest(".post-card");
      if (details.open) {
        closeOpenMenus(details);
        if (card) {
          card.classList.add("is-menu-open");
        }
      } else if (card) {
        card.classList.remove("is-menu-open");
      }
    });
  });

  document.addEventListener("click", function (event) {
    var openMenu = event.target.closest ? event.target.closest(".post-menu[open]") : null;
    if (!openMenu) {
      closeOpenMenus();
      return;
    }
    var item = event.target.closest(".post-menu-item");
    if (item) {
      window.setTimeout(function () {
        if (openMenu.open) {
          openMenu.removeAttribute("open");
        }
      }, 0);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      closeOpenMenus();
    }
  });

  // ------------------------------------------------------------------------
  // Lazy hover profile cards
  // ------------------------------------------------------------------------

  var hoverCardCache = {};
  var hoverCard = null;
  var hoverTrigger = null;
  var hoverUsername = null;
  var hoverShowTimer = null;
  var hoverHideTimer = null;
  var hoverRequestId = 0;

  function ensureHoverCard() {
    if (hoverCard) {
      return hoverCard;
    }
    hoverCard = document.createElement("div");
    hoverCard.className = "profile-hover-card";
    hoverCard.id = "profile-hover-card";
    hoverCard.setAttribute("role", "dialog");
    hoverCard.setAttribute("aria-label", "Profile preview");
    hoverCard.hidden = true;
    hoverCard.addEventListener("mouseenter", function () {
      window.clearTimeout(hoverHideTimer);
    });
    hoverCard.addEventListener("mouseleave", function () {
      scheduleHideHoverCard(220);
    });
    hoverCard.addEventListener("submit", function (event) {
      var form = event.target.closest("[data-hover-follow]");
      if (!form) {
        return;
      }
      event.preventDefault();
      var account = form.closest("[data-profile-card-user]");
      var username = account ? account.getAttribute("data-profile-card-user") : "";
      var button = form.querySelector("button");
      if (!username || !button || button.getAttribute("data-busy") === "1") {
        return;
      }
      button.setAttribute("data-busy", "1");
      button.disabled = true;
      fetch(form.getAttribute("action"), {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "X-CSRFToken": csrfToken(form),
          "X-Requested-With": "XMLHttpRequest"
        },
        body: new FormData(form)
      })
        .then(function (response) {
          return response.json().then(function (data) {
            if (!response.ok) {
              throw new Error(data.detail || "Could not update follow.");
            }
            return data;
          });
        })
        .then(function (data) {
          applyFollowState(username, data);
          hoverCardCache[username] = null;
        })
        .catch(function () {})
        .finally(function () {
          button.removeAttribute("data-busy");
          button.disabled = false;
        });
    });
    document.body.appendChild(hoverCard);
    return hoverCard;
  }

  function positionHoverCard(trigger) {
    if (!hoverCard || hoverCard.hidden || !trigger) {
      return;
    }
    var margin = 10;
    var rect = trigger.getBoundingClientRect();
    var cardRect = hoverCard.getBoundingClientRect();
    var width = cardRect.width || 330;
    var height = cardRect.height || 260;
    var left = rect.left;
    if (left + width > window.innerWidth - margin) {
      left = window.innerWidth - width - margin;
    }
    if (left < margin) {
      left = margin;
    }
    var top = rect.bottom + 8;
    if (top + height > window.innerHeight - margin) {
      var above = rect.top - height - 8;
      if (above >= margin) {
        top = above;
      } else {
        top = Math.max(margin, window.innerHeight - height - margin);
      }
    }
    hoverCard.style.left = Math.round(left) + "px";
    hoverCard.style.top = Math.round(top) + "px";
  }

  function hideHoverCard() {
    window.clearTimeout(hoverShowTimer);
    window.clearTimeout(hoverHideTimer);
    hoverShowTimer = null;
    hoverHideTimer = null;
    hoverRequestId += 1;
    hoverTrigger = null;
    hoverUsername = null;
    if (hoverCard) {
      hoverCard.hidden = true;
    }
  }

  function scheduleHideHoverCard(delay) {
    window.clearTimeout(hoverHideTimer);
    hoverHideTimer = window.setTimeout(function () {
      if (hoverCard && hoverCard.matches && hoverCard.matches(":hover")) {
        return;
      }
      hideHoverCard();
    }, typeof delay === "number" ? delay : 200);
  }

  function renderHoverCard(username, html) {
    var card = ensureHoverCard();
    card.innerHTML = html;
    card.hidden = false;
    positionHoverCard(hoverTrigger);
  }

  function showHoverCard(trigger) {
    if (!trigger) {
      return;
    }
    var username = trigger.getAttribute("data-profile-card");
    if (!username) {
      return;
    }
    window.clearTimeout(hoverHideTimer);
    hoverTrigger = trigger;
    hoverUsername = username;
    var card = ensureHoverCard();
    var cached = hoverCardCache[username];
    if (cached) {
      renderHoverCard(username, cached);
      return;
    }
    hoverRequestId += 1;
    var requestId = hoverRequestId;
    card.hidden = false;
    card.innerHTML =
      '<div class="profile-hover-loading" role="status">Loading profile...</div>';
    positionHoverCard(trigger);
    var cardUrl =
      trigger.getAttribute("data-profile-card-url") ||
      "/u/u/" + encodeURIComponent(username) + "/card/";
    fetch(cardUrl, {
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest" }
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("Could not load profile.");
        }
        return response.text();
      })
      .then(function (html) {
        hoverCardCache[username] = html;
        if (requestId !== hoverRequestId || hoverUsername !== username) {
          return;
        }
        renderHoverCard(username, html);
      })
      .catch(function () {
        if (requestId !== hoverRequestId || hoverUsername !== username) {
          return;
        }
        card.hidden = false;
        card.innerHTML =
          '<div class="profile-hover-loading" role="status">Profile preview unavailable.</div>';
        positionHoverCard(hoverTrigger);
      });
  }

  function scheduleShowHoverCard(trigger) {
    window.clearTimeout(hoverShowTimer);
    window.clearTimeout(hoverHideTimer);
    hoverShowTimer = window.setTimeout(function () {
      showHoverCard(trigger);
    }, 320);
  }

  document.addEventListener("mouseover", function (event) {
    if (!finePointer) {
      return;
    }
    var trigger = event.target.closest
      ? event.target.closest("[data-profile-card]")
      : null;
    if (!trigger) {
      return;
    }
    if (event.relatedTarget && trigger.contains(event.relatedTarget)) {
      return;
    }
    if (trigger === hoverTrigger && hoverCard && !hoverCard.hidden) {
      window.clearTimeout(hoverHideTimer);
      return;
    }
    scheduleShowHoverCard(trigger);
  });

  document.addEventListener("mouseout", function (event) {
    if (!finePointer) {
      return;
    }
    var trigger = event.target.closest
      ? event.target.closest("[data-profile-card]")
      : null;
    if (!trigger) {
      return;
    }
    if (event.relatedTarget && trigger.contains(event.relatedTarget)) {
      return;
    }
    if (hoverTrigger === trigger && hoverCard && hoverCard.contains(event.relatedTarget)) {
      return;
    }
    if (hoverTrigger === trigger || hoverShowTimer) {
      scheduleHideHoverCard(240);
    }
  });

  document.addEventListener("focusin", function (event) {
    var trigger = event.target.closest
      ? event.target.closest("[data-profile-card]")
      : null;
    if (!trigger) {
      return;
    }
    showHoverCard(trigger);
  });

  document.addEventListener("focusout", function (event) {
    if (!hoverTrigger) {
      return;
    }
    if (event.relatedTarget && (hoverTrigger.contains(event.relatedTarget) || (hoverCard && hoverCard.contains(event.relatedTarget)))) {
      return;
    }
    scheduleHideHoverCard(140);
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && hoverCard && !hoverCard.hidden) {
      hideHoverCard();
    }
  });

  window.addEventListener("scroll", function () {
    if (hoverCard && !hoverCard.hidden) {
      hideHoverCard();
    }
  }, true);

  window.addEventListener("resize", function () {
    if (hoverCard && !hoverCard.hidden) {
      hideHoverCard();
    }
  });

  // ------------------------------------------------------------------------
  // Floating Messages drawer
  // ------------------------------------------------------------------------

  var drawer = document.querySelector("[data-messages-drawer]");
  if (drawer) {
    var launcher = drawer.querySelector("[data-messages-launcher]");
    var panel = drawer.querySelector("[data-messages-panel]");
    var panelBody = drawer.querySelector("[data-messages-body]");
    var closeButton = drawer.querySelector("[data-messages-close]");
    var drawerUrl = drawer.getAttribute("data-drawer-url") || "/chat/drawer/";

    var loadDrawer = function () {
      if (!panelBody) {
        return;
      }
      panelBody.innerHTML =
        '<p class="muted messages-panel-status">Loading conversations...</p>';
      fetch(drawerUrl, {
        credentials: "same-origin",
        headers: { "X-Requested-With": "XMLHttpRequest" }
      })
        .then(function (response) {
          if (!response.ok) {
            throw new Error("Could not load messages.");
          }
          return response.text();
        })
        .then(function (html) {
          panelBody.innerHTML = html;
        })
        .catch(function () {
          panelBody.innerHTML =
            '<p class="messages-panel-status field-error" role="alert">Could not load messages. <a href="/chat/">Open your inbox</a>.</p>';
        });
    };

    var setDrawerOpen = function (open) {
      if (!panel || !launcher) {
        return;
      }
      panel.hidden = !open;
      launcher.setAttribute("aria-expanded", open ? "true" : "false");
      drawer.classList.toggle("is-open", open);
      if (open) {
        loadDrawer();
        if (closeButton) {
          closeButton.focus();
        }
      }
    };

    if (launcher) {
      launcher.addEventListener("click", function () {
        setDrawerOpen(panel.hidden);
      });
    }
    if (closeButton) {
      closeButton.addEventListener("click", function () {
        setDrawerOpen(false);
        if (launcher) {
          launcher.focus();
        }
      });
    }
    document.addEventListener("click", function (event) {
      if (panel && !panel.hidden && !drawer.contains(event.target)) {
        setDrawerOpen(false);
      }
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && panel && !panel.hidden) {
        setDrawerOpen(false);
        if (launcher) {
          launcher.focus();
        }
      }
    });
  }
})();
