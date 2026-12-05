import { langName } from "./lang";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getBook, postAhead, postFocus } from "./api/client";
import type { BlockRange, Book } from "./api/types";
import GlossaryPanel from "./components/GlossaryPanel";
import PdfPane from "./components/pdf/PdfPane";
import ReaderPane, { type Anchor, type Leader, type Mode } from "./components/ReaderPane";
import { useReadingFocus } from "./hooks/useReadingFocus";
import { useTranslations } from "./hooks/useTranslations";

const POINT_DWELL_MS = 400; // resting, not passing over on the way elsewhere

type Theme = "auto" | "light" | "dark";
const NEXT_THEME: Record<Theme, Theme> = { auto: "light", light: "dark", dark: "auto" };
const THEME_LABEL: Record<Theme, string> = { auto: "theo máy", light: "sáng", dark: "tối" };
const THEME_ICON: Record<Theme, string> = { auto: "◐", light: "☀", dark: "☾" };

/** onLibrary: desktop mode only, back to the home screen (book list). */
export default function App({ onLibrary }: { onLibrary?: () => void } = {}) {
  const [book, setBook] = useState<Book | null>(null);
  const [error, setError] = useState("");
  const [mode, setMode] = useState<Mode>("vi");
  const [glossary, setGlossary] = useState(false);
  const [narrowView, setNarrowView] = useState<"reader" | "pdf">("reader");
  const [anchor, setAnchor] = useState<Anchor | null>(null);
  const [focus, setFocus] = useState<{ range: BlockRange | null; immediate: boolean }>();
  const [active, setActive] = useState<string | null>(null);
  const [reveal, setReveal] = useState<string | null>(null);
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const saved = localStorage.getItem("theme");
      return saved === "light" || saved === "dark" ? saved : "auto";
    } catch {
      return "auto";
    }
  });
  useEffect(() => {
    if (theme === "auto") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("theme", theme);
    } catch {
      /* private window: the choice lasts this session only */
    }
  }, [theme]);
  const [jump, setJump] = useState<{ index: number; ratio: number } | null>(null);
  // the pane the reader last touched drives the other one; the follower never pushes back
  const leader = useRef<Leader>("reader");
  useEffect(() => {
    const narrow = window.matchMedia("(max-width: 800px)");
    const selectVisiblePane = () => {
      if (narrow.matches) leader.current = narrowView;
    };
    selectVisiblePane();
    narrow.addEventListener("change", selectVisiblePane);
    return () => narrow.removeEventListener("change", selectVisiblePane);
  }, [narrowView]);
  const [notice, setNotice] = useState("");
  const [translations, epoch, translationsReady] = useTranslations();
  useReadingFocus(focus?.range, epoch, focus?.immediate);

  useEffect(() => {
    getBook()
      .then((b) => {
        setBook(b);
        document.title = `${b.title} · ScholarFlow`;
      })
      .catch((e) => setError(`Không mở được sách: ${e.message}. Kiểm tra cửa sổ chạy lệnh scholarflow.`));
  }, []);

  // UC8: the pointer rests on a paragraph that is not translated yet: translate it next
  useEffect(() => {
    const b = active && book?.blocks.find((x) => x.id === active);
    const status = b && translations[b.id]?.status;
    if (!b || status === "done" || status === "flagged" || status === "running") return;
    const t = setTimeout(() => postFocus({ pin: b.index }).catch(() => {}), POINT_DWELL_MS);
    return () => clearTimeout(t);
  }, [active, book]); // eslint-disable-line react-hooks/exhaustive-deps -- not on every streamed token
  const onAnchor = useCallback((a: Anchor) => setAnchor(a), []);
  const onFocus = useCallback((range: BlockRange | null, immediate = false) => {
    setFocus((prev) => {
      if (prev && prev.range?.first === range?.first && prev.range?.last === range?.last && (!immediate || prev.immediate)) return prev;
      return { range, immediate };
    });
  }, []);
  const onHover = useCallback((id: string) => {
    setActive(id || null);
    if (id) setReveal(id);
  }, []);
  const onNotice = useCallback((msg: string) => setNotice(msg), []);
  // the PDF moved (scrolled while leading, or a jump: outline, link, page number, search):
  // put the same spot of the same block at the top of the translation
  const onNavigate = useCallback(
    (page: number, y: number) => {
      const blocks = book?.blocks ?? [];
      const b = blocks.find((b) => b.page === page && b.bbox[3] > y) ?? blocks.find((b) => b.page > page);
      if (!b) return;
      setJump({ index: b.index, ratio: Math.min(1, Math.max(0, (y - b.bbox[1]) / (b.bbox[3] - b.bbox[1] || 1))) });
    },
    [book],
  );
  // the chapter of the paragraph being read: the widest TOC level spanning at most 80 pages
  // (a book's top level may be a Part); no TOC: the next 20 pages
  const chapterIndex = focus?.range?.first ?? anchor?.index;
  const chapter = useMemo(() => {
    const b = book && chapterIndex !== undefined ? book.blocks[chapterIndex] : null;
    if (!book || !b) return null;
    const parts = b.section ? b.section.split(" > ") : [];
    const range = (inIt: (x: Book["blocks"][number]) => boolean) => {
      let first = b.index;
      let last = b.index;
      while (first > 0 && inIt(book.blocks[first - 1])) first--;
      while (last + 1 < book.blocks.length && inIt(book.blocks[last + 1])) last++;
      return { first, last };
    };
    for (let k = 1; k <= parts.length; k++) {
      const prefix = parts.slice(0, k).join(" > ");
      const r = range((x) => x.section === prefix || x.section.startsWith(prefix + " > "));
      if (book.blocks[r.last].page - book.blocks[r.first].page <= 80) return { title: parts[k - 1], ...r };
    }
    return { title: `trang ${b.page + 1}–${b.page + 20}`, ...range((x) => x.page >= b.page && x.page < b.page + 20) };
  }, [book, chapterIndex]);
  const [ahead, setAhead] = useState<{ title: string; first: number; last: number } | null>(null);
  const aheadLeft = useMemo(() => {
    if (!book || !ahead) return 0;
    return book.blocks
      .slice(ahead.first, ahead.last + 1)
      .filter((b) => (b.kind === "text" || b.kind === "heading") && !["done", "flagged"].includes(translations[b.id]?.status)).length;
  }, [book, ahead, translations]);
  const toggleAhead = () => {
    const next = ahead ? null : chapter;
    postAhead(next?.first ?? null, next?.last ?? null)
      .then(() => setAhead(next))
      .catch((e) => setNotice(`Không bật được dịch trước: ${e.message}`));
  };
  const progress = useMemo(() => {
    if (!book || !translationsReady) return "";
    const ids = book.blocks.filter((b) => b.kind === "text" || b.kind === "heading").map((b) => b.id);
    const done = ids.filter((id) => ["done", "flagged"].includes(translations[id]?.status)).length;
    return `${done}/${ids.length}`;
  }, [book, translations, translationsReady]);
  const themeLabel = `Đổi giao diện (${THEME_LABEL[theme]})`;

  if (error) return <p className="fatal">{error}</p>;
  if (!book) return <p className="fatal" role="status">Đang mở sách…</p>;

  return (
    <div className="app" data-narrow={narrowView}>
      <header className="toolbar">
        {onLibrary && (
          <button type="button" className="icon" aria-label="Thư viện" title="Mở sách khác" onClick={onLibrary}>
            <span aria-hidden="true">☰</span>
          </button>
        )}
        <h1 title={book.title}>{book.title}</h1>
        <span className="progress" role={translationsReady ? undefined : "status"}
          title={translationsReady ? `Đã dịch ${progress} đoạn` : "Đang tải bản dịch…"}>
          {translationsReady ? `Dịch ${progress}` : "Đang tải…"}
        </span>
        <button type="button" aria-pressed={!!ahead} disabled={!translationsReady || (!ahead && !chapter)} onClick={toggleAhead}
          title={`Dịch sẵn "${(ahead ?? chapter)?.title ?? ""}" trong lúc bạn đọc. Trang đang đọc luôn được ưu tiên.`}>
          {!ahead ? "Dịch trước cả chương" : aheadLeft ? `Còn ${aheadLeft} đoạn` : "Xong chương"}
        </button>
        <div className="seg" role="group" aria-label="Chế độ hiển thị">
          <button type="button" aria-pressed={mode === "vi"} onClick={() => setMode("vi")}>
            {langName(book.target_lang)}
          </button>
          <button type="button" aria-pressed={mode === "both"} onClick={() => setMode("both")}>
            Song ngữ
          </button>
        </div>
        <button type="button" className="narrow-only" onClick={() => {
          const next = narrowView === "reader" ? "pdf" : "reader";
          leader.current = next;
          setNarrowView(next);
        }}>
          {narrowView === "reader" ? "Bản gốc" : "Bản dịch"}
        </button>
        <button type="button" className="icon" aria-label={themeLabel} title={themeLabel} onClick={() => setTheme((t) => NEXT_THEME[t])}>
          <span aria-hidden="true">{THEME_ICON[theme]}</span>
        </button>
        <button type="button" className="icon" aria-label="Thuật ngữ" title="Thuật ngữ" aria-expanded={glossary} onClick={() => setGlossary((g) => !g)}>
          <span aria-hidden="true">📖︎</span>
        </button>
      </header>
      <main className="layout">
        <PdfPane book={book} anchor={anchor} active={active} leader={leader} onNavigate={onNavigate} onFocus={onFocus} onError={onNotice} onHover={onHover} />
        <ReaderPane book={book} translations={translations} translationsReady={translationsReady} mode={mode} active={active} jump={jump} reveal={reveal} leader={leader} onActive={setActive} onAnchor={onAnchor} onFocus={onFocus} />
        {glossary && <GlossaryPanel source={book.source_lang} target={book.target_lang} onClose={() => setGlossary(false)} />}
      </main>
      {notice && (
        <div className="notice" role="alert">
          {notice}
          <button type="button" aria-label="Đóng" onClick={() => setNotice("")}>×</button>
        </div>
      )}
    </div>
  );
}
