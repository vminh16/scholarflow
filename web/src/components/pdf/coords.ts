// Pure geometry for PDF viewports and annotations, using rects normalized to the page (like Block.bbox).
// No DOM, no pdf.js: unit-tested in coords.test.ts.
import type { Block, BlockRange } from "../../api/types";

export type NRect = [number, number, number, number]; // x0, y0, x1, y1 in [0, 1]
export interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}
interface ClientRect {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

const clamp = (v: number) => Math.min(1, Math.max(0, v));
const round = (v: number) => Math.round(v * 1e4) / 1e4;

/** Client rects of a text selection -> rects on the page, merged to one per line. */
export function normalizeRects(rects: Iterable<ClientRect>, page: Box): NRect[] {
  const out: NRect[] = [];
  for (const r of rects) {
    const x0 = clamp((r.left - page.left) / page.width);
    const x1 = clamp((r.right - page.left) / page.width);
    const y0 = clamp((r.top - page.top) / page.height);
    const y1 = clamp((r.bottom - page.top) / page.height);
    if ((x1 - x0) * page.width < 1 || (y1 - y0) * page.height < 1) continue; // empty, or on another page
    out.push([x0, y0, x1, y1]);
  }
  return mergeLines(out);
}

/** The text layer yields one rect per span: join those that share a line. */
export function mergeLines(rects: NRect[]): NRect[] {
  const lines: NRect[] = [];
  for (const r of [...rects].sort((a, b) => a[1] - b[1] || a[0] - b[0])) {
    const l = lines.find((l) => Math.min(l[3], r[3]) - Math.max(l[1], r[1]) > 0.5 * Math.min(l[3] - l[1], r[3] - r[1]));
    if (l) {
      l[0] = Math.min(l[0], r[0]);
      l[1] = Math.min(l[1], r[1]);
      l[2] = Math.max(l[2], r[2]);
      l[3] = Math.max(l[3], r[3]);
    } else lines.push([...r]);
  }
  return lines.map((l) => l.map(round) as NRect);
}

/** Point in page pixels -> normalized point. */
export function toPage(x: number, y: number, page: Box): [number, number] {
  return [clamp((x - page.left) / page.width), clamp((y - page.top) / page.height)];
}

export const contains = (r: NRect, x: number, y: number) => r[0] <= x && x <= r[2] && r[1] <= y && y <= r[3];

/** Inclusive range of book blocks that intersect the PDF viewport. */
export function visiblePdfRange(
  blocks: Pick<Block, "index" | "page" | "bbox">[],
  viewport: Box,
  pages: ReadonlyMap<number, Box>,
): BlockRange | null {
  const clips = new Map<number, NRect>();
  for (const [page, box] of pages) {
    if (!box.width || !box.height) continue;
    const [x0, y0] = toPage(viewport.left, viewport.top, box);
    const [x1, y1] = toPage(viewport.left + viewport.width, viewport.top + viewport.height, box);
    if (x0 < x1 && y0 < y1) clips.set(page, [x0, y0, x1, y1]);
  }
  let first = Infinity;
  let last = -1;
  for (const b of blocks) {
    const clip = clips.get(b.page);
    if (clip && b.bbox[0] < clip[2] && b.bbox[2] > clip[0] && b.bbox[1] < clip[3] && b.bbox[3] > clip[1]) {
      first = Math.min(first, b.index);
      last = Math.max(last, b.index);
    }
  }
  return last >= 0 ? { first, last } : null;
}

/** The Book IR block on `page` that overlaps `rect` most, or "" if none does. */
export function blockAt(blocks: { id: string; page: number; bbox: NRect }[], page: number, rect: NRect): string {
  let best = "";
  let area = 0;
  for (const b of blocks) {
    if (b.page !== page) continue;
    const w = Math.min(b.bbox[2], rect[2]) - Math.max(b.bbox[0], rect[0]);
    const h = Math.min(b.bbox[3], rect[3]) - Math.max(b.bbox[1], rect[1]);
    if (w > 0 && h > 0 && w * h > area) [best, area] = [b.id, w * h];
  }
  return best;
}
