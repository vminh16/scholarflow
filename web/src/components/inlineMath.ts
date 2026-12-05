import katex from "katex";
import type { Span, Translation } from "../api/types";

const mathCache = new Map<string, string | null>();

export function inlineMathHtml(span: Span): string | null {
  if (span.source?.uncertain || !span.value.trim()) return null;
  const cached = mathCache.get(span.value);
  if (cached !== undefined) return cached;
  let html = null;
  try {
    html = katex.renderToString(span.value, { throwOnError: true, strict: "error" });
  } catch {
    // Keep the original glyphs available when KaTeX rejects the reconstruction.
  }
  mathCache.set(span.value, html);
  return html;
}

export function needsSourceForMath(t: Translation | undefined): boolean {
  return t?.status === "flagged" && t.issues.some((issue) => /^(missing|extra) <m\d+\/>$/.test(issue));
}
