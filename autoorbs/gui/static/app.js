(() => {
  const appEl = document.getElementById("app");
  const API_TOKEN = appEl.dataset.token || "";

  const state = {
    home: { favorites: [], recent: [], featured: [], regions: [] },
    searchResults: [],
    searchQuery: "",
    sessions: [],
    config: {},
    preflight: null,
    filter: "all",     // "all" | "favorites" | "running" | "detected"
    region: "ALL",     // "ALL" | "GLOBAL" | "<COUNTRY_CODE>"
    viewMode: "rich",  // "rich" | "compact"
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
        "X-AutoOrbs-Token": API_TOKEN,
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

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function thumbUrl(game) {
    const id = encodeURIComponent(game.id || "");
    const name = encodeURIComponent(game.name || "Game");
    return `/api/thumb/${id}?name=${name}`;
  }

  function activeSessionForGame(gameId) {
    return state.sessions.find((s) => s.game_id === gameId);
  }

  function matchesRegion(game) {
    if (state.region === "ALL") return true;
    if (!game.is_live_quest) return true;
    const exc = game.excluded_regions || [];
    const inc = game.regions || [];
    if (state.region === "GLOBAL") {
      return Boolean(game.is_global && exc.length === 0);
    }
    if (game.is_global) {
      return !exc.includes(state.region);
    }
    return inc.includes(state.region);
  }

  function applyFilter(games) {
    let out = games.filter(matchesRegion);
    if (state.filter === "favorites") out = out.filter((g) => g.is_favorite);
    else if (state.filter === "running") out = out.filter((g) => Boolean(activeSessionForGame(g.id)));
    else if (state.filter === "detected") out = out.filter((g) => Boolean(g.effective_exe));
    return out;
  }

  function wireImageFade(imgEl) {
    if (!imgEl) return;
    if (imgEl.complete && imgEl.naturalWidth > 0) {
      imgEl.classList.add("loaded");
      return;
    }
    imgEl.addEventListener("load", () => imgEl.classList.add("loaded"), { once: true });
    imgEl.addEventListener(
      "error",
      () => {
        imgEl.classList.add("loaded");
      },
      { once: true }
    );
  }

  function renderRichCard(game) {
    const session = activeSessionForGame(game.id);
    const running = Boolean(session);
    const exeText = game.effective_exe || "No Windows .exe detected";
    const timerMins = state.config.timer_minutes || 16;
    const expirySuffix = game.expires_label ? ` · ${game.expires_label}` : "";
    const timerLabel = running
      ? `${formatDuration(session.elapsed_seconds)} / ${formatDuration(session.duration_seconds)}`
      : `${timerMins}m${expirySuffix}`;

    const badgeText = running ? "RUNNING" : game.is_favorite ? "FAVORITE" : game.is_live_quest ? "ACTIVE QUEST" : "FEATURED";
    const badgeClass = running ? "running" : game.is_favorite ? "favorite" : "featured";
    const eyebrow = running
      ? "ACTIVE ORB"
      : game.is_live_quest
      ? (game.region_label ? `LIVE QUEST · ${game.region_label}` : "LIVE DISCORD QUEST")
      : "DETECTABLE QUEST";
    const desc = game.quest_name && game.quest_name !== game.name
      ? `Quest: ${game.quest_name}`
      : game.aliases && game.aliases.length
      ? `Aliases: ${game.aliases.slice(0, 3).join(", ")}`
      : `Process target: ${exeText}`;

    const card = document.createElement("article");
    card.className = `quest-card${running ? " is-running" : ""}`;
    card.innerHTML = `
      <div class="card-hero skeleton-bg">
        <img class="lazy-img" src="${thumbUrl(game)}" alt="${escapeHtml(game.name)}" loading="lazy" />
        <div class="card-hero-scrim"></div>
        <span class="card-top-badge ${badgeClass}">
          ${running ? '<span class="badge-dot"></span>' : ""}
          ${badgeText}
        </span>
        <div class="card-top-actions">
          <button class="card-icon-btn ${game.is_favorite ? "fav-active" : ""}" title="Toggle Favorite">
            ${game.is_favorite ? "★" : "☆"}
          </button>
          <button class="card-icon-btn btn-overflow" title="Path Override / Dry-Run">•••</button>
        </div>
      </div>
      <div class="card-content">
        <div class="card-meta-row">
          <span class="meta-exe" title="${escapeHtml(exeText)}">
            <span class="detected-dot ${game.effective_exe ? "" : "missing"}"></span>
            <span class="meta-exe-text">${escapeHtml(exeText)}</span>
          </span>
          <span class="meta-timer">${timerLabel}</span>
        </div>
        <div class="card-middle-row">
          <div class="card-mini-thumb">
            <img class="lazy-img" src="${thumbUrl(game)}" alt="" loading="lazy" />
          </div>
          <div class="card-text-col">
            <div class="card-eyebrow">${eyebrow}</div>
            <h3 class="card-title" title="${escapeHtml(game.name)}">${escapeHtml(game.name)}</h3>
            <p class="card-desc" title="${escapeHtml(desc)}">${escapeHtml(desc)}</p>
          </div>
        </div>
        ${running ? `
          <div class="card-progress">
            <div class="card-progress-fill" style="width:${session.progress_pct}%"></div>
          </div>` : ""}
        <div class="card-footer-split">
          <button class="btn btn-secondary btn-sm btn-details">Path</button>
          <button class="btn ${running ? "btn-danger" : "btn-primary"} btn-sm btn-run">
            ${running ? "Stop" : "Run"}
          </button>
        </div>
      </div>
    `;

    card.querySelectorAll("img.lazy-img").forEach(wireImageFade);
    wireCardEvents(card, game, session);
    return card;
  }

  function renderCompactTile(game, idx) {
    const session = activeSessionForGame(game.id);
    const running = Boolean(session);
    const tone = idx % 2 === 0 ? "violet" : "teal";

    const tile = document.createElement("article");
    tile.className = `orb-tile ${tone}${running ? " is-running" : ""}`;
    tile.innerHTML = `
      <img class="lazy-img" src="${thumbUrl(game)}" alt="${escapeHtml(game.name)}" loading="lazy" />
      <div class="orb-tile-vignette"></div>
      <div class="orb-tile-top">
        <button class="card-icon-btn ${game.is_favorite ? "fav-active" : ""}" title="Toggle Favorite">
          ${game.is_favorite ? "★" : "☆"}
        </button>
        <button class="card-icon-btn btn-overflow" title="Path Override">•••</button>
      </div>
      <div class="orb-tile-footer">
        <div class="orb-tile-title" title="${escapeHtml(game.name)}">${escapeHtml(game.name)}</div>
        <button class="btn ${running ? "btn-danger" : "btn-primary"} btn-xs btn-run">
          ${running ? `Stop · ${formatDuration(session.remaining_seconds)}` : "Run"}
        </button>
      </div>
    `;

    tile.querySelectorAll("img.lazy-img").forEach(wireImageFade);
    wireCardEvents(tile, game, session);
    return tile;
  }

  function wireCardEvents(el, game, session) {
    const running = Boolean(session);
    const favBtn = el.querySelector("[title='Toggle Favorite']");
    if (favBtn) {
      favBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        await apiPost("/api/favorite", { game_id: game.id });
        await refreshHomeAndSearch();
      });
    }

    const runBtn = el.querySelector(".btn-run");
    if (runBtn) {
      runBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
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
    }

    const detailsBtn = el.querySelector(".btn-details");
    if (detailsBtn) {
      detailsBtn.addEventListener("click", () => openOverrideForGame(game));
    }
    const overflowBtn = el.querySelector(".btn-overflow");
    if (overflowBtn) {
      overflowBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        openOverrideForGame(game);
      });
    }
  }

  function renderGrid(containerId, games) {
    const el = $(containerId);
    el.innerHTML = "";
    el.classList.toggle("compact-grid", state.viewMode === "compact");
    const filtered = applyFilter(games);
    filtered.forEach((g, idx) => {
      el.appendChild(state.viewMode === "compact" ? renderCompactTile(g, idx) : renderRichCard(g));
    });
    return filtered.length;
  }

  function populateRegionSelect(regions) {
    const sel = $("regionFilter");
    const current = state.region;
    sel.innerHTML = `<option value="ALL">All Regions</option><option value="GLOBAL">Global</option>`;
    (regions || []).forEach((code) => {
      const opt = document.createElement("option");
      opt.value = code;
      opt.textContent = code;
      sel.appendChild(opt);
    });
    sel.value = [...sel.options].some((o) => o.value === current) ? current : "ALL";
    state.region = sel.value;
  }

  function renderHome() {
    const { favorites, recent, featured, live_quests_count, regions } = state.home;
    populateRegionSelect(regions);
    const favCount = renderGrid("favoritesGrid", favorites);
    const recCount = renderGrid("recentGrid", recent);
    renderGrid("featuredGrid", featured);

    $("featuredMeta").textContent = live_quests_count > 0
      ? `Live active Discord Quests (${featured.length})`
      : "Popular detectable titles";
    $("favoritesSection").classList.toggle("hidden", favCount === 0);
    $("recentSection").classList.toggle("hidden", recCount === 0);
  }

  function renderSearch() {
    const searching = state.searchQuery.trim().length > 0;
    $("searchSection").classList.toggle("hidden", !searching);
    $("homeSections").classList.toggle("hidden", searching);
    if (searching) {
      const shown = renderGrid("searchGrid", state.searchResults);
      $("searchCount").textContent = `${shown} match(es)`;
    }
  }

  function renderSessionsBar() {
    const bar = $("activeSessionBar");
    const list = $("activeSessionsList");
    const sessions = state.sessions;
    bar.classList.toggle("hidden", sessions.length === 0);
    $("activeCountLabel").textContent = `${sessions.length} Active Orb${sessions.length === 1 ? "" : "s"}`;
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
    $("cfgTimerMinutes").value = cfg.timer_minutes || 16;
    $("cfgAutoCleanup").checked = cfg.auto_cleanup !== false;
    $("cfgSgdbKey").value = cfg.steamgriddb_api_key || "";
    $("cfgIgdbId").value = cfg.igdb_client_id || "";
    $("cfgIgdbSecret").value = cfg.igdb_client_secret || "";
  }

  async function init() {
    try {
      const boot = await apiGet("/api/bootstrap");
      $("dbBadge").textContent = boot.db_loaded
        ? `${boot.db_count.toLocaleString()} games`
        : "Offline";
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

    setInterval(async () => {
      if (state.sessions.length > 0) {
        await refreshSessions();
        renderHome();
        renderSearch();
      }
    }, 1000);
  }

  // Filters & View Toggle
  $("regionFilter").addEventListener("change", (e) => {
    state.region = e.target.value;
    renderHome();
    renderSearch();
  });

  document.querySelectorAll(".filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.filter = pill.dataset.filter;
      document.querySelectorAll(".filter-pill").forEach((p) => p.classList.toggle("active", p === pill));
      renderHome();
      renderSearch();
    });
  });

  $("viewRichBtn").addEventListener("click", () => {
    state.viewMode = "rich";
    $("viewRichBtn").classList.add("active");
    $("viewCompactBtn").classList.remove("active");
    renderHome();
    renderSearch();
  });

  $("viewCompactBtn").addEventListener("click", () => {
    state.viewMode = "compact";
    $("viewCompactBtn").classList.add("active");
    $("viewRichBtn").classList.remove("active");
    renderHome();
    renderSearch();
  });

  // Search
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
    showToast("All active orbs stopped");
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
