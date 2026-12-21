document.addEventListener("DOMContentLoaded", () => {
  const activitiesList = document.getElementById("activities-list");
  const activityCount = document.getElementById("activity-count");
  const messageDiv = document.getElementById("message");
  const loginToggle = document.getElementById("login-toggle");
  const loginForm = document.getElementById("login-form");
  const logoutButton = document.getElementById("logout-button");
  const profileButton = document.getElementById("profile-button");
  const adminPanel = document.getElementById("admin-panel");
  const registrationDialog = document.getElementById("registration-dialog");
  const profileDialog = document.getElementById("profile-dialog");
  const activityDialog = document.getElementById("activity-dialog");
  const teacherDialog = document.getElementById("teacher-dialog");
  let activities = {};
  let currentUser = null;
  let selectedActivity = null;
  let messageTimeout;

  function showMessage(message, type = "info") {
    messageDiv.textContent = message;
    messageDiv.className = `message ${type}`;
    clearTimeout(messageTimeout);
    messageTimeout = setTimeout(() => {
      messageDiv.classList.add("hidden");
    }, 6000);
  }

  async function api(url, options = {}) {
    const response = await fetch(url, options);
    const result = await response.json();
    if (!response.ok) {
      const detail = Array.isArray(result.detail)
        ? result.detail.map((item) => item.msg).join(", ")
        : result.detail;
      throw new Error(detail || "The request could not be completed.");
    }
    return result;
  }

  function jsonOptions(method, body) {
    return {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    };
  }

  function makeButton(text, className, onClick) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = className;
    button.textContent = text;
    button.addEventListener("click", onClick);
    return button;
  }

  function updateThemeButton() {
    const isDark = document.documentElement.dataset.theme === "dark";
    document.getElementById("theme-toggle").textContent = isDark
      ? "Light mode"
      : "Dark mode";
  }

  function setTheme(theme, save = true) {
    document.documentElement.dataset.theme = theme;
    updateThemeButton();
    if (save) {
      try {
        localStorage.setItem("activity-theme", theme);
      } catch (error) {
        console.error("Could not save theme preference:", error);
        showMessage("Theme changed, but this browser could not save the choice.", "error");
      }
    }
  }

  function initializeTheme() {
    try {
      const savedTheme = localStorage.getItem("activity-theme");
      setTheme(
        savedTheme === "dark" || savedTheme === "light"
          ? savedTheme
          : window.matchMedia("(prefers-color-scheme: dark)").matches
            ? "dark"
            : "light",
        false
      );
    } catch (error) {
      console.error("Could not read theme preference:", error);
      setTheme("light", false);
    }
  }

  function slugify(name) {
    return name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  }

  function renderActivities() {
    const search = document.getElementById("activity-search").value
      .trim()
      .toLowerCase();
    const category = document.getElementById("category-filter").value;
    const sortOrder = document.getElementById("sort-order").value;
    const entries = Object.entries(activities).filter(([name, details]) => {
      const matchesSearch = `${name} ${details.description}`
        .toLowerCase()
        .includes(search);
      return matchesSearch && (!category || details.category === category);
    });

    entries.sort(([nameA, detailsA], [nameB, detailsB]) => {
      if (sortOrder === "time") {
        return (
          detailsA.start_time.localeCompare(detailsB.start_time) ||
          nameA.localeCompare(nameB)
        );
      }
      return nameA.localeCompare(nameB);
    });

    activitiesList.replaceChildren();
    activityCount.textContent = `${entries.length} ${
      entries.length === 1 ? "activity" : "activities"
    }`;
    if (entries.length === 0) {
      const empty = document.createElement("p");
      empty.textContent = "No activities match those filters.";
      activitiesList.appendChild(empty);
      return;
    }

    for (const [name, details] of entries) {
      activitiesList.appendChild(createActivityCard(name, details));
    }
    handleActivityQuery();
  }

  function createActivityCard(name, details) {
    const card = document.createElement("article");
    card.className = "activity-card";
    card.id = `activity-${slugify(name)}`;

    const category = document.createElement("span");
    category.className = "category-badge";
    category.textContent = details.category;
    card.appendChild(category);

    const heading = document.createElement("h3");
    heading.textContent = name;
    card.appendChild(heading);

    const description = document.createElement("p");
    description.textContent = details.description;
    card.appendChild(description);

    const schedule = document.createElement("p");
    schedule.className = "activity-meta";
    schedule.textContent = `Schedule: ${details.schedule}`;
    card.appendChild(schedule);

    const availability = document.createElement("p");
    availability.className = "activity-meta";
    availability.textContent = `Availability: ${Math.max(
      0,
      details.max_participants - details.participants.length
    )} spots left`;
    card.appendChild(availability);

    const participants = document.createElement("div");
    participants.className = "participants";
    const participantsHeading = document.createElement("h4");
    participantsHeading.textContent = "Registered students";
    participants.appendChild(participantsHeading);
    if (details.participants.length === 0) {
      const empty = document.createElement("p");
      empty.textContent = "No participants yet.";
      participants.appendChild(empty);
    } else {
      const list = document.createElement("ul");
      for (const email of details.participants) {
        const row = document.createElement("li");
        const emailText = document.createElement("span");
        emailText.className = "participant-email";
        emailText.textContent = email;
        row.appendChild(emailText);
        if (currentUser) {
          row.appendChild(
            makeButton("Unregister", "unregister-button", () =>
              unregisterStudent(name, email)
            )
          );
        }
        list.appendChild(row);
      }
      participants.appendChild(list);
    }
    card.appendChild(participants);

    if (currentUser) {
      const actions = document.createElement("div");
      actions.className = "card-actions";
      actions.appendChild(
        makeButton("Register student", "button", () => openRegistration(name))
      );
      actions.appendChild(
        makeButton("Copy activity link", "button button-outline button-small", () =>
          copyShortLink(name, "activity")
        )
      );
      actions.appendChild(
        makeButton("Copy registration link", "button button-outline button-small", () =>
          copyShortLink(name, "registration")
        )
      );
      card.appendChild(actions);
    }
    return card;
  }

  function handleActivityQuery() {
    const params = new URLSearchParams(window.location.search);
    const activityName = params.get("activity");
    if (!activityName || !activities[activityName]) {
      return;
    }
    const card = document.getElementById(`activity-${slugify(activityName)}`);
    card?.scrollIntoView({ behavior: "smooth", block: "center" });
    if (params.get("register") === "1") {
      if (currentUser) {
        openRegistration(activityName);
      } else {
        showMessage("A teacher must log in to register students.", "error");
      }
    }
  }

  async function loadActivities() {
    try {
      activities = await api("/activities");
      const categorySelect = document.getElementById("category-filter");
      const previousCategory = categorySelect.value;
      categorySelect.replaceChildren(new Option("All categories", ""));
      [...new Set(Object.values(activities).map((activity) => activity.category))]
        .sort()
        .forEach((value) => categorySelect.add(new Option(value, value)));
      categorySelect.value = previousCategory;
      renderActivities();
    } catch (error) {
      console.error("Could not load activities:", error);
      showMessage(error.message || "Failed to load activities.", "error");
    }
  }

  async function updateAuthStatus() {
    const result = await api("/auth/status");
    currentUser = result.authenticated ? result.user : null;
    loginToggle.classList.toggle("hidden", Boolean(currentUser));
    loginForm.classList.add("hidden");
    profileButton.classList.toggle("hidden", !currentUser);
    logoutButton.classList.toggle("hidden", !currentUser);
    adminPanel.classList.toggle(
      "hidden",
      !currentUser || currentUser.role !== "admin"
    );
    const warning = document.getElementById("account-config-warning");
    if (warning) {
      warning.classList.toggle(
        "hidden",
        Boolean(result.account_management_enabled)
      );
    }
  }

  async function refreshActivitiesAndAdmin() {
    await loadActivities();
    if (currentUser?.role === "admin") {
      await loadAdminLists();
    }
  }

  async function unregisterStudent(activity, email) {
    try {
      const result = await api(
        `/activities/${encodeURIComponent(activity)}/unregister?email=${encodeURIComponent(email)}`,
        { method: "DELETE" }
      );
      showMessage(result.message, "success");
      await refreshActivitiesAndAdmin();
    } catch (error) {
      showMessage(error.message || "Could not unregister the student.", "error");
    }
  }

  function openRegistration(activityName) {
    selectedActivity = activityName;
    document.getElementById("registration-activity").textContent = activityName;
    document.getElementById("student-email").value = "";
    registrationDialog.showModal();
  }

  async function copyShortLink(activityName, target) {
    let fullLink = "";
    try {
      const result = await api(
        `/activities/${encodeURIComponent(activityName)}/short-links`,
        jsonOptions("POST", { target })
      );
      fullLink = `${window.location.origin}${result.path}`;
      await navigator.clipboard.writeText(fullLink);
      showMessage("Short link copied to the clipboard.", "success");
    } catch (error) {
      if (fullLink) {
        showMessage(
          `Copy this link manually: ${fullLink}`,
          "error"
        );
      } else {
        showMessage(error.message || "Could not create the short link.", "error");
      }
    }
  }

  async function loadAdminLists() {
    try {
      const [managedActivities, teachers] = await Promise.all([
        api("/admin/activities"),
        api("/admin/teachers"),
      ]);
      renderAdminActivities(managedActivities);
      renderAdminTeachers(teachers);
    } catch (error) {
      console.error("Could not load admin records:", error);
      showMessage(error.message || "Could not load administration records.", "error");
    }
  }

  function renderAdminActivities(records) {
    const list = document.getElementById("admin-activities-list");
    list.replaceChildren();
    for (const name of Object.keys(records).sort()) {
      const row = document.createElement("div");
      row.className = "admin-row";
      const label = document.createElement("p");
      label.textContent = name;
      const actions = document.createElement("div");
      actions.className = "admin-row-actions";
      actions.appendChild(
        makeButton("Edit", "button button-outline button-small", () =>
          openActivityEditor(name, records[name])
        )
      );
      actions.appendChild(
        makeButton("Delete", "button button-outline button-small", () =>
          deleteActivity(name)
        )
      );
      row.append(label, actions);
      list.appendChild(row);
    }
  }

  function renderAdminTeachers(teachers) {
    const list = document.getElementById("admin-teachers-list");
    list.replaceChildren();
    for (const teacher of teachers) {
      const row = document.createElement("div");
      row.className = "admin-row";
      const label = document.createElement("p");
      label.textContent = `${teacher.display_name} (@${teacher.username}) · ${teacher.role}`;
      const actions = document.createElement("div");
      actions.className = "admin-row-actions";
      actions.appendChild(
        makeButton("Edit", "button button-outline button-small", () =>
          editTeacher(teacher)
        )
      );
      actions.appendChild(
        makeButton("Reset password", "button button-outline button-small", () =>
          resetTeacherPassword(teacher.username)
        )
      );
      if (teacher.username !== currentUser.username) {
        actions.appendChild(
          makeButton("Remove", "button button-outline button-small", () =>
            deleteTeacher(teacher.username)
          )
        );
      }
      row.append(label, actions);
      list.appendChild(row);
    }
  }

  function openActivityEditor(name = "", details = null) {
    const form = document.getElementById("activity-form");
    form.reset();
    document.getElementById("activity-original-name").value = name;
    document.getElementById("activity-form-heading").textContent = name
      ? "Edit activity"
      : "Add activity";
    document.getElementById("activity-name").value = name;
    if (details) {
      document.getElementById("activity-description").value = details.description;
      document.getElementById("activity-schedule").value = details.schedule;
      document.getElementById("activity-start-time").value = details.start_time;
      document.getElementById("activity-category").value = details.category;
      document.getElementById("activity-capacity").value =
        details.max_participants;
    }
    activityDialog.showModal();
  }

  async function deleteActivity(name) {
    if (!window.confirm(`Delete "${name}" and its registration list?`)) {
      return;
    }
    try {
      const result = await api(
        `/admin/activities/${encodeURIComponent(name)}`,
        { method: "DELETE" }
      );
      showMessage(result.message, "success");
      await refreshActivitiesAndAdmin();
    } catch (error) {
      showMessage(error.message || "Could not delete the activity.", "error");
    }
  }

  async function editTeacher(teacher) {
    const displayName = window.prompt("Display name", teacher.display_name);
    if (displayName === null) {
      return;
    }
    const role = window.prompt(
      "Role: admin or teacher",
      teacher.role
    );
    if (role === null) {
      return;
    }
    if (!["admin", "teacher"].includes(role)) {
      showMessage("Role must be admin or teacher.", "error");
      return;
    }
    try {
      await api(
        `/admin/teachers/${encodeURIComponent(teacher.username)}`,
        jsonOptions("PUT", { display_name: displayName, role })
      );
      showMessage("Teacher account updated.", "success");
      await updateAuthStatus();
      if (currentUser?.role === "admin") {
        await loadAdminLists();
      }
    } catch (error) {
      showMessage(error.message || "Could not update the teacher account.", "error");
    }
  }

  async function resetTeacherPassword(username) {
    const password = window.prompt(
      "Enter a new password (at least 12 characters)."
    );
    if (password === null) {
      return;
    }
    try {
      await api(
        `/admin/teachers/${encodeURIComponent(username)}`,
        jsonOptions("PUT", { password })
      );
      if (username === currentUser.username) {
        await api("/auth/logout", { method: "POST" });
        await updateAuthStatus();
        await loadActivities();
        showMessage("Password reset. Please log in again.", "success");
        return;
      }
      showMessage("Teacher password reset.", "success");
    } catch (error) {
      showMessage(error.message || "Could not reset the password.", "error");
    }
  }

  async function deleteTeacher(username) {
    if (!window.confirm(`Remove teacher account "${username}"?`)) {
      return;
    }
    try {
      const result = await api(
        `/admin/teachers/${encodeURIComponent(username)}`,
        { method: "DELETE" }
      );
      showMessage(result.message, "success");
      await loadAdminLists();
    } catch (error) {
      showMessage(error.message || "Could not remove the teacher account.", "error");
    }
  }

  document.getElementById("theme-toggle").addEventListener("click", () => {
    setTheme(
      document.documentElement.dataset.theme === "dark" ? "light" : "dark"
    );
  });

  document
    .getElementById("activity-search")
    .addEventListener("input", renderActivities);
  document
    .getElementById("category-filter")
    .addEventListener("change", renderActivities);
  document
    .getElementById("sort-order")
    .addEventListener("change", renderActivities);

  loginToggle.addEventListener("click", () => {
    loginForm.classList.toggle("hidden");
  });

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const credentials = {
      username: document.getElementById("teacher-username").value,
      password: document.getElementById("teacher-password").value,
    };
    try {
      const result = await api("/auth/login", jsonOptions("POST", credentials));
      loginForm.reset();
      await updateAuthStatus();
      await refreshActivitiesAndAdmin();
      showMessage(`Welcome, ${result.user.display_name}.`, "success");
    } catch (error) {
      showMessage(error.message || "Unable to log in.", "error");
    }
  });

  logoutButton.addEventListener("click", async () => {
    try {
      await api("/auth/logout", { method: "POST" });
      await updateAuthStatus();
      await loadActivities();
      showMessage("You have been logged out.", "success");
    } catch (error) {
      showMessage(error.message || "Unable to log out.", "error");
    }
  });

  profileButton.addEventListener("click", () => {
    document.getElementById("profile-identity").textContent =
      `@${currentUser.username} · ${currentUser.role}`;
    document.getElementById("profile-display-name").value =
      currentUser.display_name;
    profileDialog.showModal();
  });

  document.getElementById("profile-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api(
        "/profile",
        jsonOptions("PUT", {
          display_name: document.getElementById("profile-display-name").value,
        })
      );
      await updateAuthStatus();
      profileDialog.close();
      if (currentUser?.role === "admin") {
        await loadAdminLists();
      }
      showMessage("Profile saved.", "success");
    } catch (error) {
      showMessage(error.message || "Could not save the profile.", "error");
    }
  });

  document
    .getElementById("registration-form")
    .addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        const email = document.getElementById("student-email").value;
        const result = await api(
          `/activities/${encodeURIComponent(selectedActivity)}/signup?email=${encodeURIComponent(email)}`,
          { method: "POST" }
        );
        registrationDialog.close();
        showMessage(result.message, "success");
        await refreshActivitiesAndAdmin();
      } catch (error) {
        showMessage(error.message || "Could not register the student.", "error");
      }
    });

  document.getElementById("add-activity-button").addEventListener("click", () => {
    openActivityEditor();
  });

  document.getElementById("activity-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const originalName = document.getElementById("activity-original-name").value;
    const payload = {
      name: document.getElementById("activity-name").value.trim(),
      description: document.getElementById("activity-description").value.trim(),
      schedule: document.getElementById("activity-schedule").value.trim(),
      start_time: document.getElementById("activity-start-time").value,
      category: document.getElementById("activity-category").value,
      max_participants: Number(
        document.getElementById("activity-capacity").value
      ),
    };
    try {
      const path = originalName
        ? `/admin/activities/${encodeURIComponent(originalName)}`
        : "/admin/activities";
      const result = await api(
        path,
        jsonOptions(originalName ? "PUT" : "POST", payload)
      );
      activityDialog.close();
      showMessage(result.message, "success");
      await refreshActivitiesAndAdmin();
    } catch (error) {
      showMessage(error.message || "Could not save the activity.", "error");
    }
  });

  document.getElementById("add-teacher-button").addEventListener("click", () => {
    document.getElementById("teacher-form").reset();
    teacherDialog.showModal();
  });

  document.getElementById("teacher-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const account = {
      username: document.getElementById("new-teacher-username").value.trim(),
      display_name: document.getElementById("new-teacher-name").value.trim(),
      role: document.getElementById("new-teacher-role").value,
      password: document.getElementById("new-teacher-password").value,
    };
    try {
      await api("/admin/teachers", jsonOptions("POST", account));
      teacherDialog.close();
      showMessage("Teacher account created.", "success");
      await loadAdminLists();
    } catch (error) {
      showMessage(error.message || "Could not create the teacher account.", "error");
    }
  });

  document.querySelectorAll("[data-close-dialog]").forEach((button) => {
    button.addEventListener("click", () => {
      button.closest("dialog").close();
    });
  });

  initializeTheme();
  (async () => {
    try {
      await updateAuthStatus();
    } catch (error) {
      console.error("Could not verify teacher login:", error);
      showMessage(
        "Could not verify teacher login status. Staff controls are hidden.",
        "error"
      );
    }
    await refreshActivitiesAndAdmin();
  })();
});
