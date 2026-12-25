(() => {
  const appEl = document.getElementById("app");
  const API_TOKEN = appEl.dataset.token || "";

  const state = {
    home: { favorites: [], recent: [], featured: [] },
    searchResults: [],
    searchQuery: "",
    sessions: [],
    config: {},
    preflight: null,
  };

  const $ = (id) => document.getElementById(id);

  function showToast(msg) {
    const toast = $("toast");
    toast.textContent = msg;
    toast.classList.remove("hidden");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => toast.classList.add("hidden"), 3200);
  }

  async function apiGet(path) {
    const res = await fetch(path);
    return res.json();
  }

  async function apiPost(path, body = {}) {
    const res = await fetch(path, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-OrbsHacker-Token": API_TOKEN,
      },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok || data.ok === false) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  function formatDuration(sec) {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  function thumbUrl(game) {
    const id = encodeURIComponent(game.id || "");
    const name = encodeURIComponent(game.name || "Game");
    return `/api/thumb/${id}?name=${name}`;
  }

  function activeSessionForGame(gameId) {
    return state.sessions.find((s) => s.game_id === gameId);
  }

  function renderCard(game) {
    const session = activeSessionForGame(game.id);
    const running = Boolean(session);
    const exeText = game.effective_exe || "No Windows .exe detected";
    const extraCount = (game.all_exes || []).length > 1 ? ` (+${game.all_exes.length - 1})` : "";

    const card = document.createElement("article");
    card.className = `quest-card${running ? " is-running" : ""}`;
    card.innerHTML = `
      <div class="card-cover">
        <img src="${thumbUrl(game)}" alt="" loading="lazy" />
        <button class="card-fav-btn ${game.is_favorite ? "active" : ""}" title="Toggle Favorite">
          ${game.is_favorite ? "★" : "☆"}
        </button>
        ${running ? `<span class="card-running-badge">RUNNING · ${formatDuration(session.remaining_seconds)}</span>` : ""}
      </div>
      <div class="card-body">
        <h3 class="card-title" title="${escapeHtml(game.name)}">${escapeHtml(game.name)}</h3>
        <div class="card-exe" title="${escapeHtml(exeText)}">${escapeHtml(exeText)}${extraCount}</div>
        ${running ? `
          <div class="card-progress">
            <div class="card-progress-fill" style="width:${session.progress_pct}%"></div>
          </div>` : ""}
        <div class="card-actions">
          <button class="btn ${running ? "btn-danger" : "btn-primary"} btn-sm btn-run">
            ${running ? "Stop" : "Run"}
          </button>
          <button class="btn btn-ghost btn-sm btn-override" title="Override .exe or Dry-Run">⚙</button>
        </div>
      </div>
    `;

    card.querySelector(".card-fav-btn").addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        await apiPost("/api/favorite", { game_id: game.id });
        await refreshHomeAndSearch();
      } catch (err) {
        showToast(err.message);
      }
    });

    card.querySelector(".btn-run").addEventListener("click", async () => {
      try {
        if (running) {
          await apiPost("/api/stop", { session_id: session.session_id });
          showToast(`Stopped ${game.name}`);
        } else {
          const res = await apiPost("/api/run", { game_id: game.id });
          showToast(`Running ${game.name} (PID ${res.session.pid})`);
        }
        await refreshSessions();
        await refreshHomeAndSearch();
      } catch (err) {
        showToast(err.message);
      }
    });

    card.querySelector(".btn-override").addEventListener("click", () => {
      openOverrideForGame(game);
    });

    return card;
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderGrid(containerId, games) {
    const el = $(containerId);
    el.innerHTML = "";
    games.forEach((g) => el.appendChild(renderCard(g)));
  }

  function renderHome() {
    const { favorites, recent, featured } = state.home;
    $("favoritesSection").classList.toggle("hidden", favorites.length === 0);
    $("recentSection").classList.toggle("hidden", recent.length === 0);
    renderGrid("favoritesGrid", favorites);
    renderGrid("recentGrid", recent);
    renderGrid("featuredGrid", featured);
  }

  function renderSearch() {
    const searching = state.searchQuery.trim().length > 0;
    $("searchSection").classList.toggle("hidden", !searching);
    $("homeSections").classList.toggle("hidden", searching);
    if (searching) {
      $("searchCount").textContent = `${state.searchResults.length} match(es)`;
      renderGrid("searchGrid", state.searchResults);
    }
  }

  function renderSessionsBar() {
    const bar = $("activeSessionBar");
    const list = $("activeSessionsList");
    const sessions = state.sessions;
    bar.classList.toggle("hidden", sessions.length === 0);
    $("activeCountLabel").textContent = `${sessions.length} Active Quest${sessions.length === 1 ? "" : "s"}`;
    list.innerHTML = "";

    sessions.forEach((s) => {
      const chip = document.createElement("div");
      chip.className = "session-chip";
      chip.innerHTML = `
        <span class="session-chip-name">${escapeHtml(s.game_name)}</span>
        <span class="session-chip-meta">PID ${s.pid} · ${formatDuration(s.elapsed_seconds)} / ${formatDuration(s.duration_seconds)}</span>
        <button class="btn btn-danger btn-xs">Stop</button>
      `;
      chip.querySelector("button").addEventListener("click", async () => {
        try {
          await apiPost("/api/stop", { session_id: s.session_id });
          await refreshSessions();
          renderHome();
          renderSearch();
        } catch (err) {
          showToast(err.message);
        }
      });
      list.appendChild(chip);
    });
  }

  function renderPreflight(pf) {
    state.preflight = pf;
    const pill = $("preflightPill");
    pill.classList.remove("ok", "warn");
    pill.classList.add(pf.discord_running ? "ok" : "warn");
    $("preflightText").textContent = pf.discord_running ? "Discord Running" : "Discord Not Detected";

    const list = $("preflightChecksList");
    list.innerHTML = "";
    (pf.checks || []).forEach((c) => {
      const item = document.createElement("div");
      item.className = `check-item ${c.status}`;
      item.innerHTML = `<strong>${escapeHtml(c.label)}</strong><div class="muted">${escapeHtml(c.detail)}</div>`;
      list.appendChild(item);
    });
  }

  function openOverrideForGame(game) {
    $("advancedDrawer").classList.remove("hidden");
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "override"));
    document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("active", p.id === "tab-override"));

    $("overrideGameId").value = game.id;
    $("overrideGameLabel").value = `${game.name} (${game.id})`;
    const select = $("overrideExeSelect");
    select.innerHTML = `<option value="">-- Select detected executable --</option>`;
    (game.all_exes || []).forEach((ex) => {
      const opt = document.createElement("option");
      opt.value = ex;
      opt.textContent = ex;
      if (ex === game.effective_exe) opt.selected = true;
      select.appendChild(opt);
    });
    $("overrideExeInput").value = game.override_exe || game.effective_exe || "";
    $("overrideDiagnosticOut").classList.add("hidden");
  }

  async function refreshSessions() {
    const data = await apiGet("/api/sessions");
    state.sessions = data.sessions || [];
    renderSessionsBar();
  }

  async function refreshHomeAndSearch() {
    state.home = await apiGet("/api/home");
    if (state.searchQuery.trim()) {
      const res = await apiGet(`/api/search?q=${encodeURIComponent(state.searchQuery.trim())}`);
      state.searchResults = res.results || [];
    }
    renderHome();
    renderSearch();
  }

  function applyConfigToUi(cfg) {
    state.config = cfg || {};
    $("tosBanner").classList.toggle("hidden", Boolean(cfg.tos_acknowledged));
    $("cfgTimerMinutes").value = cfg.timer_minutes || 15;
    $("cfgAutoCleanup").checked = cfg.auto_cleanup !== false;
    $("cfgSgdbKey").value = cfg.steamgriddb_api_key || "";
    $("cfgIgdbId").value = cfg.igdb_client_id || "";
    $("cfgIgdbSecret").value = cfg.igdb_client_secret || "";
  }

  async function init() {
    try {
      const boot = await apiGet("/api/bootstrap");
      $("dbBadge").textContent = boot.db_loaded
        ? `${boot.db_source} · ${boot.db_count.toLocaleString()} games`
        : "Database offline";
      $("aboutVersion").textContent = `v${boot.version}`;
      applyConfigToUi(boot.config);
      renderPreflight(boot.preflight);
      state.sessions = boot.sessions || [];
      renderSessionsBar();
      $("orphanReportOut").textContent = `Orphan Reaper: reaped=${(boot.orphan_report?.reaped || []).length}, errors=${(boot.orphan_report?.errors || []).length}`;
      $("thumbCacheInfo").textContent = `Cache: ${boot.thumb_cache?.cached_entries || 0} entries (${Math.round((boot.thumb_cache?.total_bytes || 0) / 1024)} KB)`;

      await refreshHomeAndSearch();
    } catch (err) {
      showToast(`Init failed: ${err.message}`);
    }

    // Live 1s timer tick for active sessions
    setInterval(async () => {
      if (state.sessions.length > 0) {
        await refreshSessions();
        renderHome();
        renderSearch();
      }
    }, 1000);
  }

  // Event wiring
  let searchTimer = null;
  $("searchInput").addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    $("clearSearchBtn").classList.toggle("hidden", !state.searchQuery);
    clearTimeout(searchTimer);
    searchTimer = setTimeout(async () => {
      if (state.searchQuery.trim()) {
        const res = await apiGet(`/api/search?q=${encodeURIComponent(state.searchQuery.trim())}`);
        state.searchResults = res.results || [];
      }
      renderSearch();
    }, 120);
  });

  $("clearSearchBtn").addEventListener("click", () => {
    $("searchInput").value = "";
    state.searchQuery = "";
    $("clearSearchBtn").classList.add("hidden");
    renderSearch();
  });

  $("ackTosBtn").addEventListener("click", async () => {
    await apiPost("/api/config", { tos_acknowledged: true });
    $("tosBanner").classList.add("hidden");
  });

  $("stopAllBtn").addEventListener("click", async () => {
    await apiPost("/api/stop-all", {});
    showToast("All active quests stopped");
    await refreshSessions();
    renderHome();
    renderSearch();
  });

  $("toggleAdvancedBtn").addEventListener("click", () => {
    $("advancedDrawer").classList.toggle("hidden");
  });
  $("closeDrawerBtn").addEventListener("click", () => {
    $("advancedDrawer").classList.add("hidden");
  });
  $("preflightPill").addEventListener("click", () => {
    $("advancedDrawer").classList.remove("hidden");
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "diagnostics"));
    document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("active", p.id === "tab-diagnostics"));
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("active", p.id === `tab-${btn.dataset.tab}`));
    });
  });

  $("overrideExeSelect").addEventListener("change", (e) => {
    if (e.target.value) $("overrideExeInput").value = e.target.value;
  });

  $("saveOverrideBtn").addEventListener("click", async () => {
    const gid = $("overrideGameId").value;
    if (!gid) return showToast("Select a game first");
    await apiPost("/api/override", { game_id: gid, exe_path: $("overrideExeInput").value });
    showToast("Override saved");
    await refreshHomeAndSearch();
  });

  $("dryRunOverrideBtn").addEventListener("click", async () => {
    const gid = $("overrideGameId").value;
    if (!gid) return showToast("Select a game first");
    try {
      const res = await apiPost("/api/run", {
        game_id: gid,
        override_exe: $("overrideExeInput").value || null,
        dry_run: true,
      });
      const out = $("overrideDiagnosticOut");
      out.textContent = JSON.stringify(res.session, null, 2);
      out.classList.remove("hidden");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("runOverrideBtn").addEventListener("click", async () => {
    const gid = $("overrideGameId").value;
    if (!gid) return showToast("Select a game first");
    try {
      const res = await apiPost("/api/run", {
        game_id: gid,
        override_exe: $("overrideExeInput").value || null,
      });
      showToast(`Running override (PID ${res.session.pid})`);
      await refreshSessions();
      await refreshHomeAndSearch();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("dryRunManualBtn").addEventListener("click", async () => {
    try {
      const res = await apiPost("/api/run-manual", {
        exe_name: $("manualExeInput").value,
        label: $("manualLabelInput").value || null,
        dry_run: true,
      });
      const out = $("manualDiagnosticOut");
      out.textContent = JSON.stringify(res.session, null, 2);
      out.classList.remove("hidden");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("runManualBtn").addEventListener("click", async () => {
    try {
      const res = await apiPost("/api/run-manual", {
        exe_name: $("manualExeInput").value,
        label: $("manualLabelInput").value || null,
      });
      showToast(`Running ${res.session.game_name} (PID ${res.session.pid})`);
      await refreshSessions();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("steamSearchBtn").addEventListener("click", async () => {
    const q = $("steamSearchInput").value.trim();
    if (!q) return;
    const data = await apiGet(`/api/steam/search?q=${encodeURIComponent(q)}`);
    const sel = $("steamResultsSelect");
    sel.innerHTML = "";
    (data.results || []).forEach((item) => {
      const opt = document.createElement("option");
      opt.value = item.id;
      opt.textContent = `${item.name} (AppID: ${item.id})`;
      sel.appendChild(opt);
    });
    if ((data.results || []).length === 0) {
      sel.innerHTML = `<option value="">No Steam results found</option>`;
    }
  });

  $("dryRunSteamBtn").addEventListener("click", async () => {
    const appid = $("steamResultsSelect").value;
    if (!appid) return showToast("Select a Steam game first");
    try {
      const res = await apiPost("/api/steam/run", {
        appid: Number(appid),
        override_exe: $("steamOverrideInput").value || null,
        dry_run: true,
      });
      const out = $("steamDiagnosticOut");
      out.textContent = JSON.stringify(res.session, null, 2);
      out.classList.remove("hidden");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("runSteamBtn").addEventListener("click", async () => {
    const appid = $("steamResultsSelect").value;
    if (!appid) return showToast("Select a Steam game first");
    try {
      const res = await apiPost("/api/steam/run", {
        appid: Number(appid),
        override_exe: $("steamOverrideInput").value || null,
      });
      showToast(`Running Steam Quest ${res.session.game_name} (PID ${res.session.pid})`);
      await refreshSessions();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("refreshPreflightBtn").addEventListener("click", async () => {
    const pf = await apiGet("/api/preflight");
    renderPreflight(pf);
    showToast("Preflight refreshed");
  });

  // Modals
  $("openSettingsBtn").addEventListener("click", () => $("settingsModal").classList.remove("hidden"));
  $("openAboutBtn").addEventListener("click", () => $("aboutModal").classList.remove("hidden"));
  document.querySelectorAll(".close-modal").forEach((btn) => {
    btn.addEventListener("click", () => $(btn.dataset.modal).classList.add("hidden"));
  });

  $("saveSettingsBtn").addEventListener("click", async () => {
    try {
      const res = await apiPost("/api/config", {
        timer_minutes: Number($("cfgTimerMinutes").value),
        auto_cleanup: $("cfgAutoCleanup").checked,
        steamgriddb_api_key: $("cfgSgdbKey").value,
        igdb_client_id: $("cfgIgdbId").value,
        igdb_client_secret: $("cfgIgdbSecret").value,
      });
      applyConfigToUi(res.config);
      $("settingsModal").classList.add("hidden");
      showToast("Settings saved to AppData");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("clearThumbCacheBtn").addEventListener("click", async () => {
    const res = await apiPost("/api/thumbs/clear", {});
    $("thumbCacheInfo").textContent = `Cache: 0 entries (0 KB)`;
    showToast(`Cleared ${res.removed} cached file(s)`);
  });

  $("checkUpdatesBtn").addEventListener("click", async () => {
    $("updateStatusText").textContent = "Checking…";
    const res = await apiGet("/api/updates");
    if (!res.ok) {
      $("updateStatusText").textContent = `Check failed: ${res.error}`;
    } else if (res.update_available) {
      $("updateStatusText").textContent = `v${res.latest_version} available (${res.has_checksums ? "SHA-256 verified release" : "no checksums"})`;
    } else {
      $("updateStatusText").textContent = `Up to date (v${res.current_version})`;
    }
  });

  init();
})();
