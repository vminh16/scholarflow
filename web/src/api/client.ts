import type { Annotation, BlockRange, Book, ReaderState, Scale, ServerEvent, Term, Translation } from "./types";

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

export const getBook = () => fetch("/api/book").then((r) => json<Book>(r));
export const getTranslations = (signal?: AbortSignal) =>
  fetch("/api/translations", { signal }).then((r) => json<Translation[]>(r));
export const getGlossary = () => fetch("/api/glossary").then((r) => json<{ seed: Term[]; user: Term[] }>(r));

export const putGlossary = (terms: Term[]) =>
  fetch("/api/glossary", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(terms),
  }).then((r) => json<{ requeued: number }>(r));

/** Translate blocks first..last whenever the reading window is done; no range = stop. */
export const postAhead = (first: number | null, last: number | null) =>
  fetch("/api/ahead", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ first, last }),
  }).then((r) => {
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
  });

/** Report the visible range, or boost the block the reader points at (docs/04 UC8). */
export const postFocus = (focus: BlockRange | { pin: number } | null) =>
  fetch("/api/focus", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(focus && "pin" in focus
      ? { index: focus.pin, pin: true }
      : { index: focus?.first ?? null, last: focus?.last }),
  });

/** EventSource reconnects by itself; `onOpen` runs on every (re)connect so the caller can resync. */
export function openEvents(onEvent: (e: ServerEvent) => void, onOpen: () => void): () => void {
  const es = new EventSource("/api/events");
  es.onopen = onOpen;
  es.onmessage = (m) => onEvent(JSON.parse(m.data) as ServerEvent);
  return () => es.close();
}

export const blockImage = (id: string) => `/api/blocks/${encodeURIComponent(id)}/image`;
export const mathImage = (id: string, number: string) =>
  `/api/blocks/${encodeURIComponent(id)}/math/${number}/image`;
export const PDF_URL = "/api/book/pdf";

const sendJson = (method: string, url: string, body: unknown) =>
  fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const getAnnotations = () => fetch("/api/annotations").then((r) => json<Annotation[]>(r));
export const putAnnotation = (a: Annotation) =>
  sendJson("PUT", `/api/annotations/${a.id}`, a).then((r) => json<Annotation>(r));
export const deleteAnnotation = (id: string) =>
  fetch(`/api/annotations/${id}`, { method: "DELETE" }).then((r) => json<{ deleted: string }>(r));

export const getState = () => fetch("/api/state").then((r) => json<ReaderState>(r));
export const putState = (s: { page: number; scale: Scale }) => sendJson("PUT", "/api/state", s).then((r) => json<ReaderState>(r));

/** The original stays untouched: the server writes the annotations into a copy. */
export async function exportPdf(): Promise<void> {
  const res = await fetch("/api/export", { method: "POST" });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "annotated.pdf";
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
