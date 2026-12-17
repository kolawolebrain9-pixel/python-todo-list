(() => {
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const SVG = {
    check: '<svg class="ic-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
    grip: '<svg class="ic-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="9" cy="6" r="1"/><circle cx="15" cy="6" r="1"/><circle cx="9" cy="12" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="9" cy="18" r="1"/><circle cx="15" cy="18" r="1"/></svg>',
    trash: '<svg class="ic-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>',
    cal: '<svg class="ic-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>',
    repeat: '<svg class="ic-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/></svg>',
    sun: '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>',
    moon: '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>',
    x: '<svg class="ic-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>',
  };

  const VIEW_META = {
    today: { title: "Today", sub: () => new Date().toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" }) },
    inbox: { title: "Inbox", sub: () => "Unscheduled tasks waiting for a date" },
    upcoming: { title: "Upcoming", sub: () => "Scheduled ahead across the week" },
    board: { title: "Board", sub: () => "Drag cards between To Do, In Progress, and Done" },
    all: { title: "All Tasks", sub: () => "Everything in your workspace" },
    logbook: { title: "Logbook", sub: () => "Completed tasks you've finished" },
  };

  const state = {
    view: "today",
    priority: "",
    category: "all",
    tag: "",
    search: "",
    sort: "manual",
    tasks: [],
    categories: [],
    stats: null,
    selectedId: null,
    newCatColor: "#D94E2A",
    draggedId: null,
  };

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || data.error || `HTTP ${res.status}`);
    return data;
  }

  function showToast(message, onUndo = null) {
    const el = $("#toast");
    const undoBtn = $("#toast-undo");
    $("#toast-msg").textContent = message;
    if (onUndo) {
      undoBtn.classList.remove("hidden");
      undoBtn.onclick = async () => {
        el.classList.add("hidden");
        await onUndo();
      };
    } else {
      undoBtn.classList.add("hidden");
      undoBtn.onclick = null;
    }
    el.classList.remove("hidden");
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.add("hidden"), onUndo ? 5500 : 2800);
  }

  function fmtDue(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    const now = new Date();
    const tmr = new Date(now);
    tmr.setDate(now.getDate() + 1);
    const timePart = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    if (d.toDateString() === now.toDateString()) return `Today ${timePart}`;
    if (d.toDateString() === tmr.toDateString()) return `Tomorrow ${timePart}`;
    return d.toLocaleDateString([], { month: "short", day: "numeric" }) + ` ${timePart}`;
  }

  function catColor(name) {
    const found = state.categories.find((c) => c.name.toLowerCase() === String(name).toLowerCase());
    return found ? found.color : "#78716C";
  }

  // ── Data Sync ───────────────────────────────────────────────────────────

  async function refreshAll() {
    const params = new URLSearchParams({ status: state.view, sort: state.sort });
    if (state.priority) params.set("priority", state.priority);
    if (state.category !== "all") params.set("category", state.category);
    if (state.tag) params.set("tag", state.tag);
    if (state.search.trim()) params.set("search", state.search.trim());

    const [tRes, cRes, sRes] = await Promise.all([
      api(`/api/tasks?${params.toString()}`),
      api("/api/categories"),
      api("/api/stats"),
    ]);

    state.tasks = tRes.tasks;
    state.categories = cRes.categories;
    state.stats = sRes;

    renderHeader();
    renderStats();
    renderCategories();
    renderTags();
    renderActiveFilters();
    renderContent();

    if (state.selectedId) {
      const current = state.tasks.find((t) => t.id === state.selectedId);
      if (current) populateInspector(current);
      else closeInspector();
    }
  }

  function renderHeader() {
    const meta = VIEW_META[state.view] || VIEW_META.all;
    $("#view-title").textContent = state.category !== "all" ? state.category : meta.title;
    $("#view-subtitle").textContent = meta.sub();
    $("#app-shell").classList.toggle("board-mode", state.view === "board");
    $("#btn-clear-completed").classList.toggle("hidden", state.view !== "logbook" && !(state.stats?.completed > 0 && state.view === "all"));
  }

  function renderStats() {
    const s = state.stats;
    if (!s) return;
    $("#count-today").textContent = s.due_today + s.overdue;
    $("#count-inbox").textContent = s.inbox;
    $("#count-upcoming").textContent = s.upcoming;
    $("#count-active").textContent = s.active;
    $("#count-all").textContent = s.total;
    $("#count-completed").textContent = s.completed;

    const rate = s.completion_rate || 0;
    $("#focus-rate").textContent = `${rate}%`;
    $("#focus-sub").textContent = s.today_total
      ? `${s.today_completed} of ${s.today_total} today`
      : `${s.completed} completed`;
    const circ = 2 * Math.PI * 18;
    $("#focus-ring-bar").style.strokeDashoffset = String(circ * (1 - rate / 100));
  }

  function renderCategories() {
    $("#category-list").innerHTML = state.categories
      .map(
        (c) => `
      <div class="cat-item ${state.category.toLowerCase() === c.name.toLowerCase() ? "active" : ""}" data-cat="${esc(c.name)}">
        <span class="cat-left">
          <span class="cat-dot" style="background:${esc(c.color)}"></span>
          <span>${esc(c.name)}</span>
        </span>
        <span class="cat-right">
          <span class="nav-count">${c.task_count}</span>
          ${c.name.toLowerCase() !== "general" ? `<button class="cat-del" data-del-cat="${c.id}" title="Delete list">${SVG.x}</button>` : ""}
        </span>
      </div>`
      )
      .join("");

    $("#insp-category").innerHTML = state.categories
      .map((c) => `<option value="${esc(c.name)}">${esc(c.name)}</option>`)
      .join("");
  }

  function renderTags() {
    const tags = state.stats?.tags || [];
    $("#tag-section").classList.toggle("hidden", tags.length === 0);
    $("#tag-cloud").innerHTML = tags
      .map(
        (t) => `<button class="tag-chip ${state.tag === t.name ? "active" : ""}" data-tag="${esc(t.name)}">#${esc(t.name)} · ${t.count}</button>`
      )
      .join("");
  }

  function renderActiveFilters() {
    const pills = [];
    if (state.category !== "all") pills.push(`<span class="filter-pill">List: ${esc(state.category)} <button data-clear="category">×</button></span>`);
    if (state.priority) pills.push(`<span class="filter-pill">Priority: ${esc(state.priority)} <button data-clear="priority">×</button></span>`);
    if (state.tag) pills.push(`<span class="filter-pill">#${esc(state.tag)} <button data-clear="tag">×</button></span>`);
    if (state.search.trim()) pills.push(`<span class="filter-pill">"${esc(state.search.trim())}" <button data-clear="search">×</button></span>`);
    const wrap = $("#active-filters");
    wrap.classList.toggle("hidden", pills.length === 0);
    wrap.innerHTML = pills.length ? `<span>Filtered by:</span> ${pills.join("")}` : "";
  }

  function taskRowHTML(t) {
    const subDone = t.subtasks.filter((s) => s.completed).length;
    const dueCls = t.is_overdue ? "meta-overdue" : t.is_due_today ? "meta-today" : "";
    return `
      <div class="task-row ${t.completed ? "completed" : ""} ${state.selectedId === t.id ? "selected" : ""}"
           data-task-id="${t.id}" draggable="true">
        <span class="drag-handle" title="Drag to reorder">${SVG.grip}</span>
        <button type="button" class="check-circle prio-${t.priority} ${t.completed ? "checked" : ""}"
                data-toggle="${t.id}" aria-label="Toggle task">
          ${t.completed ? SVG.check : ""}
        </button>
        <div class="task-main">
          <div class="task-title">${esc(t.title)}</div>
          <div class="task-subline">
            <span class="meta-item"><span class="cat-dot" style="background:${esc(catColor(t.category))}"></span>${esc(t.category)}</span>
            ${t.due_date ? `<span class="meta-item ${dueCls}">${SVG.cal}${t.is_overdue ? "Overdue · " : ""}${esc(fmtDue(t.due_date))}</span>` : ""}
            ${t.recurrence !== "none" ? `<span class="meta-item">${SVG.repeat}${esc(t.recurrence)}</span>` : ""}
            ${t.subtasks.length ? `<span class="meta-item">${subDone}/${t.subtasks.length} steps</span>` : ""}
            ${t.tags.map((tag) => `<span class="meta-tag">#${esc(tag)}</span>`).join("")}
          </div>
        </div>
        <div class="row-actions">
          <button type="button" class="icon-btn danger-hover" data-delete="${t.id}" title="Delete">${SVG.trash}</button>
        </div>
      </div>`;
  }

  function renderContent() {
    const area = $("#content-area");

    if (state.view === "board") {
      renderBoard(area);
      return;
    }

    if (!state.tasks.length) {
      const hasAny = (state.stats?.total || 0) > 0;
      area.innerHTML = `
        <div class="empty-state">
          <h3>${hasAny ? "Nothing here right now" : "A calm, blank page"}</h3>
          <p>${hasAny ? "Try clearing your active filters or switching views." : "Type a task above in plain English, or load a realistic sample day to explore."}</p>
          ${hasAny ? "" : `<button id="btn-seed-demo" class="btn btn-primary btn-sm" type="button">Load sample day</button>`}
        </div>`;
      return;
    }

    if (state.view === "upcoming") {
      renderUpcoming(area);
      return;
    }

    area.innerHTML = `<div class="task-list" id="task-list">${state.tasks.map(taskRowHTML).join("")}</div>`;
    wireListDragDrop();
  }

  function renderUpcoming(area) {
    const now = new Date();
    const todayStr = now.toISOString().slice(0, 10);
    const tmr = new Date(now);
    tmr.setDate(now.getDate() + 1);
    const tmrStr = tmr.toISOString().slice(0, 10);
    const weekEnd = new Date(now);
    weekEnd.setDate(now.getDate() + 7);
    const weekStr = weekEnd.toISOString().slice(0, 10);

    const groups = [
      { key: "overdue", label: "Overdue", cls: "overdue", items: [] },
      { key: "today", label: "Today", cls: "", items: [] },
      { key: "tomorrow", label: "Tomorrow", cls: "", items: [] },
      { key: "week", label: "This Week", cls: "", items: [] },
      { key: "later", label: "Later", cls: "", items: [] },
    ];

    for (const t of state.tasks) {
      const d = (t.due_date || "").slice(0, 10);
      if (t.is_overdue) groups[0].items.push(t);
      else if (d === todayStr) groups[1].items.push(t);
      else if (d === tmrStr) groups[2].items.push(t);
      else if (d <= weekStr) groups[3].items.push(t);
      else groups[4].items.push(t);
    }

    area.innerHTML = groups
      .filter((g) => g.items.length > 0)
      .map(
        (g) => `
        <div>
          <div class="section-heading ${g.cls}">${g.label} <span class="count">${g.items.length}</span></div>
          <div class="task-list">${g.items.map(taskRowHTML).join("")}</div>
        </div>`
      )
      .join("");
  }

  function renderBoard(area) {
    const cols = [
      { status: "todo", label: "To Do" },
      { status: "in_progress", label: "In Progress" },
      { status: "done", label: "Done" },
    ];

    area.innerHTML = `
      <div class="kanban-board">
        ${cols
          .map((c) => {
            const items = state.tasks.filter((t) => t.status === c.status);
            return `
            <div class="kanban-col" data-col-status="${c.status}">
              <div class="kanban-head">
                <span>${c.label}</span>
                <span class="nav-count">${items.length}</span>
              </div>
              ${items
                .map(
                  (t) => `
                <div class="kanban-card ${t.status === "done" ? "done" : ""} ${state.selectedId === t.id ? "selected" : ""}"
                     data-task-id="${t.id}" draggable="true">
                  <div class="kanban-card-top">
                    <button type="button" class="check-circle prio-${t.priority} ${t.completed ? "checked" : ""}" data-toggle="${t.id}">
                      ${t.completed ? SVG.check : ""}
                    </button>
                    <span class="kanban-card-title">${esc(t.title)}</span>
                  </div>
                  <div class="task-subline">
                    <span class="meta-item"><span class="cat-dot" style="background:${esc(catColor(t.category))}"></span>${esc(t.category)}</span>
                    ${t.due_date ? `<span class="meta-item ${t.is_overdue ? "meta-overdue" : ""}">${esc(fmtDue(t.due_date))}</span>` : ""}
                  </div>
                </div>`
                )
                .join("")}
            </div>`;
          })
          .join("")}
      </div>`;

    wireBoardDragDrop();
  }

  // ── Drag & Drop ─────────────────────────────────────────────────────────

  function wireListDragDrop() {
    const list = $("#task-list");
    if (!list) return;
    list.addEventListener("dragstart", (e) => {
      const row = e.target.closest("[data-task-id]");
      if (!row) return;
      state.draggedId = Number(row.dataset.taskId);
      row.classList.add("dragging");
    });
    list.addEventListener("dragend", () => {
      $$(".task-row").forEach((r) => r.classList.remove("dragging", "drag-over"));
    });
    list.addEventListener("dragover", (e) => {
      e.preventDefault();
      const row = e.target.closest(".task-row");
      $$(".task-row").forEach((r) => r.classList.remove("drag-over"));
      if (row && Number(row.dataset.taskId) !== state.draggedId) row.classList.add("drag-over");
    });
    list.addEventListener("drop", async (e) => {
      e.preventDefault();
      const targetRow = e.target.closest(".task-row");
      if (!targetRow || state.draggedId === null) return;
      const targetId = Number(targetRow.dataset.taskId);
      if (targetId === state.draggedId) return;

      const order = state.tasks.map((t) => t.id);
      const fromIdx = order.indexOf(state.draggedId);
      const toIdx = order.indexOf(targetId);
      if (fromIdx === -1 || toIdx === -1) return;
      order.splice(fromIdx, 1);
      order.splice(toIdx, 0, state.draggedId);

      const items = order.map((id, idx) => ({ id, position: (idx + 1) * 100 }));
      await api("/api/tasks/reorder", { method: "POST", body: JSON.stringify({ items }) });
      state.sort = "manual";
      $("#sort-select").value = "manual";
      refreshAll();
    });
  }

  function wireBoardDragDrop() {
    $$(".kanban-card").forEach((card) => {
      card.addEventListener("dragstart", () => {
        state.draggedId = Number(card.dataset.taskId);
      });
    });
    $$(".kanban-col").forEach((col) => {
      col.addEventListener("dragover", (e) => {
        e.preventDefault();
        col.classList.add("col-over");
      });
      col.addEventListener("dragleave", () => col.classList.remove("col-over"));
      col.addEventListener("drop", async (e) => {
        e.preventDefault();
        col.classList.remove("col-over");
        if (state.draggedId === null) return;
        const newStatus = col.dataset.colStatus;
        await api("/api/tasks/reorder", {
          method: "POST",
          body: JSON.stringify({
            items: [{ id: state.draggedId, position: 0, status: newStatus }],
          }),
        });
        state.draggedId = null;
        refreshAll();
      });
    });
  }

  // ── Slide-Over Inspector ────────────────────────────────────────────────

  function openInspector(task) {
    state.selectedId = task.id;
    $("#inspector").classList.remove("hidden");
    $("#app-shell").classList.add("with-inspector");
    populateInspector(task);
    renderContent();
  }

  function closeInspector() {
    state.selectedId = null;
    $("#inspector").classList.add("hidden");
    $("#app-shell").classList.remove("with-inspector");
    renderContent();
  }

  function populateInspector(t) {
    const chk = $("#insp-toggle");
    chk.className = `check-circle prio-${t.priority} ${t.completed ? "checked" : ""}`;
    chk.innerHTML = t.completed ? SVG.check : "";
    $("#insp-status").value = t.status;
    $("#insp-title").value = t.title;
    $("#insp-desc").value = t.description || "";
    $("#insp-due").value = t.due_date ? t.due_date.slice(0, 16) : "";
    $("#insp-reminder").value = t.reminder_at ? t.reminder_at.slice(0, 16) : "";
    $("#insp-priority").value = t.priority;
    $("#insp-category").value = t.category;
    $("#insp-recurrence").value = t.recurrence;
    $("#insp-tags").value = t.tags.join(", ");

    $("#insp-subtasks").innerHTML = t.subtasks
      .map(
        (st) => `
      <div class="sub-item ${st.completed ? "done" : ""}">
        <label class="sub-left">
          <input type="checkbox" data-toggle-sub="${st.id}" ${st.completed ? "checked" : ""} />
          <span>${esc(st.title)}</span>
        </label>
        <button type="button" class="icon-btn" data-del-sub="${st.id}">${SVG.x}</button>
      </div>`
      )
      .join("");
  }

  async function saveInspectorPatch(patch) {
    if (!state.selectedId) return;
    await api(`/api/tasks/${state.selectedId}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    });
    await refreshAll();
  }

  // ── Smart Capture Preview ───────────────────────────────────────────────

  let parseTimer;
  $("#quick-input").addEventListener("input", (e) => {
    const val = e.target.value;
    clearTimeout(parseTimer);
    if (!val.trim()) {
      $("#parse-preview").innerHTML = `<span class="hint-text">Tip: try <code>today</code>, <code>tomorrow 4pm</code>, <code>!high</code>, <code>#tag</code>, <code>@Work</code>, <code>every week</code></span>`;
      return;
    }
    parseTimer = setTimeout(async () => {
      const parsed = await api(`/api/parse?q=${encodeURIComponent(val)}`);
      if (!parsed.tokens.length) {
        $("#parse-preview").innerHTML = `<span class="hint-text">Task: ${esc(parsed.title)}</span>`;
        return;
      }
      $("#parse-preview").innerHTML = parsed.tokens
        .map((tk) => `<span class="parsed-pill ${tk.kind === "date" || tk.kind === "time" ? "date" : tk.kind === "tag" ? "tag" : ""}">${esc(tk.label)}</span>`)
        .join("");
    }, 120);
  });

  $$("[data-insert]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = $("#quick-input");
      const token = btn.dataset.insert;
      if (!input.value.includes(token)) {
        input.value = (input.value.trim() + " " + token).trim() + " ";
      }
      input.focus();
      input.dispatchEvent(new Event("input"));
    });
  });

  $("#quick-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = $("#quick-input").value.trim();
    if (!text) return;
    await api("/api/tasks/quick", {
      method: "POST",
      body: JSON.stringify({
        text,
        default_category: state.category !== "all" ? state.category : "General",
        default_due_today: state.view === "today",
      }),
    });
    $("#quick-input").value = "";
    $("#quick-input").dispatchEvent(new Event("input"));
    showToast("Task added");
    refreshAll();
  });

  // ── Content Actions ─────────────────────────────────────────────────────

  $("#content-area").addEventListener("click", async (e) => {
    const seedBtn = e.target.closest("#btn-seed-demo");
    if (seedBtn) {
      await api("/api/demo-seed", { method: "POST" });
      showToast("Sample day loaded");
      refreshAll();
      return;
    }

    const toggle = e.target.closest("[data-toggle]");
    if (toggle) {
      e.stopPropagation();
      const id = Number(toggle.dataset.toggle);
      const res = await api(`/api/tasks/${id}/toggle`, { method: "POST" });
      await refreshAll();
      if (res.next_occurrence) {
        showToast("Completed — next occurrence scheduled");
      } else if (res.task.completed) {
        showToast("Task completed", async () => {
          await api(`/api/tasks/${id}/toggle`, { method: "POST" });
          refreshAll();
        });
      }
      return;
    }

    const del = e.target.closest("[data-delete]");
    if (del) {
      e.stopPropagation();
      const id = Number(del.dataset.delete);
      await api(`/api/tasks/${id}`, { method: "DELETE" });
      if (state.selectedId === id) closeInspector();
      await refreshAll();
      showToast("Task deleted", async () => {
        await api(`/api/tasks/${id}/restore`, { method: "POST" });
        refreshAll();
      });
      return;
    }

    const card = e.target.closest("[data-task-id]");
    if (card) {
      const task = state.tasks.find((t) => t.id === Number(card.dataset.taskId));
      if (task) openInspector(task);
    }
  });

  // Inspector Listeners
  $("#insp-close").addEventListener("click", closeInspector);
  $("#insp-toggle").addEventListener("click", async () => {
    if (!state.selectedId) return;
    await api(`/api/tasks/${state.selectedId}/toggle`, { method: "POST" });
    refreshAll();
  });
  $("#insp-delete").addEventListener("click", async () => {
    if (!state.selectedId) return;
    const id = state.selectedId;
    await api(`/api/tasks/${id}`, { method: "DELETE" });
    closeInspector();
    await refreshAll();
    showToast("Task deleted", async () => {
      await api(`/api/tasks/${id}/restore`, { method: "POST" });
      refreshAll();
    });
  });

  $("#insp-title").addEventListener("change", (e) => {
    if (e.target.value.trim()) saveInspectorPatch({ title: e.target.value.trim() });
  });
  $("#insp-desc").addEventListener("change", (e) => saveInspectorPatch({ description: e.target.value }));
  $("#insp-status").addEventListener("change", (e) => saveInspectorPatch({ status: e.target.value }));
  $("#insp-due").addEventListener("change", (e) => saveInspectorPatch({ due_date: e.target.value || null }));
  $("#insp-reminder").addEventListener("change", (e) => saveInspectorPatch({ reminder_at: e.target.value || null }));
  $("#insp-priority").addEventListener("change", (e) => saveInspectorPatch({ priority: e.target.value }));
  $("#insp-category").addEventListener("change", (e) => saveInspectorPatch({ category: e.target.value }));
  $("#insp-recurrence").addEventListener("change", (e) => saveInspectorPatch({ recurrence: e.target.value }));
  $("#insp-tags").addEventListener("change", (e) => saveInspectorPatch({ tags: e.target.value }));

  $$("[data-due-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.dataset.duePreset;
      if (mode === "clear") return saveInspectorPatch({ due_date: null });
      const d = new Date();
      if (mode === "tomorrow") d.setDate(d.getDate() + 1);
      if (mode === "nextweek") d.setDate(d.getDate() + 7);
      d.setHours(17, 0, 0, 0);
      const localISO = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
      saveInspectorPatch({ due_date: localISO });
    });
  });

  $("#insp-sub-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.selectedId) return;
    const title = $("#insp-sub-input").value.trim();
    if (!title) return;
    await api(`/api/tasks/${state.selectedId}/subtasks`, { method: "POST", body: JSON.stringify({ title }) });
    $("#insp-sub-input").value = "";
    refreshAll();
  });

  $("#insp-subtasks").addEventListener("click", async (e) => {
    const tog = e.target.closest("[data-toggle-sub]");
    if (tog) {
      await api(`/api/subtasks/${tog.dataset.toggleSub}/toggle`, { method: "POST" });
      refreshAll();
      return;
    }
    const del = e.target.closest("[data-del-sub]");
    if (del) {
      await api(`/api/subtasks/${del.dataset.delSub}`, { method: "DELETE" });
      refreshAll();
    }
  });

  // ── Sidebar, Filters & Categories ───────────────────────────────────────

  $$(".nav-item[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => {
      $$(".nav-item[data-view]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.view = btn.dataset.view;
      state.category = "all";
      $("#sidebar").classList.remove("open");
      refreshAll();
    });
  });

  $("#category-list").addEventListener("click", async (e) => {
    const del = e.target.closest("[data-del-cat]");
    if (del) {
      e.stopPropagation();
      await api(`/api/categories/${del.dataset.delCat}`, { method: "DELETE" });
      if (state.category !== "all") state.category = "all";
      showToast("List removed");
      refreshAll();
      return;
    }
    const item = e.target.closest(".cat-item");
    if (!item) return;
    const clicked = item.dataset.cat;
    state.category = state.category.toLowerCase() === clicked.toLowerCase() ? "all" : clicked;
    if (state.category !== "all" && state.view === "today") {
      state.view = "all";
      $$(".nav-item[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === "all"));
    }
    $("#sidebar").classList.remove("open");
    refreshAll();
  });

  $("#btn-toggle-cat-pop").addEventListener("click", () => {
    $("#cat-popover").classList.toggle("hidden");
    if (!$("#cat-popover").classList.contains("hidden")) $("#new-cat-name").focus();
  });
  $("#btn-cancel-cat").addEventListener("click", () => $("#cat-popover").classList.add("hidden"));
  $("#swatch-row").addEventListener("click", (e) => {
    const sw = e.target.closest(".swatch");
    if (!sw) return;
    $$(".swatch").forEach((s) => s.classList.remove("active"));
    sw.classList.add("active");
    state.newCatColor = sw.dataset.color;
  });
  $("#cat-popover").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/categories", {
        method: "POST",
        body: JSON.stringify({ name: $("#new-cat-name").value.trim(), color: state.newCatColor }),
      });
      $("#new-cat-name").value = "";
      $("#cat-popover").classList.add("hidden");
      showToast("List created");
      refreshAll();
    } catch (err) {
      showToast(err.message);
    }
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
    const k = btn.dataset.clear;
    if (k === "category") state.category = "all";
    if (k === "priority") { state.priority = ""; $("#filter-priority").value = ""; }
    if (k === "tag") state.tag = "";
    if (k === "search") { state.search = ""; $("#search-input").value = ""; }
    refreshAll();
  });

  let searchTimer;
  $("#search-input").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { state.search = e.target.value; refreshAll(); }, 150);
  });
  $("#filter-priority").addEventListener("change", (e) => { state.priority = e.target.value; refreshAll(); });
  $("#sort-select").addEventListener("change", (e) => { state.sort = e.target.value; refreshAll(); });
  $("#btn-clear-completed").addEventListener("click", async () => {
    const res = await api("/api/tasks/clear-completed", { method: "POST" });
    showToast(`Cleared ${res.deleted} completed task(s)`);
    refreshAll();
  });

  // ── Export / Import & Theme ─────────────────────────────────────────────

  $("#btn-export").addEventListener("click", async () => {
    const data = await api("/api/export");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `paperline-backup-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    showToast("Backup exported");
  });

  $("#input-import").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const json = JSON.parse(await file.text());
      const res = await api("/api/import", { method: "POST", body: JSON.stringify(json) });
      showToast(`Imported ${res.imported.tasks} task(s)`);
      refreshAll();
    } catch (err) {
      showToast(`Import failed: ${err.message}`);
    } finally {
      e.target.value = "";
    }
  });

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("paperline_theme", theme);
    $("#btn-theme").innerHTML = theme === "dark" ? SVG.sun : SVG.moon;
  }
  applyTheme(localStorage.getItem("paperline_theme") || "light");
  $("#btn-theme").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    applyTheme(cur === "dark" ? "light" : "dark");
  });

  $("#btn-mobile-menu").addEventListener("click", () => $("#sidebar").classList.toggle("open"));

  // ── Command Palette ─────────────────────────────────────────────────────

  function openCmdPalette() {
    $("#cmd-modal").classList.remove("hidden");
    $("#cmd-input").value = "";
    renderCmdResults("");
    $("#cmd-input").focus();
  }
  function closeCmdPalette() { $("#cmd-modal").classList.add("hidden"); }

  function renderCmdResults(q) {
    const query = q.trim().toLowerCase();
    const commands = [
      { label: "Go to Today", kind: "View", run: () => $(`.nav-item[data-view="today"]`).click() },
      { label: "Go to Inbox", kind: "View", run: () => $(`.nav-item[data-view="inbox"]`).click() },
      { label: "Go to Upcoming", kind: "View", run: () => $(`.nav-item[data-view="upcoming"]`).click() },
      { label: "Go to Board (Kanban)", kind: "View", run: () => $(`.nav-item[data-view="board"]`).click() },
      { label: "Go to Logbook", kind: "View", run: () => $(`.nav-item[data-view="logbook"]`).click() },
      { label: "Switch Light / Espresso Theme", kind: "Theme", run: () => $("#btn-theme").click() },
    ];
    const taskHits = state.tasks
      .filter((t) => !query || t.title.toLowerCase().includes(query))
      .slice(0, 6)
      .map((t) => ({ label: t.title, kind: t.category, run: () => openInspector(t) }));

    const matches = [
      ...commands.filter((c) => !query || c.label.toLowerCase().includes(query)),
      ...taskHits,
    ];
    const box = $("#cmd-results");
    box.innerHTML = matches
      .map((m, idx) => `<button type="button" class="cmd-item" data-cmd-idx="${idx}"><span>${esc(m.label)}</span><span class="kind">${esc(m.kind)}</span></button>`)
      .join("");
    box._handlers = matches;
  }

  $("#btn-cmd-palette").addEventListener("click", openCmdPalette);
  $("#cmd-backdrop").addEventListener("click", closeCmdPalette);
  $("#cmd-input").addEventListener("input", (e) => renderCmdResults(e.target.value));
  $("#cmd-results").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-cmd-idx]");
    if (!btn) return;
    const item = $("#cmd-results")._handlers?.[Number(btn.dataset.cmdIdx)];
    closeCmdPalette();
    if (item) item.run();
  });

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openCmdPalette();
      return;
    }
    if (e.key === "Escape") {
      closeCmdPalette();
      closeInspector();
    }
  });

  // ── Reminders ───────────────────────────────────────────────────────────

  async function checkReminders() {
    try {
      const { reminders } = await api("/api/reminders/due");
      const wrap = $("#reminder-banners");
      wrap.innerHTML = reminders
        .map(
          (r) => `
        <div class="reminder-banner">
          <div><strong>Reminder: ${esc(r.title)}</strong></div>
          <div class="flex-row">
            <button class="btn btn-primary btn-xs" data-rem-done="${r.id}">Complete</button>
            <button class="btn btn-ghost btn-xs" data-rem-snooze="${r.id}">Snooze 10m</button>
            <button class="btn btn-ghost btn-xs" data-rem-dismiss="${r.id}">Dismiss</button>
          </div>
        </div>`
        )
        .join("");
    } catch { /* ignore */ }
  }

  $("#reminder-banners").addEventListener("click", async (e) => {
    const done = e.target.closest("[data-rem-done]");
    if (done) { await api(`/api/tasks/${done.dataset.remDone}/toggle`, { method: "POST" }); refreshAll(); checkReminders(); return; }
    const snz = e.target.closest("[data-rem-snooze]");
    if (snz) { await api(`/api/tasks/${snz.dataset.remSnooze}/reminder/snooze`, { method: "POST", body: '{"minutes":10}' }); checkReminders(); return; }
    const dis = e.target.closest("[data-rem-dismiss]");
    if (dis) { await api(`/api/tasks/${dis.dataset.remDismiss}/reminder/dismiss`, { method: "POST" }); checkReminders(); }
  });

  // Boot
  refreshAll();
  checkReminders();
  setInterval(checkReminders, 15000);
})();
