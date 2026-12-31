window.app = {
  qs(selector, root = document) {
    return root.querySelector(selector);
  },
  qsa(selector, root = document) {
    return [...root.querySelectorAll(selector)];
  },
  escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  },
  async api(url, options = {}) {
    const normalized = { ...options };
    const finishActivity = normalized.activity === false || /\/keep-alive$/.test(url)
      ? () => {} : this.beginActivity();
    delete normalized.activity;
    try {
      if (normalized.body && typeof normalized.body !== "string") {
        normalized.body = JSON.stringify(normalized.body);
      }
      const response = await fetch(url, {
        headers: { "Content-Type": "application/json", ...(options.headers || {}) },
        ...normalized,
      });
      if (!response.ok) {
        let message = `${response.status} ${response.statusText}`;
        let payload = null;
        try {
          payload = await response.json();
          const detail = payload?.detail || payload?.message;
          message = typeof detail === "string" ? detail : (detail?.message || message);
        } catch (_error) {
          // Keep HTTP status as the fallback.
        }
        const error = new Error(message);
        error.status = response.status;
        error.payload = payload;
        throw error;
      }
      return await response.json();
    } finally {
      // Concurrent requests share feedback until the last response body is consumed.
      finishActivity();
    }
  },
  beginActivity() {
    this._activeRequests = (this._activeRequests || 0) + 1;
    if (this._activeRequests === 1) {
      this._activityTimer = window.setTimeout(() => {
        const indicator = document.getElementById("pageActivity");
        if (indicator && this._activeRequests > 0) indicator.hidden = false;
      }, 180);
    }
    let finished = false;
    return () => {
      if (finished) return;
      finished = true;
      this._activeRequests -= 1;
      if (this._activeRequests === 0) {
        window.clearTimeout(this._activityTimer);
        const indicator = document.getElementById("pageActivity");
        if (indicator) indicator.hidden = true;
      }
    };
  },
  requestData(url, options = {}) {
    return this.api(url, options);
  },
  text(value) {
    return value === null || value === undefined || value === "" ? "--" : String(value);
  },
  formatMoney(value) {
    const number = Number(value || 0);
    if (!Number.isFinite(number)) return "--";
    return number.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  },
  formatBytes(value) {
    const size = Number(value || 0);
    if (!Number.isFinite(size) || size <= 0) return "--";
    if (size < 1024) return `${size} B`;
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
    return `${(size / 1024 / 1024).toFixed(1)} MB`;
  },
  toneFromStatus(value) {
    const text = String(value || "");
    if (/部分开具/.test(text)) return "partial";
    if (/未开具/.test(text)) return "pending";
    if (/已识别|运行|ready|fresh|通过|成功|已连接|已核定|已开具/.test(text)) return "success";
    if (/待|重复|pending|review|重连|警告/.test(text)) return "warning";
    if (/失败|错误|断开|not_generated/.test(text)) return "danger";
    return "muted";
  },
  statusPill(label, tone = "muted") {
    return `<span class="status-pill status-pill--${tone}">${this.escapeHtml(label)}</span>`;
  },
  setServiceStatus(labelEl, tone, message) {
    if (!labelEl) return;
    labelEl.className = `service-status service-status--${tone || "muted"}`;
    labelEl.textContent = message || "";
  },
  setBanner(el, tone, message) {
    if (!el) return;
    el.className = `banner banner--${tone || "muted"}`;
    el.textContent = message || "";
    el.hidden = !message;
  },
  setBusy(button, busy, label) {
    if (!button) return;
    if (busy) {
      if (button.dataset.busy === "true") return;
      this._busyButtons ||= new WeakMap();
      this._busyButtons.set(button, {
        disabled: button.disabled,
        inlineSize: button.style.inlineSize,
        blockSize: button.style.blockSize,
        nodes: [...button.childNodes],
      });
      const bounds = button.getBoundingClientRect();
      if (bounds.width && bounds.height) {
        button.style.inlineSize = `${Math.ceil(bounds.width)}px`;
        button.style.blockSize = `${Math.ceil(bounds.height)}px`;
      }
      button.dataset.busy = "true";
      button.setAttribute("aria-busy", "true");
      button.disabled = true;
      if (label) button.dataset.originalText = button.textContent || "";
      if (label) button.textContent = label;
    } else {
      const saved = this._busyButtons?.get(button);
      button.dataset.busy = "false";
      button.removeAttribute("aria-busy");
      if (saved) {
        button.disabled = saved.disabled;
        button.style.inlineSize = saved.inlineSize;
        button.style.blockSize = saved.blockSize;
        button.replaceChildren(...saved.nodes);
        delete button.dataset.originalText;
        this._busyButtons.delete(button);
      }
    }
  },
  skinItems(payload) {
    if (Array.isArray(payload)) return payload;
    if (Array.isArray(payload?.skins)) return payload.skins;
    if (Array.isArray(payload?.items)) return payload.items;
    if (Array.isArray(payload?.available_skins)) return payload.available_skins;
    return [];
  },
  skinId(skin) {
    return String(skin?.id ?? skin?.skin_id ?? skin?.key ?? "").trim();
  },
  skinName(skin) {
    return String(skin?.name ?? skin?.display_name ?? skin?.title ?? this.skinId(skin) ?? "").trim();
  },
  activeSkinId(payload) {
    const active = payload?.active_skin ?? payload?.active ?? payload?.current_skin ?? null;
    if (typeof active === "string") return active.trim();
    return String(payload?.active_skin_id ?? payload?.activeSkinId ?? payload?.enabled_skin_id ?? payload?.current_skin_id ?? active?.id ?? active?.skin_id ?? "").trim();
  },
  isSkinActive(skin, payload) {
    const id = this.skinId(skin);
    return Boolean(skin?.active || skin?.enabled || skin?.is_active || (id && id === this.activeSkinId(payload)));
  },
  isSkinReadOnly(skin) {
    return Boolean(skin?.read_only || skin?.readonly || skin?.built_in || skin?.builtin || skin?.source === "built-in" || skin?.source === "builtin");
  },
  skinCssHref(skin, payload = {}) {
    const explicit = skin?.css_url ?? skin?.cssUrl ?? skin?.stylesheet_url ?? skin?.stylesheet ?? skin?.href ?? skin?.url ?? "";
    if (explicit) return String(explicit);
    const activeHref = payload?.active_css_url ?? payload?.activeCssUrl ?? "";
    if (activeHref && (!skin || this.isSkinActive(skin, payload))) return String(activeHref);
    if (this.skinId(skin) === "animal-island") return "/static/skins/animal-island/skin.css";
    return "";
  },
  safeSkinClass(skinId) {
    const slug = String(skinId || "").toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "");
    return slug ? `skin-${slug}` : "";
  },
  skinBypassRequested() {
    const params = new URLSearchParams(window.location.search || "");
    return ["1", "true", "yes", "on"].includes(String(params.get("no_skin") || "").toLowerCase());
  },
  workspaceSkinIsolated(id) {
    return !!id && String(document.documentElement.dataset.workspaceIsolatedSkins || "").split(" ").includes(id);
  },
  hydrateServerSkin() {
    if (document.body?.dataset.page === "backend") return null;
    if (this.skinBypassRequested()) {
      this.clearSkin();
      return null;
    }
    const link = document.getElementById("activeSkinStylesheet");
    if (!link) {
      this.clearSkin();
      return null;
    }
    const href = String(link.getAttribute("href") || "").trim();
    const id = String(link.dataset.skinId || "").trim();
    if (this.workspaceSkinIsolated(id)) { this.clearSkin(); return null; }
    if (!href || !id) return null;
    document.documentElement.dataset.activeSkin = id;
    const body = document.body;
    if (body) {
      if (body.dataset.skinClass) body.classList.remove(body.dataset.skinClass);
      const className = this.safeSkinClass(id);
      if (className) {
        body.classList.add(className);
        body.dataset.skinClass = className;
      }
      body.dataset.activeSkin = id;
    }
    document.dispatchEvent(new CustomEvent("app:skin-applied"));
    return { id, stylesheet_url: href };
  },
  clearSkin() {
    const link = document.getElementById("activeSkinStylesheet");
    if (link) link.remove();
    const body = document.body;
    if (body?.dataset.skinClass) body.classList.remove(body.dataset.skinClass);
    if (body) {
      delete body.dataset.skinClass;
      delete body.dataset.activeSkin;
    }
    delete document.documentElement.dataset.activeSkin;
    document.dispatchEvent(new CustomEvent("app:skin-applied"));
  },
  applySkinPayload(payload) {
    if (document.body?.dataset.page === "backend") return null;
    if (this.skinBypassRequested()) {
      this.clearSkin();
      return null;
    }
    const items = this.skinItems(payload);
    const activeId = this.activeSkinId(payload);
    const activeObject = payload?.active_skin ?? payload?.active ?? payload?.current_skin ?? null;
    const activeHref = payload?.active_css_url ?? payload?.activeCssUrl ?? "";
    const active = items.find((skin) => this.isSkinActive(skin, payload))
      || items.find((skin) => this.skinId(skin) && this.skinId(skin) === activeId)
      || (activeObject && typeof activeObject === "object" ? activeObject : null)
      || (activeId && activeHref ? { id: activeId, stylesheet_url: activeHref } : null);
    const href = this.skinCssHref(active, payload);
    const id = this.skinId(active) || activeId;
    // Embedded modules consume the workspace's policy on every read-back, not just
    // first paint; saved standalone preferences and business drafts remain intact.
    if (this.workspaceSkinIsolated(id)) { this.clearSkin(); return null; }
    if (!active || !href || !id) {
      this.clearSkin();
      return null;
    }
    let link = document.getElementById("activeSkinStylesheet");
    if (!link) {
      link = document.createElement("link");
      link.id = "activeSkinStylesheet";
      link.rel = "stylesheet";
      document.head.appendChild(link);
    }
    if (link.getAttribute("href") !== href) link.setAttribute("href", href);
    link.dataset.skinId = id;
    document.documentElement.dataset.activeSkin = id;
    const body = document.body;
    if (body) {
      if (body.dataset.skinClass) body.classList.remove(body.dataset.skinClass);
      const className = this.safeSkinClass(id);
      if (className) {
        body.classList.add(className);
        body.dataset.skinClass = className;
      }
      body.dataset.activeSkin = id;
    }
    document.dispatchEvent(new CustomEvent("app:skin-applied"));
    return active;
  },
  async loadCurrentSkin(options = {}) {
    if (document.body?.dataset.page === "backend") return null;
    if (this.skinBypassRequested()) {
      this.clearSkin();
      return null;
    }
    const hydrated = this.hydrateServerSkin();
    if (hydrated || options.fetchIfMissing === false) return hydrated;
    try {
      const payload = await this.api("/api/v1/skins");
      return this.applySkinPayload(payload);
    } catch (_error) {
      if (!document.getElementById("activeSkinStylesheet")) this.clearSkin();
      return null;
    }
  },
  renderTable(table, rows, columns) {
    const thead = table.querySelector("thead");
    const tbody = table.querySelector("tbody");
    thead.innerHTML = `<tr>${columns.map((c) => `<th>${this.escapeHtml(c.label)}</th>`).join("")}</tr>`;
    tbody.innerHTML = rows.length
      ? rows.map((row) => `<tr>${columns.map((c) => `<td>${c.render ? c.render(row) : app.escapeHtml(app.text(row[c.key]))}</td>`).join("")}</tr>`).join("")
      : `<tr><td colspan="${columns.length}">暂无数据</td></tr>`;
  },
  tableToTsv(table) {
    return [...table.querySelectorAll("tr")]
      .map((tr) => [...tr.children].map((cell) => {
        const clone = cell.cloneNode(true);
        clone.querySelectorAll("button").forEach((button) => button.remove());
        clone.querySelectorAll("input, textarea, select").forEach((control) => {
          const value = control.type === "checkbox" ? (control.checked ? "已选" : "") : (control.value || "");
          control.replaceWith(document.createTextNode(value));
        });
        return (clone.innerText || "").replace(/\s+/g, " ").trim();
      }).join("\t"))
      .join("\n");
  },
  connectEvents(labelEl, onRefresh, options = {}) {
    const source = new EventSource("/api/v1/events/stream");
    const refreshOnFirstOpen = options.refreshOnFirstOpen !== false;
    let openedOnce = false;
    let sawError = false;
    this.setServiceStatus(labelEl, "muted", "系统服务连接状态：初始化中");
    source.onopen = () => {
      this.setServiceStatus(labelEl, "success", "系统服务连接状态：已连接");
      const shouldRefresh = refreshOnFirstOpen || openedOnce || sawError;
      openedOnce = true;
      sawError = false;
      if (shouldRefresh && onRefresh) onRefresh("eventsource.open");
    };
    source.onerror = () => {
      if (document.body?.dataset.systemShutdownSubmitted === "true") return;
      sawError = true;
      this.setServiceStatus(labelEl, "warning", "系统服务连接状态：重连中");
    };
    source.addEventListener("bridge.rebuild_completed", () => onRefresh && onRefresh("bridge.rebuild_completed"));
    source.addEventListener("settings.watch_dir_updated", () => onRefresh && onRefresh("settings.watch_dir_updated"));
    source.addEventListener("cost_analysis.reference_status_updated", () => onRefresh && onRefresh("cost_analysis.reference_status_updated"));
    source.addEventListener("monitor.started", () => onRefresh && onRefresh("monitor.started"));
    source.addEventListener("monitor.stopped", () => onRefresh && onRefresh("monitor.stopped"));
    source.addEventListener("monitor.sync_completed", () => onRefresh && onRefresh("monitor.sync_completed"));
    source.addEventListener("monitor.sync_failed", () => onRefresh && onRefresh("monitor.sync_failed"));
    source.addEventListener("invoice.changed", () => onRefresh && onRefresh("invoice.changed"));
    source.addEventListener("cost_analysis.updated", () => onRefresh && onRefresh("cost_analysis.updated"));
    source.addEventListener("manual_edit.synced", () => onRefresh && onRefresh("manual_edit.synced"));
    // A confirmed shutdown is intentional; do not report its SSE closure as a reconnect failure.
    document.addEventListener("app:shutdown-accepted", () => {
      source.close();
      this.setServiceStatus(labelEl, "muted", "系统服务连接状态：关闭中");
    }, { once: true });
    return source;
  },
  debounce(fn, wait = 300) {
    let timer = 0;
    return (...args) => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => fn(...args), wait);
    };
  },
  bindNavigationTransitions() {
    if (this._navigationTransitionsBound) return;
    this._navigationTransitionsBound = true;
    let resetTimer = 0;
    const reset = () => {
      window.clearTimeout(resetTimer);
      document.body?.classList.remove("is-page-navigating");
      document.querySelectorAll("a[aria-busy]").forEach((link) => link.removeAttribute("aria-busy"));
    };
    // Native navigation preserves downloads and browser history. Reset on bfcache restore
    // and cancelled navigation so a failed destination cannot leave the current page inert.
    window.addEventListener("pageshow", reset);
    window.addEventListener("pagehide", reset);
    document.addEventListener("click", (event) => {
      const link = event.target.closest?.("a[href]");
      if (!link || !this.shouldAnimateNavigation(event, link)) return;
      reset();
      document.body?.classList.add("is-page-navigating");
      link.setAttribute("aria-busy", "true");
      resetTimer = window.setTimeout(reset, 8000);
    });
  },
  bindStickyControls() {
    const topbar = document.querySelector(".topbar");
    if (!topbar) return;
    const update = () => {
      document.documentElement.style.setProperty("--topbar-height", `${Math.ceil(topbar.getBoundingClientRect().height)}px`);
    };
    update();
    if (typeof ResizeObserver === "function") new ResizeObserver(update).observe(topbar);
    window.addEventListener("resize", update, { passive: true });
  },
  // Persistent bottom horizontal scrollbar for wide classic tables (.table-shell,
  // .document-preview-scroll, .temporary-table-scroll) whose bottom edge sits below the viewport;
  // hides automatically once the list bottom scrolls into view.
  bindStickyHorizontalScrollbars() {
    if (typeof window === "undefined" || typeof document === "undefined") return;
    if (window.__invoiceHubStickyHScrollBound) return;
    window.__invoiceHubStickyHScrollBound = true;

    const SELECTOR = ".table-shell, .document-preview-scroll, .temporary-table-scroll, .document-batch__scroll";
    const BAR_HEIGHT = 22;
    const MIN_ABOVE = 40;
    const MIN_WIDTH = 80;
    const MIN_THUMB = 36;
    const OVERFLOW_EPS = 2;
    const BOTTOM_EPS = 2;
    const OBSTACLE_GAP = 6;
    const clampVal = (v, lo, hi) => (hi <= lo ? lo : Math.min(hi, Math.max(lo, v)));
    const isClip = (v) => v === "auto" || v === "scroll" || v === "hidden" || v === "clip";

    let host = document.body;
    const layer = document.createElement("div");
    layer.className = "sticky-hscroll-layer";
    layer.dataset.stickyHscrollRoot = "true";
    layer.hidden = true;
    host.appendChild(layer);

    let candidates = [];
    let dirty = true;
    let scheduled = false;
    let rafId = null;
    let drag = null;
    const barMap = new Map();
    const observed = new Set();
    const resizeObserver = typeof ResizeObserver === "function" ? new ResizeObserver(() => schedule(false)) : null;

    const thumbMetrics = (trackWidth, clientWidth, scrollWidth, scrollLeft) => {
      const safeTrack = Math.max(0, trackWidth);
      const maxScroll = Math.max(0, scrollWidth - clientWidth);
      if (safeTrack <= 0 || scrollWidth <= 0 || maxScroll <= 0) {
        return { thumbWidth: safeTrack, thumbLeft: 0, travel: 0, percent: 0 };
      }
      const ratio = clampVal(clientWidth / scrollWidth, 0.05, 1);
      const thumbWidth = Math.min(safeTrack, Math.max(MIN_THUMB, Math.round(safeTrack * ratio)));
      const travel = Math.max(0, safeTrack - thumbWidth);
      const progress = clampVal(scrollLeft / maxScroll, 0, 1);
      return { thumbWidth, thumbLeft: Math.round(progress * travel), travel, percent: Math.round(progress * 100) };
    };

    const syncObserved = (list) => {
      if (!resizeObserver) return;
      const next = new Set();
      if (document.body) next.add(document.body);
      for (const el of list) {
        next.add(el);
        const table = el.querySelector?.("table");
        if (table) next.add(table);
      }
      for (const prev of observed) {
        if (!next.has(prev)) {
          resizeObserver.unobserve(prev);
          observed.delete(prev);
        }
      }
      for (const el of next) {
        if (!observed.has(el)) {
          resizeObserver.observe(el);
          observed.add(el);
        }
      }
    };

    const findTopModal = () => {
      const dialogs = document.querySelectorAll("dialog[open], .modal-backdrop:not([hidden])");
      for (let i = dialogs.length - 1; i >= 0; i -= 1) {
        const node = dialogs[i];
        const rect = node.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) continue;
        const st = window.getComputedStyle(node);
        if (st.display === "none" || st.visibility === "hidden") continue;
        return node;
      }
      return null;
    };

    const computeClip = (el) => {
      let left = 0;
      let top = 0;
      let right = window.innerWidth;
      let bottom = window.innerHeight;
      let parent = el.parentElement;
      while (parent && parent !== document.documentElement) {
        const st = window.getComputedStyle(parent);
        const cx = isClip(st.overflowX || st.overflow);
        const cy = isClip(st.overflowY || st.overflow);
        if (cx || cy) {
          const r = parent.getBoundingClientRect();
          const cl = r.left + parent.clientLeft;
          const ct = r.top + parent.clientTop;
          const cr = parent.clientWidth > 0 ? cl + parent.clientWidth : r.right;
          const cb = parent.clientHeight > 0 ? ct + parent.clientHeight : r.bottom;
          if (cx) {
            left = Math.max(left, cl);
            right = Math.min(right, cr);
          }
          if (cy) {
            top = Math.max(top, ct);
            bottom = Math.min(bottom, cb);
          }
        }
        parent = parent.parentElement;
      }
      return { left, top, right, bottom, width: Math.max(0, right - left), height: Math.max(0, bottom - top) };
    };

    const updateEntryThumb = (entry) => {
      const target = entry.target;
      const trackWidth = entry.track.clientWidth || Math.max(0, entry.width - 50);
      const maxScroll = Math.max(0, target.scrollWidth - target.clientWidth);
      const m = thumbMetrics(trackWidth, target.clientWidth, target.scrollWidth, target.scrollLeft);
      entry.thumb.style.width = `${m.thumbWidth}px`;
      entry.thumb.style.transform = `translateX(${m.thumbLeft}px)`;
      entry.el.setAttribute("aria-valuenow", String(m.percent));
      entry.prevBtn.disabled = target.scrollLeft <= 1;
      entry.nextBtn.disabled = target.scrollLeft >= maxScroll - 1;
    };

    const applyScroll = (entry, nextLeft, smooth) => {
      const maxScroll = Math.max(0, entry.target.scrollWidth - entry.target.clientWidth);
      const clamped = clampVal(nextLeft, 0, maxScroll);
      const reduced = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (smooth && !reduced && typeof entry.target.scrollTo === "function") {
        entry.target.scrollTo({ left: clamped, behavior: "smooth" });
      } else {
        entry.target.scrollLeft = clamped;
      }
      updateEntryThumb(entry);
    };

    const createBarEntry = (target) => {
      const bar = document.createElement("div");
      bar.className = "sticky-hscroll";
      bar.setAttribute("role", "scrollbar");
      bar.setAttribute("aria-orientation", "horizontal");
      bar.setAttribute("aria-label", "列表横向滚动条");
      bar.setAttribute("aria-valuemin", "0");
      bar.setAttribute("aria-valuemax", "100");
      bar.setAttribute("aria-valuenow", "0");
      bar.tabIndex = 0;

      const makeBtn = (label, pathD) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "sticky-hscroll__step";
        btn.setAttribute("aria-label", label);
        btn.tabIndex = -1;
        btn.innerHTML = `<svg viewBox="0 0 12 12" aria-hidden="true"><path d="${pathD}"/></svg>`;
        btn.addEventListener("pointerdown", (event) => event.stopPropagation());
        return btn;
      };

      const prevBtn = makeBtn("向左滚动", "M7.5 2.5L4 6l3.5 3.5");
      const nextBtn = makeBtn("向右滚动", "M4.5 2.5L8 6l-3.5 3.5");
      const track = document.createElement("div");
      track.className = "sticky-hscroll__track";
      const rail = document.createElement("div");
      rail.className = "sticky-hscroll__rail";
      rail.setAttribute("aria-hidden", "true");
      const thumb = document.createElement("div");
      thumb.className = "sticky-hscroll__thumb";
      track.append(rail, thumb);
      bar.append(prevBtn, track, nextBtn);

      const entry = { target, el: bar, prevBtn, nextBtn, track, thumb, width: 0 };

      prevBtn.addEventListener("click", () => applyScroll(entry, target.scrollLeft - Math.max(140, Math.round(target.clientWidth * 0.45)), true));
      nextBtn.addEventListener("click", () => applyScroll(entry, target.scrollLeft + Math.max(140, Math.round(target.clientWidth * 0.45)), true));

      thumb.addEventListener("pointerdown", (event) => {
        if (event.button !== 0) return;
        event.preventDefault();
        event.stopPropagation();
        try {
          thumb.setPointerCapture?.(event.pointerId);
        } catch (_error) {
          // Ignore pointer capture errors.
        }
        drag = {
          entry,
          pointerId: event.pointerId,
          captureEl: thumb,
          startX: event.clientX,
          startScrollLeft: target.scrollLeft,
          trackWidth: track.clientWidth || Math.max(0, entry.width - 50),
        };
        bar.classList.add("is-dragging");
      });

      track.addEventListener("pointerdown", (event) => {
        if (event.button !== 0 || event.target === thumb) return;
        event.preventDefault();
        const tr = track.getBoundingClientRect();
        const tw = tr.width || track.clientWidth;
        if (tw <= 0) return;
        const maxScroll = Math.max(0, target.scrollWidth - target.clientWidth);
        const m = thumbMetrics(tw, target.clientWidth, target.scrollWidth, target.scrollLeft);
        const desiredThumb = clampVal(event.clientX - tr.left - m.thumbWidth / 2, 0, m.travel);
        const nextLeft = m.travel > 0 ? clampVal((desiredThumb / m.travel) * maxScroll, 0, maxScroll) : 0;
        applyScroll(entry, nextLeft, false);
        try {
          track.setPointerCapture?.(event.pointerId);
        } catch (_error) {
          // Ignore pointer capture errors.
        }
        drag = { entry, pointerId: event.pointerId, captureEl: track, startX: event.clientX, startScrollLeft: nextLeft, trackWidth: tw };
        bar.classList.add("is-dragging");
      });

      bar.addEventListener("wheel", (event) => {
        const delta = event.deltaX !== 0 ? event.deltaX : event.shiftKey ? event.deltaY : 0;
        if (!delta) return;
        event.preventDefault();
        applyScroll(entry, target.scrollLeft + delta, false);
      }, { passive: false });

      bar.addEventListener("keydown", (event) => {
        const step = 80;
        const page = Math.max(160, Math.round(target.clientWidth * 0.8));
        const maxScroll = Math.max(0, target.scrollWidth - target.clientWidth);
        let next = null;
        if (event.key === "ArrowLeft") next = target.scrollLeft - step;
        else if (event.key === "ArrowRight") next = target.scrollLeft + step;
        else if (event.key === "PageUp") next = target.scrollLeft - page;
        else if (event.key === "PageDown") next = target.scrollLeft + page;
        else if (event.key === "Home") next = 0;
        else if (event.key === "End") next = maxScroll;
        if (next === null) return;
        event.preventDefault();
        applyScroll(entry, next, false);
      });

      return entry;
    };

    const recompute = () => {
      scheduled = false;
      rafId = null;
      if (dirty) {
        candidates = Array.from(document.querySelectorAll(SELECTOR));
        dirty = false;
        syncObserved(candidates);
      }

      const activeModal = findTopModal();
      const desiredHost = activeModal && activeModal.tagName === "DIALOG" ? activeModal : document.body;
      if (desiredHost && desiredHost !== host) {
        host = desiredHost;
        host.appendChild(layer);
      }
      layer.classList.toggle("sticky-hscroll-layer--modal", !!activeModal);

      const obstacles = [];
      for (const bar of document.querySelectorAll(".cost-action-bar:not([hidden])")) {
        if (activeModal && !activeModal.contains(bar)) continue;
        const r = bar.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) obstacles.push(r);
      }

      const activeTargets = new Set();
      for (const el of candidates) {
        if (!el.isConnected || el.closest("[data-sticky-hscroll='off']")) continue;
        if (activeModal) {
          if (!activeModal.contains(el)) continue;
        } else if (el.closest("dialog[open], .modal-backdrop:not([hidden])")) {
          continue;
        }
        const maxScroll = el.scrollWidth - el.clientWidth;
        if (maxScroll < OVERFLOW_EPS) continue;
        const st = window.getComputedStyle(el);
        if (st.display === "none" || st.visibility === "hidden") continue;
        const ox = st.overflowX || st.overflow;
        if (ox !== "auto" && ox !== "scroll") continue;

        const rect = el.getBoundingClientRect();
        if (rect.width < MIN_WIDTH || rect.height < MIN_ABOVE) continue;
        const clip = computeClip(el);
        if (clip.width < MIN_WIDTH || clip.height < BAR_HEIGHT + MIN_ABOVE) continue;

        const barLeft = Math.max(rect.left, clip.left);
        const barRight = Math.min(rect.right, clip.right);
        const barWidth = Math.round(barRight - barLeft);
        if (barWidth < MIN_WIDTH) continue;

        let effectiveBottom = clip.bottom;
        for (const obs of obstacles) {
          if (obs.right > barLeft && obs.left < barRight && obs.bottom > clip.top && obs.top < effectiveBottom) {
            effectiveBottom = Math.min(effectiveBottom, obs.top - OBSTACLE_GAP);
          }
        }
        // Hide automatically as soon as the table's real bottom edge enters the visible viewport.
        if (rect.bottom <= effectiveBottom + BOTTOM_EPS) continue;
        const top = Math.round(effectiveBottom - BAR_HEIGHT);
        if (rect.top > top - MIN_ABOVE || top < clip.top) continue;

        activeTargets.add(el);
        let entry = barMap.get(el);
        if (!entry) {
          entry = createBarEntry(el);
          barMap.set(el, entry);
          layer.appendChild(entry.el);
        }
        entry.width = barWidth;
        entry.el.style.left = `${Math.round(barLeft)}px`;
        entry.el.style.top = `${top}px`;
        entry.el.style.width = `${barWidth}px`;
        updateEntryThumb(entry);
      }

      for (const [target, entry] of barMap.entries()) {
        if (!activeTargets.has(target)) {
          entry.el.remove();
          barMap.delete(target);
        }
      }
      layer.hidden = activeTargets.size === 0;
    };

    const schedule = (markDirty) => {
      if (markDirty) dirty = true;
      if (scheduled) return;
      scheduled = true;
      const id = window.requestAnimationFrame(recompute);
      if (scheduled) rafId = id;
    };

    window.addEventListener("scroll", (event) => {
      const entry = event.target instanceof HTMLElement ? barMap.get(event.target) : null;
      if (entry) {
        if (entry.target.scrollWidth - entry.target.clientWidth < OVERFLOW_EPS) schedule(false);
        else updateEntryThumb(entry);
        return;
      }
      schedule(false);
    }, { capture: true, passive: true });

    window.addEventListener("resize", () => schedule(false), { passive: true });
    window.addEventListener("pointermove", (event) => {
      if (!drag || event.pointerId !== drag.pointerId) return;
      const target = drag.entry.target;
      const maxScroll = Math.max(0, target.scrollWidth - target.clientWidth);
      const m = thumbMetrics(drag.trackWidth, target.clientWidth, target.scrollWidth, target.scrollLeft);
      if (m.travel <= 0 || maxScroll <= 0) return;
      target.scrollLeft = clampVal(drag.startScrollLeft + ((event.clientX - drag.startX) / m.travel) * maxScroll, 0, maxScroll);
      updateEntryThumb(drag.entry);
    });
    const endDrag = (event) => {
      if (!drag || event.pointerId !== drag.pointerId) return;
      try {
        drag.captureEl.releasePointerCapture?.(event.pointerId);
      } catch (_error) {
        // Ignore release errors.
      }
      drag.entry.el.classList.remove("is-dragging");
      drag = null;
    };
    window.addEventListener("pointerup", endDrag);
    window.addEventListener("pointercancel", endDrag);

    if (typeof MutationObserver === "function") {
      const isOwn = (node) => node instanceof Element && (node.hasAttribute("data-sticky-hscroll-root") || !!node.closest("[data-sticky-hscroll-root]"));
      new MutationObserver((records) => {
        let relevant = false;
        let structural = false;
        for (const record of records) {
          if (isOwn(record.target)) continue;
          if (record.type === "childList") {
            const allOwn =
              (record.addedNodes.length > 0 || record.removedNodes.length > 0) &&
              Array.from(record.addedNodes).every(isOwn) &&
              Array.from(record.removedNodes).every(isOwn);
            if (allOwn) continue;
            relevant = true;
            structural = true;
            break;
          }
          relevant = true;
        }
        if (relevant) schedule(structural);
      }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["style", "class", "hidden", "open"] });
    }

    schedule(true);
  },
  shouldAnimateNavigation(event, link) {
    if (event.defaultPrevented || event.button !== 0) return false;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return false;
    if (link.target && link.target !== "_self") return false;
    if (link.hasAttribute("download") || link.closest("form")) return false;
    const rawHref = link.getAttribute("href") || "";
    if (!rawHref || rawHref.startsWith("#")) return false;
    let url;
    try {
      url = new URL(link.href, window.location.href);
    } catch (_error) {
      return false;
    }
    if (!["http:", "https:"].includes(url.protocol) || url.origin !== window.location.origin) return false;
    if (url.searchParams.has("no_skin") || new URLSearchParams(window.location.search || "").has("no_skin")) return false;
    const samePage = url.pathname === window.location.pathname && url.search === window.location.search;
    if (samePage && url.hash) return false;
    return url.href !== window.location.href;
  },
};

(() => {
  // Passive guard: if a classic template ever renders inside a workspace .module-frame
  // without workspace_embed=1, suppress its standalone topbar immediately before paint/heal.
  const suppressEmbeddedTopbar = () => {
    try {
      if (window.parent !== window && window.frameElement?.classList?.contains("module-frame")) {
        document.documentElement.dataset.workspaceEmbedded = "true";
        const topbar = document.querySelector(".topbar");
        if (topbar) topbar.hidden = true;
      }
    } catch (_error) {
      // Ignore inaccessible cross-origin frames.
    }
  };
  suppressEmbeddedTopbar();
  const load = () => {
    suppressEmbeddedTopbar();
    if (window.app?.loadCurrentSkin) void window.app.loadCurrentSkin({ fetchIfMissing: false });
    if (window.app?.bindNavigationTransitions) window.app.bindNavigationTransitions();
    if (window.app?.bindStickyControls) window.app.bindStickyControls();
    if (window.app?.bindStickyHorizontalScrollbars) window.app.bindStickyHorizontalScrollbars();
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", load, { once: true });
  } else {
    load();
  }
})();
