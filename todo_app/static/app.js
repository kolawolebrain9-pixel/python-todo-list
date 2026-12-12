(() => {
  const state = {
    status: "all",
    priority: "",
    category: "all",
    tag: "",
    search: "",
    sort: "smart",
    tasks: [],
    categories: [],
    stats: null,
    notifiedReminders: new Set(),
  };

  // DOM helpers
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  async function api(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  function showToast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(el._timer);
    el._timer = setTimeout(() => el.classList.add("hidden"), 2800);
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatDateTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function playChime() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(880, ctx.currentTime);
      osc.frequency.exponentialRampToValueAtTime(660, ctx.currentTime + 0.25);
      gain.gain.setValueAtTime(0.12, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.35);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.35);
    } catch {
      // Audio playback blocked before user gesture
    }
  }

  // ── Data Loading ────────────────────────────────────────────────────────

  async function refreshAll() {
    const params = new URLSearchParams({
      status: state.status,
      sort: state.sort,
    });
    if (state.priority) params.set("priority", state.priority);
    if (state.category && state.category !== "all") params.set("category", state.category);
    if (state.tag) params.set("tag", state.tag);
    if (state.search.trim()) params.set("search", state.search.trim());

    const [tasksRes, catsRes, statsRes] = await Promise.all([
      api(`/api/tasks?${params.toString()}`),
      api("/api/categories"),
      api("/api/stats"),
    ]);

    state.tasks = tasksRes.tasks;
    state.categories = catsRes.categories;
    state.stats = statsRes;

    renderStats();
    renderCategories();
    renderTags();
    renderActiveFilters();
    renderTasks();
  }

  // ── Rendering ───────────────────────────────────────────────────────────

  function renderStats() {
    const s = state.stats;
    if (!s) return;
    $("#count-all").textContent = s.total;
    $("#count-active").textContent = s.active;
    $("#count-today").textContent = s.due_today;
    $("#count-overdue").textContent = s.overdue;
    $("#count-recurring").textContent = s.recurring;
    $("#count-completed").textContent = s.completed;
    $("#completion-rate").textContent = `${s.completion_rate}%`;
    $("#completion-bar").style.width = `${s.completion_rate}%`;
  }

  function renderCategories() {
    const list = $("#category-list");
    const select = $("#task-category");

    const allItem = `
      <div class="cat-item ${state.category === "all" ? "active" : ""}" data-cat="all">
        <div class="cat-left">
          <span class="cat-dot" style="background: var(--primary)"></span>
          <span>All Categories</span>
        </div>
      </div>
    `;

    const items = state.categories
      .map(
        (c) => `
      <div class="cat-item ${state.category.toLowerCase() === c.name.toLowerCase() ? "active" : ""}" data-cat="${escapeHtml(c.name)}">
        <div class="cat-left">
          <span class="cat-dot" style="background: ${escapeHtml(c.color)}"></span>
          <span>${escapeHtml(c.name)}</span>
        </div>
        <div class="cat-right">
          <span class="badge">${c.task_count}</span>
          ${
            c.name.toLowerCase() !== "general"
              ? `<button class="cat-delete" data-del-cat="${c.id}" title="Delete category">✕</button>`
              : ""
          }
        </div>
      </div>`
      )
      .join("");

    list.innerHTML = allItem + items;

    select.innerHTML = state.categories
      .map((c) => `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)}</option>`)
      .join("");
  }

  function renderTags() {
    const cloud = $("#tag-cloud");
    const tags = state.stats?.tags || [];
    if (!tags.length) {
      cloud.innerHTML = `<span class="muted">No tags yet</span>`;
      return;
    }
    cloud.innerHTML = tags
      .map(
        (t) => `
      <button class="tag-chip ${state.tag === t.name ? "active" : ""}" data-tag="${escapeHtml(t.name)}">
        #${escapeHtml(t.name)} (${t.count})
      </button>`
      )
      .join("");
  }

  function renderActiveFilters() {
    const wrap = $("#active-filters");
    const pills = [];
    if (state.category !== "all") {
      pills.push(
        `<span class="filter-pill">Category: ${escapeHtml(state.category)} <button data-clear="category">×</button></span>`
      );
    }
    if (state.priority) {
      pills.push(
        `<span class="filter-pill">Priority: ${escapeHtml(state.priority)} <button data-clear="priority">×</button></span>`
      );
    }
    if (state.tag) {
      pills.push(
        `<span class="filter-pill">Tag: #${escapeHtml(state.tag)} <button data-clear="tag">×</button></span>`
      );
    }
    if (state.search.trim()) {
      pills.push(
        `<span class="filter-pill">Search: "${escapeHtml(state.search.trim())}" <button data-clear="search">×</button></span>`
      );
    }

    if (!pills.length) {
      wrap.classList.add("hidden");
      wrap.innerHTML = "";
    } else {
      wrap.classList.remove("hidden");
      wrap.innerHTML = `<span>Active filters:</span> ${pills.join("")}`;
    }
  }

  function getCategoryColor(name) {
    const found = state.categories.find((c) => c.name.toLowerCase() === name.toLowerCase());
    return found ? found.color : "#6366f1";
  }

  function renderTasks() {
    const container = $("#task-list");
    if (!state.tasks.length) {
      container.innerHTML = `
        <div class="empty-state">
          <h3>No tasks here</h3>
          <p>Add a new task above or press <kbd>N</kbd> for full options.</p>
        </div>`;
      return;
    }

    container.innerHTML = state.tasks
      .map((t) => {
        const catColor = getCategoryColor(t.category);
        const doneSub = t.subtasks.filter((s) => s.completed).length;
        const totalSub = t.subtasks.length;
        const dueBadgeClass = t.is_overdue
          ? "pill-overdue"
          : t.is_due_today
            ? "pill-today"
            : "";

        return `
        <article class="task-card priority-${t.priority} ${t.completed ? "completed" : ""} ${t.is_overdue ? "overdue" : ""}" data-id="${t.id}">
          <div class="task-top">
            <input type="checkbox" class="task-checkbox" data-toggle="${t.id}" ${t.completed ? "checked" : ""} />
            <div class="task-body">
              <div class="task-title-row">
                <span class="task-title">${escapeHtml(t.title)}</span>
              </div>
              ${t.description ? `<p class="task-desc">${escapeHtml(t.description)}</p>` : ""}

              <div class="task-meta">
                <span class="pill pill-${t.priority}">${t.priority.toUpperCase()}</span>
                <span class="pill">
                  <span class="cat-dot" style="background:${escapeHtml(catColor)}"></span>
                  ${escapeHtml(t.category)}
                </span>
                ${
                  t.due_date
                    ? `<span class="pill ${dueBadgeClass}">📅 ${t.is_overdue ? "Overdue · " : ""}${formatDateTime(t.due_date)}</span>`
                    : ""
                }
                ${
                  t.reminder_at && !t.reminder_dismissed
                    ? `<span class="pill">🔔 ${formatDateTime(t.reminder_at)}</span>`
                    : ""
                }
                ${
                  t.recurrence !== "none"
                    ? `<span class="pill pill-recur">🔁 ${escapeHtml(t.recurrence)}</span>`
                    : ""
                }
                ${
                  totalSub > 0
                    ? `<span class="pill">☑ ${doneSub}/${totalSub} subtasks</span>`
                    : ""
                }
                ${t.tags
                  .map(
                    (tag) =>
                      `<span class="pill pill-tag" data-filter-tag="${escapeHtml(tag)}">#${escapeHtml(tag)}</span>`
                  )
                  .join("")}
              </div>

              <div class="subtasks">
                ${t.subtasks
                  .map(
                    (st) => `
                  <div class="subtask-row ${st.completed ? "done" : ""}">
                    <label class="subtask-left">
                      <input type="checkbox" data-toggle-sub="${st.id}" ${st.completed ? "checked" : ""} />
                      <span>${escapeHtml(st.title)}</span>
                    </label>
                    <button class="icon-btn" data-del-sub="${st.id}" title="Delete subtask">✕</button>
                  </div>`
                  )
                  .join("")}
                <form class="subtask-add" data-add-sub="${t.id}">
                  <input type="text" placeholder="+ Add subtask..." />
                  <button type="submit" class="btn btn-ghost btn-sm">Add</button>
                </form>
              </div>
            </div>

            <div class="task-actions">
              <button class="icon-btn" data-edit="${t.id}" title="Edit task">✏️</button>
              <button class="icon-btn" data-delete="${t.id}" title="Delete task">🗑️</button>
            </div>
          </div>
        </article>`;
      })
      .join("");
  }

  // ── Reminders Polling ───────────────────────────────────────────────────

  async function checkReminders() {
    try {
      const { reminders } = await api("/api/reminders/due");
      const container = $("#reminder-banners");
      if (!reminders.length) {
        container.innerHTML = "";
        return;
      }

      container.innerHTML = reminders
        .map(
          (r) => `
        <div class="reminder-banner">
          <div>
            <strong>🔔 Reminder: ${escapeHtml(r.title)}</strong>
            <div class="muted">${r.due_date ? `Due ${formatDateTime(r.due_date)}` : "Scheduled reminder"}</div>
          </div>
          <div class="reminder-actions">
            <button class="btn btn-primary btn-sm" data-rem-complete="${r.id}">Complete</button>
            <button class="btn btn-ghost btn-sm" data-rem-snooze="${r.id}">Snooze 10m</button>
            <button class="btn btn-ghost btn-sm" data-rem-dismiss="${r.id}">Dismiss</button>
          </div>
        </div>`
        )
        .join("");

      for (const r of reminders) {
        const key = `${r.id}:${r.reminder_at}`;
        if (!state.notifiedReminders.has(key)) {
          state.notifiedReminders.add(key);
          playChime();
          if ("Notification" in window && Notification.permission === "granted") {
            new Notification("TaskFlow Reminder", {
              body: r.title,
            });
          }
        }
      }
    } catch {
      // Ignore transient network errors
    }
  }

  // ── Modals ──────────────────────────────────────────────────────────────

  function openTaskModal(task = null) {
    $("#task-id").value = task ? task.id : "";
    $("#modal-title").textContent = task ? "Edit Task" : "New Task";
    $("#task-title").value = task ? task.title : "";
    $("#task-desc").value = task ? task.description : "";
    $("#task-priority").value = task ? task.priority : "medium";
    $("#task-category").value = task ? task.category : "General";
    $("#task-recurrence").value = task ? task.recurrence : "none";
    $("#task-due").value = task?.due_date ? task.due_date.slice(0, 16) : "";
    $("#task-reminder").value = task?.reminder_at ? task.reminder_at.slice(0, 16) : "";
    $("#task-tags").value = task ? task.tags.join(", ") : "";
    $("#task-initial-subtasks").value = "";
    $("#modal-subtasks-wrap").classList.toggle("hidden", Boolean(task));
    $("#task-modal").classList.remove("hidden");
    $("#task-title").focus();
  }

  function closeTaskModal() {
    $("#task-modal").classList.add("hidden");
  }

  function openCategoryModal() {
    $("#cat-name").value = "";
    $("#cat-color").value = "#8b5cf6";
    $("#category-modal").classList.remove("hidden");
    $("#cat-name").focus();
  }

  function closeCategoryModal() {
    $("#category-modal").classList.add("hidden");
  }

  // ── Event Wiring ────────────────────────────────────────────────────────

  $$(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      $$(".nav-item").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.status = btn.dataset.status;
      refreshAll();
    });
  });

  $("#category-list").addEventListener("click", async (e) => {
    const delBtn = e.target.closest("[data-del-cat]");
    if (delBtn) {
      e.stopPropagation();
      const catId = Number(delBtn.dataset.delCat);
      if (!confirm("Delete this category? Existing tasks will move to General.")) return;
      try {
        await api(`/api/categories/${catId}`, { method: "DELETE" });
        state.category = "all";
        showToast("Category deleted");
        refreshAll();
      } catch (err) {
        showToast(err.message);
      }
      return;
    }

    const item = e.target.closest(".cat-item");
    if (!item) return;
    state.category = item.dataset.cat;
    refreshAll();
  });

  $("#tag-cloud").addEventListener("click", (e) => {
    const chip = e.target.closest("[data-tag]");
    if (!chip) return;
    state.tag = state.tag === chip.dataset.tag ? "" : chip.dataset.tag;
    refreshAll();
  });

  $("#active-filters").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-clear]");
    if (!btn) return;
    const key = btn.dataset.clear;
    if (key === "category") state.category = "all";
    if (key === "priority") {
      state.priority = "";
      $("#filter-priority").value = "";
    }
    if (key === "tag") state.tag = "";
    if (key === "search") {
      state.search = "";
      $("#search-input").value = "";
    }
    refreshAll();
  });

  let searchTimer;
  $("#search-input").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.search = e.target.value;
      refreshAll();
    }, 180);
  });

  $("#filter-priority").addEventListener("change", (e) => {
    state.priority = e.target.value;
    refreshAll();
  });

  $("#sort-select").addEventListener("change", (e) => {
    state.sort = e.target.value;
    refreshAll();
  });

  $("#quick-add-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const title = $("#quick-title").value.trim();
    if (!title) return;
    try {
      await api("/api/tasks", {
        method: "POST",
        body: JSON.stringify({
          title,
          priority: $("#quick-priority").value,
          category: state.category !== "all" ? state.category : "General",
          due_date: $("#quick-due").value || null,
        }),
      });
      $("#quick-title").value = "";
      $("#quick-due").value = "";
      showToast("Task added");
      refreshAll();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("#task-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = $("#task-id").value;
    const payload = {
      title: $("#task-title").value.trim(),
      description: $("#task-desc").value.trim(),
      priority: $("#task-priority").value,
      category: $("#task-category").value,
      recurrence: $("#task-recurrence").value,
      due_date: $("#task-due").value || null,
      reminder_at: $("#task-reminder").value || null,
      tags: $("#task-tags").value,
    };

    if (!id) {
      const lines = $("#task-initial-subtasks")
        .value.split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
      payload.subtasks = lines;
    }

    try {
      if (id) {
        await api(`/api/tasks/${id}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Task updated");
      } else {
        await api("/api/tasks", { method: "POST", body: JSON.stringify(payload) });
        showToast("Task created");
      }
      closeTaskModal();
      refreshAll();
      checkReminders();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("#task-list").addEventListener("click", async (e) => {
    const toggle = e.target.closest("[data-toggle]");
    if (toggle) {
      const res = await api(`/api/tasks/${toggle.dataset.toggle}/toggle`, { method: "POST" });
      if (res.next_occurrence) {
        showToast("Completed! Next recurring task scheduled.");
      }
      refreshAll();
      checkReminders();
      return;
    }

    const editBtn = e.target.closest("[data-edit]");
    if (editBtn) {
      const task = state.tasks.find((t) => t.id === Number(editBtn.dataset.edit));
      if (task) openTaskModal(task);
      return;
    }

    const delBtn = e.target.closest("[data-delete]");
    if (delBtn) {
      await api(`/api/tasks/${delBtn.dataset.delete}`, { method: "DELETE" });
      showToast("Task deleted");
      refreshAll();
      return;
    }

    const toggleSub = e.target.closest("[data-toggle-sub]");
    if (toggleSub) {
      await api(`/api/subtasks/${toggleSub.dataset.toggleSub}/toggle`, { method: "POST" });
      refreshAll();
      return;
    }

    const delSub = e.target.closest("[data-del-sub]");
    if (delSub) {
      await api(`/api/subtasks/${delSub.dataset.delSub}`, { method: "DELETE" });
      refreshAll();
      return;
    }

    const tagEl = e.target.closest("[data-filter-tag]");
    if (tagEl) {
      state.tag = tagEl.dataset.filterTag;
      refreshAll();
    }
  });

  $("#task-list").addEventListener("submit", async (e) => {
    const subForm = e.target.closest("[data-add-sub]");
    if (!subForm) return;
    e.preventDefault();
    const input = subForm.querySelector("input");
    const title = input.value.trim();
    if (!title) return;
    await api(`/api/tasks/${subForm.dataset.addSub}/subtasks`, {
      method: "POST",
      body: JSON.stringify({ title }),
    });
    input.value = "";
    refreshAll();
  });

  $("#reminder-banners").addEventListener("click", async (e) => {
    const comp = e.target.closest("[data-rem-complete]");
    if (comp) {
      await api(`/api/tasks/${comp.dataset.remComplete}/toggle`, { method: "POST" });
      showToast("Task marked complete");
      refreshAll();
      checkReminders();
      return;
    }
    const snooze = e.target.closest("[data-rem-snooze]");
    if (snooze) {
      await api(`/api/tasks/${snooze.dataset.remSnooze}/reminder/snooze`, {
        method: "POST",
        body: JSON.stringify({ minutes: 10 }),
      });
      showToast("Reminder snoozed for 10 minutes");
      checkReminders();
      refreshAll();
      return;
    }
    const dismiss = e.target.closest("[data-rem-dismiss]");
    if (dismiss) {
      await api(`/api/tasks/${dismiss.dataset.remDismiss}/reminder/dismiss`, {
        method: "POST",
      });
      checkReminders();
      refreshAll();
    }
  });

  $("#btn-new-task").addEventListener("click", () => openTaskModal());
  $("#btn-close-modal").addEventListener("click", closeTaskModal);
  $("#btn-cancel-modal").addEventListener("click", closeTaskModal);
  $("#task-modal .modal-backdrop").addEventListener("click", closeTaskModal);

  $("#btn-add-category").addEventListener("click", openCategoryModal);
  $("#btn-close-cat-modal").addEventListener("click", closeCategoryModal);
  $("#btn-cancel-cat").addEventListener("click", closeCategoryModal);
  $("#category-modal .modal-backdrop").addEventListener("click", closeCategoryModal);

  $("#category-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/categories", {
        method: "POST",
        body: JSON.stringify({
          name: $("#cat-name").value.trim(),
          color: $("#cat-color").value,
        }),
      });
      closeCategoryModal();
      showToast("Category created");
      refreshAll();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("#btn-clear-completed").addEventListener("click", async () => {
    const res = await api("/api/tasks/clear-completed", { method: "POST" });
    showToast(`Cleared ${res.deleted} completed task(s)`);
    refreshAll();
  });

  $("#btn-notify-perm").addEventListener("click", async () => {
    if (!("Notification" in window)) {
      showToast("Browser notifications are not supported here.");
      return;
    }
    const perm = await Notification.requestPermission();
    showToast(perm === "granted" ? "Desktop alerts enabled!" : `Permission: ${perm}`);
  });

  $("#btn-export").addEventListener("click", async () => {
    const data = await api("/api/export");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `todo-backup-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
    showToast("Backup exported");
  });

  $("#input-import").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const json = JSON.parse(text);
      const res = await api("/api/import", { method: "POST", body: JSON.stringify(json) });
      showToast(`Imported ${res.imported.tasks} task(s)`);
      refreshAll();
    } catch (err) {
      showToast(`Import failed: ${err.message}`);
    } finally {
      e.target.value = "";
    }
  });

  // Theme toggle
  const savedTheme = localStorage.getItem("taskflow_theme") || "dark";
  document.documentElement.setAttribute("data-theme", savedTheme);
  $("#btn-theme").textContent = savedTheme === "dark" ? "☀️" : "🌙";

  $("#btn-theme").addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme");
    const next = current === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("taskflow_theme", next);
    $("#btn-theme").textContent = next === "dark" ? "☀️" : "🌙";
  });

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    const tag = document.activeElement?.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
      if (e.key === "Escape") {
        closeTaskModal();
        closeCategoryModal();
      }
      return;
    }
    if (e.key.toLowerCase() === "n") {
      e.preventDefault();
      openTaskModal();
    } else if (e.key === "/") {
      e.preventDefault();
      $("#search-input").focus();
    } else if (e.key === "Escape") {
      closeTaskModal();
      closeCategoryModal();
    }
  });

  // Boot
  refreshAll();
  checkReminders();
  setInterval(checkReminders, 15000);
})();
