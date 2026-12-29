/* SNAPGRAM - Reel upload wizard, edit guard, and discard confirmation. */
(function () {
  "use strict";

  var wizard = document.querySelector("[data-reel-wizard]");
  var editForm = document.querySelector("[data-reel-edit-form]");
  var dialog = document.querySelector("[data-discard-dialog]");

  if (!wizard && !editForm) {
    return;
  }

  var allowLeave = false;
  var dialogOpen = false;
  var pendingConfirm = null;
  var pendingFromHistory = false;
  var lastTrigger = null;
  var leavingForGuard = false;

  function hasUnsavedChanges() {
    if (editForm) {
      var initial = editForm.getAttribute("data-initial-caption") || "";
      var field = editForm.querySelector('textarea[name="caption"]');
      return Boolean(field) && field.value !== initial;
    }
    if (wizard) {
      return Boolean(currentFile) || Boolean(captionInput && captionInput.value.length > 0);
    }
    return false;
  }

  function restoreGuardEntry() {
    try {
      window.history.pushState({ reelFormGuard: true }, "", window.location.href);
    } catch (error) {
      /* History state is a progressive enhancement. */
    }
  }

  function focusElement(element) {
    if (!element || typeof element.focus !== "function") {
      return;
    }
    try {
      element.focus({ preventScroll: true });
    } catch (error) {
      element.focus();
    }
  }

  function openDiscardDialog(onConfirm, options) {
    if (!dialog) {
      if (window.confirm("Discard your changes?")) {
        onConfirm();
      }
      return;
    }
    options = options || {};
    pendingConfirm = onConfirm;
    pendingFromHistory = Boolean(options.fromHistory);
    if (!dialogOpen) {
      lastTrigger = options.trigger || document.activeElement;
    }
    dialog.hidden = false;
    document.body.classList.add("has-confirm-dialog");
    dialogOpen = true;
    var keepButton = dialog.querySelector(".btn[data-discard-cancel]");
    focusElement(keepButton);
  }

  function closeDiscardDialog(restoreFocus) {
    if (!dialog || !dialogOpen) {
      return;
    }
    dialog.hidden = true;
    document.body.classList.remove("has-confirm-dialog");
    dialogOpen = false;
    pendingConfirm = null;
    pendingFromHistory = false;
    if (restoreFocus) {
      focusElement(lastTrigger);
    }
    lastTrigger = null;
  }

  function cancelDiscardDialog() {
    var wasFromHistory = pendingFromHistory;
    closeDiscardDialog(true);
    if (wasFromHistory) {
      restoreGuardEntry();
    }
  }

  function confirmDiscardDialog() {
    var action = pendingConfirm;
    var fromHistory = pendingFromHistory;
    closeDiscardDialog(false);
    if (typeof action === "function") {
      action(fromHistory);
    }
  }

  if (dialog) {
    dialog.addEventListener("click", function (event) {
      var target = event.target;
      if (!target || !target.closest) {
        return;
      }
      if (target.closest("[data-discard-cancel]")) {
        event.preventDefault();
        cancelDiscardDialog();
        return;
      }
      if (target.closest("[data-discard-confirm]")) {
        event.preventDefault();
        confirmDiscardDialog();
      }
    });

    dialog.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        event.preventDefault();
        cancelDiscardDialog();
        return;
      }
      if (event.key !== "Tab") {
        return;
      }
      var focusable = dialog.querySelectorAll("button:not([disabled])");
      if (!focusable.length) {
        return;
      }
      var first = focusable[0];
      var last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        focusElement(last);
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        focusElement(first);
      }
    });
  }

  // ------------------------------------------------------------------------
  // Wizard state and helpers
  // ------------------------------------------------------------------------

  var currentFile = null;
  var objectUrl = null;
  var captionInput = null;
  var steps = [];
  var stepOrder = [];
  var progressSteps = [];
  var currentStep = "select";
  var fileInput = null;
  var dropzone = null;
  var dropTitle = null;
  var dropBrowse = null;
  var fileInfo = null;
  var fileError = null;
  var previewVideo = null;
  var previewEmpty = null;
  var summaryVideo = null;
  var summaryCaption = null;
  var captionCount = null;
  var maxBytes = 50 * 1024 * 1024;
  var maxCaption = 2200;
  var cancelUrl = "/";

  function formatBytes(bytes) {
    if (bytes >= 1024 * 1024) {
      var mb = bytes / (1024 * 1024);
      return (mb >= 10 ? Math.round(mb) : Math.round(mb * 10) / 10) + " MB";
    }
    if (bytes >= 1024) {
      return Math.round(bytes / 1024) + " KB";
    }
    return bytes + " B";
  }

  function updateCaptionCount(input, counter) {
    if (!input || !counter) {
      return;
    }
    var length = input.value.length;
    counter.textContent = length + " / " + maxCaption;
    counter.classList.toggle("is-near", maxCaption - length <= 100);
  }

  function updateSummaryCaption() {
    if (!summaryCaption || !captionInput) {
      return;
    }
    var text = captionInput.value.trim();
    summaryCaption.textContent = text || "No caption";
  }

  function setFileError(message) {
    if (!fileError) {
      return;
    }
    fileError.textContent = message || "";
    fileError.hidden = !message;
    if (dropzone) {
      dropzone.classList.toggle("is-invalid", Boolean(message));
    }
  }

  function clearServerFileError() {
    if (!wizard) {
      return;
    }
    wizard.querySelectorAll("[data-server-video-error]").forEach(function (node) {
      node.hidden = true;
      node.textContent = "";
    });
  }

  function revokeObjectUrl() {
    if (objectUrl && window.URL && typeof window.URL.revokeObjectURL === "function") {
      window.URL.revokeObjectURL(objectUrl);
    }
    objectUrl = null;
  }

  function applyPreviewSource() {
    [previewVideo, summaryVideo].forEach(function (video) {
      if (!video) {
        return;
      }
      video.pause();
      if (objectUrl) {
        video.src = objectUrl;
        video.load();
      } else {
        video.removeAttribute("src");
        video.load();
      }
    });
    if (previewEmpty) {
      previewEmpty.hidden = Boolean(objectUrl);
    }
  }

  function resetSelectedFile() {
    currentFile = null;
    if (fileInput) {
      fileInput.value = "";
    }
    revokeObjectUrl();
    applyPreviewSource();
    if (fileInfo) {
      fileInfo.hidden = true;
      fileInfo.textContent = "";
    }
    if (dropTitle) {
      dropTitle.textContent = "Drag and drop a video";
    }
    if (dropBrowse) {
      dropBrowse.textContent = "Select from computer";
    }
  }

  function isSupportedVideo(file) {
    if (file.type) {
      return /^video\/(mp4|webm)$/i.test(file.type);
    }
    return /\.(mp4|webm)$/i.test(file.name || "");
  }

  function validateFile(file) {
    if (!file) {
      return "Choose a video to continue.";
    }
    if (!isSupportedVideo(file)) {
      return "Choose an MP4 or WebM video.";
    }
    if (file.size > maxBytes) {
      return "That video is too large. Choose a file " + Math.round(maxBytes / (1024 * 1024)) + " MB or smaller.";
    }
    if (file.size === 0) {
      return "That video file is empty. Choose another file.";
    }
    return "";
  }

  function selectFile(file) {
    var error = validateFile(file);
    if (error) {
      resetSelectedFile();
      setFileError(error);
      return false;
    }
    clearServerFileError();
    setFileError("");
    currentFile = file;
    revokeObjectUrl();
    objectUrl = window.URL.createObjectURL(file);
    applyPreviewSource();
    if (fileInfo) {
      fileInfo.textContent = file.name + " \u00b7 " + formatBytes(file.size);
      fileInfo.hidden = false;
    }
    if (dropTitle) {
      dropTitle.textContent = "Video selected";
    }
    if (dropBrowse) {
      dropBrowse.textContent = "Choose a different video";
    }
    return true;
  }

  function tryPlay(video) {
    if (!video || !video.src) {
      return;
    }
    try {
      video.currentTime = 0;
    } catch (error) {
      /* Metadata may not be loaded yet. */
    }
    var attempt = video.play();
    if (attempt && typeof attempt.catch === "function") {
      attempt.catch(function () {});
    }
  }

  function showStep(name, focusHeading) {
    if (stepOrder.indexOf(name) === -1) {
      name = "select";
    }
    currentStep = name;
    steps.forEach(function (section) {
      var active = section.getAttribute("data-wizard-step") === name;
      section.hidden = !active;
      if (active) {
        var heading = section.querySelector("h2");
        if (heading && !heading.hasAttribute("tabindex")) {
          heading.setAttribute("tabindex", "-1");
        }
      }
    });
    var currentIndex = stepOrder.indexOf(name);
    progressSteps.forEach(function (step) {
      var key = step.getAttribute("data-wizard-progress-step");
      var index = stepOrder.indexOf(key);
      step.classList.toggle("is-active", key === name);
      step.classList.toggle("is-complete", index > -1 && index < currentIndex);
      if (key === name) {
        step.setAttribute("aria-current", "step");
      } else {
        step.removeAttribute("aria-current");
      }
    });

    if (name === "preview") {
      if (summaryVideo) {
        summaryVideo.pause();
      }
      tryPlay(previewVideo);
    } else if (name === "share") {
      if (previewVideo) {
        previewVideo.pause();
      }
      updateSummaryCaption();
      tryPlay(summaryVideo);
    } else {
      if (previewVideo) {
        previewVideo.pause();
      }
      if (summaryVideo) {
        summaryVideo.pause();
      }
    }

    if (focusHeading) {
      var activeSection = steps.filter(function (section) {
        return section.getAttribute("data-wizard-step") === name;
      })[0];
      var heading = activeSection ? activeSection.querySelector("h2") : null;
      focusElement(heading);
      var card = wizard.closest(".reel-wizard-card");
      if (card && typeof card.scrollIntoView === "function") {
        try {
          card.scrollIntoView({ block: "nearest", behavior: "auto" });
        } catch (error) {
          card.scrollIntoView();
        }
      }
    }
  }

  function goNext() {
    var index = stepOrder.indexOf(currentStep);
    if (currentStep === "select") {
      var error = currentFile ? "" : "Choose a video to continue.";
      if (error) {
        setFileError(error);
        if (fileInput) {
          focusElement(fileInput);
        }
        return;
      }
      setFileError("");
    }
    if (currentStep === "details") {
      updateSummaryCaption();
    }
    if (index > -1 && index < stepOrder.length - 1) {
      showStep(stepOrder[index + 1], true);
    }
  }

  function goBack() {
    var index = stepOrder.indexOf(currentStep);
    if (index > 0) {
      showStep(stepOrder[index - 1], true);
    }
  }

  if (wizard) {
    steps = Array.prototype.slice.call(wizard.querySelectorAll("[data-wizard-step]"));
    stepOrder = steps.map(function (section) {
      return section.getAttribute("data-wizard-step");
    });
    progressSteps = Array.prototype.slice.call(
      document.querySelectorAll("[data-wizard-progress-step]")
    );
    fileInput = wizard.querySelector("[data-reel-file]");
    dropzone = wizard.querySelector("[data-reel-dropzone]");
    dropTitle = wizard.querySelector("[data-reel-dropzone-title]");
    dropBrowse = wizard.querySelector(".reel-dropzone-browse");
    fileInfo = wizard.querySelector("[data-reel-file-info]");
    fileError = wizard.querySelector("[data-reel-file-error]");
    previewVideo = wizard.querySelector("[data-reel-preview-player]");
    previewEmpty = wizard.querySelector("[data-reel-preview-empty]");
    summaryVideo = wizard.querySelector("[data-reel-summary-player]");
    summaryCaption = wizard.querySelector("[data-reel-summary-caption]");
    captionInput = wizard.querySelector('textarea[name="caption"]');
    captionCount = document.querySelector("[data-caption-count]");
    cancelUrl = wizard.getAttribute("data-cancel-url") || "/";
    maxBytes = parseInt(wizard.getAttribute("data-max-bytes"), 10) || maxBytes;
    maxCaption = parseInt(wizard.getAttribute("data-max-caption"), 10) || maxCaption;

    if (fileInput) {
      fileInput.addEventListener("change", function () {
        var file = fileInput.files && fileInput.files[0];
        if (!file) {
          if (!currentFile) {
            resetSelectedFile();
          }
          return;
        }
        selectFile(file);
      });
    }

    if (dropzone) {
      ["dragenter", "dragover"].forEach(function (type) {
        dropzone.addEventListener(type, function (event) {
          event.preventDefault();
          event.stopPropagation();
          dropzone.classList.add("is-dragover");
        });
      });
      ["dragleave", "dragend"].forEach(function (type) {
        dropzone.addEventListener(type, function (event) {
          event.preventDefault();
          event.stopPropagation();
          dropzone.classList.remove("is-dragover");
        });
      });
      dropzone.addEventListener("drop", function (event) {
        event.preventDefault();
        event.stopPropagation();
        dropzone.classList.remove("is-dragover");
        var files = event.dataTransfer && event.dataTransfer.files;
        var file = files && files[0];
        if (!file) {
          return;
        }
        if (window.DataTransfer) {
          try {
            var transfer = new window.DataTransfer();
            transfer.items.add(file);
            fileInput.files = transfer.files;
          } catch (error) {
            /* Selection still previews even if the input cannot be populated. */
          }
        }
        selectFile(file);
      });
    }

    if (captionInput) {
      captionInput.addEventListener("input", function () {
        updateCaptionCount(captionInput, captionCount);
        updateSummaryCaption();
      });
      updateCaptionCount(captionInput, captionCount);
      updateSummaryCaption();
    }

    wizard.addEventListener("click", function (event) {
      var target = event.target;
      if (!target || !target.closest) {
        return;
      }
      if (target.closest("[data-wizard-next]")) {
        event.preventDefault();
        goNext();
      } else if (target.closest("[data-wizard-back]")) {
        event.preventDefault();
        goBack();
      }
    });

    wizard.addEventListener("submit", function (event) {
      if (!currentFile) {
        event.preventDefault();
        showStep("select", true);
        setFileError("Choose a video to continue.");
        return;
      }
      allowLeave = true;
      var submitButton = event.submitter || wizard.querySelector('button[type="submit"]');
      if (submitButton) {
        submitButton.disabled = true;
        submitButton.textContent = "Sharing...";
      }
    });

    showStep(wizard.getAttribute("data-initial-step") || "select", false);
  }

  if (editForm) {
    captionInput = editForm.querySelector('textarea[name="caption"]');
    captionCount = document.querySelector("[data-caption-count]");
    if (captionInput) {
      captionInput.addEventListener("input", function () {
        updateCaptionCount(captionInput, captionCount);
      });
      updateCaptionCount(captionInput, captionCount);
    }
    editForm.addEventListener("submit", function () {
      allowLeave = true;
    });
    var editCancel = document.querySelector("[data-reel-cancel]");
    if (editCancel && editCancel.getAttribute("href")) {
      cancelUrl = editCancel.getAttribute("href");
    }
  }

  // ------------------------------------------------------------------------
  // Discard guards: cancel links, internal navigation, browser back, unload
  // ------------------------------------------------------------------------

  function leaveTo(url) {
    allowLeave = true;
    window.location.assign(url);
  }

  var formPath = window.location.pathname;

  function leaveAfterHistoryBack() {
    allowLeave = true;
    window.history.back();
    window.setTimeout(function () {
      if (!document.hidden && window.location.pathname === formPath) {
        window.location.assign(cancelUrl);
      }
    }, 450);
  }

  document.addEventListener(
    "click",
    function (event) {
      if (event.defaultPrevented || event.button !== 0) {
        return;
      }
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
        return;
      }
      var link = event.target && event.target.closest ? event.target.closest("a[href]") : null;
      if (!link) {
        return;
      }
      if (link.closest("[data-discard-dialog]")) {
        return;
      }
      if (link.hasAttribute("download")) {
        return;
      }
      var target = link.getAttribute("target");
      if (target && target !== "_self") {
        return;
      }
      var href = link.getAttribute("href") || "";
      if (!href || href.charAt(0) === "#" || /^javascript:/i.test(href)) {
        return;
      }
      var url;
      try {
        url = new URL(link.href, window.location.href);
      } catch (error) {
        return;
      }
      if (url.origin !== window.location.origin) {
        return;
      }
      if (allowLeave || !hasUnsavedChanges()) {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      openDiscardDialog(
        function () {
          leaveTo(url.href);
        },
        { trigger: link }
      );
    },
    true
  );

  window.addEventListener("beforeunload", function (event) {
    if (allowLeave || !hasUnsavedChanges()) {
      return;
    }
    event.preventDefault();
    event.returnValue = "";
    return "";
  });

  // Add a same-document guard entry so browser Back can show the custom modal.
  restoreGuardEntry();

  window.addEventListener("popstate", function () {
    if (allowLeave || leavingForGuard) {
      return;
    }
    if (!hasUnsavedChanges()) {
      leavingForGuard = true;
      window.history.back();
      return;
    }
    openDiscardDialog(
      function () {
        leaveAfterHistoryBack();
      },
      { fromHistory: true }
    );
  });
})();
