/* SNAPGRAM - Create chooser dialog (post or reel). */
(function () {
  "use strict";

  var dialog = document.querySelector("[data-create-chooser]");
  if (!dialog) {
    return;
  }

  var lastTrigger = null;

  function focusableItems() {
    return Array.prototype.slice.call(
      dialog.querySelectorAll('a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])')
    ).filter(function (element) {
      return !element.hidden && element.offsetParent !== null;
    });
  }

  function focusFirst() {
    var items = focusableItems();
    if (!items.length) {
      return;
    }
    var firstChoice = dialog.querySelector(".create-choice");
    var target = firstChoice || items[0];
    try {
      target.focus({ preventScroll: true });
    } catch (error) {
      target.focus();
    }
  }

  function openDialog(trigger) {
    lastTrigger = trigger || document.activeElement;
    dialog.hidden = false;
    document.body.classList.add("has-create-chooser");
    focusFirst();
  }

  function closeDialog(restoreFocus) {
    if (dialog.hidden) {
      return;
    }
    dialog.hidden = true;
    document.body.classList.remove("has-create-chooser");
    var trigger = lastTrigger;
    lastTrigger = null;
    if (restoreFocus && trigger && document.contains(trigger) && typeof trigger.focus === "function") {
      try {
        trigger.focus({ preventScroll: true });
      } catch (error) {
        trigger.focus();
      }
    }
  }

  document.addEventListener("click", function (event) {
    var target = event.target;
    if (!target || !target.closest) {
      return;
    }

    var trigger = target.closest("[data-create-chooser-open]");
    if (trigger && dialog) {
      if (
        (event.button && event.button !== 0) ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return;
      }
      event.preventDefault();
      openDialog(trigger);
      return;
    }

    if (dialog.hidden) {
      return;
    }

    var closer = target.closest("[data-create-chooser-close]");
    if (closer) {
      event.preventDefault();
      closeDialog(true);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (dialog.hidden) {
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopImmediatePropagation();
      closeDialog(true);
      return;
    }
    if (event.key !== "Tab") {
      return;
    }
    var items = focusableItems();
    if (!items.length) {
      return;
    }
    var first = items[0];
    var last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    } else if (!dialog.contains(document.activeElement)) {
      event.preventDefault();
      first.focus();
    }
  }, true);
})();
