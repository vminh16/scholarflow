import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { blockImage } from "../api/client";
import type { Block, BlockRange, Book, Status, Translation } from "../api/types";
import type { Translations } from "../hooks/useTranslations";
import { Tagged } from "./Tagged";
import { needsSourceForMath } from "./inlineMath";
import { visibleReaderRange } from "./readingRange";

export type Mode = "vi" | "both";
export type Leader = "pdf" | "reader";
/** Handlers that mark a pane as the one the reader is driving (wheel, touch, keys, scrollbar). */
export const lead = (leader: React.RefObject<Leader>, who: Leader, onLead: () => void) => {
  const set = () => {
    if (leader.current === who) return;
    leader.current = who;
    onLead();
  };
  return { onWheel: set, onPointerDown: set, onTouchStart: set, onKeyDown: set };
};
/** Pages around the reading point whose blocks are rendered; the rest are empty boxes of about
 * the right height. A 548-page book is 6600 blocks and 5000 formulas: all of them cost the tab 2 GB. */
const RENDER_PAGES = 3;
const STATUS_LABEL: Record<Exclude<Status, "done">, string> = {
  pending: "Chờ dịch",
  running: "Đang dịch…",
  flagged: "Cần kiểm tra",
  error: "Lỗi dịch",
};

export interface Anchor {
  index: number; // first block visible at the top of the reader
  ratio: number; // how far the top edge is into that block, 0..1
}

export default function ReaderPane({
  book,
  translations,
  translationsReady,
  mode,
  active,
  jump,
  reveal,
  leader,
  onActive,
  onAnchor,
  onFocus,
}: {
  book: Book;
  translations: Translations;
  translationsReady: boolean;
  mode: Mode;
  active: string | null;
  jump: { index: number; ratio: number } | null; // a new object = put this point of the block at the top
  reveal: string | null; // hovered in the PDF: make sure this block is on screen
  leader: React.RefObject<Leader>;
  onActive: (id: string | null) => void;
  onAnchor: (a: Anchor) => void;
  onFocus: (range: BlockRange | null) => void;
}) {
  const ref = useRef<HTMLElement>(null);
  const measureSoon = useRef<() => void>(() => {});
  const [centerPage, setCenterPage] = useState(0);
  // a jump first renders the target's pages, then scrolls to the real (not estimated) block
  useLayoutEffect(() => {
    if (jump) setCenterPage(book.blocks[jump.index]?.page ?? 0);
  }, [jump, book]);
  const applied = useRef<typeof jump>(null); // centerPage also changes on plain scrolling: jump once
  useLayoutEffect(() => {
    const el = ref.current;
    const target = jump && jump !== applied.current && el?.querySelector<HTMLElement>(`[data-index="${jump.index}"]`);
    if (!el || !target || target.dataset.placeholder) return;
    applied.current = jump;
    const r = target.getBoundingClientRect();
    el.scrollTop += r.top + jump.ratio * r.height - el.getBoundingClientRect().top - 1;
  }, [jump, centerPage]);
  useEffect(() => {
    const el = reveal && ref.current?.querySelector<HTMLElement>(`[data-id="${reveal}"]`);
    if (el) el.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [reveal]);
  // image blocks are cropped from the page: size them relative to the text column
  const textWidth = useMemo(() => {
    const w = book.blocks.filter((b) => b.kind === "text").map((b) => b.bbox[2] - b.bbox[0]);
    return w.sort((a, b) => a - b)[Math.floor(w.length * 0.9)] ?? 0.75;
  }, [book]);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let frame = 0;
    const measure = () => {
      frame = 0;
      if (!el.clientHeight) return;
      const blocks = el.querySelectorAll<HTMLElement>("[data-index]"); // placeholders get swapped
      const top = el.getBoundingClientRect().top + el.clientTop;
      const range = visibleReaderRange(blocks.length, (i) => blocks[i].getBoundingClientRect(), top, top + el.clientHeight);
      if (leader.current === "reader") {
        onFocus(range && {
          first: Number(blocks[range.first].dataset.index),
          last: Number(blocks[range.last].dataset.index),
        });
      }
      if (!range) return;
      const child = blocks[range.first];
      const r = child.getBoundingClientRect();
      const ratio = Math.min(1, Math.max(0, (top + 1 - r.top) / Math.max(r.height, 1)));
      const index = Number(child.dataset.index);
      setCenterPage(book.blocks[index].page);
      onAnchor({ index, ratio });
    };
    const onScroll = () => (frame ||= requestAnimationFrame(measure));
    measureSoon.current = onScroll;
    const ro = new ResizeObserver(onScroll);
    ro.observe(el);
    ro.observe(el.firstElementChild!); // the visible range can change as translations and images lay out
    measure();
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      ro.disconnect();
      el.removeEventListener("scroll", onScroll);
      cancelAnimationFrame(frame);
    };
  }, [onAnchor, onFocus, book, leader]);

  return (
    <section ref={ref} className="pane reader" aria-label="Bản dịch" aria-busy={!translationsReady} lang={book.target_lang} {...lead(leader, "reader", () => measureSoon.current())}>
      <div className="column">
        {book.blocks.map((b) => (
          <BlockView
            key={b.id}
            block={b}
            t={translations[b.id]}
            translationsReady={translationsReady}
            mode={mode}
            active={active === b.id}
            textWidth={textWidth}
            onActive={onActive}
            near={Math.abs(b.page - centerPage) <= RENDER_PAGES}
            sourceLang={book.source_lang}
          />
        ))}
      </div>
    </section>
  );
}

