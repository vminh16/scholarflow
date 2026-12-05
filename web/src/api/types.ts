// Mirrors the backend contract in docs/02-architecture.md §5. Keep in sync with core/models.py.

export type BlockKind = "text" | "heading" | "display_math" | "figure" | "code";
export type Status = "pending" | "running" | "done" | "flagged" | "error";
export type BlockRange = { first: number; last: number };

export interface Span {
  kind: "m" | "c" | "r"; // math (LaTeX) | code | reference
  value: string;
  source?: { page: number; bbox: Block["bbox"]; uncertain: boolean } | null;
}

export interface Block {
  id: string;
  index: number;
  page: number;
  kind: BlockKind;
  bbox: [number, number, number, number]; // normalized to the page
  text: string; // source with <m1/> <c1/> <r1/> tags
  spans: Record<string, Span>;
  section: string; // TOC path, e.g. "6 Deep Feedforward Networks > 6.5 Back-Propagation"
}

export interface Book {
  id: string;
  title: string;
  page_count: number;
  blocks: Block[];
  source_lang: string;
  target_lang: string;
}

export interface Translation {
  id: string;
  text: string;
  status: Status;
  issues: string[];
}

export type ServerEvent =
  | { type: "status"; id: string; status: Status }
  | { type: "delta"; id: string; d: string }
  | { type: "reset"; id: string }
  | ({ type: "done" } & Translation);

export type Policy = "TRANSLATE" | "PARENTHETICAL" | "KEEP_EN";

export interface Term {
  source: string;
  target: string;
  policy: Policy;
}

// v0.1-reader (docs/02 §5.1b). Keep in sync with core/annotations.py.
export type AnnotationKind = "highlight" | "note";
export type Color = "yellow" | "green" | "blue" | "pink";
export const COLORS: Color[] = ["yellow", "green", "blue", "pink"];

export interface Annotation {
  id: string; // UUID made by the client
  book_id: string;
  page: number; // 0-based
  kind: AnnotationKind;
  rects: [number, number, number, number][]; // normalized to the page, like Block.bbox
  color: Color;
  quote: string;
  note: string;
  block_id: string;
  created: string;
  updated: string;
}

export type Scale = number | "auto" | "page-width" | "page-fit";

export interface ReaderState {
  book_id: string;
  page: number;
  scale: Scale;
}
