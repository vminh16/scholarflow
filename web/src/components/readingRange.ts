import type { BlockRange } from "../api/types";

/** Visible offsets in the reader's ordered list of block elements. */
export function visibleReaderRange(
  count: number,
  rect: (i: number) => { top: number; bottom: number },
  top: number,
  bottom: number,
): BlockRange | null {
  if (bottom <= top) return null;
  let lo = 0;
  let hi = count;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (rect(mid).bottom > top) hi = mid;
    else lo = mid + 1;
  }
  const first = lo;
  while (lo < count && rect(lo).top < bottom) lo++;
  return lo > first ? { first, last: lo - 1 } : null;
}
