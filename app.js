(() => {
  "use strict";

  const REPO = "Meta-Dusk/pytoningans";
  const RELEASE_API = `https://api.github.com/repos/${REPO}/releases/latest`;
  const FALLBACK_URL = `https://github.com/${REPO}/releases/latest`;
  const CACHE_KEY = "pytoningans_latest_release_v1";
  const CACHE_TTL_MS = 10 * 60 * 1000;
  const IS_LOCAL_PREVIEW =
    window.location.protocol === "file:" ||
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1" ||
    window.location.hostname === "[::1]";

  const SHOWCASE_SLOTS = [
    {
      file: "control-panel.png",
      title: "Control Panel and Live Controls",
      desc: "Spawn entities, launch Mod Tools, step simulation time, and monitor counts in a compact hub.",
    },
    {
      file: "sandbox.png",
      title: "2D Multi-Material Sandbox",
      desc: "Pour liquids, powders, static solid walls, and gases with GPU physics and chemistry.",
    },
    {
      file: "desktop-physics.png",
      title: "Desktop Window Physics",
      desc: "Characters walk, jump, and collide with real Windows apps and drawn solid sandbox terrain.",
    },
    {
      file: "mod-sprite-editor.png",
      title: "Mod Editor and Sprite Editor",
      desc: "Slice sprite sheets, paint pixels, map animations/sounds, and edit dialogue triggers.",
    },
    {
      file: "mod-browser.png",
      title: "Community Mod Browser",
      desc: "Browse pinned GitHub-hosted Content, UI, Library, and Extension packs and switch Collections.",
    },
  ];

  // --- Seasonal event logos (Dec 1 – Jan 1 inclusive, reverts Jan 2) ---
  function applySeasonalAssets() {
    const now = new Date();
    const month = now.getMonth() + 1;
    const day = now.getDate();
    const isFestive = month === 12 || (month === 1 && day === 1);
    if (!isFestive) return;

    const festiveLogo = "./assets/events/festive/logo.png";
    const festiveFavicon = "./assets/events/festive/favicon.ico";
    const probe = new Image();
    probe.addEventListener("load", () => {
      document
        .querySelectorAll('img[src="./assets/logo.png"]')
        .forEach((img) => {
          img.src = festiveLogo;
        });
      const iconLink = document.querySelector('link[rel="icon"]');
      if (iconLink) {
        iconLink.setAttribute("href", festiveFavicon);
      }
    });
    probe.src = festiveLogo;
  }
  applySeasonalAssets();

  // --- Theme toggle ---
  const root = document.documentElement;
  const themeBtn = document.getElementById("theme-toggle");
  const themeIcon = document.getElementById("theme-icon");

  function applyTheme(mode) {
    const safe = mode === "light" ? "light" : "dark";
    root.setAttribute("data-theme", safe);
    if (themeIcon) {
      themeIcon.textContent = safe === "light" ? "☾" : "☀";
    }
    try {
      localStorage.setItem("pyto_site_theme", safe);
    } catch {
      /* ignore storage errors */
    }
  }

  let savedTheme = "dark";
  try {
    savedTheme = localStorage.getItem("pyto_site_theme") || "dark";
  } catch {
    savedTheme = "dark";
  }
  applyTheme(savedTheme);

  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      applyTheme(
        root.getAttribute("data-theme") === "light" ? "dark" : "light",
      );
    });
  }

  // --- Hero optional custom preview ---
  const heroFallbackText = document.getElementById("hero-fallback-text");
  const showcaseDesc = document.getElementById("showcase-desc");
  if (IS_LOCAL_PREVIEW) {
    if (heroFallbackText) {
      heroFallbackText.textContent =
        "Local preview: drop hero.png into website/assets/showcase/ to replace this frame.";
    }
    if (showcaseDesc) {
      showcaseDesc.textContent =
        "Local preview: drop matching images into website/assets/showcase/ and they appear automatically.";
    }
  }

  const heroCustomImg = document.getElementById("hero-custom-img");
  const heroFallback = document.getElementById("hero-fallback");
  if (heroCustomImg && heroFallback) {
    const showHeroImage = () => {
      heroCustomImg.classList.remove("is-hidden");
      heroFallback.classList.add("is-hidden");
    };
    const showHeroFallback = () => {
      heroCustomImg.classList.add("is-hidden");
      heroFallback.classList.remove("is-hidden");
    };
    heroCustomImg.addEventListener("load", showHeroImage);
    heroCustomImg.addEventListener("error", showHeroFallback);
    if (heroCustomImg.complete) {
      if (heroCustomImg.naturalWidth > 0) {
        showHeroImage();
      } else {
        showHeroFallback();
      }
    }
  }

  // --- Showcase gallery with graceful placeholders ---
  const showcaseGrid = document.getElementById("showcase-grid");
  const lightbox = document.getElementById("lightbox");
  const lightboxImg = document.getElementById("lightbox-img");
  const lightboxTitle = document.getElementById("lightbox-title");
  const lightboxClose = document.getElementById("lightbox-close");
  const lightboxBackdrop = document.getElementById("lightbox-backdrop");

  function openLightbox(src, title) {
    if (!lightbox || !lightboxImg || !lightboxTitle) return;
    lightboxImg.src = src;
    lightboxImg.alt = title;
    lightboxTitle.textContent = title;
    lightbox.classList.remove("is-hidden");
  }

  function closeLightbox() {
    if (!lightbox || !lightboxImg) return;
    lightbox.classList.add("is-hidden");
    lightboxImg.src = "";
  }

  if (lightboxClose) lightboxClose.addEventListener("click", closeLightbox);
  if (lightboxBackdrop)
    lightboxBackdrop.addEventListener("click", closeLightbox);
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") closeLightbox();
  });

  if (showcaseGrid) {
    SHOWCASE_SLOTS.forEach((slot) => {
      const card = document.createElement("article");
      card.className = "card showcase-card";

      const media = document.createElement("div");
      media.className = "showcase-media";

      const placeholder = document.createElement("div");
      placeholder.className = "showcase-placeholder";
      const phTitle = document.createElement("strong");
      const phHint = document.createElement("span");
      if (IS_LOCAL_PREVIEW) {
        phTitle.textContent = `[ASSET SLOT] ${slot.file}`;
        phHint.textContent = `Drop into website/assets/showcase/${slot.file}`;
      } else {
        phTitle.textContent = "[PREVIEW COMING SOON]";
        phHint.textContent = slot.title;
      }
      placeholder.appendChild(phTitle);
      placeholder.appendChild(phHint);
      media.appendChild(placeholder);

      const img = document.createElement("img");
      img.alt = slot.title;
      img.className = "is-hidden";
      const imgPath = `./assets/showcase/${slot.file}`;
      img.addEventListener("click", () => openLightbox(imgPath, slot.title));
      media.appendChild(img);

      const probe = new Image();
      probe.addEventListener("load", () => {
        img.src = imgPath;
        placeholder.classList.add("is-hidden");
        img.classList.remove("is-hidden");
      });
      probe.addEventListener("error", () => {
        img.remove();
      });
      probe.src = imgPath;

      const meta = document.createElement("div");
      meta.className = "showcase-meta";
      const h3 = document.createElement("h3");
      h3.textContent = slot.title;
      const p = document.createElement("p");
      p.textContent = slot.desc;
      meta.appendChild(h3);
      meta.appendChild(p);

      card.appendChild(media);
      card.appendChild(meta);
      showcaseGrid.appendChild(card);
    });
  }

  // --- Copy SHA-256 command ---
  const copyBtn = document.getElementById("copy-hash-btn");
  const hashCmdEl = document.getElementById("hash-cmd");
  if (copyBtn && hashCmdEl) {
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(hashCmdEl.textContent || "");
        const prev = copyBtn.textContent;
        copyBtn.textContent = "Copied!";
        setTimeout(() => {
          copyBtn.textContent = prev || "Copy";
        }, 1500);
      } catch {
        copyBtn.textContent = "Select & Copy";
      }
    });
  }

  // --- Safe GitHub Releases mirroring ---
  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes <= 0) return "";
    const mb = bytes / (1024 * 1024);
    return `${mb.toFixed(1)} MB`;
  }

  function renderReleaseNotes(container, markdownBody) {
    container.textContent = "";
    const lines = String(markdownBody || "")
      .replace(/<!--[\s\S]*?-->/g, "")
      .split(/\r?\n/);

    let currentList = null;
    let added = 0;

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line || line === "---" || line.startsWith("|")) {
        currentList = null;
        continue;
      }
      if (line.startsWith("#")) {
        const heading = document.createElement("h4");
        heading.textContent = line.replace(/^#+\s*/, "");
        container.appendChild(heading);
        currentList = null;
        added += 1;
        continue;
      }
      if (line.startsWith("- ") || line.startsWith("* ")) {
        if (!currentList) {
          currentList = document.createElement("ul");
          container.appendChild(currentList);
        }
        const li = document.createElement("li");
        li.textContent = line.slice(2).replace(/\*\*/g, "").replace(/`/g, "");
        currentList.appendChild(li);
        added += 1;
        continue;
      }
      const p = document.createElement("p");
      p.textContent = line.replace(/\*\*/g, "").replace(/`/g, "");
      container.appendChild(p);
      currentList = null;
      added += 1;
    }

    if (added === 0) {
      const p = document.createElement("p");
      p.textContent = "View full release notes directly on GitHub Releases.";
      container.appendChild(p);
    }
  }

  function applyReleaseData(data) {
    const tag = data && data.tag_name ? String(data.tag_name) : "";
    const htmlUrl =
      data && data.html_url ? String(data.html_url) : FALLBACK_URL;
    const assets = Array.isArray(data && data.assets) ? data.assets : [];

    const stdAsset = assets.find(
      (a) =>
        a &&
        typeof a.name === "string" &&
        a.name.endsWith("-Win64-Installer.exe") &&
        !a.name.includes("-with-console-"),
    );
    const conAsset = assets.find(
      (a) =>
        a &&
        typeof a.name === "string" &&
        a.name.endsWith("-with-console-Win64-Installer.exe"),
    );
    const sumAsset = assets.find((a) => a && a.name === "SHA256SUMS.txt");

    const heroVersionText = document.getElementById("hero-version-text");
    const heroFrameTag = document.getElementById("hero-frame-tag");
    const statusEl = document.getElementById("release-status");
    const heroDlBtn = document.getElementById("hero-download-btn");
    const stdLink = document.getElementById("std-download-link");
    const stdSize = document.getElementById("std-size");
    const stdFile = document.getElementById("std-filename");
    const conLink = document.getElementById("con-download-link");
    const conSize = document.getElementById("con-size");
    const conFile = document.getElementById("con-filename");
    const sumLink = document.getElementById("checksums-link");
    const notesEl = document.getElementById("release-notes-content");

    if (tag) {
      if (heroVersionText)
        heroVersionText.textContent = `Latest Stable: ${tag}`;
      if (heroFrameTag) heroFrameTag.textContent = tag;
    }

    if (statusEl) {
      const dateStr =
        data && data.published_at
          ? new Date(data.published_at).toLocaleDateString(undefined, {
              year: "numeric",
              month: "short",
              day: "numeric",
            })
          : "";
      statusEl.textContent = tag
        ? `Showing ${tag}${dateStr ? ` · Released ${dateStr}` : ""} (mirrored from GitHub Releases)`
        : "Using GitHub Releases latest link";
    }

    if (stdAsset && stdAsset.browser_download_url) {
      if (stdLink) {
        stdLink.href = stdAsset.browser_download_url;
        stdLink.textContent = `Download ${tag || "Latest"} (.exe)`;
      }
      if (heroDlBtn) {
        heroDlBtn.href = stdAsset.browser_download_url;
        heroDlBtn.textContent = `Download ${tag || "for Windows"}`;
      }
      if (stdSize)
        stdSize.textContent = formatBytes(stdAsset.size) || "Win64 Installer";
      if (stdFile) stdFile.textContent = stdAsset.name;
      if (hashCmdEl) {
        hashCmdEl.textContent = `Get-FileHash .\\${stdAsset.name} -Algorithm SHA256`;
      }
    } else if (stdLink) {
      stdLink.href = htmlUrl;
    }

    if (conAsset && conAsset.browser_download_url) {
      if (conLink) {
        conLink.href = conAsset.browser_download_url;
        conLink.textContent = `Download Console ${tag || "Latest"} (.exe)`;
      }
      if (conSize)
        conSize.textContent = formatBytes(conAsset.size) || "With Console";
      if (conFile) conFile.textContent = conAsset.name;
    } else if (conLink) {
      conLink.href = htmlUrl;
    }

    if (sumLink) {
      sumLink.href =
        sumAsset && sumAsset.browser_download_url
          ? sumAsset.browser_download_url
          : htmlUrl;
    }

    if (notesEl && data && data.body) {
      renderReleaseNotes(notesEl, data.body);
    }
  }

  async function loadLatestRelease() {
    try {
      const cachedRaw = sessionStorage.getItem(CACHE_KEY);
      if (cachedRaw) {
        const cached = JSON.parse(cachedRaw);
        if (
          cached &&
          Date.now() - cached.savedAt < CACHE_TTL_MS &&
          cached.data
        ) {
          applyReleaseData(cached.data);
          return;
        }
      }
    } catch {
      /* ignore cache errors */
    }

    try {
      const resp = await fetch(RELEASE_API, {
        headers: { Accept: "application/vnd.github+json" },
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      try {
        sessionStorage.setItem(
          CACHE_KEY,
          JSON.stringify({ savedAt: Date.now(), data }),
        );
      } catch {
        /* ignore cache errors */
      }
      applyReleaseData(data);
    } catch {
      const statusEl = document.getElementById("release-status");
      if (statusEl) {
        statusEl.textContent =
          "Could not reach GitHub API right now — buttons link straight to the latest release page.";
      }
    }
  }

  loadLatestRelease();
})();
