import { useEffect, useState, type RefObject } from "react";
import type { Scale } from "../../api/types";
import type { FindStatus } from "./PdfViewer";

export type Tool = "select" | "note";
const PRESETS: [Scale, string][] = [
  ["auto", "Tự động"],
  ["page-width", "Vừa chiều rộng"],
  ["page-fit", "Vừa trang"],
  [0.5, "50%"],
  [0.75, "75%"],
  [1, "100%"],
  [1.25, "125%"],
  [1.5, "150%"],
  [2, "200%"],
  [3, "300%"],
];

export default function Toolbar(props: {
  page: number;
  numPages: number;
  scale: Scale;
  find: FindStatus;
  tool: Tool;
  sidebar: boolean;
  pageInput: RefObject<HTMLInputElement | null>;
  findInput: RefObject<HTMLInputElement | null>;
  onSidebar(): void;
  onPage(page: number): void;
  onScale(s: Scale): void;
  onZoom(dir: 1 | -1): void;
  onFind(query: string, again: boolean, previous: boolean): void;
  onTool(t: Tool): void;
  onExport(): void;
}) {
  const [pageText, setPageText] = useState("1");
  const [query, setQuery] = useState("");
  useEffect(() => setPageText(String(props.page + 1)), [props.page]);
  const known = PRESETS.some(([v]) => v === props.scale);
  const f = props.find;

  if (!props.numPages) return null;

  return (
    <div className="pdf-toolbar" role="toolbar" aria-label="Công cụ PDF">
      <button type="button" className="icon" aria-label="Mục lục và chú thích" aria-pressed={props.sidebar}
        onClick={props.onSidebar} title="Mục lục và chú thích">
        <span aria-hidden="true">☰</span>
      </button>
      <form
        className="pageno"
        onSubmit={(e) => {
          e.preventDefault();
          const n = Number(pageText);
          if (Number.isInteger(n) && n >= 1 && n <= props.numPages) props.onPage(n - 1);
          else setPageText(String(props.page + 1));
        }}
      >
        <input ref={props.pageInput} aria-label="Số trang (Ctrl+L)" inputMode="numeric" size={4} value={pageText}
          onChange={(e) => setPageText(e.target.value)} onFocus={(e) => e.target.select()} />
        <span>/ {props.numPages}</span>
      </form>
      <div className="zoom">
        <button type="button" aria-label="Thu nhỏ (Ctrl −)" onClick={() => props.onZoom(-1)}>−</button>
        <select aria-label="Mức zoom" value={String(props.scale)}
          onChange={(e) => props.onScale(isNaN(Number(e.target.value)) ? (e.target.value as Scale) : Number(e.target.value))}>
          {!known && typeof props.scale === "number" && (
            <option value={String(props.scale)}>{Math.round(props.scale * 100)}%</option>
          )}
          {PRESETS.map(([v, label]) => (
            <option key={String(v)} value={String(v)}>{label}</option>
          ))}
        </select>
        <button type="button" aria-label="Phóng to (Ctrl +)" onClick={() => props.onZoom(1)}>+</button>
      </div>
      <form role="search" className="find" onSubmit={(e) => e.preventDefault()}>
        <input ref={props.findInput} type="search" placeholder="Tìm trong PDF (Ctrl+F)" aria-label="Tìm trong PDF" value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            props.onFind(e.target.value, false, false);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") props.onFind(query, true, e.shiftKey);
          }}
        />
        <button type="button" aria-label="Kết quả trước" disabled={!query} onClick={() => props.onFind(query, true, true)}>‹</button>
        <button type="button" aria-label="Kết quả sau" disabled={!query} onClick={() => props.onFind(query, true, false)}>›</button>
        <span className="count" aria-live="polite">
          {!query ? "" : f.state === "notfound" ? "Không thấy" : f.total ? `${f.current}/${f.total}` : "Đang tìm…"}
        </span>
      </form>
      <button type="button" className="icon" aria-label="Ghim ghi chú" aria-pressed={props.tool === "note"}
        onClick={() => props.onTool(props.tool === "note" ? "select" : "note")}
        title="Bấm vào trang để ghim một ghi chú. Bôi đen chữ để tô sáng.">
        <span aria-hidden="true">✎</span>
      </button>
      <button type="button" className="icon" aria-label="Xuất PDF" onClick={props.onExport}
        title="Xuất PDF có chú thích">
        <span aria-hidden="true">↓</span>
      </button>
    </div>
  );
}
