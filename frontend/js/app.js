/* ==========================================================
   MediaFlow Pro - Shared Navbar, Footer & Theme Controller
   ========================================================== */

const NAV_ITEMS = [
  { href: "index.html", icon: "fa-house", label: "Home" },
  { href: "audio.html", icon: "fa-music", label: "Audio" },
  { href: "video.html", icon: "fa-video", label: "Video" },
  { href: "dashboard.html", icon: "fa-chart-line", label: "Dashboard" },
  { href: "history.html", icon: "fa-clock-rotate-left", label: "History" },
  { href: "settings.html", icon: "fa-sliders", label: "Settings" },
  { href: "admin.html", icon: "fa-shield-halved", label: "Admin" },
];

function renderChrome(activePage) {
  const navHost = document.getElementById("site-navbar");
  if (navHost) {
    const user = MediaFlowAPI.getUser();
    const isAdmin = Boolean(user && user.role === "admin" && MediaFlowAPI.getToken());
    const visibleNavItems = NAV_ITEMS.filter(
      (item) => item.href !== "admin.html" || isAdmin
    );
    const linksHtml = visibleNavItems.map((item) => {
      const cls = item.href === activePage ? "active" : "";
      return `<li><a href="${item.href}" class="${cls}"><i class="fa-solid ${item.icon}"></i><span>${item.label}</span></a></li>`;
    }).join("");

    const userPill = user
      ? `<a href="settings.html" class="btn btn-secondary btn-sm" title="Signed in as ${MediaFlowAPI.escapeHtml(user.username)}"><i class="fa-solid fa-user-check"></i><span>${MediaFlowAPI.escapeHtml(user.username)}</span></a>`
      : `<a href="settings.html" class="btn btn-primary btn-sm"><i class="fa-solid fa-right-to-bracket"></i><span>Sign In</span></a>`;

    navHost.innerHTML = `
      <nav class="navbar">
        <div class="container nav-inner">
          <a href="index.html" class="brand">
            <div class="brand-icon"><i class="fa-solid fa-play"></i></div>
            <div>MediaFlow <span class="accent">Pro</span></div>
          </a>
          <ul class="nav-links" id="navLinks">${linksHtml}</ul>
          <div class="nav-actions">
            ${userPill}
            <button class="icon-btn" id="themeToggle" title="Toggle theme" aria-label="Toggle theme">
              <i class="fa-solid fa-sun"></i>
            </button>
            <button class="icon-btn mobile-toggle" id="mobileMenuBtn" aria-label="Open menu">
              <i class="fa-solid fa-bars"></i>
            </button>
          </div>
        </div>
      </nav>`;

    const toggle = document.getElementById("themeToggle");
    if (toggle) {
      toggle.addEventListener("click", () => {
        const next = MediaFlowAPI.getTheme() === "dark" ? "light" : "dark";
        MediaFlowAPI.applyTheme(next);
      });
    }

    const mobileBtn = document.getElementById("mobileMenuBtn");
    const navLinks = document.getElementById("navLinks");
    if (mobileBtn && navLinks) {
      mobileBtn.addEventListener("click", () => {
        navLinks.classList.toggle("open");
      });
    }
  }

  const footerHost = document.getElementById("site-footer");
  if (footerHost) {
    footerHost.innerHTML = `
      <footer class="footer">
        <div class="container footer-inner">
          <div>
            <strong>MediaFlow Pro</strong> &copy; ${new Date().getFullYear()} &middot; For authorized &amp; owned media only.
          </div>
          <div class="footer-links">
            <a href="about.html">About</a>
            <a href="contact.html">Contact</a>
            <a href="settings.html">Settings</a>
            <a href="/docs" target="_blank" rel="noopener">API Docs</a>
          </div>
        </div>
      </footer>`;
  }

  MediaFlowAPI.applyTheme(MediaFlowAPI.getTheme());
}

document.addEventListener("DOMContentLoaded", () => {
  const active = document.body.dataset.page || "index.html";
  renderChrome(active);
});

function statusBadgeHtml(status) {
  const s = (status || "").toLowerCase();
  if (s === "completed") return `<span class="badge badge-green"><i class="fa-solid fa-check"></i> completed</span>`;
  if (s === "downloading" || s === "processing") return `<span class="badge badge-blue"><i class="fa-solid fa-spinner spin"></i> ${MediaFlowAPI.escapeHtml(s)}</span>`;
  if (s === "queued") return `<span class="badge badge-amber"><i class="fa-solid fa-clock"></i> queued</span>`;
  if (s === "cancelled") return `<span class="badge badge-gray"><i class="fa-solid fa-ban"></i> cancelled</span>`;
  return `<span class="badge badge-red"><i class="fa-solid fa-xmark"></i> ${MediaFlowAPI.escapeHtml(s || "failed")}</span>`;
}
