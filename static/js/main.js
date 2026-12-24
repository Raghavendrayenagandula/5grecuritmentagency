document.addEventListener("DOMContentLoaded", () => {
  // Mobile navigation toggle
  const navToggle = document.querySelector("[data-nav-toggle]");
  const siteNav = document.querySelector("[data-site-nav]");
  if (navToggle && siteNav) {
    navToggle.addEventListener("click", () => {
      const expanded = navToggle.getAttribute("aria-expanded") === "true";
      navToggle.setAttribute("aria-expanded", String(!expanded));
      siteNav.classList.toggle("is-open", !expanded);
    });
  }

  // Preselect enquiry type when clicking "Hire staff" or ?type=employer
  const enquirySelect = document.querySelector("#id_enquiry_type");
  const params = new URLSearchParams(window.location.search);
  const queryType = params.get("type");
  if (enquirySelect && (queryType === "employer" || queryType === "job_seeker")) {
    enquirySelect.value = queryType;
  }

  document.querySelectorAll("[data-enquiry-type]").forEach((trigger) => {
    trigger.addEventListener("click", () => {
      const targetType = trigger.getAttribute("data-enquiry-type");
      if (enquirySelect && targetType) {
        enquirySelect.value = targetType;
      }
    });
  });

  // Client-side file size & extension helper (server validates strictly as well)
  const MAX_BYTES = 2 * 1024 * 1024;
  document.querySelectorAll('input[type="file"]').forEach((input) => {
    input.addEventListener("change", () => {
      const file = input.files && input.files[0];
      const existingNote = input.parentElement.querySelector("[data-file-feedback]");
      if (existingNote) {
        existingNote.remove();
      }
      if (!file) {
        return;
      }
      const feedback = document.createElement("p");
      feedback.setAttribute("data-file-feedback", "true");
      if (file.size > MAX_BYTES) {
        feedback.className = "field-errors";
        feedback.textContent = "Selected file exceeds the 2 MB limit. Please choose a smaller file.";
      } else {
        feedback.className = "help-text";
        const kb = Math.max(1, Math.round(file.size / 1024));
        feedback.textContent = `Selected: ${file.name} (${kb} KB)`;
      }
      input.parentElement.appendChild(feedback);
    });
  });

  // Confirm destructive actions in /manage/
  document.querySelectorAll("[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const message = form.getAttribute("data-confirm") || "Are you sure?";
      if (!window.confirm(message)) {
        event.preventDefault();
      }
    });
  });
});
