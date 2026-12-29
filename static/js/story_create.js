/* SNAPGRAM - story upload preview and client-side trim/reorder editor (no dependencies). */
(function () {
  "use strict";

  var form = document.querySelector("[data-story-form]");
  if (!form) {
    return;
  }

  var input = form.querySelector("[data-story-files]");
  var editsInput = form.querySelector("[data-story-edits]");
  var editor = form.querySelector("[data-story-editor]");
  var list = form.querySelector("[data-story-editor-list]");
  var count = form.querySelector("[data-story-editor-count]");
  var errorBox = form.querySelector("[data-story-editor-error]");
  var MAX_ITEMS = 3;
  var MAX_IMAGE_BYTES = 5 * 1024 * 1024;
  var MAX_VIDEO_BYTES = 50 * 1024 * 1024;
  var MAX_CLIP_SECONDS = 60;
  var MIN_CLIP_SECONDS = 1;
  var IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];
  var IMAGE_EXTENSIONS = /\.(jpe?g|png|webp)$/i;
  var VIDEO_EXTENSIONS = /\.(mp4|webm)$/i;

  var items = [];
  var nextId = 1;

  var canRewriteFiles = true;
  try {
    var probe = new DataTransfer();
    canRewriteFiles = Boolean(probe && probe.items);
  } catch (error) {
    canRewriteFiles = false;
  }

  function setError(message) {
    if (!errorBox) {
      return;
    }
    if (message) {
      errorBox.textContent = message;
      errorBox.hidden = false;
    } else {
      errorBox.textContent = "";
      errorBox.hidden = true;
    }
  }

  function formatSeconds(value) {
    if (!isFinite(value)) {
      return "0.0s";
    }
    return value.toFixed(1) + "s";
  }

  function isVideoFile(file) {
    var type = (file.type || "").toLowerCase();
    var name = (file.name || "").toLowerCase();
    return type.indexOf("video/") === 0 || VIDEO_EXTENSIONS.test(name);
  }

  function fileProblem(file) {
    var name = (file.name || "").toLowerCase();
    var type = (file.type || "").toLowerCase();
    if (isVideoFile(file)) {
      var extMatch = name.match(/\.(mp4|webm)$/);
      if (!extMatch) {
        return "Unsupported video format. Upload an MP4 or WebM video.";
      }
      var videoTypeOk =
        type === "" ||
        type === "application/octet-stream" ||
        type === "video/mp4" ||
        type === "video/webm";
      if (!videoTypeOk) {
        return "Upload a valid MP4 or WebM video.";
      }
      if (type === "video/mp4" && extMatch[1] !== "mp4") {
        return "The video file extension does not match its content type.";
      }
      if (type === "video/webm" && extMatch[1] !== "webm") {
        return "The video file extension does not match its content type.";
      }
      if (file.size > MAX_VIDEO_BYTES) {
        return "Each video must be 50 MB or smaller.";
      }
      return "";
    }
    if (type && IMAGE_TYPES.indexOf(type) === -1 && !IMAGE_EXTENSIONS.test(name)) {
      return "Unsupported file. Choose a JPEG, PNG, WebP, MP4, or WebM file.";
    }
    if (!IMAGE_EXTENSIONS.test(name)) {
      return "Upload a JPEG, PNG, or WebP photo.";
    }
    if (file.size > MAX_IMAGE_BYTES) {
      return "Each photo must be 5 MB or smaller.";
    }
    return "";
  }

  function revokeItem(item) {
    if (item && item.url) {
      try {
        URL.revokeObjectURL(item.url);
      } catch (error) {
        /* Ignore object URL cleanup failures. */
      }
    }
  }

  function syncForm() {
    if (editsInput) {
      var edits = items.map(function (item) {
        if (
          item.kind === "video" &&
          item.durationKnown &&
          item.duration > MIN_CLIP_SECONDS
        ) {
          return {
            trim_start_ms: Math.round(item.trimStart * 1000),
            trim_end_ms: Math.round(item.trimEnd * 1000),
          };
        }
        return { trim_start_ms: 0, trim_end_ms: 0 };
      });
      editsInput.value = edits.length ? JSON.stringify(edits) : "";
    }

    if (input && canRewriteFiles) {
      try {
        var transfer = new DataTransfer();
        items.forEach(function (item) {
          transfer.items.add(item.file);
        });
        input.files = transfer.files;
      } catch (error) {
        canRewriteFiles = false;
      }
    }

    if (count) {
      count.textContent = items.length
        ? items.length + " of " + MAX_ITEMS + " selected"
        : "";
    }
    if (editor) {
      editor.hidden = items.length === 0;
    }
    if (!canRewriteFiles && items.length > 1 && (!errorBox || errorBox.hidden)) {
      setError(
        "Your browser cannot reorder selected files. Select them again in the order you want before sharing."
      );
    }
  }

  function updateTrimUI(item) {
    if (!item || item.kind !== "video" || !item.trimWrap) {
      return;
    }
    var trimActive = item.durationKnown && item.duration > MIN_CLIP_SECONDS;
    item.trimWrap.hidden = !trimActive;
    if (!trimActive) {
      if (item.trimNote) {
        item.trimNote.textContent =
          item.durationKnown && item.duration > 0 && item.duration <= MIN_CLIP_SECONDS
            ? "This clip is very short and will play in full."
            : "";
      }
      return;
    }

    if (item.startRange) {
      item.startRange.value = String(item.trimStart);
      item.startRange.max = String(
        Math.max(0, Math.min(item.duration - MIN_CLIP_SECONDS, item.trimEnd - MIN_CLIP_SECONDS))
      );
    }
    if (item.endRange) {
      item.endRange.value = String(item.trimEnd);
      item.endRange.min = String(Math.min(item.duration, item.trimStart + MIN_CLIP_SECONDS));
      item.endRange.max = String(Math.min(item.duration, item.trimStart + MAX_CLIP_SECONDS));
    }
    if (item.startOutput) {
      item.startOutput.textContent = formatSeconds(item.trimStart);
    }
    if (item.endOutput) {
      item.endOutput.textContent = formatSeconds(item.trimEnd);
    }
    var clipLength = item.trimEnd - item.trimStart;
    if (item.trimNote) {
      var note = "Clip length: " + formatSeconds(clipLength) + " (max 60s).";
      if (item.duration > MAX_CLIP_SECONDS) {
        note += " Your video is " + formatSeconds(item.duration) + "; trim it to 60 seconds or less.";
      }
      item.trimNote.textContent = note;
    }
  }

  function clampTrim(item, changed) {
    if (!item || item.kind !== "video" || !item.durationKnown) {
      return;
    }
    var duration = item.duration;
    var start = Math.max(0, Math.min(item.trimStart, duration));
    var end = Math.max(0, Math.min(item.trimEnd, duration));
    if (changed === "start") {
      if (end - start < MIN_CLIP_SECONDS) {
        end = Math.min(duration, start + MIN_CLIP_SECONDS);
      } else if (end - start > MAX_CLIP_SECONDS) {
        end = start + MAX_CLIP_SECONDS;
      }
    } else {
      if (end - start < MIN_CLIP_SECONDS) {
        start = Math.max(0, end - MIN_CLIP_SECONDS);
        if (end - start < MIN_CLIP_SECONDS) {
          end = Math.min(duration, start + MIN_CLIP_SECONDS);
        }
      } else if (end - start > MAX_CLIP_SECONDS) {
        end = start + MAX_CLIP_SECONDS;
      }
    }
    item.trimStart = Math.round(start * 10) / 10;
    item.trimEnd = Math.round(end * 10) / 10;
    updateTrimUI(item);
    syncForm();
  }

  function onVideoMetadata(item) {
    var video = item.video;
    if (!video) {
      return;
    }
    var duration = video.duration;
    if (!isFinite(duration) || duration <= 0) {
      return;
    }
    item.duration = duration;
    item.durationKnown = true;
    if (!item.trimInitialized) {
      item.trimStart = 0;
      item.trimEnd =
        Math.floor(Math.min(duration, MAX_CLIP_SECONDS) * 10) / 10;
      item.trimInitialized = true;
    } else {
      item.trimStart = Math.min(item.trimStart, Math.max(0, duration - MIN_CLIP_SECONDS));
      item.trimEnd = Math.min(item.trimEnd, duration);
    }
    if (item.trimLoading) {
      item.trimLoading.hidden = true;
    }
    updateTrimUI(item);
    syncForm();
  }

  function buildTrimControls(item) {
    var wrap = document.createElement("div");
    wrap.className = "story-editor-trim";
    wrap.hidden = true;

    var loading = document.createElement("p");
    loading.className = "help-text story-editor-trim-note";
    loading.textContent = "Loading video details...";

    function makeRow(labelText, key) {
      var label = document.createElement("label");
      label.className = "story-editor-trim-row";
      var text = document.createElement("span");
      text.textContent = labelText;
      var range = document.createElement("input");
      range.type = "range";
      range.min = "0";
      range.max = "1";
      range.step = "0.1";
      range.value = "0";
      range.setAttribute("aria-label", labelText + " of " + (item.file.name || "video"));
      var output = document.createElement("output");
      output.textContent = "0.0s";
      range.addEventListener("input", function () {
        item[key] = parseFloat(range.value) || 0;
        clampTrim(item, key === "trimStart" ? "start" : "end");
      });
      label.appendChild(text);
      label.appendChild(range);
      label.appendChild(output);
      wrap.appendChild(label);
      return { range: range, output: output };
    }

    var start = makeRow("Start", "trimStart");
    var end = makeRow("End", "trimEnd");
    var note = document.createElement("p");
    note.className = "help-text story-editor-trim-note";

    wrap.appendChild(note);
    wrap.appendChild(loading);

    item.trimWrap = wrap;
    item.trimLoading = loading;
    item.trimNote = note;
    item.startRange = start.range;
    item.startOutput = start.output;
    item.endRange = end.range;
    item.endOutput = end.output;
    return wrap;
  }

  function renderList() {
    if (!list) {
      return;
    }
    while (list.firstChild) {
      list.removeChild(list.firstChild);
    }
    items.forEach(function (item, index) {
      var card = document.createElement("article");
      card.className = "story-editor-item";
      card.setAttribute("data-story-editor-item", "");

      var preview = document.createElement("div");
      preview.className = "story-editor-preview";
      if (item.kind === "video") {
        var video = document.createElement("video");
        video.src = item.url;
        video.muted = true;
        video.playsInline = true;
        video.preload = "metadata";
        video.controls = true;
        video.className = "story-editor-media";
        video.setAttribute("aria-label", "Preview of " + (item.file.name || "video"));
        video.addEventListener("loadedmetadata", function () {
          onVideoMetadata(item);
        });
        video.addEventListener("error", function () {
          if (item.trimLoading) {
            item.trimLoading.textContent =
              "Could not preview this video here. It will still be validated when you share.";
          }
        });
        item.video = video;
        preview.appendChild(video);
      } else {
        var image = document.createElement("img");
        image.src = item.url;
        image.alt = "Preview of " + (item.file.name || "photo");
        image.className = "story-editor-media";
        preview.appendChild(image);
      }
      card.appendChild(preview);

      var meta = document.createElement("div");
      meta.className = "story-editor-meta";
      var title = document.createElement("div");
      title.className = "story-editor-title";
      var name = document.createElement("strong");
      name.textContent = item.file.name || (item.kind === "video" ? "Video" : "Photo");
      var kind = document.createElement("span");
      kind.className = "story-editor-kind";
      kind.textContent = item.kind === "video" ? "Video" : "Photo";
      title.appendChild(name);
      title.appendChild(kind);
      meta.appendChild(title);

      if (item.kind === "video") {
        meta.appendChild(buildTrimControls(item));
      }

      var actions = document.createElement("div");
      actions.className = "story-editor-actions";
      var up = document.createElement("button");
      up.type = "button";
      up.className = "btn btn--secondary btn--sm";
      up.textContent = "Move up";
      up.setAttribute("aria-label", "Move " + (item.file.name || "item") + " earlier");
      up.disabled = index === 0 || !canRewriteFiles;
      up.addEventListener("click", function () {
        moveItem(index, -1);
      });
      var down = document.createElement("button");
      down.type = "button";
      down.className = "btn btn--secondary btn--sm";
      down.textContent = "Move down";
      down.setAttribute("aria-label", "Move " + (item.file.name || "item") + " later");
      down.disabled = index === items.length - 1 || !canRewriteFiles;
      down.addEventListener("click", function () {
        moveItem(index, 1);
      });
      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "btn btn--danger btn--sm";
      remove.textContent = "Remove";
      remove.addEventListener("click", function () {
        removeItem(item.id);
      });
      actions.appendChild(up);
      actions.appendChild(down);
      actions.appendChild(remove);
      meta.appendChild(actions);
      card.appendChild(meta);
      list.appendChild(card);

      if (item.kind === "video" && item.durationKnown) {
        updateTrimUI(item);
      }
    });
  }

  function moveItem(index, delta) {
    var target = index + delta;
    if (target < 0 || target >= items.length) {
      return;
    }
    var moved = items.splice(index, 1)[0];
    items.splice(target, 0, moved);
    setError("");
    renderList();
    syncForm();
  }

  function removeItem(id) {
    var index = -1;
    for (var i = 0; i < items.length; i += 1) {
      if (items[i].id === id) {
        index = i;
        break;
      }
    }
    if (index === -1) {
      return;
    }
    var removed = items.splice(index, 1)[0];
    revokeItem(removed);
    setError("");
    renderList();
    syncForm();
  }

  function readFiles(fileList) {
    items.forEach(revokeItem);
    items = [];
    var files = Array.prototype.slice.call(fileList || []);
    var problems = [];
    var accepted = 0;

    files.forEach(function (file) {
      if (accepted >= MAX_ITEMS) {
        problems.push("A story can contain at most " + MAX_ITEMS + " photos or videos.");
        return;
      }
      var problem = fileProblem(file);
      if (problem) {
        problems.push((file.name ? file.name + ": " : "") + problem);
        return;
      }
      items.push({
        id: nextId++,
        file: file,
        url: URL.createObjectURL(file),
        kind: isVideoFile(file) ? "video" : "image",
        duration: 0,
        durationKnown: false,
        trimInitialized: false,
        trimStart: 0,
        trimEnd: 0,
      });
      accepted += 1;
    });

    renderList();
    syncForm();
    setError(problems.join(" "));
  }

  if (input) {
    input.addEventListener("change", function () {
      readFiles(input.files);
    });
  }

  function validateBeforeSubmit() {
    if (!items.length) {
      setError("Choose at least one photo or video for your story.");
      return false;
    }
    for (var i = 0; i < items.length; i += 1) {
      var item = items[i];
      if (
        item.kind === "video" &&
        item.durationKnown &&
        item.duration > MIN_CLIP_SECONDS
      ) {
        var clipLength = item.trimEnd - item.trimStart;
        if (clipLength < MIN_CLIP_SECONDS - 0.001) {
          setError("Each trimmed video clip must be at least 1 second long.");
          return false;
        }
        if (clipLength > MAX_CLIP_SECONDS + 0.05) {
          setError("Video clips can be at most 60 seconds long.");
          return false;
        }
        if (item.trimEnd <= item.trimStart) {
          setError("The video trim end must be after its start.");
          return false;
        }
      }
    }
    return true;
  }

  form.addEventListener("submit", function (event) {
    syncForm();
    if (!validateBeforeSubmit()) {
      event.preventDefault();
    }
  });

  window.addEventListener("pagehide", function () {
    items.forEach(revokeItem);
  });
})();
