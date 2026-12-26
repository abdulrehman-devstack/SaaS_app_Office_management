function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// taking data 

function formatLogDetail(val) {
  if (!val) return "";
  if (typeof val === "string") return val;
  if (typeof val === "number" || typeof val === "boolean") return String(val);
  if (Array.isArray(val)) return val.map(formatLogDetail).filter(Boolean).join(" • ");
  if (typeof val === "object") {
    const parts = [];
    for (const [k, v] of Object.entries(val)) {
      if (v !== null && v !== undefined && v !== "") {
        parts.push(`${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`);
      }
    }
    return parts.join(" • ");
  }
  return String(val);
}

// adding loader 

function initStartupPreloader(forceShow = false) {
  if (document.getElementById("app-preloader")) return; 
  if (sessionStorage.getItem("preloader_shown") && !forceShow) return;

  const overlay = document.createElement("div");
  overlay.id = "app-preloader";
  overlay.innerHTML = `
    <canvas id="constellation-canvas"></canvas>
    <div class="loader-center">
      <div class="loader-ring-wrap">
        <svg class="loader-ring-svg" viewBox="0 0 92 92">
          <defs>
            <linearGradient id="loaderGrad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stop-color="#2563eb" />
              <stop offset="100%" stop-color="#06b6d4" />
            </linearGradient>
          </defs>
          <circle class="loader-ring-track" cx="46" cy="46" r="42" />
          <circle class="loader-ring-arc" cx="46" cy="46" r="42" />
        </svg>
        <div class="loader-emblem">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#2563eb" stroke-width="2.4">
            <polygon points="12 2 2 7 12 12 22 7 12 2"></polygon>
            <polyline points="2 17 12 22 22 17"></polyline>
            <polyline points="2 12 12 17 22 12"></polyline>
          </svg>
        </div>
      </div>
      <div class="loader-caption">RealiaOps Platform</div>
    </div>
  `;
  document.body.prepend(overlay);

  const canvas = document.getElementById("constellation-canvas");
  const ctx = canvas ? canvas.getContext("2d") : null;
  let animId = null;

  function resize() {
    if (!canvas) return;
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
  }

  // canvas for header 

  if (canvas && ctx) {
    resize();
    window.addEventListener("resize", resize);
    const nodes = Array.from({ length: 32 }, () => ({
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      vx: (Math.random() - 0.5) * 0.45,
      vy: (Math.random() - 0.5) * 0.45,
      r: Math.random() * 1.8 + 1.2,
    }));

    function draw() {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        a.x += a.vx; a.y += a.vy;
        if (a.x < 0 || a.x > canvas.width) a.vx *= -1;
        if (a.y < 0 || a.y > canvas.height) a.vy *= -1;
        ctx.beginPath();
        ctx.arc(a.x, a.y, a.r, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(37, 99, 235, 0.35)";
        ctx.fill();
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          const d = Math.hypot(a.x - b.x, a.y - b.y);
          if (d < 140) {
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            ctx.lineTo(b.x, b.y);
            ctx.strokeStyle = `rgba(37, 99, 235, ${0.14 * (1 - d / 140)})`;
            ctx.lineWidth = 1;
            ctx.stroke();
          }
        }
      }
      animId = requestAnimationFrame(draw);
    }
    draw();
  }

  // loader timer 

  setTimeout(() => {
    overlay.classList.add("is-hidden");
    sessionStorage.setItem("preloader_shown", "1");
    setTimeout(() => {
      if (animId) cancelAnimationFrame(animId);
      window.removeEventListener("resize", resize);
      overlay.remove();
    }, 550);
  }, 1100);
}

function skeletonRows(count = 4) {
  return Array.from({ length: count }, () => `<div class="skeleton sk-row"></div>`).join("");
}

function toggleSidebar() {
  const sb = document.getElementById("app-sidebar");
  if (sb) sb.classList.toggle("open");
}

function toggleNotifPopover() {
  const pop = document.getElementById("notif-popover");
  if (pop) pop.classList.toggle("open");
}

async function pollNotificationsWithAlert() {
  const badge = document.getElementById("notif-badge");
  const listEl = document.getElementById("notif-popover-list");
  if (!badge || !listEl) return;

  try {
    const res = await apiRequest("/notifications");
    const items = Array.isArray(res) ? res : res.items || [];
    const unread = items.filter((n) => !n.is_read);
    const prevCount = Number(sessionStorage.getItem("last_unread_count") || "0");

    if (unread.length > 0) {
      badge.textContent = unread.length > 9 ? "9+" : String(unread.length);
      badge.classList.add("show");
      if (unread.length > prevCount) {
        const latest = unread[0];
        showNotificationAlert(latest.title || "New Alert", latest.body || "");
      }
    } else {
      badge.classList.remove("show");
    }
    sessionStorage.setItem("last_unread_count", String(unread.length));

    listEl.innerHTML = items.length
      ? items.slice(0, 6).map((n) => `
          <div onclick="markSingleNotifRead(${n.id})" style="cursor:pointer;padding:9px 6px;border-bottom:1px solid var(--border-light);font-size:0.83rem;opacity:${n.is_read ? "0.6" : "1"};">
            <div style="font-weight:700;">${escapeHtml(n.title)} ${n.is_read ? "<span style='color:#059669;font-size:0.74rem;'>(Read)</span>" : ""}</div>
            <div style="color:var(--ink-secondary);">${escapeHtml(n.body || "")}</div>
          </div>
        `).join("")
      : `<div style="padding:12px;color:var(--ink-muted);font-size:0.84rem;">No notifications right now.</div>`;
  } catch { }
}

