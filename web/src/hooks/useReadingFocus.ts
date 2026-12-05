import { useEffect, useRef } from "react";
import { postFocus } from "../api/client";
import type { BlockRange } from "../api/types";

/** Debounce viewport changes during scrolling (docs/04 S1.9). */
export const FOCUS_DEBOUNCE_MS = 600;

export function useReadingFocus(range: BlockRange | null | undefined, epoch = 0, immediate = false) {
  const sent = useRef<{ range: BlockRange | null; epoch: number } | null>(null);
  useEffect(() => {
    if (range === undefined) return;
    const prev = sent.current;
    if (prev?.epoch === epoch && prev.range?.first === range?.first && prev.range?.last === range?.last) return;
    const send = () => {
      sent.current = { range, epoch };
      postFocus(range).catch(() => {});
    };
    if (immediate) return send();
    const t = setTimeout(send, FOCUS_DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [range, epoch, immediate]);
}
