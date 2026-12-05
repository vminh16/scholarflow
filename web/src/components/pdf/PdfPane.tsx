import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { exportPdf, getState, PDF_URL, putState } from "../../api/client";
import type { Annotation, BlockRange, Book, Color, Scale } from "../../api/types";
import { useAnnotations } from "../../hooks/useAnnotations";
import { lead, type Anchor, type Leader } from "../ReaderPane";
import { AnnotationLayer, ColorPicker, NoteEditor } from "./AnnotationLayer";
import { blockAt, contains, normalizeRects, toPage, visiblePdfRange, type NRect } from "./coords";
import PdfViewer, { type FindStatus, type OutlineItem, type ViewerEvents, type ViewerHandle } from "./PdfViewer";
import Sidebar from "./Sidebar";
import Toolbar, { type Tool } from "./Toolbar";

const clampScale = (s: Scale) => (typeof s === "number" ? Math.min(5, Math.max(0.25, s)) : s);

/** Left pane: the original PDF with the basics of a PDF reader (docs/04 v0.1-reader). */
export default memo(function PdfPane({
  book,
  anchor,
  active,
  leader,
  onNavigate,
  onFocus,
  onError,
  onHover,
}: {
  book: Book;
  anchor: Anchor | null;
  active: string | null;
  leader: React.RefObject<Leader>;
  onNavigate(page: number, yRatio: number): void;
  onFocus(range: BlockRange | null, immediate?: boolean): void;
  onError(msg: string): void;
  /** The pointer is over this block of the original ("" = none): the translation marks it. */
  onHover(id: string): void;
}) {
  const v = useRef<ViewerHandle>(null);
  const pageInput = useRef<HTMLInputElement>(null);
  const findInput = useRef<HTMLInputElement>(null);
  const restored = useRef(false);
  const [numPages, setNumPages] = useState(0);
  const [outline, setOutline] = useState<OutlineItem[]>([]);
  const [page, setPage] = useState(0);
  const [scale, setScale] = useState<Scale>("auto");
  const [find, setFind] = useState<FindStatus>({ state: "idle", current: 0, total: 0 });
  const [, setLayout] = useState(0); // bump: page boxes moved, redraw the overlay
  const [sidebar, setSidebar] = useState(false);
  const [tool, setTool] = useState<Tool>("select");
  const [selection, setSelection] = useState<{ page: number; rects: NRect[]; quote: string } | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const { items, save, remove } = useAnnotations(onError);
  const list = useMemo(() => Object.values(items).sort((a, b) => a.page - b.page || a.rects[0][1] - b.rects[0][1]), [items]);

  const reportFocus = (explicit = false) => {
    if (!explicit && leader.current !== "pdf") return;
    const view = v.current?.visiblePages();
    if (!view) return;
    leader.current = "pdf";
    onFocus(visiblePdfRange(book.blocks, view.viewport, view.pages), explicit);
  };

  const events: ViewerEvents = {
    onReady(n, o) {
      setNumPages(n);
      setOutline(o);
      getState()
        .then((s) => {
          v.current?.setScale(s.scale);
          // wait for the new scale's layout before jumping into the page
          requestAnimationFrame(() => v.current?.goTo(Math.min(s.page, n - 1), 0));
        })
        .catch(() => {}) // first open, or the backend restarted: start at page 1
        .finally(() => (restored.current = true));
    },
    onPage: setPage,
    onScale: setScale,
    onNavigate(page, yRatio, explicit) {
      reportFocus(explicit);
      onNavigate(page, yRatio);
    },
    leading: () => leader.current === "pdf",
    onLayout() {
      setLayout((x) => x + 1);
      reportFocus();
    },
    onFind: setFind,
  };

  // the reader scrolled the translation: bring the same spot of the same block to the top
  useEffect(() => {
    if (leader.current === "pdf") return; // the translation is following us: don't chase it back
    const b = anchor && book.blocks[anchor.index];
    if (b) v.current?.scrollTo(b.page, b.bbox[1] + anchor.ratio * (b.bbox[3] - b.bbox[1]));
  }, [anchor, book, leader]);

  // remember page and zoom; never before the saved position was restored, or it would be overwritten
  useEffect(() => {
    if (!restored.current) return;
    const t = setTimeout(() => putState({ page, scale: clampScale(scale) }).catch((e) => console.warn(e)), 1000);
    return () => clearTimeout(t);
  }, [page, scale]);

  // shortcuts as in Evince
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      const k = e.key.toLowerCase();
      const act = { f: () => findInput.current?.focus(), l: () => pageInput.current?.focus(),
        "=": () => v.current?.zoom(1), "+": () => v.current?.zoom(1), "-": () => v.current?.zoom(-1) }[k]; // prettier-ignore
      if (act) {
        e.preventDefault();
        act();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const make = (page: number, rects: NRect[], kind: Annotation["kind"], color: Color, quote = ""): Annotation => ({
    id: crypto.randomUUID(), book_id: book.id, page, kind, rects, color, quote, note: "",
    block_id: blockAt(book.blocks, page, rects[0]), created: "", updated: "",
  }); // prettier-ignore

  const onPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    const pageEl = (e.target as HTMLElement).closest<HTMLElement>(".page");
    const sel = window.getSelection();
    if (sel && !sel.isCollapsed && sel.rangeCount) {
      const range = sel.getRangeAt(0);
      const startPage = range.startContainer.parentElement?.closest<HTMLElement>(".page");
      const p = Number(startPage?.dataset.pageNumber) - 1;
      const box = v.current?.pageBox(p, true);
      // shortcut: a selection over two pages keeps only the part on its first page
      const rects = box ? normalizeRects(range.getClientRects(), box) : [];
      if (rects.length) setSelection({ page: p, rects, quote: sel.toString().trim().slice(0, 2000) });
      return;
    }
    setSelection(null);
    if (!pageEl) return;
    const p = Number(pageEl.dataset.pageNumber) - 1;
    const box = v.current?.pageBox(p, true);
    if (!box) return;
    const [x, y] = toPage(e.clientX, e.clientY, box);
    if (tool === "note") {
      const a = make(p, [[x, y, Math.min(1, x + 0.02), Math.min(1, y + 0.015)]], "note", "yellow");
      save(a);
      setEditing(a.id);
      setTool("select");
      return;
    }
    const hit = list.find((a) => a.page === p && a.kind === "highlight" && a.rects.some((r) => contains(r, x, y)));
    setEditing(hit?.id ?? null);
  };

  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const pageEl = (e.target as HTMLElement).closest<HTMLElement>(".page");
    const p = Number(pageEl?.dataset.pageNumber) - 1;
    const box = pageEl && v.current?.pageBox(p, true);
    if (!box) return onHover("");
    const [x, y] = toPage(e.clientX, e.clientY, box);
    onHover(blockAt(book.blocks, p, [x, y, x + 0.001, y + 0.001]));
  };

  const highlight = (color: Color, edit: boolean) => {
    if (!selection) return;
    const a = make(selection.page, selection.rects, "highlight", color, selection.quote);
    save(a);
    window.getSelection()?.removeAllRanges();
    setSelection(null);
    if (edit) setEditing(a.id);
  };

  const popAt = (page: number, r: NRect, below = true) => {
    const box = v.current?.pageBox(page);
    return box ? { left: box.left + r[0] * box.width, top: box.top + (below ? r[3] : r[1]) * box.height + 6 } : null;
  };
  const editingA = editing ? items[editing] : undefined;
  const editPos = editingA && popAt(editingA.page, editingA.rects.at(-1)!);
  const selPos = selection && popAt(selection.page, selection.rects.at(-1)!);
  const pageBox = useCallback((p: number) => v.current?.pageBox(p) ?? null, []);

  return (
    <section className="pane pdf" aria-label="Bản gốc" data-tool={tool} {...lead(leader, "pdf", () => reportFocus())}>
      <Toolbar page={page} numPages={numPages} scale={scale} find={find} tool={tool} sidebar={sidebar}
        pageInput={pageInput} findInput={findInput}
        onSidebar={() => setSidebar((s) => !s)}
        onPage={(p) => v.current?.goToPage(p)}
        onScale={(s) => v.current?.setScale(s)}
        onZoom={(d) => v.current?.zoom(d)}
        onFind={(q, again, prev) => v.current?.find(q, again, prev)}
        onTool={setTool}
        onExport={() => exportPdf().catch((e) => onError(`Không xuất được PDF: ${e.message}`))} />
      <div className="pdf-body">
        {sidebar && (
          <Sidebar outline={outline} annotations={list}
            onDest={(d) => v.current?.goToDest(d)}
            onAnnotation={(a) => {
              v.current?.goTo(a.page, Math.max(0, a.rects[0][1] - 0.05));
              setEditing(a.id);
            }} />
        )}
        <PdfViewer url={PDF_URL} handle={v} events={events} onPointerUp={onPointerUp} onPointerMove={onPointerMove}>
          <AnnotationLayer annotations={list} pageBox={pageBox} active={active ? book.blocks.find((b) => b.id === active) : undefined}
            onOpen={setEditing} />
          {selection && selPos && (
            <div className="ann-pop sel" style={selPos} onPointerUp={(e) => e.stopPropagation()}>
              <ColorPicker onPick={(c) => highlight(c, false)} />
              <button type="button" onClick={() => highlight("yellow", true)}>Ghi chú</button>
            </div>
          )}
          {editingA && editPos && (
            <NoteEditor key={editingA.id} a={editingA} pos={editPos} onSave={save}
              onDelete={(id) => {
                remove(id);
                setEditing(null);
              }}
              onClose={() => setEditing(null)} />
          )}
        </PdfViewer>
      </div>
    </section>
  );
});
