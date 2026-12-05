import { useState } from "react";
import type { Annotation } from "../../api/types";
import type { OutlineItem } from "./PdfViewer";

export default function Sidebar({
  outline,
  annotations,
  onDest,
  onAnnotation,
}: {
  outline: OutlineItem[];
  annotations: Annotation[];
  onDest(dest: unknown): void;
  onAnnotation(a: Annotation): void;
}) {
  const [tab, setTab] = useState<"toc" | "notes">("toc");
  return (
    <aside className="pdf-sidebar" aria-label="Thanh bên">
      <div className="tabs" role="tablist">
        <button type="button" role="tab" aria-selected={tab === "toc"} onClick={() => setTab("toc")}>Mục lục</button>
        <button type="button" role="tab" aria-selected={tab === "notes"} onClick={() => setTab("notes")}>
          Chú thích ({annotations.length})
        </button>
      </div>
      {tab === "toc" ? (
        outline.length ? <Tree items={outline} onDest={onDest} /> : <p className="hint">Sách không có mục lục nhúng.</p>
      ) : annotations.length ? (
        <ul className="notes">
          {annotations.map((a) => (
            <li key={a.id}>
              <button type="button" onClick={() => onAnnotation(a)}>
                <span className={`swatch ann-${a.color}`} aria-hidden />
                <span className="where">Tr. {a.page + 1}</span>
                <span className="what">{a.note || a.quote || "Ghi chú"}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="hint">Bôi đen chữ để tô sáng, hoặc dùng "Ghim ghi chú".</p>
      )}
    </aside>
  );
}

function Tree({ items, onDest }: { items: OutlineItem[]; onDest(dest: unknown): void }) {
  return (
    <ul className="toc">
      {items.map((i, k) => (
        <li key={k}>
          <button type="button" onClick={() => onDest(i.dest)} disabled={!i.dest}>{i.title}</button>
          {i.items.length > 0 && <Tree items={i.items} onDest={onDest} />}
        </li>
      ))}
    </ul>
  );
}
