// Small page features shared by several pages.
// Each part runs only if its page has the matching elements.
document.addEventListener("DOMContentLoaded", () => {
  // Phone menu: the ☰ button opens and closes the menu
  const menuButton = document.querySelector(".menu-toggle");
  const nav = document.querySelector(".main-nav");

  if (menuButton && nav) {
    menuButton.addEventListener("click", () => {
      const isOpen = nav.classList.toggle("open");
      menuButton.setAttribute("aria-expanded", String(isOpen));
    });
  }

  // Student Profiles: the "Create your profile" popup
  const profileFormPanel = document.getElementById("profileFormPanel");
  const profileFormToggle = document.getElementById("toggleProfileForm");
  const profileFormCancel = document.getElementById("cancelProfileForm");
  const profileFormCancelFooter =
    document.getElementById("cancelProfileFormFooter");

  if (profileFormPanel && profileFormToggle) {
    const openProfileForm = () => {
      profileFormPanel.showModal();
      profileFormToggle.setAttribute("aria-expanded", "true");
      profileFormPanel.querySelector("select[name='topic']")?.focus();    };

    const closeProfileForm = () => {
      if (profileFormPanel.open) profileFormPanel.close();
    };

    profileFormToggle.addEventListener("click", openProfileForm);
    profileFormCancel?.addEventListener("click", closeProfileForm);
    profileFormCancelFooter?.addEventListener("click", closeProfileForm);
    profileFormPanel.addEventListener("close", () => {
      profileFormToggle.setAttribute("aria-expanded", "false");
    });

    // Open the popup straight away when the page asks for it (e.g. after an error)
    if (profileFormPanel.hasAttribute("data-show-on-load")) {
      openProfileForm();
    }
  }

  // Ask the Community: search box and topic/answered filters for the questions
  const search = document.getElementById("questionSearch");
  const category = document.getElementById("questionCategory");
  const status = document.getElementById("questionStatus");
  const filterButton = document.getElementById("filterQuestions");
  const emptyQuestions = document.getElementById("emptyQuestions");
  const questionResultCount = document.getElementById("questionResultCount");
  const questionCards = [...document.querySelectorAll(".question-card")];

  // Shows only the question cards that match the search and both filters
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

  // Project forms: the category tick boxes.
  // At most 4 can be ticked, and "Other" shows a box for your own category.
  const MAX_CATEGORIES = 4;

  document.querySelectorAll(".category-select, .category-tags").forEach(picker => {
    const form = picker.closest("form");
    const text = picker.querySelector(".category-select-text");
    const boxes = [...picker.querySelectorAll("input[name='domain']")];
    const error = picker.parentElement.querySelector(".category-error");
    const otherField = form?.querySelector(".other-category-field");
    const otherInput = otherField?.querySelector("input");

    // Updates the form every time a box is ticked or unticked
    const update = () => {
      const chosen = boxes.filter(box => box.checked).map(box => box.value);

      if (text) text.textContent = chosen.length ? chosen.join(", ") : "Select categories";

      // Grey out the other boxes once 4 are ticked
      boxes.forEach(box => {
        box.disabled = !box.checked && chosen.length >= MAX_CATEGORIES;
      });

      // "Your own category" appears only when Other is ticked
      if (otherField) {
        const otherChosen = chosen.includes("Other");
        otherField.style.display = otherChosen ? "" : "none";
        otherInput.required = otherChosen;
      }

      if (chosen.length && error) error.textContent = "";
    };

    boxes.forEach(box => box.addEventListener("change", update));
    // Show the saved choices straight away (edit page)
    update();

    // At least one category must be ticked before the form is sent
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
  // Projects: show only the cards of the chosen category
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

  // Projects: the "I'm interested" form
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

    // Clicking a project's button opens the form with that project chosen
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

    // Check the name and message before the form is sent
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

  // Student Profiles: search box and department/topic filters
  const profileSearch = document.getElementById("profileSearch");
  const profileDepartment = document.getElementById("profileDepartment");
  const profileTopic = document.getElementById("profileTopic");

  if (profileSearch && profileDepartment && profileTopic) {
    const cards = [...document.querySelectorAll(".profile-card")];
    const empty = document.getElementById("emptyProfiles");
    const resultCount = document.getElementById("profileResultCount");

    // Shows only the profile cards that match the search and both filters
    const applyFilters = () => {
      const term = profileSearch.value.trim().toLowerCase();
      let visible = 0;

      cards.forEach(card => {
        const matchesText = card.textContent.toLowerCase().includes(term);
        const matchesDepartment = profileDepartment.value === "all" ||
          card.dataset.department === profileDepartment.value;
        const matchesTopic = profileTopic.value === "all" ||
          card.dataset.topic === profileTopic.value;

        const show = matchesText && matchesDepartment && matchesTopic;
        card.classList.toggle("hidden", !show);

        if (show) visible++;
      });

      if (empty) empty.classList.toggle("hidden", visible !== 0);

      if (resultCount) {
        resultCount.textContent =
          `${visible} ${visible === 1 ? "profile" : "profiles"} found`;
      }
    };

    profileSearch.addEventListener("input", applyFilters);
    profileDepartment.addEventListener("change", applyFilters);
    profileTopic.addEventListener("change", applyFilters);
    applyFilters();
  }

  // Unread messages in the browser tab, e.g. "(2) Campus Connect".
  // Only for logged-in students: their top bar has data-unread-url.
  // Checks every 20 seconds, also while the tab is in the background.
  const unreadUrl = document.querySelector(".site-header")?.dataset.unreadUrl;

  if (unreadUrl) {
    const pageTitle = document.title;

    const updateUnreadCount = () => {
      fetch(unreadUrl)
        // Logged out (e.g. after 2 hours): count 0, so the plain title comes back
        .then((response) => (response.ok ? response.json() : { count: 0 }))
        .then((data) => {
          document.title = data.count ? `(${data.count}) ${pageTitle}` : pageTitle;
        })
        .catch(() => {});
    };

    updateUnreadCount();
    setInterval(updateUnreadCount, 20000);
    // The chat page calls this straight after new messages are read
    window.updateUnreadCount = updateUnreadCount;
  }
});

// Show / Hide button inside password boxes
document.querySelectorAll(".password-toggle").forEach(function (button) {
  button.addEventListener("click", function () {
    var input = button.parentElement.querySelector("input");
    var show = input.type === "password";
    input.type = show ? "text" : "password";
    button.textContent = show ? "Hide" : "Show";
    button.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
});
