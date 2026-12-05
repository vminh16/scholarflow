import { memo } from "react";
import { mathImage } from "../api/client";
import type { Span } from "../api/types";
import { inlineMathHtml } from "./inlineMath";

const TAG = /<([mcr])(\d+)\/>/g;
const MATH_ALT = "Công thức trong sách gốc";

/**
 * Text with placeholder tags. Model output is only ever rendered as text nodes; the one
 * HTML insertion is KaTeX's own output for a span the parser extracted from the PDF.
 */
export const Tagged = memo(function Tagged({
  text,
  spans,
  blockId,
  streaming = false,
}: {
  text: string;
  spans: Record<string, Span>;
  blockId: string;
  streaming?: boolean;
}) {
  const src = streaming ? text.replace(/<(?:[mcr]\d*\/?)?$/, "") : text; // drop a half-streamed tag
  const out: React.ReactNode[] = [];
  let last = 0;
  for (const m of src.matchAll(TAG)) {
    if (m.index > last) out.push(src.slice(last, m.index));
    const span = spans[m[0]];
    const key = `${m.index}`;
    if (!span) out.push(m[0]); // invented by the model; QA flags it
    else if (span.kind === "m") {
      const html = inlineMathHtml(span);
      if (html !== null) {
        out.push(<span key={key} className="math" dangerouslySetInnerHTML={{ __html: html }} />);
      } else if (span.source) {
        out.push(
          <img
            key={key}
            className="math-crop"
            src={mathImage(blockId, m[2])}
            loading="lazy"
            alt={MATH_ALT}
            style={{ maxWidth: "100%", maxHeight: "1.45em", verticalAlign: "-0.3em" }}
          />,
        );
      } else {
        out.push(<span key={key}>[{MATH_ALT}]</span>);
      }
    } else if (span.kind === "c") out.push(<code key={key}>{span.value}</code>);
    else out.push(<span key={key} className="ref">{span.value}</span>);
    last = m.index + m[0].length;
  }
  if (last < src.length) out.push(src.slice(last));
  return <>{out}</>;
});