const BlockView = memo(function BlockView({
  block,
  t,
  translationsReady,
  mode,
  active,
  textWidth,
  onActive,
  near,
  sourceLang,
}: {
  block: Block;
  t: Translation | undefined;
  translationsReady: boolean;
  mode: Mode;
  active: boolean;
  textWidth: number;
  onActive: (id: string | null) => void;
  near: boolean;
  sourceLang: string;
}) {
  const common = {
    "data-index": block.index,
    "data-id": block.id,
    className: `block ${block.kind}${active ? " active" : ""}`,
    onMouseEnter: () => onActive(block.id),
    onMouseLeave: () => onActive(null),
    onClick: () => onActive(block.id), // touch screens have no hover
  };
  const status = t?.status ?? (translationsReady ? "pending" : undefined);
  const statusLabel = status && status !== "done" ? STATUS_LABEL[status] : undefined;
  if (!near) {
    // ~75 characters a line at 1.7 x 17 px; images keep their aspect at their share of the column
    const [x0, y0, x1, y1] = block.bbox;
    const image = block.kind === "display_math" || block.kind === "figure";
    const h = image
      ? (650 * Math.min(1, (x1 - x0) / textWidth) * (y1 - y0) * 1.3) / Math.max(x1 - x0, 0.01)
      : Math.ceil(block.text.length / 75) * 29;
    const statusHeight = statusLabel && status !== "pending" && (block.kind === "text" || block.kind === "heading") ? 17 : 0;
    return <div data-index={block.index} data-id={block.id} data-placeholder="1" className="block" style={{ height: h + statusHeight }} />;
  }
  if (block.kind === "display_math" || block.kind === "figure") {
    const width = Math.min(100, ((block.bbox[2] - block.bbox[0]) / textWidth) * 100);
    return (
      <figure {...common}>
        <img
          className={block.kind === "display_math" ? "math-crop" : undefined}
          src={blockImage(block.id)}
          loading="lazy"
          alt={block.kind === "figure" ? "Hình trong sách gốc" : "Công thức trong sách gốc"}
          style={{ width: `${width}%` }}
        />
      </figure>
    );
  }
  if (block.kind === "code") {
    return (
      <pre {...common} lang="en">
        {block.text}
      </pre>
    );
  }
  const Tag = block.kind === "heading" ? "h2" : "p";
  const hasVi = !!t?.text && !needsSourceForMath(t);
  const showSource = mode === "both" || !hasVi || status === "running";
  // Keep the source readable and stationary while the translation grows below it.
  const source = (
    <Tag className="source" lang={sourceLang}>
      <Tagged text={block.text} spans={block.spans} blockId={block.id} />
    </Tag>
  );
  const vi = hasVi && (
    <Tag className="vi">
      <Tagged text={t!.text} spans={block.spans} blockId={block.id} streaming={status === "running"} />
    </Tag>
  );
  return (
    <div {...common} data-status={status}>
      {statusLabel && <p className={status === "pending" ? "sr-only" : "block-status"} lang="vi">{statusLabel}</p>}
      {showSource && source}
      {vi}
      {status === "flagged" && (
        <p className="note" lang="vi">Bản dịch chưa đạt kiểm tra tự động: {t!.issues.join("; ")}</p>
      )}
      {status === "error" && (
        <p className="note" lang="vi">Sẽ tự thử lại. {t!.issues.join("; ")}</p>
      )}
    </div>
  );
});