async function markSingleNotifRead(id) {
  try {
    await apiRequest(`/notifications/${id}/read`, { method: "PATCH" });
    await pollNotificationsWithAlert();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function markAllNotifsRead() {
  try {
    const res = await apiRequest("/notifications");
    const items = Array.isArray(res) ? res : res.items || [];
    const unread = items.filter((n) => !n.is_read);

    if (!unread.length) {
      sessionStorage.setItem("last_unread_count", "0");
      showToast("All notifications are already read", "info");
      await pollNotificationsWithAlert();
      return;
    }

    await Promise.all(
      unread.map((item) => apiRequest(`/notifications/${item.id}/read`, { method: "PATCH" }))
    );

    sessionStorage.setItem("last_unread_count", "0");
    showToast("All notifications marked as read", "success");
    await pollNotificationsWithAlert();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function initAppLayout(activePage) {
  requireAuth();
  initStartupPreloader(false);

  const user = getUserInfo();
  const displayName = user.name || user.email || "Developer";
  const initials = escapeHtml(displayName.slice(0, 2).toUpperCase());

  const mainNav = [
    { key: "dashboard", label: "Dashboard", icon: "⊞", href: "/app/dashboard.html" },
    { key: "clients", label: "Clients", icon: "👥", href: "/app/clients.html" },
    { key: "projects", label: "Projects", icon: "📁", href: "/app/projects.html" },
    { key: "tasks", label: "Tasks", icon: "✓", href: "/app/tasks.html" },
    { key: "team", label: "Team", icon: "👤", href: "/app/team.html" },
    { key: "analytics", label: "Analytics", icon: "📈", href: "/app/analytics.html" },
    { key: "ai", label: "Claude AI", icon: "✦", href: "/app/ai.html" },
  ];

  const shellRoot = document.getElementById("app-shell-root");
  const innerContent = document.getElementById("page-content-source");
  if (!shellRoot || !innerContent) return;

  const pageHtml = innerContent.innerHTML;
  innerContent.remove();

  shellRoot.innerHTML = `
    <div class="app-shell">
      <aside class="sidebar" id="app-sidebar">
        <div>
          <a href="/app/dashboard.html" class="brand-row">
            <div class="brand-icon">R</div>
            <span class="brand-name">RealiaOps</span>
          </a>

          <div class="nav-group">
            ${mainNav.map((n) => `
              <a href="${n.href}" class="nav-item ${activePage === n.key ? "active" : ""}">
                <span>${n.icon}</span>
                <span>${n.label}</span>
              </a>
            `).join("")}
          </div>
        </div>

        <div class="nav-bottom">
          <a href="/app/settings.html" class="nav-item ${activePage === "settings" ? "active" : ""}">
            <span>⚙</span>
            <span>Settings</span>
          </a>
          <button type="button" class="nav-item" onclick="logoutUser()">
            <span>↪</span>
            <span>Logout</span>
          </button>
        </div>
      </aside>

      <div class="main-column">
        <header class="topbar">
          <div class="topbar-left">
            <button type="button" class="btn btn-secondary btn-sm mobile-toggle" onclick="toggleSidebar()">☰</button>
            <input class="search-box" id="global-search" type="search" placeholder="Search anything..." onkeydown="if(event.key==='Enter') handleGlobalSearch(this.value)" />
          </div>

          <div class="topbar-right">
            <button type="button" class="icon-btn" onclick="toggleNotifPopover()" title="Notifications">
              🔔
              <span class="notif-badge" id="notif-badge">0</span>
            </button>

            <div class="notif-popover" id="notif-popover">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                <strong style="font-size:0.9rem;">Notifications</strong>
                <button type="button" class="btn btn-secondary btn-sm" onclick="markAllNotifsRead()">Mark all read</button>
              </div>
              <div id="notif-popover-list"></div>
            </div>

            <div class="profile-chip">
              <div class="avatar-circle">${initials}</div>
              <span>Hi, ${escapeHtml(displayName)}</span>
            </div>
          </div>
        </header>

        <main class="content-area">
          ${pageHtml}
        </main>
      </div>
    </div>
  `;

  pollNotificationsWithAlert();
  setInterval(pollNotificationsWithAlert, 20000);
}

function handleGlobalSearch(query) {
  const q = (query || "").trim();
  if (!q) return;
  window.location.href = `/app/clients.html?q=${encodeURIComponent(q)}`;
}