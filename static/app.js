
// Shared navigation and small frontend interactions for Campus Connect.
document.addEventListener("DOMContentLoaded", () => {
  const menuButton = document.querySelector(".menu-toggle");
  const nav = document.querySelector(".main-nav");

  if (menuButton && nav) {
    menuButton.addEventListener("click", () => {
      const isOpen = nav.classList.toggle("open");
      menuButton.setAttribute("aria-expanded", String(isOpen));
    });
  }

  const seniorRegistrationPanel = document.getElementById("seniorRegistrationPanel");
  const seniorRegistrationToggle = document.getElementById("toggleSeniorRegistration");
  const seniorRegistrationCancel = document.getElementById("cancelSeniorRegistration");
  const seniorRegistrationCancelFooter =
    document.getElementById("cancelSeniorRegistrationFooter");

  if (seniorRegistrationPanel && seniorRegistrationToggle) {
    const openSeniorRegistration = () => {
      seniorRegistrationPanel.showModal();
      seniorRegistrationToggle.setAttribute("aria-expanded", "true");
      seniorRegistrationPanel.querySelector("select[name='topic']")?.focus();    };

    const closeSeniorRegistration = () => {
      if (seniorRegistrationPanel.open) seniorRegistrationPanel.close();
    };

    seniorRegistrationToggle.addEventListener("click", openSeniorRegistration);
    seniorRegistrationCancel?.addEventListener("click", closeSeniorRegistration);
    seniorRegistrationCancelFooter?.addEventListener("click", closeSeniorRegistration);
    seniorRegistrationPanel.addEventListener("close", () => {
      seniorRegistrationToggle.setAttribute("aria-expanded", "false");
    });

    if (seniorRegistrationPanel.hasAttribute("data-show-on-load")) {
      openSeniorRegistration();
    }
  }

  // Ask Seniors: question search and filters.
  const search = document.getElementById("questionSearch");
  const category = document.getElementById("questionCategory");
  const status = document.getElementById("questionStatus");
  const filterButton = document.getElementById("filterQuestions");
  const emptyQuestions = document.getElementById("emptyQuestions");
  const questionResultCount = document.getElementById("questionResultCount");
  const questionCards = [...document.querySelectorAll(".question-card")];

  const applyQuestionFilters = () => {
    const term = search ? search.value.trim().toLowerCase() : "";
    let visible = 0;

    questionCards.forEach(card => {
      const matchesText = card.textContent.toLowerCase().includes(term);
      const matchesCategory = !category || category.value === "all" ||
        card.dataset.category === category.value;
      const matchesStatus = !status || status.value === "all" ||
        card.dataset.status === status.value;

      const show = matchesText && matchesCategory && matchesStatus;
      card.classList.toggle("hidden", !show);

      if (show) visible++;
    });

    if (emptyQuestions) {
      emptyQuestions.classList.toggle("hidden", visible !== 0);
    }

    if (questionResultCount) {
      questionResultCount.textContent =
        `${visible} ${visible === 1 ? "question" : "questions"} found`;
    }
  };

  if (search && category && status) {
    filterButton?.addEventListener("click", applyQuestionFilters);
    search.addEventListener("input", applyQuestionFilters);
    category.addEventListener("change", applyQuestionFilters);
    status.addEventListener("change", applyQuestionFilters);
    applyQuestionFilters();
  }

  // Project forms: "Select categories" dropdown with tick boxes.
  const MAX_CATEGORIES = 4;

  document.querySelectorAll(".category-select, .category-tags").forEach(picker => {
    const form = picker.closest("form");
    const text = picker.querySelector(".category-select-text");
    const boxes = [...picker.querySelectorAll("input[name='domain']")];
    const error = picker.parentElement.querySelector(".category-error");
    const otherField = form?.querySelector(".other-category-field");
    const otherInput = otherField?.querySelector("input");

    const update = () => {
      const chosen = boxes.filter(box => box.checked).map(box => box.value);

      // Show the chosen categories in the box
      if (text) text.textContent = chosen.length ? chosen.join(", ") : "Select categories";

      // No more than 4: grey out the rest once 4 are ticked
      boxes.forEach(box => {
        box.disabled = !box.checked && chosen.length >= MAX_CATEGORIES;
      });

      // "Your own category" only when Other is ticked
      if (otherField) {
        const otherChosen = chosen.includes("Other");
        otherField.style.display = otherChosen ? "" : "none";
        otherInput.required = otherChosen;
      }

      if (chosen.length && error) error.textContent = "";
    };

    boxes.forEach(box => box.addEventListener("change", update));
    update();  // on the edit page, show the saved choices straight away

    // At least one category must be ticked
    form?.addEventListener("submit", event => {
      if (!boxes.some(box => box.checked)) {
        event.preventDefault();
        picker.open = true;
        if (error) error.textContent = "Please select at least one category.";
        picker.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    });
  });

  // Close an open category list when clicking anywhere outside it
  document.addEventListener("click", event => {
    document.querySelectorAll(".category-select[open]").forEach(picker => {
      if (!picker.contains(event.target)) picker.open = false;
    });
  });
  const projectCategory = document.getElementById("projectCategory");

  if (projectCategory) {
    const cards = [...document.querySelectorAll(".project-card")];
    const empty = document.getElementById("emptyProjects");

    projectCategory.addEventListener("change", () => {
      let visible = 0;

      cards.forEach(card => {
        const show = projectCategory.value === "all" ||
          card.dataset.category.split(" ").includes(projectCategory.value);

        card.classList.toggle("hidden", !show);

        if (show) visible++;
      });

      if (empty) empty.classList.toggle("hidden", visible !== 0);
    });
  }

  // Projects: interest form.
  const interestPanel = document.getElementById("interest-form");
  const interestProject = document.getElementById("interestProject");
  const interestForm = document.getElementById("projectInterestForm");
  const interestFeedback = document.getElementById("interestFeedback");
  const interestButtons = [...document.querySelectorAll(".project-interest-trigger")];

  if (interestPanel && interestProject && interestForm && interestFeedback) {
    const closeButton = document.getElementById("closeInterestForm");

    const setInterestPanelOpen = isOpen => {
      interestPanel.hidden = !isOpen;
      interestButtons.forEach(button =>
        button.setAttribute("aria-expanded", String(isOpen))
      );
    };

    interestButtons.forEach(button => {
      button.addEventListener("click", () => {
        const selectedProject = button.dataset.project;

        const matchingOption = [...interestProject.options].find(
          option => option.textContent.trim() === selectedProject
        );

        if (matchingOption) {
          interestProject.value = matchingOption.value;
        }

        interestFeedback.textContent = "";
        interestFeedback.classList.remove("form-success", "form-error");

        setInterestPanelOpen(true);
        interestPanel.scrollIntoView({ behavior: "smooth", block: "center" });
        document.getElementById("interestName").focus({ preventScroll: true });
      });
    });

    closeButton?.addEventListener("click", () => {
      interestForm.reset();
      interestFeedback.textContent = "";
      interestFeedback.classList.remove("form-success", "form-error");
      setInterestPanelOpen(false);
    });

    interestForm.addEventListener("input", () => {
      interestFeedback.textContent = "";
      interestFeedback.classList.remove("form-success", "form-error");
    });

    interestForm.addEventListener("submit", event => {
      const nameInput = document.getElementById("interestName");
      const messageInput = document.getElementById("interestMessage");

      const name = nameInput.value.trim();
      const message = messageInput.value.trim();

      if (!name) {
        event.preventDefault();
        interestFeedback.textContent = "Please enter your name.";
        interestFeedback.classList.add("form-error");
        nameInput.focus();
        return;
      }

      if (message.length < 10) {
        event.preventDefault();
        interestFeedback.textContent =
          "Please enter at least 10 characters about how you can contribute.";
        interestFeedback.classList.add("form-error");
        messageInput.focus();
        return;
      }
    });
  }

  // Senior directory: search and filters.
  const seniorSearch = document.getElementById("seniorSearch");
  const seniorDepartment = document.getElementById("seniorDepartment");
  const seniorTopic = document.getElementById("seniorTopic");

  if (seniorSearch && seniorDepartment && seniorTopic) {
    const cards = [...document.querySelectorAll(".senior-card")];
    const empty = document.getElementById("emptySeniors");
    const resultCount = document.getElementById("seniorResultCount");

    const applyFilters = () => {
      const term = seniorSearch.value.trim().toLowerCase();
      let visible = 0;

      cards.forEach(card => {
        const matchesText = card.textContent.toLowerCase().includes(term);
        const matchesDepartment = seniorDepartment.value === "all" ||
          card.dataset.department === seniorDepartment.value;
        const matchesTopic = seniorTopic.value === "all" ||
          card.dataset.topic === seniorTopic.value;

        const show = matchesText && matchesDepartment && matchesTopic;
        card.classList.toggle("hidden", !show);

        if (show) visible++;
      });

      if (empty) empty.classList.toggle("hidden", visible !== 0);

      if (resultCount) {
        resultCount.textContent =
          `${visible} ${visible === 1 ? "senior" : "seniors"} found`;
      }
    };

    seniorSearch.addEventListener("input", applyFilters);
    seniorDepartment.addEventListener("change", applyFilters);
    seniorTopic.addEventListener("change", applyFilters);
    applyFilters();
  }
});

// Show / Hide button inside password fields
document.querySelectorAll(".password-toggle").forEach(function (button) {
  button.addEventListener("click", function () {
    var input = button.parentElement.querySelector("input");
    var show = input.type === "password";
    input.type = show ? "text" : "password";
    button.textContent = show ? "Hide" : "Show";
    button.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
});
