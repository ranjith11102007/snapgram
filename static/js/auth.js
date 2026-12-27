/* SNAPGRAM - progressive enhancements for the authentication pages. */
(function () {
  "use strict";

  // Password visibility toggles: without JavaScript the fields stay masked.
  document.querySelectorAll("[data-password-toggle]").forEach(function (button) {
    var targetId = button.getAttribute("aria-controls");
    var input = targetId ? document.getElementById(targetId) : null;
    if (!input) {
      return;
    }

    button.addEventListener("click", function () {
      var reveal = input.type === "password";
      input.type = reveal ? "text" : "password";
      button.classList.toggle("is-visible", reveal);
      button.setAttribute("aria-pressed", reveal ? "true" : "false");

      var label = button.getAttribute("aria-label") || "Show password";
      label = reveal
        ? label.replace(/^Show/i, "Hide")
        : label.replace(/^Hide/i, "Show");
      button.setAttribute("aria-label", label);
      button.setAttribute("title", label);
    });
  });

  // Expose server-side errors to assistive technology as soon as the page loads.
  document.querySelectorAll("[data-auth-form]").forEach(function (form) {
    form.querySelectorAll(".auth-field").forEach(function (field) {
      var input = field.querySelector("input, select, textarea");
      if (!input) {
        return;
      }

      var describedBy = (input.getAttribute("aria-describedby") || "")
        .split(/\s+/)
        .filter(Boolean);

      var help = field.querySelector(".auth-help");
      if (help) {
        if (!help.id) {
          help.id = (input.id || "auth-field") + "_help";
        }
        if (describedBy.indexOf(help.id) === -1) {
          describedBy.push(help.id);
        }
      }

      var errors = field.querySelectorAll(".field-error");
      if (errors.length) {
        field.classList.add("is-invalid");
        input.setAttribute("aria-invalid", "true");
        errors.forEach(function (error) {
          if (error.id && describedBy.indexOf(error.id) === -1) {
            describedBy.push(error.id);
          }
        });
      }

      if (describedBy.length) {
        input.setAttribute("aria-describedby", describedBy.join(" "));
      }
    });
  });
})();
