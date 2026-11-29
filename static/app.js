/* FINDr Thin UI Client — HTML rendering, DOM events, and fetch("/api/...") ONLY.
   All Data Structures, Algorithms, auth checks, and JSON persistence run exclusively in Python. */
(function () {
  "use strict";

  const $app = document.getElementById("app");
  const $toast = document.getElementById("toast");

  const DAY = 86_400_000;
  const HOUR = 3_600_000;

  const VIEW_TITLES = {
    search: "FINDr — Search",
    report: "FINDr — Report Missing",
    found: "FINDr — I Found Something",
    activity: "FINDr — My Activity",
    desk: "FINDr — Front Desk",
    intake: "FINDr — Log an Item",
    cleanup: "FINDr — Retention Cleanup",
    audit: "FINDr — Audit Log",
    accounts: "FINDr — Manage Accounts",
    pulse: "FINDr — System Pulse",
  };

  const state = {
    token: sessionStorage.getItem("findr_token") || "",
    boot: null,
    view: "search",
    modal: null,
    // Search UI state (values come from Python /api/search)
    search: {
      q: "",
      category: "",
      gate: "",
      when: "",
      sort: "relevance",
      algo: "binary",
      board: "all",
      data: null,
      loading: false,
      suggestions: [],
      sugIndex: -1,
    },
    // View data snapshots from Python API
    desk: null,
    deskGate: "",
    activity: null,
    cleanup: null,
    audit: null,
    auditFilter: { itemId: "", action: "" },
    accounts: null,
    accountEdit: null,
    // Forms state
    foundResult: null,
    foundPhoto: "",
    intakePhoto: "",
    reportResult: null,
    prefillFound: null,
    // System Pulse state (100% from Python /api/pulse/*)
    pulse: {
      state: null,
      trace: null,
      benchmark: null,
      structures: null,
      targetId: "",
      miss: false,
      opFilter: "all",
      dsTab: "trie",
      sizesInput: "100,1000,10000",
      triePrefix: "",
      trieMatches: null,
      loading: false,
      bmLoading: false,
    },
    // Confirmation states
    confirmReset: false,
    confirmDeleteUser: "",
  };

  let toastTimer = null;
  let searchTimer = null;
  let suggestTimer = null;

  // ------------------------------------------------------------------ formatting & DOM helpers
  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function hue(seed) {
    let h = 2166136261;
    const s = String(seed || "");
    for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
    return Math.abs(h) % 360;
  }

  function ago(ts) {
    if (!ts) return "—";
    const diff = Math.max(0, Date.now() - ts);
    const m = Math.round(diff / 60_000);
    if (m < 1) return "just now";
    if (m < 60) return `${m}m ago`;
    const h = Math.round(m / 60);
    if (h < 48) return `${h}h ago`;
    const d = Math.round(h / 24);
    return `${d}d ago`;
  }

  function fmtDate(ts) {
    if (!ts) return "—";
    return new Date(ts).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  function localDtVal(ts) {
    const d = new Date(ts || Date.now());
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function statusBadgeClass(st) {
    if (st === "UNCLAIMED") return "b-ok";
    if (st === "CLAIM_PENDING") return "b-warn";
    if (st === "PENDING_DROPOFF") return "b-wait";
    if (st === "CLAIMED") return "b-done";
    return "b-bad";
  }

  function toast(msg, isErr) {
    $toast.textContent = msg;
    $toast.className = isErr ? "show err" : "show";
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { $toast.className = ""; }, 3600);
  }

  function applyTheme(t) {
    if (t === "dark" || t === "light") {
      document.documentElement.setAttribute("data-theme", t);
      localStorage.setItem("findr_theme", t);
    } else {
      document.documentElement.removeAttribute("data-theme");
      localStorage.removeItem("findr_theme");
    }
  }

  function currentTheme() {
    const attr = document.documentElement.getAttribute("data-theme");
    if (attr) return attr;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function resizePhoto(file) {
    return new Promise((resolve, reject) => {
      if (!file || !file.type.startsWith("image/")) {
        reject(new Error("Please pick an image file."));
        return;
      }
      const reader = new FileReader();
      reader.onerror = () => reject(new Error("Could not read image."));
      reader.onload = () => {
        const img = new Image();
        img.onerror = () => reject(new Error("Unsupported image format."));
        img.onload = () => {
          const maxDim = 640;
          const scale = Math.min(1, maxDim / Math.max(img.width, img.height));
          const w = Math.max(1, Math.round(img.width * scale));
          const h = Math.max(1, Math.round(img.height * scale));
          const c = document.createElement("canvas");
          c.width = w;
          c.height = h;
          c.getContext("2d").drawImage(img, 0, 0, w, h);
          resolve(c.toDataURL("image/jpeg", 0.78));
        };
        img.src = reader.result;
      };
      reader.readAsDataURL(file);
    });
  }

  // ------------------------------------------------------------------ Python API client
  async function api(method, path, body) {
    const headers = {};
    if (state.token) headers["X-Findr-Token"] = state.token;
    const opts = { method, headers };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const resp = await fetch(path, opts);
    const text = await resp.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { error: text }; }
    if (!resp.ok) {
      if (resp.status === 401 && state.token && !path.startsWith("/api/auth/")) {
        state.token = "";
        sessionStorage.removeItem("findr_token");
      }
      throw new Error(data.error || `Request failed (${resp.status})`);
    }
    return data;
  }

  async function refreshBootstrap() {
    state.boot = await api("GET", "/api/bootstrap");
  }

  // ------------------------------------------------------------------ data loaders
  function whenCutoffMs(when) {
    if (when === "24h") return Date.now() - 24 * HOUR;
    if (when === "7d") return Date.now() - 7 * DAY;
    if (when === "30d") return Date.now() - 30 * DAY;
    return null;
  }

  async function loadSearch(silent) {
    state.search.loading = true;
    const p = new URLSearchParams();
    if (state.search.q.trim()) p.set("q", state.search.q.trim());
    if (state.search.category) p.set("category", state.search.category);
    if (state.search.gate) p.set("gate", state.search.gate);
    const lo = whenCutoffMs(state.search.when);
    if (lo !== null) p.set("from", String(lo));
    p.set("sort", state.search.sort);
    p.set("algo", state.search.algo);
    p.set("board", state.search.board);
    if (silent) p.set("silent", "1");
    try {
      const data = await api("GET", "/api/search?" + p.toString());
      state.search.data = data;
    } catch (err) {
      toast(err.message, true);
    } finally {
      state.search.loading = false;
      render();
    }
  }

  async function loadDesk() {
    const q = state.deskGate ? "?gate=" + encodeURIComponent(state.deskGate) : "";
    state.desk = await api("GET", "/api/desk" + q);
    await refreshBootstrap();
  }

  async function loadActivity() {
    state.activity = await api("GET", "/api/activity");
    await refreshBootstrap();
  }

  async function loadCleanup() {
    state.cleanup = await api("GET", "/api/cleanup");
    await refreshBootstrap();
  }

  async function loadAudit() {
    const p = new URLSearchParams();
    if (state.auditFilter.itemId.trim()) p.set("itemId", state.auditFilter.itemId.trim());
    if (state.auditFilter.action) p.set("action", state.auditFilter.action);
    const qs = p.toString() ? "?" + p.toString() : "";
    state.audit = await api("GET", "/api/audit" + qs);
  }

  async function loadAccounts() {
    state.accounts = await api("GET", "/api/accounts");
  }

  async function loadPulse(includeBenchmark) {
    state.pulse.loading = true;
    render();
    try {
      const tp = new URLSearchParams();
      if (state.pulse.miss) tp.set("miss", "1");
      else if (state.pulse.targetId) tp.set("target", state.pulse.targetId);
      const tqs = tp.toString() ? "?" + tp.toString() : "";
      const [pState, pTrace, pStructs] = await Promise.all([
        api("GET", "/api/pulse/state"),
        api("GET", "/api/pulse/trace-items" + tqs),
        state.pulse.structures ? Promise.resolve(state.pulse.structures) : api("GET", "/api/pulse/structures"),
      ]);
      state.pulse.state = pState;
      state.pulse.trace = pTrace;
      state.pulse.structures = pStructs;
      if (!state.pulse.miss && pTrace && pTrace.targetId) state.pulse.targetId = pTrace.targetId;
    } catch (err) {
      toast(err.message, true);
    } finally {
      state.pulse.loading = false;
      render();
    }
    if (includeBenchmark || !state.pulse.benchmark) {
      await runPulseBenchmark();
    }
  }

  async function runPulseBenchmark() {
    state.pulse.bmLoading = true;
    render();
    try {
      state.pulse.benchmark = await api("GET", "/api/pulse/benchmark?sizes=" + encodeURIComponent(state.pulse.sizesInput));
    } catch (err) {
      toast(err.message, true);
    } finally {
      state.pulse.bmLoading = false;
      render();
    }
  }

  // ------------------------------------------------------------------ navigation
  function allowedFor(view) {
    const role = state.boot && state.boot.user ? state.boot.user.role : null;
    if (view === "search" || view === "pulse") return true;
    if (view === "report" || view === "found" || view === "activity") return role === "student";
    if (view === "desk" || view === "intake" || view === "cleanup" || view === "audit" || view === "accounts") return role === "staff";
    return false;
  }

  async function go(rawView, opts) {
    const view = rawView === "lab" ? "pulse" : (VIEW_TITLES[rawView] ? rawView : "search");
    if (!allowedFor(view)) {
      const role = state.boot && state.boot.user ? state.boot.user.role : null;
      if (!role) {
        openModal({ type: "auth", tab: "login", next: view });
        return;
      }
      toast("That tab is not available for your role.", true);
      return go("search", opts);
    }
    const prevView = state.view;
    state.view = view;
    state.confirmReset = false;
    state.confirmDeleteUser = "";
    document.title = VIEW_TITLES[view] || "FINDr";
    if (!opts || !opts.noHash) {
      if (location.hash !== "#" + view) history.replaceState(null, "", "#" + view);
    }
    render();
    if (prevView !== view && typeof window !== "undefined" && window.scrollTo) {
      window.scrollTo(0, 0);
    }
    try {
      if (view === "search") await loadSearch(Boolean(opts && opts.silent));
      else if (view === "desk") { await loadDesk(); render(); }
      else if (view === "activity") { await loadActivity(); render(); }
      else if (view === "cleanup") { await loadCleanup(); render(); }
      else if (view === "audit") { await loadAudit(); render(); }
      else if (view === "accounts") { await loadAccounts(); render(); }
      else if (view === "pulse") await loadPulse(false);
    } catch (err) {
      toast(err.message, true);
    }
  }

  function openModal(m) {
    state.modal = m;
    render();
  }

  function closeModal() {
    state.modal = null;
    render();
  }

  // ------------------------------------------------------------------ rendering helpers
  function ticketPhotoStub(it, idx) {
    const h = hue(it.category || it.title);
    const letter = esc((it.title || "?").trim().charAt(0).toUpperCase() || "?");
    const alt = `${esc(it.title)} — ${esc(it.gateName || "Campus Security")}`;
    const prio = idx === 0 ? ' fetchpriority="high"' : ' loading="lazy"';
    if (it.photo) {
      return `
        <button type="button" class="zoom" data-act="zoom" data-id="${esc(it.id)}" aria-label="Enlarge ${esc(it.title)}">
          <img src="${esc(it.photo)}" alt="${alt}"${prio} data-fallback="1">
        </button>
        <div class="tile" style="--h:${h}" aria-hidden="true" hidden>${letter}</div>`;
    }
    return `<div class="tile" style="--h:${h}" aria-hidden="true">${letter}</div>`;
  }

  function renderTicketCard(it, idx, extra) {
    const user = state.boot && state.boot.user;
    const isStaff = user && user.role === "staff";
    const tags = (it.tags || []).slice(0, 6).map((t) => `<span class="tag">#${esc(t)}</span>`).join("");
    const canClaim = it.status === "UNCLAIMED" && !isStaff;
    const scoreHtml = extra && extra.scorePct ? `<span class="score">${esc(extra.scorePct)}% match</span>` : "";
    return `
      <article class="ticket">
        <div class="stub">
          ${ticketPhotoStub(it, idx)}
          <span class="tid">${esc(it.id)}</span>
        </div>
        <div class="tbody">
          <div class="rowtop">
            <div>
              <h3>${esc(it.title)}</h3>
              ${scoreHtml}
            </div>
            <span class="badge ${statusBadgeClass(it.status)}">${esc(it.statusLabel || it.status)}</span>
          </div>
          <dl class="facts">
            <div><dt>Where</dt><dd><span class="loc">${esc(it.gateName || it.gate)}</span></dd></div>
            <div><dt>Found</dt><dd>${esc(ago(it.foundAt))} <span class="muted">(${esc(fmtDate(it.foundAt))})</span></dd></div>
            <div><dt>Type</dt><dd>${esc(it.categoryLabel || it.category)}</dd></div>
          </dl>
          ${it.description ? `<p class="desc">${esc(it.description)}</p>` : ""}
          ${tags ? `<div class="tags">${tags}</div>` : ""}
          <div class="actions">
            ${canClaim ? `<button type="button" class="btn primary small" data-act="open-claim" data-id="${esc(it.id)}">This is mine</button>` : ""}
            ${it.status === "CLAIM_PENDING" ? `<span class="muted small">Claim under review at security desk</span>` : ""}
            ${it.lookalikes > 0 ? `<button type="button" class="btn small" data-act="lookalikes" data-id="${esc(it.id)}">Compare ${it.lookalikes + 1} similar</button>` : ""}
          </div>
        </div>
      </article>`;
  }

  function renderMissingCard(r) {
    const tags = (r.tags || []).slice(0, 6).map((t) => `<span class="tag">#${esc(t)}</span>`).join("");
    return `
      <article class="missing-card">
        <header>
          <div>
            <span class="mono muted">${esc(r.id)} · ${esc(r.categoryLabel || r.category)}</span>
            <h3>${esc(r.title)}</h3>
          </div>
          <span class="badge b-wait">MISSING</span>
        </header>
        <dl class="facts">
          <div><dt>Last</dt><dd><span class="loc">${esc(r.gateName || r.gate)}</span></dd></div>
          <div><dt>Lost</dt><dd>${esc(ago(r.lostAt))} <span class="muted">(${esc(fmtDate(r.lostAt))})</span></dd></div>
        </dl>
        ${r.description ? `<p class="desc">${esc(r.description)}</p>` : ""}
        ${tags ? `<div class="tags">${tags}</div>` : ""}
        <footer>
          <button type="button" class="btn small" data-act="found-like" data-id="${esc(r.id)}" data-title="${esc(r.title)}" data-category="${esc(r.category)}" data-gate="${esc(r.gate)}" data-tags="${esc((r.tags || []).join(", "))}">I found something like this</button>
        </footer>
      </article>`;
  }

  // ------------------------------------------------------------------ Header & Footer
  function renderHeader() {
    const boot = state.boot;
    const user = boot && boot.user;
    const badges = (boot && boot.badges) || {};
    const navItems = [{ id: "search", label: "Search" }];
    if (user && user.role === "student") {
      navItems.push(
        { id: "report", label: "Report missing" },
        { id: "found", label: "I found something" },
        { id: "activity", label: "My activity", badge: badges.activity || 0 }
      );
    } else if (user && user.role === "staff") {
      navItems.push(
        { id: "desk", label: "Front desk", badge: badges.desk || 0 },
        { id: "intake", label: "Log an item" },
        { id: "cleanup", label: "Cleanup", badge: badges.cleanup || 0 },
        { id: "audit", label: "Audit log" },
        { id: "accounts", label: "Accounts" }
      );
    }
    navItems.push({ id: "pulse", label: "System Pulse" });

    return `
      <header id="hdr">
        <div class="bar-in">
          <button type="button" class="brand" data-nav="search" aria-label="FINDr home">
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" aria-hidden="true">
              <path d="M4 7a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v12l-3-2-3 2-3-2-3 2-3-2-1 .6V7z"/>
              <circle cx="12" cy="8.5" r="1.4" fill="currentColor"/>
            </svg>
            <span class="wm">FIND<b>r</b></span>
          </button>
          <nav class="main" aria-label="Primary">
            ${navItems.map((n) => `
              <button type="button" class="navbtn" data-nav="${n.id}" ${state.view === n.id ? 'aria-current="page"' : ""}>
                ${esc(n.label)}${n.badge ? `<span class="count">${n.badge}</span>` : ""}
              </button>`).join("")}
          </nav>
          <div class="who">
            ${user
              ? `<span><b>${esc(user.name)}</b> <span class="muted">(${esc(user.role)})</span></span>
                 <button type="button" class="btn small" data-act="logout">Sign out</button>`
              : `<button type="button" class="btn primary small" data-act="open-auth">Sign in</button>`}
          </div>
        </div>
      </header>`;
  }

  function renderFooter() {
    const user = state.boot && state.boot.user;
    const isStaff = user && user.role === "staff";
    const dark = currentTheme() === "dark";
    return `
      <footer class="foot wrap">
        <div>
          <b>FINDr</b> · Pure-Python Lost &amp; Found (Trie · HashTable · Binary/Jump/Linear Search · Merge Sort · Min-Heap · Queue · Stack · LinkedList)
        </div>
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
          <button type="button" class="btn small" data-act="toggle-theme">${dark ? "Light mode" : "Dark mode"}</button>
          ${isStaff
            ? (state.confirmReset
              ? `<button type="button" class="btn danger small" data-act="do-reset">Confirm reset demo?</button>
                 <button type="button" class="btn small" data-act="cancel-reset">Cancel</button>`
              : `<button type="button" class="btn small" data-act="arm-reset">Reset demo data</button>`)
            : ""}
        </div>
      </footer>`;
  }

  // ------------------------------------------------------------------ Search view
  function renderSearch() {
    const boot = state.boot;
    const s = state.search;
    const data = s.data;
    const foundRows = data ? (data.results || []) : [];
    const missingRows = data && data.missing ? (data.missing.results || []) : [];
    const metrics = data && data.metrics ? data.metrics : null;

    let dym = null;
    if (data) {
      if (s.board === "found") dym = data.didYouMean;
      else if (s.board === "missing") dym = data.missing && data.missing.didYouMean;
      else dym = data.didYouMean || (data.missing && data.missing.didYouMean);
    }

    const totalFound = data ? data.total : (boot.stats.byStatus.UNCLAIMED + boot.stats.byStatus.CLAIM_PENDING);
    const totalMissing = data && data.missing ? data.missing.total : boot.stats.openReports;
    const showFound = s.board === "all" || s.board === "found";
    const showMissing = s.board === "all" || s.board === "missing";

    const sugHtml = s.suggestions.length ? `
      <ul class="suggest" role="listbox" id="sug-list">
        ${s.suggestions.map((w, i) => `
          <li role="option" aria-selected="${i === s.sugIndex ? "true" : "false"}" data-sug="${esc(w)}">${esc(w)}</li>`).join("")}
      </ul>` : "";

    return `
      <main class="wrap">
        <div class="head">
          <h1>Campus Lost &amp; Found</h1>
          <p class="muted">Search items held at security gates or browse student missing notices. Every search runs live in Python.</p>
        </div>

        <section class="stack" aria-label="Search controls">
          <div class="searchbox">
            <label class="sr-only" for="q-input">Search lost and found items</label>
            <input id="q-input" type="search" value="${esc(s.q)}" placeholder="Try 'black wallet', 'umbrela' (typo fix), 'payong', or 'flask'…" autocomplete="off" aria-autocomplete="list" aria-controls="sug-list">
            ${sugHtml}
          </div>

          ${dym ? `
            <div class="callout">
              <span>Showing typo-corrected matches for <b>"${esc(dym)}"</b> (Python Levenshtein edit distance).</span>
              <button type="button" class="btn small" data-act="use-dym" data-q="${esc(dym)}">Use "${esc(dym)}"</button>
            </div>` : ""}

          <div class="board-bar">
            <div class="board-switch" role="group" aria-label="Board filter">
              <button type="button" class="chip" data-board="all" aria-pressed="${s.board === "all"}">All <span class="muted">(${totalFound + totalMissing})</span></button>
              <button type="button" class="chip" data-board="found" aria-pressed="${s.board === "found"}">Held at security <span class="muted">(${totalFound})</span></button>
              <button type="button" class="chip" data-board="missing" aria-pressed="${s.board === "missing"}">Reported missing <span class="muted">(${totalMissing})</span></button>
            </div>
            ${metrics ? `
              <p class="engine mono">
                <span>Python engine · ${metrics.indexed} indexed · ${esc(metrics.algorithm)} window (${metrics.windowComparisons} cmp) · ${metrics.ms} ms</span>
                <button type="button" class="btn ghost small" data-nav="pulse">Open System Pulse →</button>
              </p>` : ""}
          </div>

          <div class="chips" role="group" aria-label="Categories">
            <button type="button" class="chip" data-cat="" aria-pressed="${s.category === ""}">All categories</button>
            ${boot.categories.map((c) => `
              <button type="button" class="chip" data-cat="${esc(c.id)}" aria-pressed="${s.category === c.id}">
                ${esc(c.label)}${c.count ? ` <span class="muted">${c.count}</span>` : ""}
              </button>`).join("")}
          </div>

          <div class="filters">
            <div class="field">
              <label for="f-gate">Gate / Office</label>
              <select id="f-gate">
                <option value="">All locations</option>
                ${boot.gates.map(([gid, gname]) => `<option value="${esc(gid)}" ${s.gate === gid ? "selected" : ""}>${esc(gname)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label for="f-when">Time window</label>
              <select id="f-when">
                <option value="" ${s.when === "" ? "selected" : ""}>Any time</option>
                <option value="24h" ${s.when === "24h" ? "selected" : ""}>Last 24 hours</option>
                <option value="7d" ${s.when === "7d" ? "selected" : ""}>Last 7 days</option>
                <option value="30d" ${s.when === "30d" ? "selected" : ""}>Last 30 days</option>
              </select>
            </div>
            <div class="field">
              <label for="f-sort">Sort (Merge Sort)</label>
              <select id="f-sort">
                <option value="relevance" ${s.sort === "relevance" ? "selected" : ""}>Best match</option>
                <option value="newest" ${s.sort === "newest" ? "selected" : ""}>Newest first</option>
                <option value="oldest" ${s.sort === "oldest" ? "selected" : ""}>Oldest first</option>
              </select>
            </div>
            <div class="field">
              <label for="f-algo">Window algorithm</label>
              <select id="f-algo">
                <option value="binary" ${s.algo === "binary" ? "selected" : ""}>Binary search O(log n)</option>
                <option value="linear" ${s.algo === "linear" ? "selected" : ""}>Linear search O(n)</option>
              </select>
            </div>
          </div>
        </section>

        ${showFound ? `
          <section class="sect" aria-label="Held at campus security">
            <header>
              <h2>Held at campus security</h2>
              <span class="mono muted">${foundRows.length} item${foundRows.length === 1 ? "" : "s"}</span>
            </header>
            ${foundRows.length
              ? `<div class="results">${foundRows.map((r, i) => renderTicketCard(r.item, i)).join("")}</div>`
              : `<div class="panel empty">
                  <h3>No held items match that search</h3>
                  <p class="muted">Try fewer words, clear a filter, or file a missing report so Python's smart matcher alerts you automatically.</p>
                  <div style="display:flex;gap:8px;flex-wrap:wrap">
                    <button type="button" class="btn" data-act="clear-filters">Clear filters</button>
                    <button type="button" class="btn primary" data-nav="report">Report missing item</button>
                  </div>
                </div>`}
          </section>` : ""}

        ${showMissing ? `
          <section class="sect" aria-label="Reported missing by students">
            <header>
              <h2>Reported missing</h2>
              <span class="mono muted">${missingRows.length} open notice${missingRows.length === 1 ? "" : "s"}</span>
            </header>
            ${missingRows.length
              ? `<div class="missing-grid">${missingRows.map((r) => renderMissingCard(r.report)).join("")}</div>`
              : `<div class="panel empty"><h3>No open missing notices match</h3><p class="muted">Try broadening your search filters.</p></div>`}
          </section>` : ""}
      </main>`;
  }

  // ------------------------------------------------------------------ Student views
  function renderReport() {
    const boot = state.boot;
    return `
      <main class="wrap">
        <div class="head">
          <h1>Report a missing item</h1>
          <p class="muted">Python checks your report against held security inventory immediately and alerts you whenever a matching item arrives.</p>
        </div>

        ${state.reportResult ? `
          <section class="panel stack">
            <div class="callout">
              <span><b>Missing report ${esc(state.reportResult.report.id)} posted!</b> Smart matcher found ${state.reportResult.matches.length} possible match(es) already held at security.</span>
              <button type="button" class="btn small" data-nav="activity">View My Activity</button>
            </div>
            ${state.reportResult.matches.length ? `
              <div class="results">
                ${state.reportResult.matches.map((m, i) => renderTicketCard(m.item, i, { scorePct: Math.round(m.score * 100) })).join("")}
              </div>` : ""}
          </section>` : ""}

        <form class="panel stack" id="form-report">
          <div class="grid2">
            <div class="field">
              <label for="rep-title">What did you lose? *</label>
              <input id="rep-title" name="title" type="text" required minlength="3" maxlength="60" placeholder="e.g. Black folding umbrella">
            </div>
            <div class="field">
              <label for="rep-cat">Category *</label>
              <select id="rep-cat" name="category" required>
                ${boot.categories.map((c) => `<option value="${esc(c.id)}">${esc(c.label)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label for="rep-gate">Last seen near *</label>
              <select id="rep-gate" name="gate" required>
                ${boot.gates.map(([gid, gname]) => `<option value="${esc(gid)}">${esc(gname)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label for="rep-lost">When did you lose it?</label>
              <input id="rep-lost" name="lostAt" type="datetime-local" value="${esc(localDtVal(Date.now() - 2 * HOUR))}">
            </div>
          </div>
          <div class="grid2">
            <div class="field">
              <label for="rep-tags">Keywords / tags (comma separated)</label>
              <input id="rep-tags" name="tags" type="text" placeholder="e.g. black, wooden handle, payong">
            </div>
            <div class="field">
              <label for="rep-contact">Contact email or mobile (kept private)</label>
              <input id="rep-contact" name="contact" type="text" maxlength="80" placeholder="you@school.edu">
            </div>
          </div>
          <div class="field">
            <label for="rep-desc">Helpful public description</label>
            <textarea id="rep-desc" name="description" maxlength="300" placeholder="Color, brand, where around the building you left it…"></textarea>
          </div>
          <div class="formerr" id="rep-err" hidden></div>
          <div><button type="submit" class="btn primary">Post missing notice</button></div>
        </form>
      </main>`;
  }

  function renderFound() {
    const boot = state.boot;
    const pre = state.prefillFound || {};
    return `
      <main class="wrap">
        <div class="head">
          <h1>I found something</h1>
          <p class="muted">Log what you found to receive a 5-character drop-off code, then hand the item to the selected campus security gate.</p>
        </div>

        ${state.prefillFound ? `
          <div class="callout">
            <span>Pre-filled from missing notice <b>${esc(state.prefillFound.reportId || "")}</b> ("${esc(state.prefillFound.title)}"). Adjust any details and submit to generate your drop-off code.</span>
            <button type="button" class="btn small" data-act="clear-prefill">Clear prefill</button>
          </div>` : ""}

        ${state.foundResult ? `
          <section class="panel stack">
            <h2>Show this drop-off code to security</h2>
            <div><span class="code">${esc(state.foundResult.item.code)}</span></div>
            <p class="muted">Item <b>${esc(state.foundResult.item.id)}</b> (${esc(state.foundResult.item.title)}) is queued at <b>${esc(state.foundResult.item.gateName)}</b>. It will appear in public search once staff confirms receipt.</p>
          </section>` : ""}

        <form class="panel stack" id="form-found">
          <div class="hp" aria-hidden="true">
            <label for="fnd-hp">Website</label>
            <input id="fnd-hp" name="website" type="text" tabindex="-1" autocomplete="off">
          </div>
          <div class="grid2">
            <div class="field">
              <label for="fnd-title">Item title *</label>
              <input id="fnd-title" name="title" type="text" required minlength="3" maxlength="60" value="${esc(pre.title || "")}" placeholder="e.g. Blue insulated flask">
            </div>
            <div class="field">
              <label for="fnd-cat">Category *</label>
              <select id="fnd-cat" name="category" required>
                ${boot.categories.map((c) => `<option value="${esc(c.id)}" ${pre.category === c.id ? "selected" : ""}>${esc(c.label)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label for="fnd-gate">Gate where you will drop it off *</label>
              <select id="fnd-gate" name="gate" required>
                ${boot.gates.map(([gid, gname]) => `<option value="${esc(gid)}" ${pre.gate === gid ? "selected" : ""}>${esc(gname)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label for="fnd-at">Time found</label>
              <input id="fnd-at" name="foundAt" type="datetime-local" value="${esc(localDtVal(Date.now() - 30 * 60_000))}">
            </div>
          </div>
          <div class="field">
            <label for="fnd-tags">Keywords (comma separated)</label>
            <input id="fnd-tags" name="tags" type="text" value="${esc(pre.tags || "")}" placeholder="e.g. hydro, blue, dented">
          </div>
          <div class="field">
            <label for="fnd-desc">Public description (avoid revealing secret details)</label>
            <textarea id="fnd-desc" name="description" maxlength="300" placeholder="General appearance and where on campus it was spotted…"></textarea>
          </div>
          <div class="field">
            <label for="fnd-secret">Private verification detail (only security sees this)</label>
            <input id="fnd-secret" name="secret" type="text" maxlength="300" placeholder="e.g. sticker under the cap, lockscreen photo, initials inside…">
            <span class="help">Used by Python's Levenshtein claim matcher so only the real owner passes verification.</span>
          </div>
          <div class="field">
            <label for="fnd-photo">Optional photo</label>
            <input id="fnd-photo" type="file" accept="image/*" data-photo="found">
            <div id="fnd-photo-box">${state.foundPhoto ? `<img class="photo-preview" src="${esc(state.foundPhoto)}" alt="Selected item preview">` : ""}</div>
          </div>
          <div class="formerr" id="fnd-err" hidden></div>
          <div><button type="submit" class="btn primary">Generate drop-off code</button></div>
        </form>
      </main>`;
  }

  function renderActivity() {
    const act = state.activity;
    if (!act) return `<main class="wrap"><p class="muted mono">Loading your activity…</p></main>`;
    return `
      <main class="wrap">
        <div class="head">
          <h1>My activity</h1>
          <p class="muted">Your missing reports, smart-match alerts, submitted claims, and found-item drop-off codes.</p>
        </div>

        <section class="sect">
          <header><h2>My missing reports &amp; smart matches</h2><span class="mono muted">${act.reports.length}</span></header>
          ${act.reports.length ? act.reports.map((entry) => {
            const r = entry.report;
            return `
              <div class="panel stack">
                <div class="rowtop">
                  <div>
                    <span class="mono muted">${esc(r.id)} · ${esc(r.gateName)} · Lost ${esc(ago(r.lostAt))}</span>
                    <h3>${esc(r.title)}</h3>
                  </div>
                  <div style="display:flex;gap:8px;align-items:center">
                    <span class="badge ${r.status === "OPEN" ? "b-wait" : "b-done"}">${esc(r.status)}</span>
                    ${r.status === "OPEN" ? `<button type="button" class="btn small" data-act="close-report" data-id="${esc(r.id)}">Mark found / Close</button>` : ""}
                  </div>
                </div>
                ${entry.alerts.length ? `
                  <div class="stack">
                    <span class="lbl">Possible matches held at security (${entry.alerts.length})</span>
                    <div class="results">
                      ${entry.alerts.map((a, i) => renderTicketCard(a.item, i, { scorePct: Math.round(a.alert.score * 100) })).join("")}
                    </div>
                  </div>` : `<p class="muted small">No matching security items yet — Python will alert you here if one arrives.</p>`}
              </div>`;
          }).join("") : `<div class="panel empty"><h3>No missing reports yet</h3><button type="button" class="btn primary" data-nav="report">Report a missing item</button></div>`}
        </section>

        <section class="sect">
          <header><h2>My claims</h2><span class="mono muted">${act.claims.length}</span></header>
          ${act.claims.length ? `
            <div class="panel tight"><ul class="rows">
              ${act.claims.map((c) => `
                <li>
                  <div class="main">
                    <div><b>${esc(c.item.title)}</b> <span class="mono muted">${esc(c.item.id)} · ${esc(c.claim.id)}</span></div>
                    <p class="muted small">Submitted ${esc(ago(c.claim.at))} at ${esc(c.item.gateName)}</p>
                  </div>
                  <span class="badge ${c.claim.status === "APPROVED" ? "b-ok" : c.claim.status === "REJECTED" ? "b-bad" : "b-warn"}">${esc(c.claim.status)}</span>
                </li>`).join("")}
            </ul></div>` : `<p class="muted">You haven't claimed any items yet.</p>`}
        </section>

        <section class="sect">
          <header><h2>Items I turned in</h2><span class="mono muted">${act.finds.length}</span></header>
          ${act.finds.length ? `
            <div class="panel tight"><ul class="rows">
              ${act.finds.map((f) => `
                <li>
                  <div class="main">
                    <div><b>${esc(f.title)}</b> <span class="mono muted">${esc(f.id)}</span></div>
                    <p class="muted small">${esc(f.gateName)} · Reported ${esc(ago(f.foundAt))}</p>
                  </div>
                  <div class="btns">
                    ${f.code && f.status === "PENDING_DROPOFF" ? `<span class="code small">${esc(f.code)}</span>` : ""}
                    <span class="badge ${statusBadgeClass(f.status)}">${esc(f.statusLabel)}</span>
                  </div>
                </li>`).join("")}
            </ul></div>` : `<p class="muted">You haven't logged any found items yet.</p>`}
        </section>
      </main>`;
  }

  // ------------------------------------------------------------------ Staff views
  function renderDesk() {
    const d = state.desk;
    if (!d) return `<main class="wrap"><p class="muted mono">Loading front desk queues…</p></main>`;
    const boot = state.boot;
    return `
      <main class="wrap">
        <div class="head">
          <h1>Front desk</h1>
          <p class="muted">Confirm student drop-offs (FIFO Queue), verify owner claims (Levenshtein match breakdown), and undo mistakes (LIFO Stack).</p>
        </div>

        <div class="panel" style="display:flex;flex-wrap:wrap;gap:14px;justify-content:space-between;align-items:center">
          <div class="strip">
            <span><b>${d.stats.byStatus.UNCLAIMED}</b>Unclaimed</span>
            <span><b>${d.pending.length}</b>Pending drop-offs</span>
            <span><b>${d.claims.length}</b>Pending claims</span>
            <span><b>${d.stats.byStatus.CLAIMED}</b>Released</span>
          </div>
          <div>
            ${d.undoTop
              ? `<button type="button" class="btn" data-act="undo">Undo: ${esc(d.undoTop.type)} on ${esc(d.undoTop.itemId)}</button>`
              : `<button type="button" class="btn" disabled>Undo stack empty</button>`}
          </div>
        </div>

        <form class="panel" id="form-quick-receive" style="display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end">
          <div class="field" style="flex:1 1 180px">
            <label for="qr-code">Quick receive by drop-off code or item ID</label>
            <input id="qr-code" name="idOrCode" type="text" required placeholder="e.g. 5-char code or I-0055">
          </div>
          <div class="field" style="flex:2 1 240px">
            <label for="qr-secret">Update / add private verification detail (optional)</label>
            <input id="qr-secret" name="secret" type="text" placeholder="Leave blank to keep finder's note">
          </div>
          <button type="submit" class="btn primary">Confirm drop-off</button>
        </form>

        <section class="sect">
          <header>
            <h2>Pending student drop-offs (FIFO Queue)</h2>
            <select id="desk-gate" class="inline" aria-label="Filter pending by gate">
              <option value="">All gates</option>
              ${boot.gates.map(([gid, gname]) => `<option value="${esc(gid)}" ${state.deskGate === gid ? "selected" : ""}>${esc(gname)}</option>`).join("")}
            </select>
          </header>
          ${d.pending.length ? `
            <div class="panel tight"><ul class="rows">
              ${d.pending.map((p) => `
                <li>
                  <div class="main">
                    <div>
                      <span class="code small">${esc(p.code || "—")}</span>
                      <b>${esc(p.title)}</b> <span class="mono muted">${esc(p.id)}</span>
                      ${p.stale ? `<span class="badge b-bad">Over 48h</span>` : ""}
                    </div>
                    <p class="muted small">${esc(p.gateName)} · Finder: ${esc(p.finderName)} (${esc(p.finderId)}) · ${esc(ago(p.createdAt))}</p>
                    ${p.secret ? `<p class="small"><b>Private note:</b> ${esc(p.secret)}</p>` : ""}
                  </div>
                  <div class="btns">
                    <button type="button" class="btn primary small" data-act="receive" data-id="${esc(p.id)}">Confirm received</button>
                    <button type="button" class="btn danger small" data-act="reject-pending" data-id="${esc(p.id)}">Reject / Spam</button>
                  </div>
                </li>`).join("")}
            </ul></div>` : `<div class="panel empty"><h3>Drop-off queue is clear</h3></div>`}
        </section>

        <section class="sect">
          <header><h2>Pending ownership claims (FIFO Queue)</h2><span class="mono muted">${d.claims.length}</span></header>
          ${d.claims.length ? `
            <div class="panel tight"><ul class="rows">
              ${d.claims.map((row) => {
                const c = row.claim;
                const it = row.item;
                const pct = c.score == null ? "Manual check" : `${Math.round(c.score * 100)}% keyword match`;
                return `
                  <li>
                    <div class="main">
                      <div>
                        <b>${esc(it.title)}</b> <span class="mono muted">${esc(it.id)} · ${esc(c.id)}</span>
                        <span class="badge ${c.manual ? "b-warn" : "b-ok"}">${esc(pct)}</span>
                      </div>
                      <p class="small"><b>Claimant:</b> ${esc(c.claimantName)} (${esc(c.claimantId)})${c.contact ? ` · ${esc(c.contact)}` : ""} · ${esc(ago(c.at))}</p>
                      <p class="small"><b>Claimant described:</b> "${esc(c.details)}"</p>
                      <p class="small muted"><b>On file:</b> "${esc(it.secret || "(none)")}"</p>
                      ${!c.manual ? `<p class="mono small">Matched: ${(c.matched || []).map(esc).join(", ") || "none"} · Missed: ${(c.missed || []).map(esc).join(", ") || "none"}</p>` : ""}
                    </div>
                    <div class="btns">
                      <button type="button" class="btn primary small" data-act="approve-claim" data-id="${esc(c.id)}">Approve &amp; release</button>
                      <button type="button" class="btn danger small" data-act="reject-claim" data-id="${esc(c.id)}">Reject claim</button>
                    </div>
                  </li>`;
              }).join("")}
            </ul></div>` : `<div class="panel empty"><h3>No claims waiting for review</h3></div>`}
        </section>
      </main>`;
  }

  function renderIntake() {
    const boot = state.boot;
    const pre = state.prefillFound || {};
    return `
      <main class="wrap">
        <div class="head">
          <h1>Log an item directly</h1>
          <p class="muted">Staff intake adds the item straight to searchable inventory (HashTable + Prefix Trie + sorted arrays) and triggers smart-match alerts.</p>
        </div>

        ${state.prefillFound ? `
          <div class="callout">
            <span>Pre-filled from missing notice <b>${esc(state.prefillFound.reportId || "")}</b> ("${esc(state.prefillFound.title)}"). Adjust any details and submit to notify the owner via smart match.</span>
            <button type="button" class="btn small" data-act="clear-prefill">Clear prefill</button>
          </div>` : ""}

        <form class="panel stack" id="form-intake">
          <div class="grid2">
            <div class="field">
              <label for="in-title">Item title *</label>
              <input id="in-title" name="title" type="text" required minlength="3" maxlength="60" value="${esc(pre.title || "")}" placeholder="e.g. Black leather wallet">
            </div>
            <div class="field">
              <label for="in-cat">Category *</label>
              <select id="in-cat" name="category" required>
                ${boot.categories.map((c) => `<option value="${esc(c.id)}" ${pre.category === c.id ? "selected" : ""}>${esc(c.label)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label for="in-gate">Gate / Office holding it *</label>
              <select id="in-gate" name="gate" required>
                ${boot.gates.map(([gid, gname]) => `<option value="${esc(gid)}" ${pre.gate === gid ? "selected" : ""}>${esc(gname)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label for="in-at">Time found</label>
              <input id="in-at" name="foundAt" type="datetime-local" value="${esc(localDtVal(Date.now()))}">
            </div>
          </div>
          <div class="field">
            <label for="in-tags">Keywords (comma separated)</label>
            <input id="in-tags" name="tags" type="text" value="${esc(pre.tags || "")}" placeholder="e.g. leather, black, cash">
          </div>
          <div class="field">
            <label for="in-desc">Public description</label>
            <textarea id="in-desc" name="description" maxlength="300" placeholder="Visible details safe to show publicly…"></textarea>
          </div>
          <div class="field">
            <label for="in-secret">Private verification detail (kept hidden from students)</label>
            <input id="in-secret" name="secret" type="text" maxlength="300" placeholder="e.g. photo inside, engraving, lockscreen wallpaper…">
          </div>
          <div class="field">
            <label for="in-photo">Optional photo</label>
            <input id="in-photo" type="file" accept="image/*" data-photo="intake">
            <div id="in-photo-box">${state.intakePhoto ? `<img class="photo-preview" src="${esc(state.intakePhoto)}" alt="Selected item preview">` : ""}</div>
          </div>
          <div class="formerr" id="in-err" hidden></div>
          <div><button type="submit" class="btn primary">Add to inventory</button></div>
        </form>
      </main>`;
  }

  function renderCleanup() {
    const cl = state.cleanup;
    if (!cl) return `<main class="wrap"><p class="muted mono">Loading Min-Heap retention queue…</p></main>`;
    return `
      <main class="wrap">
        <div class="head">
          <h1>Retention cleanup</h1>
          <p class="muted">Backed by a Python Min-Heap ordered by oldest found timestamp so expired items surface first in O(log n).</p>
        </div>

        <div class="panel stack">
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:14px">
            <div class="field" style="flex:1 1 280px">
              <label for="ret-days">Retention limit: <b id="ret-val">${cl.retentionDays}</b> days (30–60 days)</label>
              <input id="ret-days" type="range" min="30" max="60" value="${cl.retentionDays}">
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              <button type="button" class="btn primary" data-act="process-oldest" data-disp="archived" ${cl.due ? "" : "disabled"}>Archive oldest overdue (${cl.due})</button>
              <button type="button" class="btn" data-act="process-oldest" data-disp="donated" ${cl.due ? "" : "disabled"}>Donate oldest overdue</button>
            </div>
          </div>
        </div>

        <div class="panel tight tablewrap">
          <table>
            <caption class="sr-only">Unclaimed items ordered oldest first by the Python retention Min-Heap</caption>
            <thead>
              <tr>
                <th scope="col">ID</th>
                <th scope="col">Item</th>
                <th scope="col">Gate</th>
                <th scope="col" class="num">Age</th>
                <th scope="col">Retention</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              ${cl.queue.map((row) => {
                const pct = Math.min(100, Math.round((row.ageDays / cl.retentionDays) * 100));
                return `
                  <tr>
                    <td class="mono">${esc(row.item.id)}</td>
                    <td><b>${esc(row.item.title)}</b></td>
                    <td>${esc(row.item.gateName)}</td>
                    <td class="num mono">${row.ageDays.toFixed(1)}d</td>
                    <td>
                      <div class="meter ${row.due ? "over" : ""}" aria-label="${pct}% of retention period"><i style="width:${pct}%"></i></div>
                      <span class="small ${row.due ? "mono" : "muted"}">${row.due ? `Overdue by ${row.daysOver.toFixed(1)}d` : `${Math.max(0, cl.retentionDays - row.ageDays).toFixed(1)}d left`}</span>
                    </td>
                    <td>
                      <div style="display:flex;gap:6px;flex-wrap:wrap">
                        <button type="button" class="btn small" data-act="archive-item" data-id="${esc(row.item.id)}" data-disp="archived">Archive</button>
                        <button type="button" class="btn small" data-act="archive-item" data-id="${esc(row.item.id)}" data-disp="donated">Donate</button>
                      </div>
                    </td>
                  </tr>`;
              }).join("")}
            </tbody>
          </table>
        </div>
      </main>`;
  }

  function renderAudit() {
    const aud = state.audit;
    if (!aud) return `<main class="wrap"><p class="muted mono">Loading audit trail…</p></main>`;
    const actions = ["", "ITEM_LOGGED", "ITEM_VERIFIED", "PENDING_REJECTED", "CLAIM_SUBMITTED", "CLAIM_FAILED", "CLAIM_APPROVED", "CLAIM_REJECTED", "ROLLBACK", "ITEM_ARCHIVED", "ITEM_DONATED", "RETENTION_FLAG", "RETENTION_SET", "REPORT_FILED", "REPORT_CLOSED", "MATCH_ALERT"];
    return `
      <main class="wrap">
        <div class="head">
          <h1>Audit log</h1>
          <p class="muted">Append-only chain of custody stored in a Python Singly Linked List (newest entries shown first).</p>
        </div>

        <form class="panel" id="form-audit-filter" style="display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end">
          <div class="field" style="flex:1 1 180px">
            <label for="af-item">Filter by Item ID</label>
            <input id="af-item" type="text" value="${esc(state.auditFilter.itemId)}" placeholder="e.g. I-0004">
          </div>
          <div class="field" style="flex:1 1 200px">
            <label for="af-act">Filter by Action</label>
            <select id="af-act">
              ${actions.map((a) => `<option value="${esc(a)}" ${state.auditFilter.action === a ? "selected" : ""}>${a || "All actions"}</option>`).join("")}
            </select>
          </div>
          <button type="submit" class="btn primary">Apply filter</button>
        </form>

        <div class="panel tight tablewrap">
          <table>
            <caption class="sr-only">Staff and system chain-of-custody audit log entries</caption>
            <thead>
              <tr>
                <th scope="col" class="num">#</th>
                <th scope="col">Time</th>
                <th scope="col">Actor</th>
                <th scope="col">Action</th>
                <th scope="col">Item</th>
                <th scope="col">Detail</th>
              </tr>
            </thead>
            <tbody>
              ${aud.entries.map((e) => `
                <tr>
                  <td class="num mono">${e.seq}</td>
                  <td class="mono">${esc(fmtDate(e.at))}</td>
                  <td>${esc(e.actor)} <span class="muted">(${esc(e.role)})</span></td>
                  <td><span class="op-pill">${esc(e.action)}</span></td>
                  <td class="mono">${esc(e.itemId || "—")}</td>
                  <td>${esc(e.detail)}</td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>
      </main>`;
  }

  function renderAccounts() {
    const data = state.accounts;
    if (!data) return `<main class="wrap"><p class="muted mono">Loading accounts…</p></main>`;
    const ed = state.accountEdit;
    return `
      <main class="wrap">
        <div class="head">
          <h1>Manage login accounts</h1>
          <p class="muted">Add, edit, or remove student and staff accounts here — or edit <code class="mono">${esc(data.file || "backend/accounts.json")}</code> directly in any text editor (Python hot-reloads changes automatically without restarting).</p>
        </div>

        <form class="panel stack" id="form-account">
          <div class="rowtop">
            <h2>${ed ? `Edit account "${esc(ed.username)}"` : "Add new account"}</h2>
            ${ed ? `<button type="button" class="btn small" data-act="cancel-acc-edit">Switch to Add new</button>` : ""}
          </div>
          <div class="grid2">
            <div class="field">
              <label for="ac-user">Username *</label>
              <input id="ac-user" name="username" type="text" required minlength="3" maxlength="24" value="${esc(ed ? ed.username : "")}" ${ed ? "readonly" : ""} placeholder="e.g. maria">
            </div>
            <div class="field">
              <label for="ac-pass">Password ${ed ? "(leave blank to keep current)" : "*"}</label>
              <input id="ac-pass" name="password" type="text" ${ed ? "" : "required"} minlength="4" maxlength="64" placeholder="${ed ? "Unchanged if blank" : "4-64 characters"}">
            </div>
            <div class="field">
              <label for="ac-name">Full name *</label>
              <input id="ac-name" name="name" type="text" required minlength="2" maxlength="60" value="${esc(ed ? ed.name : "")}" placeholder="e.g. Maria Santos">
            </div>
            <div class="field">
              <label for="ac-sid">Student / Staff ID *</label>
              <input id="ac-sid" name="student_id" type="text" required minlength="4" maxlength="16" value="${esc(ed ? ed.student_id : "")}" placeholder="e.g. 24-05555 or STAFF-03">
            </div>
          </div>
          <div class="field" style="max-width:240px">
            <label for="ac-role">Role</label>
            <select id="ac-role" name="role">
              <option value="student" ${!ed || ed.role === "student" ? "selected" : ""}>Student / Employee</option>
              <option value="staff" ${ed && ed.role === "staff" ? "selected" : ""}>Security Staff</option>
            </select>
          </div>
          <div class="formerr" id="ac-err" hidden></div>
          <div><button type="submit" class="btn primary">${ed ? "Save account changes" : "Add account"}</button></div>
        </form>

        <div class="panel tight tablewrap">
          <table>
            <caption class="sr-only">Configured FINDr user accounts stored in backend/accounts.json</caption>
            <thead>
              <tr>
                <th scope="col">Username</th>
                <th scope="col">Name</th>
                <th scope="col">ID</th>
                <th scope="col">Role</th>
                <th scope="col">Password</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              ${data.accounts.map((a) => `
                <tr>
                  <td class="mono"><b>${esc(a.username)}</b></td>
                  <td>${esc(a.name)}</td>
                  <td class="mono">${esc(a.student_id)}</td>
                  <td><span class="badge ${a.role === "staff" ? "b-ok" : "b-done"}">${esc(a.role)}</span></td>
                  <td class="mono">${esc(a.password)}</td>
                  <td>
                    <div style="display:flex;gap:6px;flex-wrap:wrap">
                      <button type="button" class="btn small" data-act="edit-acc" data-user="${esc(a.username)}">Edit</button>
                      ${state.confirmDeleteUser === a.username
                        ? `<button type="button" class="btn danger small" data-act="do-del-acc" data-user="${esc(a.username)}">Confirm delete?</button>
                           <button type="button" class="btn small" data-act="cancel-del-acc">Cancel</button>`
                        : `<button type="button" class="btn danger small" data-act="arm-del-acc" data-user="${esc(a.username)}">Delete</button>`}
                    </div>
                  </td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>
      </main>`;
  }

  // ------------------------------------------------------------------ System Pulse view (100% Python)
  function renderPulse() {
    const p = state.pulse;
    const ps = p.state;
    const tr = p.trace;
    const bm = p.benchmark;
    const st = p.structures;

    if (!ps) return `<main class="wrap"><p class="muted mono">Loading live Python System Pulse…</p></main>`;

    const c = ps.counts;
    const opCats = [
      ["all", "All tabs"], ["search", "Search"], ["report", "Reports"],
      ["desk", "Front desk"], ["intake", "Intake"], ["cleanup", "Cleanup"], ["accounts", "Accounts"],
    ];
    const ops = (ps.ops || []).filter((o) => p.opFilter === "all" || o.tab === p.opFilter);

    // Real-inventory 3-way trace columns
    let traceHtml = "";
    if (tr && tr.items && tr.items.length) {
      const algos = [
        ["linear", "Linear Search", "O(n)"],
        ["jump", "Jump Search", "O(√n)"],
        ["binary", "Binary Search", "O(log n)"],
      ];
      traceHtml = `
        <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end">
          <div class="field" style="flex:1 1 280px">
            <label for="pulse-target">Target item in sorted Python <code class="mono">by_id</code> array (${tr.items.length} items)</label>
            <select id="pulse-target">
              ${tr.items.map((it) => `<option value="${esc(it.id)}" ${!tr.miss && tr.targetId === it.id ? "selected" : ""}>${esc(it.id)} — ${esc(it.title)} (${esc(it.gateName)})</option>`).join("")}
            </select>
          </div>
          <button type="button" class="btn ${tr.miss ? "primary" : ""}" data-act="pulse-miss">${tr.miss ? "Testing absent ID (worst case)" : "Test absent ID (worst case)"}</button>
          <button type="button" class="btn" data-act="pulse-refresh">Refresh live snapshot</button>
        </div>

        ${tr.targetItem ? `
          <div class="callout">
            <span>Tracing real item <b>${esc(tr.targetItem.id)} — ${esc(tr.targetItem.title)}</b> (${esc(tr.targetItem.gateName)} · ${esc(tr.targetItem.categoryLabel)}). Click any cell below to trace a different item.</span>
          </div>` : `
          <div class="callout">
            <span>Tracing absent target <b>${esc(tr.targetId)}</b> (worst-case miss across all ${tr.items.length} searchable items).</span>
          </div>`}

        <div class="labgrid">
          ${algos.map(([key, label, bigO]) => {
            const res = tr.results[key];
            const visited = new Set((res.steps || []).map((s) => (s.index != null ? s.index : (s.mid != null ? s.mid : s.jump_to))).filter((v) => v != null));
            return `
              <div class="panel labcol stack">
                <div class="rowtop">
                  <h3>${label}</h3>
                  <span class="dsa-pill">${bigO}</span>
                </div>
                <p class="mono small">
                  <b>${res.comparisons}</b> comparison${res.comparisons === 1 ? "" : "s"} · ${res.found ? `Found at index ${res.index}` : "Not found (miss)"}
                </p>
                <div class="lab-cells">
                  ${tr.items.map((it, idx) => {
                    const isFound = res.found && res.index === idx;
                    const isHit = visited.has(idx);
                    const cls = isFound ? "lab-cell found" : (isHit ? "lab-cell hit" : "lab-cell");
                    return `<button type="button" class="${cls}" data-act="pulse-pick" data-id="${esc(it.id)}" title="${esc(it.id)} — ${esc(it.title)}">${it.numId}</button>`;
                  }).join("")}
                </div>
              </div>`;
          }).join("")}
        </div>

        ${tr.window ? `
          <div class="panel">
            <h3>Date-Window Range Comparison (Last 7 Days on Sorted <code class="mono">by_time</code>)</h3>
            <p class="small muted" style="margin-top:6px">
              Both algorithms returned the exact same <b>${tr.window.matchedCount}</b> item(s):
              <b class="mono" style="color:var(--brand)">Binary lower/upper bound: ${tr.window.binaryComparisons} comparisons</b> vs.
              <b class="mono" style="color:var(--bad)">Linear scan: ${tr.window.linearComparisons} comparisons</b>.
            </p>
          </div>` : ""}`;
    }

    // Multi-size benchmark table + log-scale bars
    let benchHtml = p.bmLoading
      ? `<p class="muted mono">Running Python benchmark across ${esc(p.sizesInput)}…</p>`
      : `<p class="muted mono">Click "Run Python benchmark" to measure across multiple dataset sizes.</p>`;
    if (bm && bm.rows) {
      const worstRows = bm.rows.filter((r) => r.case === "worst");
      const maxLog = Math.max(1, ...worstRows.map((r) => Math.log10(Math.max(1, r.linear.comparisons) + 1)));
      const pctBar = (v) => Math.max(3, Math.round((Math.log10(Math.max(1, v) + 1) / maxLog) * 86));
      const fmtDur = (cell) => {
        const us = cell && typeof cell.us === "number" ? cell.us : (cell && typeof cell.ms === "number" ? cell.ms * 1000 : 0);
        return us >= 1000 ? `${(us / 1000).toFixed(2)} ms` : `${us.toFixed(1)} µs`;
      };
      benchHtml = `
        <div class="tablewrap">
          <table>
            <caption class="sr-only">Python empirical search comparison across dataset sizes for Linear, Jump, and Binary search</caption>
            <thead>
              <tr>
                <th scope="col" class="num">Size (n)</th>
                <th scope="col">Case</th>
                <th scope="col" class="num">Linear O(n)</th>
                <th scope="col" class="num">Jump O(√n)</th>
                <th scope="col" class="num">Binary O(log n)</th>
                <th scope="col" class="num">Linear / Binary</th>
              </tr>
            </thead>
            <tbody>
              ${bm.rows.map((r) => {
                const ratio = (r.linear.comparisons / Math.max(1, r.binary.comparisons)).toFixed(1);
                return `
                  <tr>
                    <td class="num mono">${r.n.toLocaleString()}</td>
                    <td>${esc(r.case)}</td>
                    <td class="num mono">${r.linear.comparisons} cmp · ${fmtDur(r.linear)}</td>
                    <td class="num mono">${r.jump.comparisons} cmp · ${fmtDur(r.jump)}</td>
                    <td class="num mono"><b>${r.binary.comparisons} cmp</b> · ${fmtDur(r.binary)}</td>
                    <td class="num mono">${ratio}×</td>
                  </tr>`;
              }).join("")}
            </tbody>
          </table>
        </div>
        <div class="stack" style="margin-top:12px">
          <div class="small muted">
            <b>Worst-case comparisons (log scale):</b>
            <span class="key b-lin"></span>Linear
            <span class="key b-jmp"></span>Jump
            <span class="key b-bin"></span>Binary
          </div>
          ${worstRows.map((r) => `
            <div class="barrow">
              <span class="mono">n = ${r.n.toLocaleString()}</span>
              <div class="bars">
                <span class="bar b-lin" style="width:${pctBar(r.linear.comparisons)}%"><i>${r.linear.comparisons}</i></span>
                <span class="bar b-jmp" style="width:${pctBar(r.jump.comparisons)}%"><i>${r.jump.comparisons}</i></span>
                <span class="bar b-bin" style="width:${pctBar(r.binary.comparisons)}%"><i>${r.binary.comparisons}</i></span>
              </div>
            </div>`).join("")}
        </div>`;
    }

    // Live Data Structures Inspector panel
    let dsPanel = "";
    if (p.dsTab === "trie") {
      dsPanel = `
        <div class="stack">
          <div class="strip">
            <span><b>${ps.trie.wordCount}</b>Item Trie words</span>
            <span><b>${ps.trie.reportWordCount}</b>Report Trie words</span>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end">
            <div class="field" style="flex:1 1 220px;max-width:340px">
              <label for="pulse-trie-in">Live Python Trie prefix lookup</label>
              <input id="pulse-trie-in" type="text" value="${esc(p.triePrefix)}" placeholder="Type prefix e.g. bl, umb, calc…">
            </div>
            <button type="button" class="btn small" data-act="pulse-trie-test">Walk Trie</button>
          </div>
          ${p.trieMatches !== null ? `<p class="mono small">Completions: ${p.trieMatches.length ? p.trieMatches.map(esc).join(", ") : "(no prefix match)"}</p>` : ""}
          <div>
            <span class="lbl">Sample indexed words (sorted via Merge Sort)</span>
            <div class="tags" style="margin-top:6px">${(ps.trie.sampleWords || []).map((w) => `<span class="tag">${esc(w)}</span>`).join("")}</div>
          </div>
        </div>`;
    } else if (p.dsTab === "hash") {
      const hs = ps.hash;
      dsPanel = `
        <div class="stack">
          <div class="strip">
            <span><b>${hs.size}</b>Stored items</span>
            <span><b>${hs.buckets}</b>Buckets</span>
            <span><b>${hs.collisions}</b>Collisions</span>
            <span><b>${hs.longestChain}</b>Longest chain</span>
          </div>
          <p class="small muted">Each cell shows bucket index and separate-chaining depth (djb2 hash, auto-resizes above 0.75 load factor).</p>
          <div class="bucket-grid">
            ${(hs.bucketSizes || []).map((sz, i) => `
              <div class="bucket-box ${sz > 1 ? "chain" : sz === 1 ? "used" : ""}" title="Bucket #${i}: ${sz} item(s)">#${i}<br>${sz}</div>`).join("")}
          </div>
        </div>`;
    } else if (p.dsTab === "queues") {
      dsPanel = `
        <div class="grid2">
          <div class="stack">
            <h3>Pending drop-offs FIFO (${ps.queues.pending.length})</h3>
            <ul class="rows panel tight">
              ${ps.queues.pending.length ? ps.queues.pending.map((q) => `
                <li><div class="main"><b>${esc(q.title)}</b><span class="mono small muted">${esc(q.id)} · ${esc(q.gateName)} · ${esc(ago(q.createdAt))}</span></div></li>`).join("")
                : `<li><span class="muted">Queue empty</span></li>`}
            </ul>
          </div>
          <div class="stack">
            <h3>Pending claims FIFO (${ps.queues.claims.length})</h3>
            <ul class="rows panel tight">
              ${ps.queues.claims.length ? ps.queues.claims.map((q) => `
                <li><div class="main"><b>${esc(q.title)}</b><span class="mono small muted">${esc(q.claimId)} on ${esc(q.itemId)} · ${esc(ago(q.at))}</span></div></li>`).join("")
                : `<li><span class="muted">Queue empty</span></li>`}
            </ul>
          </div>
        </div>`;
    } else if (p.dsTab === "heap") {
      dsPanel = `
        <div class="stack">
          <p class="small muted">Python binary Min-Heap ordered by oldest found timestamp (retention threshold: <b>${ps.heap.retentionDays} days</b>).</p>
          <div class="tablewrap">
            <table>
              <caption class="sr-only">Top oldest items in the Python retention Min-Heap</caption>
              <thead><tr><th scope="col">ID</th><th scope="col">Item</th><th scope="col">Gate</th><th scope="col" class="num">Age</th><th scope="col">Status</th></tr></thead>
              <tbody>
                ${(ps.heap.top || []).map((h) => `
                  <tr>
                    <td class="mono">${esc(h.id)}</td>
                    <td><b>${esc(h.title)}</b></td>
                    <td>${esc(h.gateName)}</td>
                    <td class="num mono">${h.ageDays}d</td>
                    <td><span class="badge ${h.due ? "b-bad" : "b-ok"}">${h.due ? `Overdue +${h.daysOver}d` : "Within limit"}</span></td>
                  </tr>`).join("")}
              </tbody>
            </table>
          </div>
        </div>`;
    } else {
      dsPanel = `
        <div class="grid2">
          <div class="stack">
            <h3>LIFO Undo Stack (${ps.stacks.undo.length} recent)</h3>
            <ul class="rows panel tight">
              ${ps.stacks.undo.length ? ps.stacks.undo.map((u) => `
                <li><div class="main"><b>${esc(u.title)}</b><span class="mono small muted">${esc(u.itemId)} · ${esc(u.type || "transition")} (${esc(u.from || "—")} → ${esc(u.to || "—")})</span></div></li>`).join("")
                : `<li><span class="muted">Undo stack is currently empty</span></li>`}
            </ul>
          </div>
          <div class="stack">
            <h3>Audit LinkedList (latest 8)</h3>
            <ul class="rows panel tight">
              ${(ps.stacks.auditRecent || []).map((a) => `
                <li><div class="main"><div><span class="op-pill">${esc(a.action)}</span> <span class="mono">${esc(a.itemId || "—")}</span></div><span class="small muted">seq #${esc(a.seq)} · ${esc(a.role)} · ${esc(ago(a.at))}</span></div></li>`).join("")}
            </ul>
          </div>
        </div>`;
    }

    const dsTabs = [
      ["trie", "Prefix Trie"],
      ["hash", "Chained Hash Table"],
      ["queues", "FIFO Queues"],
      ["heap", "Retention Min-Heap"],
      ["stacks", "Undo Stack & Audit List"],
    ];

    return `
      <main class="wrap">
        <div class="head">
          <h1>System Pulse</h1>
          <p class="muted">Live telemetry, real-inventory algorithm traces, multi-size benchmarks, and trade-off analysis powered 100% by Python (<code class="mono">backend/findr_dsa/</code>).</p>
        </div>

        <section class="panel">
          <div class="strip">
            <span><b>${c.searchable}</b>Searchable</span>
            <span><b>${c.totalItems}</b>Total items</span>
            <span><b>${c.openReports}</b>Open reports</span>
            <span><b>${c.pendingDropoffs}</b>Pending drop-offs</span>
            <span><b>${c.pendingClaims}</b>Pending claims</span>
            <span><b>${c.dueCleanup}</b>Overdue cleanup</span>
            <span><b>${c.undoDepth}</b>Undo stack</span>
            <span><b>${c.auditEntries}</b>Audit entries</span>
            <span><b>${c.accounts}</b>Accounts</span>
          </div>
        </section>

        <section class="sect">
          <header>
            <h2>Live Python activity stream</h2>
            <span class="mono muted">${ps.totalOps} total recorded ops</span>
          </header>
          <div class="chips">
            ${opCats.map(([cid, lbl]) => `
              <button type="button" class="chip" data-opfilter="${cid}" aria-pressed="${p.opFilter === cid}">${lbl}</button>`).join("")}
          </div>
          <div class="panel tight">
            <ul class="pulse-stream">
              ${ops.length ? ops.map((o) => `
                <li>
                  <span class="op-pill">${esc(o.op)}</span>
                  <div>
                    <span>${esc(o.summary)}</span>
                    <div class="small muted">${esc(ago(o.at))} · tab: <button type="button" class="btn ghost small" data-nav="${esc(o.tab === "auth" ? "search" : o.tab)}">${esc(o.tab)}</button></div>
                  </div>
                  <span class="dsa-pill">${esc(o.dsa)}</span>
                </li>`).join("")
                : `<li><span class="muted">No operations in this category yet.</span></li>`}
            </ul>
          </div>
        </section>

        <section class="sect">
          <header>
            <h2>Real-inventory search trace (Linear vs Jump vs Binary)</h2>
            <span class="mono muted">Sorted Python by_id &amp; by_time arrays</span>
          </header>
          ${traceHtml}
        </section>

        <section class="sect">
          <header>
            <h2>Multi-size speed benchmark</h2>
            <span class="mono muted">Equivalent datasets · best / average / worst case</span>
          </header>
          <div class="panel stack">
            <form id="form-benchmark" style="display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end">
              <div class="field" style="flex:1 1 240px;max-width:340px">
                <label for="bm-sizes">Dataset sizes (comma-separated, up to 200,000)</label>
                <input id="bm-sizes" type="text" value="${esc(p.sizesInput)}">
              </div>
              <button type="submit" class="btn primary" ${p.bmLoading ? "disabled" : ""}>${p.bmLoading ? "Running in Python…" : "Run Python benchmark"}</button>
            </form>
            ${benchHtml}
          </div>
        </section>

        ${st ? `
          <section class="sect">
            <header>
              <h2>Algorithm trade-offs &amp; why FINDr uses Binary Search + Merge Sort</h2>
              <span class="mono muted">Complexity, advantages &amp; limitations</span>
            </header>
            <div class="tradeoffs-grid">
              ${(st.tradeoffs || []).map((t) => `
                <article class="tradeoff-card ${t.chosen ? "chosen" : ""}">
                  <div class="rowtop">
                    <h3>${esc(t.name)}</h3>
                    <span class="badge ${t.chosen ? "b-ok" : "b-done"}">${t.chosen ? "USED IN FINDR" : "COMPARED"}</span>
                  </div>
                  <span class="dsa-pill" style="align-self:flex-start">${esc(t.complexity)}</span>
                  <dl>
                    <div><dt>Advantages</dt><dd>${esc(t.advantages)}</dd></div>
                    <div><dt>Limitations</dt><dd>${esc(t.limitations)}</dd></div>
                    <div><dt>Why in FINDr</dt><dd>${esc(t.why_findr)}</dd></div>
                  </dl>
                </article>`).join("")}
            </div>

            <div class="panel tight tablewrap">
              <table>
                <caption class="sr-only">Complete list of Data Structures and Algorithms implemented in backend/findr_dsa</caption>
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    <th scope="col">Kind</th>
                    <th scope="col">Where used in FINDr</th>
                    <th scope="col">Time</th>
                    <th scope="col">Space</th>
                  </tr>
                </thead>
                <tbody>
                  ${(st.structures || []).map((row) => `
                    <tr>
                      <td><b>${esc(row.name)}</b></td>
                      <td><span class="op-pill">${esc(row.kind)}</span></td>
                      <td>${esc(row.where)}</td>
                      <td class="mono">${esc(row.time)}</td>
                      <td class="mono">${esc(row.space)}</td>
                    </tr>`).join("")}
                </tbody>
              </table>
            </div>
          </section>` : ""}

        <section class="sect">
          <header>
            <h2>Live Python data structures inspector</h2>
            <span class="mono muted">Inspect real in-memory backend structures</span>
          </header>
          <div class="tabs" role="tablist" aria-label="Python data structures">
            ${dsTabs.map(([id, label]) => `
              <button type="button" role="tab" aria-selected="${p.dsTab === id ? "true" : "false"}" data-dstab="${id}">${label}</button>`).join("")}
          </div>
          <div class="panel" role="tabpanel">${dsPanel}</div>
        </section>
      </main>`;
  }

  // ------------------------------------------------------------------ Modals
  function renderModal() {
    const m = state.modal;
    if (!m) return "";

    if (m.type === "auth") {
      const tab = m.tab || "login";
      return `
        <div class="scrim" data-scrim="1">
          <div class="modal" role="dialog" aria-modal="true" aria-labelledby="auth-title">
            <header>
              <h2 id="auth-title">${tab === "login" ? "Sign in to FINDr" : "Create student account"}</h2>
              <button type="button" class="btn small" data-act="close-modal" aria-label="Close">✕</button>
            </header>
            <div class="tabs" role="tablist" aria-label="Authentication mode">
              <button type="button" role="tab" aria-selected="${tab === "login" ? "true" : "false"}" data-authtab="login">Sign in</button>
              <button type="button" role="tab" aria-selected="${tab === "signup" ? "true" : "false"}" data-authtab="signup">Create account</button>
            </div>
            ${tab === "login" ? `
              <form class="stack" id="form-login">
                <div class="field">
                  <label for="lg-user">Username</label>
                  <input id="lg-user" name="username" type="text" required autocomplete="username" value="${esc(m.prefillUser || "")}" placeholder="e.g. staff or jamie">
                </div>
                <div class="field">
                  <label for="lg-pass">Password</label>
                  <input id="lg-pass" name="password" type="password" required autocomplete="current-password" value="${esc(m.prefillPass || "")}" placeholder="Enter password">
                </div>
                <div class="formerr" id="auth-err" hidden></div>
                <button type="submit" class="btn primary">Sign in</button>
              </form>
              <div class="stack" style="border-top:1.5px solid var(--line);padding-top:12px">
                <span class="lbl">Quick-fill demo accounts (editable in backend/accounts.json)</span>
                <div class="demo-pills">
                  <button type="button" class="btn small" data-fill-u="staff" data-fill-p="2026">Staff (staff / 2026)</button>
                  <button type="button" class="btn small" data-fill-u="jamie" data-fill-p="1234">Student Jamie (jamie / 1234)</button>
                  <button type="button" class="btn small" data-fill-u="ana" data-fill-p="1234">Student Ana (ana / 1234)</button>
                </div>
              </div>` : `
              <form class="stack" id="form-signup">
                <div class="grid2">
                  <div class="field">
                    <label for="su-user">Username *</label>
                    <input id="su-user" name="username" type="text" required minlength="3" maxlength="24" placeholder="e.g. juan24">
                  </div>
                  <div class="field">
                    <label for="su-pass">Password *</label>
                    <input id="su-pass" name="password" type="password" required minlength="4" maxlength="64" placeholder="4-64 characters">
                  </div>
                </div>
                <div class="grid2">
                  <div class="field">
                    <label for="su-name">Full name *</label>
                    <input id="su-name" name="name" type="text" required minlength="2" maxlength="60" placeholder="e.g. Juan Dela Cruz">
                  </div>
                  <div class="field">
                    <label for="su-sid">Student / Employee ID *</label>
                    <input id="su-sid" name="studentId" type="text" required minlength="4" maxlength="16" placeholder="e.g. 24-08123">
                  </div>
                </div>
                <div class="formerr" id="auth-err" hidden></div>
                <button type="submit" class="btn primary">Create account &amp; sign in</button>
              </form>`}
          </div>
        </div>`;
    }

    if (m.type === "claim" && m.item) {
      return `
        <div class="scrim" data-scrim="1">
          <div class="modal" role="dialog" aria-modal="true" aria-labelledby="claim-title">
            <header>
              <div>
                <span class="mono muted">${esc(m.item.id)} · ${esc(m.item.gateName)}</span>
                <h2 id="claim-title">Claim: ${esc(m.item.title)}</h2>
              </div>
              <button type="button" class="btn small" data-act="close-modal" aria-label="Close">✕</button>
            </header>
            <p class="small muted">Describe a private detail only the real owner would know (contents, stickers, engraving, lock screen). Python verifies it with Levenshtein matching before queuing it for staff.</p>
            <form class="stack" id="form-claim">
              <div class="field">
                <label for="cl-details">Private identifying detail *</label>
                <textarea id="cl-details" name="details" required minlength="8" maxlength="300" placeholder="What is inside, scratched on it, or shown on the screen?"></textarea>
              </div>
              <div class="field">
                <label for="cl-contact">Contact email or phone</label>
                <input id="cl-contact" name="contact" type="text" maxlength="80" placeholder="you@school.edu">
              </div>
              <div class="formerr" id="claim-err" hidden></div>
              <div style="display:flex;gap:8px;justify-content:flex-end">
                <button type="button" class="btn" data-act="close-modal">Cancel</button>
                <button type="submit" class="btn primary">Verify &amp; submit claim</button>
              </div>
            </form>
          </div>
        </div>`;
    }

    if (m.type === "lookalikes") {
      return `
        <div class="scrim" data-scrim="1">
          <div class="modal wide" role="dialog" aria-modal="true" aria-labelledby="la-title">
            <header>
              <h2 id="la-title">Similar items held at campus security</h2>
              <button type="button" class="btn small" data-act="close-modal" aria-label="Close">✕</button>
            </header>
            <p class="small muted">Grouped by Python's title-group HashTable and sorted chronologically via Merge Sort so you can pick the exact match.</p>
            <div class="results">
              ${(m.items || []).map((it, i) => renderTicketCard(it, i)).join("")}
            </div>
          </div>
        </div>`;
    }

    if (m.type === "photo" && m.item) {
      return `
        <div class="scrim" data-scrim="1">
          <div class="modal photo" role="dialog" aria-modal="true" aria-labelledby="ph-title">
            <header>
              <div>
                <span class="mono muted">${esc(m.item.id)} · ${esc(m.item.gateName)}</span>
                <h2 id="ph-title">${esc(m.item.title)}</h2>
              </div>
              <button type="button" class="btn small" data-act="close-modal" aria-label="Close">✕</button>
            </header>
            <img src="${esc(m.item.photo)}" alt="${esc(m.item.title)} — ${esc(m.item.gateName)}" data-modal-photo="1">
            <p class="muted small" id="ph-fallback" hidden>Image could not be loaded (offline or blocked by network).</p>
          </div>
        </div>`;
    }

    return "";
  }

  // ------------------------------------------------------------------ master render
  function render() {
    if (!state.boot) return;
    let body = "";
    if (state.view === "search") body = renderSearch();
    else if (state.view === "report") body = renderReport();
    else if (state.view === "found") body = renderFound();
    else if (state.view === "activity") body = renderActivity();
    else if (state.view === "desk") body = renderDesk();
    else if (state.view === "intake") body = renderIntake();
    else if (state.view === "cleanup") body = renderCleanup();
    else if (state.view === "audit") body = renderAudit();
    else if (state.view === "accounts") body = renderAccounts();
    else if (state.view === "pulse") body = renderPulse();

    // Preserve active search input focus & selection when updating search results
    const active = document.activeElement;
    const keepFocusId = active && active.id === "q-input" ? "q-input" : null;
    const selStart = keepFocusId ? active.selectionStart : null;
    const selEnd = keepFocusId ? active.selectionEnd : null;

    $app.innerHTML = renderHeader() + body + renderFooter() + renderModal();

    if (keepFocusId) {
      const el = document.getElementById(keepFocusId);
      if (el) {
        el.focus();
        if (selStart != null && selEnd != null) {
          try { el.setSelectionRange(selStart, selEnd); } catch (_) {}
        }
      }
    }
  }

  // ------------------------------------------------------------------ find cached item helper
  function findVisibleItem(id) {
    if (state.search.data) {
      const hit = (state.search.data.results || []).find((r) => r.item.id === id);
      if (hit) return hit.item;
    }
    if (state.activity) {
      for (const rep of state.activity.reports) {
        const hit = rep.alerts.find((a) => a.item.id === id);
        if (hit) return hit.item;
      }
    }
    if (state.reportResult) {
      const hit = (state.reportResult.matches || []).find((m) => m.item.id === id);
      if (hit) return hit.item;
    }
    if (state.modal && state.modal.type === "lookalikes") {
      const hit = (state.modal.items || []).find((it) => it.id === id);
      if (hit) return hit;
    }
    return null;
  }

  // ------------------------------------------------------------------ global event delegation
  // Capture broken photos and swap cleanly to the color initial tile
  document.addEventListener("error", (e) => {
    const img = e.target;
    if (!img || img.tagName !== "IMG") return;
    if (img.dataset.fallback) {
      const btn = img.closest(".zoom");
      if (btn) {
        btn.hidden = true;
        const tile = btn.nextElementSibling;
        if (tile && tile.classList.contains("tile")) tile.hidden = false;
      }
    } else if (img.dataset.modalPhoto) {
      img.hidden = true;
      const fb = document.getElementById("ph-fallback");
      if (fb) fb.hidden = false;
    }
  }, true);

  document.addEventListener("click", async (e) => {
    const scrim = e.target.closest("[data-scrim]");
    if (scrim && e.target === scrim) return closeModal();

    const sug = e.target.closest("[data-sug]");
    if (sug) {
      clearTimeout(suggestTimer);
      clearTimeout(searchTimer);
      state.search.q = sug.dataset.sug;
      state.search.suggestions = [];
      state.search.sugIndex = -1;
      await loadSearch(false);
      return;
    }

    const nav = e.target.closest("[data-nav]");
    if (nav) {
      state.foundResult = null;
      state.reportResult = null;
      state.prefillFound = null;
      await go(nav.dataset.nav);
      return;
    }

    const boardBtn = e.target.closest("[data-board]");
    if (boardBtn) {
      state.search.board = boardBtn.dataset.board;
      await loadSearch(true);
      return;
    }

    const catBtn = e.target.closest(".chip[data-cat]");
    if (catBtn) {
      state.search.category = catBtn.dataset.cat;
      await loadSearch(false);
      return;
    }

    const opBtn = e.target.closest("[data-opfilter]");
    if (opBtn) {
      state.pulse.opFilter = opBtn.dataset.opfilter;
      render();
      return;
    }

    const dsBtn = e.target.closest("[data-dstab]");
    if (dsBtn) {
      state.pulse.dsTab = dsBtn.dataset.dstab;
      render();
      return;
    }

    const authTab = e.target.closest("[data-authtab]");
    if (authTab && state.modal && state.modal.type === "auth") {
      state.modal.tab = authTab.dataset.authtab;
      render();
      return;
    }

    const fillBtn = e.target.closest("[data-fill-u]");
    if (fillBtn) {
      const u = document.getElementById("lg-user");
      const p = document.getElementById("lg-pass");
      if (u) u.value = fillBtn.dataset.fillU;
      if (p) p.value = fillBtn.dataset.fillP;
      return;
    }

    const actEl = e.target.closest("[data-act]");
    if (!actEl) return;
    const act = actEl.dataset.act;

    try {
      if (act === "close-modal") return closeModal();
      if (act === "open-auth") return openModal({ type: "auth", tab: "login" });

      if (act === "logout") {
        await api("POST", "/api/auth/logout", {});
        state.token = "";
        sessionStorage.removeItem("findr_token");
        await refreshBootstrap();
        toast("Signed out.");
        return go("search", { silent: true });
      }

      if (act === "toggle-theme") {
        applyTheme(currentTheme() === "dark" ? "light" : "dark");
        render();
        return;
      }

      if (act === "use-dym") {
        state.search.q = actEl.dataset.q;
        await loadSearch(false);
        return;
      }

      if (act === "clear-filters") {
        clearTimeout(suggestTimer);
        clearTimeout(searchTimer);
        state.search.q = "";
        state.search.suggestions = [];
        state.search.category = "";
        state.search.gate = "";
        state.search.when = "";
        state.search.board = "all";
        await loadSearch(true);
        return;
      }

      if (act === "zoom") {
        const it = findVisibleItem(actEl.dataset.id);
        if (!it || !it.photo) return;
        return openModal({ type: "photo", item: it });
      }

      if (act === "lookalikes") {
        const res = await api("GET", `/api/items/${encodeURIComponent(actEl.dataset.id)}/lookalikes`);
        return openModal({ type: "lookalikes", items: res.items || [] });
      }

      if (act === "open-claim") {
        const user = state.boot && state.boot.user;
        const it = findVisibleItem(actEl.dataset.id);
        if (!it) return;
        if (!user) return openModal({ type: "auth", tab: "login", claimAfter: it });
        if (user.role !== "student") return toast("Only student/employee accounts can submit claims.", true);
        return openModal({ type: "claim", item: it });
      }

      if (act === "found-like") {
        state.foundResult = null;
        state.prefillFound = {
          reportId: actEl.dataset.id || "",
          title: actEl.dataset.title || "",
          category: actEl.dataset.category || "",
          gate: actEl.dataset.gate || "",
          tags: actEl.dataset.tags || "",
        };
        const user = state.boot && state.boot.user;
        if (!user) return openModal({ type: "auth", tab: "login", next: "found" });
        if (user.role === "staff") return go("intake");
        return go("found");
      }

      if (act === "clear-prefill") {
        state.prefillFound = null;
        render();
        return;
      }

      if (act === "close-report") {
        await api("POST", `/api/reports/${encodeURIComponent(actEl.dataset.id)}/close`, {});
        toast("Missing report closed.");
        await loadActivity();
        render();
        return;
      }

      if (act === "receive") {
        const res = await api("POST", "/api/desk/receive", { idOrCode: actEl.dataset.id });
        toast(`Received ${res.item.id} into searchable inventory (${res.alerts} match alert(s)).`);
        await loadDesk();
        render();
        return;
      }

      if (act === "reject-pending") {
        await api("POST", "/api/desk/reject-pending", { itemId: actEl.dataset.id, reason: "rejected at front desk" });
        toast("Pending submission rejected.");
        await loadDesk();
        render();
        return;
      }

      if (act === "approve-claim") {
        const res = await api("POST", `/api/desk/claims/${encodeURIComponent(actEl.dataset.id)}/approve`, {});
        toast(`Approved claim — ${res.item.id} released to owner.`);
        await loadDesk();
        render();
        return;
      }

      if (act === "reject-claim") {
        await api("POST", `/api/desk/claims/${encodeURIComponent(actEl.dataset.id)}/reject`, { reason: "did not pass desk check" });
        toast("Claim rejected; item returned to Unclaimed.");
        await loadDesk();
        render();
        return;
      }

      if (act === "undo") {
        const res = await api("POST", "/api/desk/undo", {});
        toast(`Rolled back ${res.item.id} to ${res.item.statusLabel}.`);
        await loadDesk();
        render();
        return;
      }

      if (act === "archive-item") {
        const res = await api("POST", "/api/cleanup/archive", { itemId: actEl.dataset.id, disposition: actEl.dataset.disp });
        toast(`${res.item.id} marked ${actEl.dataset.disp}.`);
        await loadCleanup();
        render();
        return;
      }

      if (act === "process-oldest") {
        const res = await api("POST", "/api/cleanup/process-oldest", { disposition: actEl.dataset.disp });
        toast(`Oldest overdue item ${res.item.id} ${actEl.dataset.disp}.`);
        await loadCleanup();
        render();
        return;
      }

      if (act === "edit-acc") {
        const found = (state.accounts.accounts || []).find((a) => a.username === actEl.dataset.user);
        if (found) {
          state.accountEdit = { ...found };
          render();
          window.scrollTo({ top: 0, behavior: "smooth" });
        }
        return;
      }

      if (act === "cancel-acc-edit") {
        state.accountEdit = null;
        render();
        return;
      }

      if (act === "arm-del-acc") {
        state.confirmDeleteUser = actEl.dataset.user;
        render();
        return;
      }

      if (act === "cancel-del-acc") {
        state.confirmDeleteUser = "";
        render();
        return;
      }

      if (act === "do-del-acc") {
        await api("DELETE", `/api/accounts/${encodeURIComponent(actEl.dataset.user)}`);
        state.confirmDeleteUser = "";
        if (state.accountEdit && state.accountEdit.username === actEl.dataset.user) state.accountEdit = null;
        toast(`Deleted account "${actEl.dataset.user}".`);
        await loadAccounts();
        render();
        return;
      }

      if (act === "arm-reset") {
        state.confirmReset = true;
        render();
        return;
      }

      if (act === "cancel-reset") {
        state.confirmReset = false;
        render();
        return;
      }

      if (act === "do-reset") {
        await api("POST", "/api/reset", {});
        state.confirmReset = false;
        await refreshBootstrap();
        toast("Demo catalog reset to 60 items & 18 reports (accounts preserved).");
        return go(state.view, { silent: true });
      }

      if (act === "pulse-pick") {
        state.pulse.miss = false;
        state.pulse.targetId = actEl.dataset.id;
        await loadPulse(false);
        return;
      }

      if (act === "pulse-miss") {
        state.pulse.miss = !state.pulse.miss;
        await loadPulse(false);
        return;
      }

      if (act === "pulse-refresh") {
        await loadPulse(false);
        return;
      }

      if (act === "pulse-trie-test") {
        const inp = document.getElementById("pulse-trie-in");
        const val = inp ? inp.value : state.pulse.triePrefix;
        state.pulse.triePrefix = val;
        const res = await api("GET", `/api/suggest?silent=1&q=${encodeURIComponent(val)}`);
        state.pulse.trieMatches = res.suggestions || [];
        render();
        return;
      }
    } catch (err) {
      toast(err.message, true);
    }
  });

  document.addEventListener("input", (e) => {
    const t = e.target;
    if (!t) return;
    if (t.id === "q-input") {
      state.search.q = t.value;
      clearTimeout(searchTimer);
      clearTimeout(suggestTimer);
      if (t.value.trim().length >= 1) {
        suggestTimer = setTimeout(async () => {
          try {
            const res = await api("GET", `/api/suggest?q=${encodeURIComponent(t.value)}`);
            state.search.suggestions = res.suggestions || [];
            state.search.sugIndex = -1;
            render();
          } catch (_) {}
        }, 120);
      } else {
        state.search.suggestions = [];
      }
      searchTimer = setTimeout(() => loadSearch(false), 200);
    } else if (t.id === "ret-days") {
      const lbl = document.getElementById("ret-val");
      if (lbl) lbl.textContent = t.value;
    } else if (t.id === "bm-sizes") {
      state.pulse.sizesInput = t.value;
    } else if (t.id === "pulse-trie-in") {
      state.pulse.triePrefix = t.value;
    }
  });

  document.addEventListener("change", async (e) => {
    const t = e.target;
    if (!t) return;
    try {
      if (t.id === "f-gate") { state.search.gate = t.value; await loadSearch(false); }
      else if (t.id === "f-when") { state.search.when = t.value; await loadSearch(false); }
      else if (t.id === "f-sort") { state.search.sort = t.value; await loadSearch(false); }
      else if (t.id === "f-algo") { state.search.algo = t.value; await loadSearch(false); }
      else if (t.id === "desk-gate") { state.deskGate = t.value; await loadDesk(); render(); }
      else if (t.id === "ret-days") {
        await api("POST", "/api/cleanup/retention", { days: Number(t.value) });
        toast(`Retention limit updated to ${t.value} days.`);
        await loadCleanup();
        render();
      } else if (t.id === "pulse-target") {
        state.pulse.miss = false;
        state.pulse.targetId = t.value;
        await loadPulse(false);
      } else if (t.dataset && t.dataset.photo) {
        const file = t.files && t.files[0];
        if (!file) return;
        const dataUrl = await resizePhoto(file);
        const boxId = t.dataset.photo === "found" ? "fnd-photo-box" : "in-photo-box";
        if (t.dataset.photo === "found") state.foundPhoto = dataUrl;
        else state.intakePhoto = dataUrl;
        const box = document.getElementById(boxId);
        if (box) box.innerHTML = `<img class="photo-preview" src="${esc(dataUrl)}" alt="Selected item preview">`;
      }
    } catch (err) {
      toast(err.message, true);
    }
  });

  document.addEventListener("keydown", async (e) => {
    if (e.key === "Escape") {
      if (state.modal) return closeModal();
      if (state.search.suggestions.length) {
        state.search.suggestions = [];
        render();
      }
      return;
    }
    if (e.target && e.target.getAttribute && e.target.getAttribute("role") === "tab" && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
      const list = e.target.closest('[role="tablist"]');
      if (list) {
        const tabs = Array.from(list.querySelectorAll('[role="tab"]'));
        const idx = tabs.indexOf(e.target);
        if (idx >= 0 && tabs.length > 1) {
          e.preventDefault();
          const next = tabs[(idx + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
          const dsKey = next.dataset.dstab;
          const authKey = next.dataset.authtab;
          next.click();
          const sel = dsKey ? `[data-dstab="${dsKey}"]` : (authKey ? `[data-authtab="${authKey}"]` : null);
          const fresh = sel ? document.querySelector(sel) : null;
          if (fresh) fresh.focus();
        }
      }
      return;
    }
    if (e.target && e.target.id === "q-input" && state.search.suggestions.length) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        state.search.sugIndex = (state.search.sugIndex + 1) % state.search.suggestions.length;
        render();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        state.search.sugIndex = (state.search.sugIndex - 1 + state.search.suggestions.length) % state.search.suggestions.length;
        render();
      } else if (e.key === "Enter" && state.search.sugIndex >= 0) {
        e.preventDefault();
        state.search.q = state.search.suggestions[state.search.sugIndex];
        state.search.suggestions = [];
        state.search.sugIndex = -1;
        await loadSearch(false);
      }
    }
  });

  document.addEventListener("submit", async (e) => {
    const f = e.target;
    if (!f || !f.id) return;
    e.preventDefault();
    const fd = new FormData(f);

    try {
      if (f.id === "form-login") {
        const errBox = document.getElementById("auth-err");
        try {
          const res = await api("POST", "/api/auth/login", {
            username: fd.get("username"),
            password: fd.get("password"),
          });
          state.token = res.token;
          sessionStorage.setItem("findr_token", res.token);
          const next = state.modal && state.modal.next;
          const claimAfter = state.modal && state.modal.claimAfter;
          state.modal = null;
          await refreshBootstrap();
          toast(`Signed in as ${res.name} (${res.role}).`);
          if (claimAfter && res.role === "student") return openModal({ type: "claim", item: claimAfter });
          if (next === "found" && res.role === "staff") return go("intake");
          if (next && allowedFor(next)) return go(next);
          return go(res.role === "staff" ? "desk" : "search", { silent: true });
        } catch (err) {
          if (errBox) { errBox.textContent = err.message; errBox.hidden = false; }
        }
        return;
      }

      if (f.id === "form-signup") {
        const errBox = document.getElementById("auth-err");
        try {
          const res = await api("POST", "/api/auth/signup", {
            username: fd.get("username"),
            password: fd.get("password"),
            name: fd.get("name"),
            studentId: fd.get("studentId"),
          });
          state.token = res.token;
          sessionStorage.setItem("findr_token", res.token);
          const next = state.modal && state.modal.next;
          const claimAfter = state.modal && state.modal.claimAfter;
          state.modal = null;
          await refreshBootstrap();
          toast(`Welcome, ${res.name}! Account saved to backend/accounts.json.`);
          if (claimAfter) return openModal({ type: "claim", item: claimAfter });
          if (next && allowedFor(next)) return go(next);
          return go("search", { silent: true });
        } catch (err) {
          if (errBox) { errBox.textContent = err.message; errBox.hidden = false; }
        }
        return;
      }

      if (f.id === "form-claim" && state.modal && state.modal.item) {
        const errBox = document.getElementById("claim-err");
        try {
          const res = await api("POST", "/api/claims", {
            itemId: state.modal.item.id,
            details: fd.get("details"),
            contact: fd.get("contact"),
          });
          if (!res.ok) {
            if (errBox) {
              errBox.textContent = `${res.message} (${res.attemptsLeft} attempt(s) left)`;
              errBox.hidden = false;
            }
            return;
          }
          state.modal = null;
          toast(`Claim ${res.claim.id} submitted for staff review.`);
          await refreshBootstrap();
          await loadSearch(true);
        } catch (err) {
          if (errBox) { errBox.textContent = err.message; errBox.hidden = false; }
        }
        return;
      }

      if (f.id === "form-report") {
        const errBox = document.getElementById("rep-err");
        try {
          const lostRaw = fd.get("lostAt");
          const res = await api("POST", "/api/reports", {
            title: fd.get("title"),
            category: fd.get("category"),
            gate: fd.get("gate"),
            tags: fd.get("tags"),
            description: fd.get("description"),
            contact: fd.get("contact"),
            lostAt: lostRaw ? new Date(lostRaw).getTime() : Date.now(),
          });
          state.reportResult = res;
          await refreshBootstrap();
          toast(`Missing report ${res.report.id} filed.`);
          render();
          if (window.scrollTo) window.scrollTo(0, 0);
        } catch (err) {
          if (errBox) { errBox.textContent = err.message; errBox.hidden = false; }
        }
        return;
      }

      if (f.id === "form-found") {
        const errBox = document.getElementById("fnd-err");
        try {
          const foundRaw = fd.get("foundAt");
          const res = await api("POST", "/api/items", {
            title: fd.get("title"),
            category: fd.get("category"),
            gate: fd.get("gate"),
            tags: fd.get("tags"),
            description: fd.get("description"),
            secret: fd.get("secret"),
            website: fd.get("website"),
            photo: state.foundPhoto || null,
            foundAt: foundRaw ? new Date(foundRaw).getTime() : Date.now(),
          });
          state.foundResult = res;
          state.foundPhoto = "";
          state.prefillFound = null;
          await refreshBootstrap();
          toast(`Drop-off code ${res.item.code} generated!`);
          render();
          if (window.scrollTo) window.scrollTo(0, 0);
        } catch (err) {
          if (errBox) { errBox.textContent = err.message; errBox.hidden = false; }
        }
        return;
      }

      if (f.id === "form-intake") {
        const errBox = document.getElementById("in-err");
        try {
          const foundRaw = fd.get("foundAt");
          const res = await api("POST", "/api/items", {
            title: fd.get("title"),
            category: fd.get("category"),
            gate: fd.get("gate"),
            tags: fd.get("tags"),
            description: fd.get("description"),
            secret: fd.get("secret"),
            photo: state.intakePhoto || null,
            foundAt: foundRaw ? new Date(foundRaw).getTime() : Date.now(),
          });
          state.intakePhoto = "";
          state.prefillFound = null;
          await refreshBootstrap();
          toast(`Logged ${res.item.id} directly to searchable inventory (${res.alerts} match alert(s)).`);
          return go("search", { silent: true });
        } catch (err) {
          if (errBox) { errBox.textContent = err.message; errBox.hidden = false; }
        }
        return;
      }

      if (f.id === "form-quick-receive") {
        const res = await api("POST", "/api/desk/receive", {
          idOrCode: fd.get("idOrCode"),
          secret: fd.get("secret"),
        });
        toast(`Confirmed drop-off ${res.item.id} (${res.alerts} alert(s)).`);
        await loadDesk();
        render();
        return;
      }

      if (f.id === "form-audit-filter") {
        state.auditFilter = {
          itemId: document.getElementById("af-item").value,
          action: document.getElementById("af-act").value,
        };
        await loadAudit();
        render();
        return;
      }

      if (f.id === "form-account") {
        const errBox = document.getElementById("ac-err");
        try {
          const payload = {
            username: fd.get("username"),
            password: fd.get("password"),
            name: fd.get("name"),
            student_id: fd.get("student_id"),
            role: fd.get("role"),
          };
          if (state.accountEdit) {
            await api("PUT", `/api/accounts/${encodeURIComponent(state.accountEdit.username)}`, payload);
            toast(`Updated account "${state.accountEdit.username}".`);
          } else {
            await api("POST", "/api/accounts", payload);
            toast(`Created account "${payload.username}".`);
          }
          state.accountEdit = null;
          await loadAccounts();
          render();
        } catch (err) {
          if (errBox) { errBox.textContent = err.message; errBox.hidden = false; }
        }
        return;
      }

      if (f.id === "form-benchmark") {
        await runPulseBenchmark();
        return;
      }
    } catch (err) {
      toast(err.message, true);
    }
  });

  window.addEventListener("hashchange", () => {
    const h = (location.hash || "#search").slice(1);
    if (h !== state.view) go(h, { noHash: true, silent: true });
  });

  // ------------------------------------------------------------------ boot
  (async function init() {
    const savedTheme = localStorage.getItem("findr_theme");
    if (savedTheme === "dark" || savedTheme === "light") applyTheme(savedTheme);
    try {
      await refreshBootstrap();
      const initial = (location.hash || "#search").slice(1) || "search";
      await go(initial, { silent: true });
    } catch (err) {
      $app.innerHTML = `<div class="wrap" style="padding-top:48px"><div class="panel stack"><h2>Could not reach FINDr Python backend</h2><p class="muted">${esc(err.message)}</p><p class="small">Make sure the server is running with <code class="mono">python3 app.py</code>.</p></div></div>`;
    }
  })();
})();
