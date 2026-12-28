/* SNAPGRAM - HTTP-polled direct chat (progressive enhancement, no dependencies). */
(function () {
  "use strict";

  var POLL_INTERVAL_MS = 5000;
  var reducedMotion = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;

  function initThread(root) {
    if (!root || root.getAttribute("data-chat-bound") === "1") {
      return;
    }
    root.setAttribute("data-chat-bound", "1");

    var pollUrl = root.getAttribute("data-poll-url");
    var sendUrl = root.getAttribute("data-send-url");
    var after = parseInt(root.getAttribute("data-after") || "0", 10);
    var list = root.querySelector("[data-chat-messages]");
    var status = root.querySelector("[data-chat-status]");
    var form = root.querySelector(".chat-composer");
    var csrfInput = root.querySelector("[name=csrfmiddlewaretoken]");
    var csrfToken = csrfInput ? csrfInput.value : "";
    var intervalId = null;
    var destroyed = false;

    function setStatus(label) {
      if (status) {
        status.textContent = label;
      }
    }

    function scrollToBottom() {
      var container = root.querySelector(".chat-thread-scroll");
      if (container) {
        container.scrollTop = container.scrollHeight;
      }
    }

    function buildSharedPost(post) {
      var anchor = document.createElement("a");
      anchor.className = "chat-shared-post";
      anchor.href = post.url || "#";

      var imageWrap = document.createElement("span");
      imageWrap.className =
        "chat-shared-post-image-wrap" +
        (post.video_url ? " chat-shared-post-image-wrap--video" : "");
      if (post.video_url) {
        var video = document.createElement("video");
        video.className = "chat-shared-post-image";
        video.src = post.video_url + "#t=0.1";
        video.muted = true;
        video.playsInline = true;
        video.preload = "metadata";
        video.setAttribute("aria-label", "Shared reel by " + (post.author || "SNAPGRAM user"));
        imageWrap.appendChild(video);
        var play = document.createElement("span");
        play.className = "chat-shared-post-play";
        play.setAttribute("aria-hidden", "true");
        play.innerHTML =
          '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.5v13l11-6.5z"/></svg>';
        imageWrap.appendChild(play);
      } else if (post.image_url) {
        var image = document.createElement("img");
        image.className = "chat-shared-post-image";
        image.src = post.image_url;
        image.alt = "Shared photo by " + (post.author || "SNAPGRAM user");
        image.loading = "lazy";
        imageWrap.appendChild(image);
      }

      var copy = document.createElement("span");
      copy.className = "chat-shared-post-copy";
      var author = document.createElement("strong");
      author.textContent = "@" + (post.author || "user");
      var caption = document.createElement("span");
      caption.className = "chat-shared-post-caption";
      caption.textContent =
        post.caption || (post.is_reel ? "View shared reel" : "View shared photo");
      var cta = document.createElement("span");
      cta.className = "chat-shared-post-cta";
      cta.textContent = "Open post";
      copy.appendChild(author);
      copy.appendChild(caption);
      copy.appendChild(cta);

      anchor.appendChild(imageWrap);
      anchor.appendChild(copy);
      return anchor;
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
      item.className =
        "chat-bubble" +
        (payload.is_mine ? " chat-bubble--mine" : "") +
        (payload.post ? " chat-bubble--shared" : "");
      item.setAttribute("data-message-id", String(payload.id));

      if (payload.post) {
        item.appendChild(buildSharedPost(payload.post));
        if (payload.text && payload.text !== "Shared a post") {
          var sharedNote = document.createElement("span");
          sharedNote.className = "chat-bubble-text";
          sharedNote.textContent = payload.text;
          item.appendChild(sharedNote);
        }
      } else {
        var text = document.createElement("span");
        text.className = "chat-bubble-text";
        text.textContent = payload.text;
        item.appendChild(text);
      }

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
      item.appendChild(time);
      list.appendChild(item);
      scrollToBottom();
    }

    function poll() {
      if (destroyed || document.hidden || !pollUrl) {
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
          if (destroyed) {
            return;
          }
          setStatus("Live");
          if (data.after && data.after > after) {
            after = data.after;
          }
          (data.messages || []).forEach(function (payload) {
            appendMessage(payload);
          });
        })
        .catch(function () {
          if (!destroyed) {
            setStatus("Reconnecting.");
          }
        });
    }

    function onVisibilityChange() {
      if (!document.hidden) {
        poll();
      }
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
            if (destroyed) {
              return;
            }
            field.value = "";
            if (data.message && data.message.id > after) {
              after = data.message.id;
            }
            appendMessage(data.message);
            setStatus("Live");
          })
          .catch(function () {
            if (!destroyed) {
              setStatus("Could not send - try again");
            }
          })
          .finally(function () {
            button.disabled = false;
          });
      });
    }

    document.addEventListener("visibilitychange", onVisibilityChange);

    if (!reducedMotion) {
      scrollToBottom();
    }
    intervalId = window.setInterval(poll, POLL_INTERVAL_MS);

    root._snapgramChatCleanup = function () {
      destroyed = true;
      if (intervalId !== null) {
        window.clearInterval(intervalId);
        intervalId = null;
      }
      document.removeEventListener("visibilitychange", onVisibilityChange);
      root.removeAttribute("data-chat-bound");
      root._snapgramChatCleanup = null;
    };
  }

  function destroyThread(root) {
    if (root && typeof root._snapgramChatCleanup === "function") {
      root._snapgramChatCleanup();
    }
  }

  window.SnapgramChat = {
    init: initThread,
    destroy: destroyThread,
  };

  document.querySelectorAll("[data-chat-thread]").forEach(initThread);
})();
