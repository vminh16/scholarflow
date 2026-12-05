"""Static, offline review page: edit drafts into gold translations, export review.json."""

import json

TEMPLATE = r"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Duyệt benchmark</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.js"></script>
<style>
:root{--bg:#fff;--fg:#1d1d1f;--muted:#6b6b70;--line:#e3e3e6;--card:#fafafa;--ok:#1a7f37;--warn:#b35900;--bad:#c62828}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--fg:#ececf0;--muted:#a0a0a8;--line:#2c2c31;--card:#1c1c20;--ok:#56d364;--warn:#f0a35e;--bad:#ff7b72}}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px;display:flex;gap:12px;flex-wrap:wrap;align-items:center;z-index:1}
main{max-width:980px;margin:0 auto;padding:16px}
.item{border:1px solid var(--line);border-radius:10px;background:var(--card);padding:14px;margin:0 0 18px}
.meta{color:var(--muted);font-size:13px;display:flex;gap:8px;flex-wrap:wrap}
.en{margin:8px 0}.issues{color:var(--warn);font-size:14px}
textarea{width:100%;min-height:110px;box-sizing:border-box;font:15px/1.5 system-ui;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:8px}
.preview{border-left:3px solid var(--line);padding-left:10px;margin:8px 0}
.ref{color:var(--muted);font-family:monospace;font-size:13px}
details{font-size:14px;color:var(--muted)} img{max-width:100%;background:#fff}
button{font:inherit;padding:4px 12px;border-radius:6px;border:1px solid var(--line);background:var(--bg);color:var(--fg);cursor:pointer}
button[data-on]{outline:2px solid currentColor}.s-ok{color:var(--ok)}.s-edited{color:var(--warn)}.s-rejected{color:var(--bad)}
input[type=text]{width:100%;box-sizing:border-box;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:4px 8px}
</style></head><body>
<header><strong>Duyệt benchmark</strong><span id="progress"></span>
<label><input type="checkbox" id="onlyTodo"> chỉ mục chưa duyệt</label>
<button id="export">Tải review.json</button></header>
<main id="list"></main>
<script id="data" type="application/json">__DATA__</script>
<script>
const items = JSON.parse(document.getElementById('data').textContent);
const KEY = 'bench-review:';
// in-memory state is the source of truth; localStorage only survives reloads when the browser allows it
const mem = {};
const load = id => { if (!(id in mem)) { try { mem[id] = JSON.parse(localStorage.getItem(KEY + id)); } catch { mem[id] = null; } } return mem[id]; };
const save = (id, v) => { mem[id] = v; try { localStorage.setItem(KEY + id, JSON.stringify(v)); } catch {} };
const esc = s => s.replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const md = s => esc(s).replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>').replace(/\*(.+?)\*/g,'<em>$1</em>');
const tex = (t, display) => katex.renderToString(t, {throwOnError:false, displayMode:display});
function render(text, spans) {
  return text.split(/(<[mcr]\d+\/>)/).map(p => {
    const s = spans[p];
    if (!s) return md(p);
    if (s.kind === 'm') return tex(s.value, false);
    if (s.kind === 'c') return '<code>' + esc(s.value) + '</code>';
    return '<span class="ref">' + esc(s.value) + '</span>';
  }).join('');
}
function state(it) { return load(it.id) || {vi: it.vi ?? it.vi_draft ?? '', status: it.review.status, notes: it.review.notes || ''}; }
function progress() {
  const done = items.filter(it => state(it).status !== 'todo').length;
  document.getElementById('progress').textContent = done + ' / ' + items.length + ' đã duyệt';
}
function card(it) {
  const st = state(it), el = document.createElement('section');
  el.className = 'item'; el.id = it.id;
  const terms = it.terms.map(t => esc(t.source) + ' → ' + esc(t.policy === 'KEEP_EN' ? t.source : t.target) + ' <small>(' + t.policy + ')</small>').join(' · ');
  const ctx = it.context;
  el.innerHTML = `<div class="meta"><span>${esc(it.id)}</span><span>${esc(it.kind)}</span><span>${it.features.join(', ')}</span><span>§ ${esc(it.section)}</span></div>
    <div class="en">${render(it.en, it.spans)}</div>
    ${terms ? '<div class="meta">Glossary: ' + terms + '</div>' : ''}
    <details><summary>Ngữ cảnh</summary>
      ${ctx.prev ? '<p><b>Trước:</b> ' + esc(ctx.prev) + '</p>' : ''}
      ${(ctx.display_math || []).map(d => tex(d, true)).join('')}
      ${ctx.next ? '<p><b>Sau:</b> ' + esc(ctx.next) + '</p>' : ''}
      ${ctx.image ? '<img loading="lazy" src="' + esc(ctx.image) + '" alt="">' : ''}
    </details>
    ${(it.draft_issues || []).length ? '<div class="issues">⚠ ' + it.draft_issues.map(esc).join(' · ') + '</div>' : ''}
    ${it.revision_notes ? '<div class="issues">✎ ' + esc(it.revision_notes) + '</div>' : ''}
    ${(it.draft_history || []).length ? '<details><summary>Bản nháp trước (' + esc(it.draft_by || '') + ' đã biên tập)</summary><div class="preview">' + render(it.draft_history[it.draft_history.length - 1], it.spans) + '</div></details>' : ''}
    <textarea aria-label="Bản dịch"></textarea>
    <div class="preview"></div>
    <div class="meta"><button data-s="ok" class="s-ok">Đúng</button><button data-s="edited" class="s-edited">Đã sửa</button><button data-s="rejected" class="s-rejected">Loại</button></div>
    <input type="text" placeholder="Ghi chú (tùy chọn)" aria-label="Ghi chú">`;
  const ta = el.querySelector('textarea'), pv = el.querySelector('.preview'), notes = el.querySelector('input');
  ta.value = st.vi; notes.value = st.notes;
  const paint = () => {
    const s = state(it); pv.innerHTML = render(ta.value, it.spans);
    el.querySelectorAll('button').forEach(b => b.toggleAttribute('data-on', b.dataset.s === s.status));
  };
  const put = patch => { save(it.id, Object.assign(state(it), patch)); paint(); progress(); };
  ta.addEventListener('input', () => put({vi: ta.value}));
  notes.addEventListener('input', () => put({notes: notes.value}));
  el.querySelectorAll('button').forEach(b => b.addEventListener('click', () => put({vi: ta.value, status: b.dataset.s})));
  paint();
  return el;
}
function draw() {
  const only = document.getElementById('onlyTodo').checked, list = document.getElementById('list');
  list.replaceChildren(...items.filter(it => !only || state(it).status === 'todo').map(card));
  progress();
}
document.getElementById('onlyTodo').addEventListener('change', draw);
document.getElementById('export').addEventListener('click', () => {
  const out = items.map(it => Object.assign({id: it.id}, state(it))).filter(r => r.status !== 'todo');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 1)], {type: 'application/json'}));
  a.download = 'review.json'; a.click();
});
draw();
</script></body></html>
"""


def build(items: list[dict]) -> str:
    data = json.dumps(items, ensure_ascii=False).replace("</", "<\\/")
    return TEMPLATE.replace("__DATA__", data)
