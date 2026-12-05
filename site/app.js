// ScholarFlow landing page: scroll reveal, live translation demo, OS-aware downloads with
// live counts from the GitHub Releases API (no server; GitHub counts every asset download).
const REPO = "vminh16/scholarflow";
const ASSETS = { windows: /x64-setup\.exe$/, linux: /_amd64\.deb$/ };

// ---------- i18n (Vietnamese in the HTML, English here) ----------
const EN = {
  "nav.features": "Features", "nav.get": "Download",
  "hero.eyebrow": "Open source · Offline · Free",
  "hero.title": 'Read English technical books <mark class="marker">in Vietnamese</mark>.',
  "hero.lead": "Open a PDF and the translation appears next to the original. The page you are reading is translated first, formulas and figures stay intact, and everything runs on your computer.",
  "hero.download": "Download", "hero.source": "View source", "hero.downloads": "downloads",
  "demo.caption": "Translated on-device: about 0.4 s per paragraph on a GPU",
  "features.title": "Built for reading technical books",
  "f1.t": "Side by side", "f1.d": "The original PDF on the left, Vietnamese on the right, scrolling together.",
  "f2.t": "Translates where you read", "f2.d": "Visible paragraphs first; the next pages are translated in the background.",
  "f3.t": "Math stays math", "f3.d": "Formulas, figures, tables and algorithm boxes look exactly like the original.",
  "f4.t": "Consistent terms", "f4.d": "A built-in math/ML glossary you can edit; only affected paragraphs are re-translated.",
  "f5.t": "Offline and private", "f5.d": "Download the model once; after that nothing leaves your computer.",
  "f6.t": "Runs on modest hardware", "f6.d": "A CPU and about 1 GB of RAM are enough. A dedicated GPU is about 6× faster.",
  "get.title": "Get ScholarFlow",
  "desk.t": "Desktop app", "desk.pill": "Available",
  "desk.d": "For Ubuntu and Windows. Click to download the installer; on first launch the app downloads the translation model (535 MB).",
  "desk.cmd": "Or install with one command:",
  "web.t": "Web app", "web.d": "Try it in your browser, nothing to install.",
  "ext.t": "Browser extension", "ext.d": "Translate PDF papers right in the browser you already use.",
  "soon": "Coming soon", "soon.btn": "In preparation",
  "src.t": "Source code", "src.d": "Open source on GitHub. The translation model is public on Hugging Face.",
  "foot.built": "Built on", "foot.issues": "Report a bug or suggest a feature",
};
const VI = {};
document.querySelectorAll("[data-i18n]").forEach((el) => (VI[el.dataset.i18n] = el.textContent));
document.querySelectorAll("[data-i18n-html]").forEach((el) => (VI[el.dataset.i18nHtml] = el.innerHTML));
let lang = localStorage.getItem("lang") || (navigator.language.startsWith("vi") ? "vi" : "en");

function applyLang() {
  const dict = lang === "en" ? EN : VI;
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = dict[el.dataset.i18n] ?? el.textContent));
  document.querySelectorAll("[data-i18n-html]").forEach((el) => (el.innerHTML = dict[el.dataset.i18nHtml] ?? el.innerHTML));
  document.getElementById("lang").textContent = lang === "en" ? "VI" : "EN";
}
document.getElementById("lang").addEventListener("click", () => {
  lang = lang === "en" ? "vi" : "en";
  localStorage.setItem("lang", lang);
  applyLang();
});
applyLang();

// ---------- nav border once scrolled ----------
const nav = document.querySelector(".nav");
addEventListener("scroll", () => nav.classList.toggle("scrolled", scrollY > 8), { passive: true });

// ---------- scroll reveal (staggered within each section) ----------
const io = new IntersectionObserver((entries) => {
  entries.forEach((e) => {
    if (!e.isIntersecting) return;
    const siblings = [...e.target.parentElement.querySelectorAll(":scope > .rv")];
    e.target.style.transitionDelay = `${Math.max(0, siblings.indexOf(e.target)) * 70}ms`;
    e.target.classList.add("in");
    io.unobserve(e.target);
  });
}, { rootMargin: "0px 0px -10% 0px" });
document.querySelectorAll(".rv").forEach((el) => io.observe(el));

// ---------- live translation demo: streams like the app does ----------
const VI_TEXT = "Tác tử chọn hành động có giá trị ước tính cao nhất, Q(s, a), và cập nhật ước tính sau mỗi phần thưởng.";
const typed = document.getElementById("typed");
const words = VI_TEXT.split(" ");
async function stream() {
  for (;;) {
    typed.innerHTML = "";
    for (let i = 0; i < words.length; i++) {
      const w = words[i].startsWith("Q(s,") ? `<span class="math">Q(s, a)</span>,` : words[i];
      if (words[i] === "a),") continue; // the formula is one token, as in the app
      typed.innerHTML += (i ? " " : "") + w;
      await new Promise((r) => setTimeout(r, 70 + Math.random() * 90));
    }
    await new Promise((r) => setTimeout(r, 4000));
  }
}
if (!matchMedia("(prefers-reduced-motion: reduce)").matches) stream();
else typed.textContent = VI_TEXT;

// ---------- downloads: detect OS, link the right installer, show live counts ----------
const os = /Windows/i.test(navigator.userAgent) ? "windows" : /Linux|X11/i.test(navigator.userAgent) ? "linux" : null;
const heroBtn = document.getElementById("hero-download");
if (os) {
  document.getElementById("hero-os").textContent = os === "windows" ? "cho Windows" : "cho Ubuntu";
  document.querySelector(`.dl-btn[data-asset="${os}"]`)?.classList.add("mine");
}
if (lang === "en" && os) document.getElementById("hero-os").textContent = os === "windows" ? "for Windows" : "for Ubuntu";

const fmt = (n) => n.toLocaleString(lang === "en" ? "en-US" : "vi-VN");
fetch(`https://api.github.com/repos/${REPO}/releases`)
  .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
  .then((releases) => {
    let total = 0;
    const latest = {};
    for (const rel of releases) {
      for (const a of rel.assets) {
        total += a.download_count;
        for (const [key, re] of Object.entries(ASSETS)) {
          if (re.test(a.name) && !latest[key]) latest[key] = a; // releases come newest first
        }
      }
    }
    document.getElementById("downloads").textContent = fmt(total);
    for (const [key, a] of Object.entries(latest)) {
      const btn = document.querySelector(`.dl-btn[data-asset="${key}"]`);
      btn.href = a.browser_download_url;
      btn.querySelector(".size").textContent = `${key === "windows" ? "x64 · .exe" : "x86_64 · .deb"} · ${Math.round(a.size / 2 ** 20)} MB`;
    }
    if (os && latest[os]) heroBtn.href = latest[os].browser_download_url;
  })
  .catch(() => {}); // rate-limited or offline: buttons keep pointing at the Releases page

fetch(`https://api.github.com/repos/${REPO}`)
  .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
  .then((repo) => (document.getElementById("stars").textContent = fmt(repo.stargazers_count)))
  .catch(() => {});

// ---------- copy install commands ----------
document.querySelectorAll(".copy").forEach((btn) =>
  btn.addEventListener("click", async () => {
    await navigator.clipboard.writeText(document.getElementById(btn.dataset.copy).textContent);
    btn.textContent = "✓";
    btn.classList.add("done");
    setTimeout(() => ((btn.textContent = "Copy"), btn.classList.remove("done")), 1500);
  }),
);
