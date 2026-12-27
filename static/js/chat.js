/* SNAPGRAM — HTTP-polled direct chat (progressive enhancement, no dependencies). */
(function () {
  "use strict";

  var root = document.querySelector("[data-chat-thread]");
  if (!root) {
    return;
  }

  var pollUrl = root.getAttribute("data-poll-url");
  var sendUrl = root.getAttribute("data-send-url");
  var after = parseInt(root.getAttribute("data-after") || "0", 10);
  var list = root.querySelector("[data-chat-messages]");
  var status = root.querySelector("[data-chat-status]");
  var form = root.querySelector(".chat-composer");
  var csrfInput = root.querySelector("[name=csrfmiddlewaretoken]");
  var csrfToken = csrfInput ? csrfInput.value : "";
  var POLL_INTERVAL_MS = 5000;
  var reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function setStatus(label) {
    if (status) {
      status.textContent = label;
    }
  }

  function scrollToBottom() {
    var container = root.querySelector(".chat-thread-scroll") || document.scrollingElement;
    if (container) {
      container.scrollTop = container.scrollHeight;
    }
  }

  function appendMessage(payload) {
    if (!list || !payload || !payload.id) {
      return;
    }
    if (list.querySelector('[data-message-id="' + payload.id + '"]')) {
      return;
    }
    var empty = root.querySelector(".chat-empty");
    if (empty) {
      empty.remove();
    }
    var item = document.createElement("li");
    item.className = "chat-bubble" + (payload.is_mine ? " chat-bubble--mine" : "");
    item.setAttribute("data-message-id", String(payload.id));

    var text = document.createElement("span");
    text.className = "chat-bubble-text";
    text.textContent = payload.text;

    var time = document.createElement("time");
    time.className = "chat-bubble-time";
    var date = new Date(payload.created_at);
    if (!isNaN(date.getTime())) {
      time.setAttribute("datetime", payload.created_at);
      time.textContent = date.toLocaleTimeString([], {
        hour: "numeric",
        minute: "2-digit",
      });
    }

    item.appendChild(text);
    item.appendChild(time);
    list.appendChild(item);
    scrollToBottom();
  }

  function poll() {
    if (document.hidden) {
      return;
    }
    fetch(pollUrl + "?after=" + encodeURIComponent(after), {
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("Poll failed");
        }
        return response.json();
      })
      .then(function (data) {
        setStatus("Live");
        if (data.after && data.after > after) {
          after = data.after;
        }
        (data.messages || []).forEach(function (payload) {
          appendMessage(payload);
        });
      })
      .catch(function () {
        setStatus("Reconnecting…");
      });
  }

  if (form) {
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var field = form.querySelector("textarea[name=text]");
      var button = form.querySelector("button[type=submit]");
      if (!field || !field.value.trim() || !button) {
        return;
      }
      button.disabled = true;
      fetch(sendUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "X-CSRFToken": csrfToken,
          "X-Requested-With": "XMLHttpRequest",
        },
        body: new FormData(form),
      })
        .then(function (response) {
          if (!response.ok) {
            throw new Error("Send failed");
          }
          return response.json();
        })
        .then(function (data) {
          field.value = "";
          if (data.message && data.message.id > after) {
            after = data.message.id;
          }
          appendMessage(data.message);
          setStatus("Live");
        })
        .catch(function () {
          setStatus("Could not send — try again");
        })
        .finally(function () {
          button.disabled = false;
        });
    });
  }

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) {
      poll();
    }
  });

  if (!reducedMotion) {
    scrollToBottom();
  }
  window.setInterval(poll, POLL_INTERVAL_MS);
})();
