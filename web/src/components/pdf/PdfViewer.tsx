// ADAPTER: the only module that touches pdf.js (docs/02 §3). The rest of the app sees ViewerHandle.
import { pdfjs } from "./pdfjs-global";
import { EventBus, FindState, PDFFindController, PDFHistory, PDFLinkService, PDFViewer } from "pdfjs-dist/web/pdf_viewer.mjs";
import "pdfjs-dist/web/pdf_viewer.css";
import { useEffect, useImperativeHandle, useRef, useState, type ReactNode, type Ref } from "react";
import type { Scale } from "../../api/types";
import type { Box } from "./coords";

export const TOP = 24; // px: an anchored point sits this far below the top edge
const DISABLE_EDITOR = -1; // AnnotationEditorType.DISABLE: annotations are ours (docs/04 R3)

export interface OutlineItem {
  title: string;
  dest: unknown;
  items: OutlineItem[];
}
export interface FindStatus {
  state: "idle" | "found" | "notfound" | "wrapped" | "pending";
  current: number;
  total: number;
}
export interface ViewerHandle {
  /** Programmatic follow (reader -> PDF): no onNavigate, so the panes never chase each other. */
  scrollTo(page: number, yRatio: number): void;
  /** Explicit jump by the reader: also reports onNavigate so the translation pane follows. */
  goTo(page: number, yRatio: number): void;
  /** A page number typed by the reader: recorded in history, so Alt+← comes back. */
  goToPage(page: number): void;
  goToDest(dest: unknown): void;
  setScale(s: Scale): void;
  zoom(dir: 1 | -1): void;
  find(query: string, again: boolean, previous: boolean): void;
  /** Page box in the scrolled content (for the overlay), or in the viewport (for selections). */
  pageBox(page: number, client?: boolean): Box | null;
  /** Viewport and nearby pages in scrolled content coordinates. */
  visiblePages(): { viewport: Box; pages: Map<number, Box> } | null;
}

const FIND_STATE: Record<number, FindStatus["state"]> = {
  [FindState.FOUND]: "found",
  [FindState.NOT_FOUND]: "notfound",
  [FindState.WRAPPED]: "wrapped",
  [FindState.PENDING]: "pending",
};

type Outline = Awaited<ReturnType<pdfjs.PDFDocumentProxy["getOutline"]>> | null;
const toOutline = (o: Outline): OutlineItem[] =>
  (o ?? []).map((i) => ({ title: i.title, dest: i.dest, items: toOutline(i.items as Outline) }));

export interface ViewerEvents {
  onReady(numPages: number, outline: OutlineItem[]): void;
  onPage(page: number): void;
  onScale(scale: Scale): void;
  /** `explicit`: a jump (outline, link, page number, search, history), not plain scrolling. */
  onNavigate(page: number, yRatio: number, explicit: boolean): void;
  /** True while the PDF pane leads: its scrolling then moves the translation. */
  leading(): boolean;
  onLayout(): void;
  onFind(f: FindStatus): void;
}

export default function PdfViewer({
  url,
  handle,
  events,
  children,
  onPointerUp,
  onPointerMove,
}: {
  url: string;
  handle: Ref<ViewerHandle>;
  events: ViewerEvents;
  children: ReactNode; // overlay, positioned with pageBox()
  onPointerUp: (e: React.PointerEvent<HTMLDivElement>) => void;
  onPointerMove: (e: React.PointerEvent<HTMLDivElement>) => void;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<HTMLDivElement>(null);
  const [renderState, setRenderState] = useState<"loading" | "ready" | { error: string }>("loading");
  const pdf = useRef<{ viewer: PDFViewer; eventBus: EventBus; linkService: PDFLinkService } | null>(null);
  const quiet = useRef(false); // a zoom re-scrolls the current page: not a jump by the reader
  const cb = useRef(events);
  cb.current = events;

  const pageBox = (page: number, client = false): Box | null => {
    const div: HTMLElement | undefined = pdf.current?.viewer.getPageView(page)?.div;
    const c = containerRef.current;
    if (!div || !c) return null;
    const r = div.getBoundingClientRect();
    if (client) return { left: r.left, top: r.top, width: r.width, height: r.height };
    const cr = c.getBoundingClientRect();
    return { left: r.left - cr.left + c.scrollLeft, top: r.top - cr.top + c.scrollTop, width: r.width, height: r.height };
  };

  // Use the scroll position: pdf.js updates currentPageNumber a frame later.
  const pageAt = (y: number) => {
    let lo = 0;
    let hi = (pdf.current?.viewer.pagesCount ?? 0) - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if ((pageBox(mid)?.top ?? Infinity) <= y) lo = mid;
      else hi = mid - 1;
    }
    return lo;
  };

  const emitNav = (explicit: boolean) => {
    const c = containerRef.current;
    if (!c || (!explicit && !cb.current.leading())) return;
    const y = c.scrollTop + TOP;
    const page = pageAt(y);
    const box = pageBox(page);
    if (box) cb.current.onNavigate(page, Math.min(1, Math.max(0, (y - box.top) / box.height)), explicit);
  };
  const jumped = () => emitNav(true);

  const withoutNav = (f: () => void) => {
    quiet.current = true;
    try {
      f();
    } finally {
      quiet.current = false;
    }
  };

  const scrollTo = (page: number, yRatio: number) => {
    const box = pageBox(page);
    if (box && containerRef.current) containerRef.current.scrollTop = box.top + yRatio * box.height - TOP;
  };

  useImperativeHandle(handle, () => ({
    scrollTo,
    goTo(page, yRatio) {
      scrollTo(page, yRatio);
      requestAnimationFrame(jumped);
    },
    goToPage(page) {
      pdf.current?.linkService.goToPage(page + 1);
    },
    goToDest(dest) {
      if (dest) void pdf.current?.linkService.goToDestination(dest as string | unknown[]);
    },
    setScale(s) {
      const p = pdf.current;
      if (p) withoutNav(() => (p.viewer.currentScaleValue = String(s)));
    },
    zoom(dir) {
      const p = pdf.current;
      if (p) withoutNav(() => (dir > 0 ? p.viewer.increaseScale() : p.viewer.decreaseScale()));
    },
    find(query, again, previous) {
      pdf.current?.eventBus.dispatch("find", {
        source: null, type: again ? "again" : "", query, caseSensitive: false, entireWord: false,
        highlightAll: true, findPrevious: previous, matchDiacritics: false,
      }); // prettier-ignore
    },
    pageBox,
    visiblePages() {
      const c = containerRef.current;
      if (!c?.clientHeight || !c.clientWidth || !pdf.current?.viewer.pagesCount) return null;
      const viewport = { left: c.scrollLeft, top: c.scrollTop, width: c.clientWidth, height: c.clientHeight };
      const pages = new Map<number, Box>();
      for (let page = pageAt(viewport.top); page < pdf.current.viewer.pagesCount; page++) {
        const box = pageBox(page);
        if (!box || box.top >= viewport.top + viewport.height) break;
        if (box.top + box.height > viewport.top) pages.set(page, box);
      }
      return { viewport, pages };
    },
  }));

  useEffect(() => {
    let disposed = false;
    const fail = (error: Error) => {
      if (!disposed) setRenderState({ error: `Không hiển thị được bản gốc: ${error.message}` });
    };
    const container = containerRef.current!;
    const element = viewerRef.current!;
    const eventBus = new EventBus();
    const linkService = new PDFLinkService({ eventBus });
    const findController = new PDFFindController({ eventBus, linkService });
    const viewer = new PDFViewer({
      container, viewer: element, eventBus, linkService, findController,
      removePageBorders: true, annotationEditorMode: DISABLE_EDITOR,
    }); // prettier-ignore
    linkService.setViewer(viewer);
    const history = new PDFHistory({ linkService, eventBus });
    linkService.setHistory(history);
    pdf.current = { viewer, eventBus, linkService };

    // links and outline entries land in scrollPageIntoView: the translation pane follows them
    const scrollPageIntoView = viewer.scrollPageIntoView.bind(viewer);
    viewer.scrollPageIntoView = (args) => {
      scrollPageIntoView(args);
      if (!quiet.current) requestAnimationFrame(jumped);
    };
    const layout = () => requestAnimationFrame(() => cb.current.onLayout());
    eventBus.on("pagechanging", (e: { pageNumber: number }) => cb.current.onPage(e.pageNumber - 1));
    eventBus.on("scalechanging", (e: { scale: number; presetValue?: string }) => {
      cb.current.onScale((e.presetValue as Scale | undefined) ?? e.scale);
      layout();
    });
    eventBus.on("pagesloaded", layout); // every page now has its own size
    const onRendered = ({ cssTransform, error }: { cssTransform: boolean; error: Error | null }) => {
      if (disposed || cssTransform) return;
      eventBus.off("pagerendered", onRendered);
      if (error) fail(error);
      else setRenderState("ready");
    };
    eventBus.on("pagerendered", onRendered);
    eventBus.on("updatefindmatchescount", (e: { matchesCount: { current: number; total: number } }) =>
      cb.current.onFind({ state: "found", ...e.matchesCount }),
    );
    eventBus.on("updatefindcontrolstate", (e: { state: number; matchesCount: { current: number; total: number } }) => {
      cb.current.onFind({ state: FIND_STATE[e.state] ?? "idle", ...e.matchesCount });
      if (e.state === FindState.FOUND || e.state === FindState.WRAPPED) requestAnimationFrame(jumped);
    });
    let frame = 0;
    const onScroll = () => {
      if (cb.current.leading()) frame ||= requestAnimationFrame(() => ((frame = 0), emitNav(false)));
    };
    container.addEventListener("scroll", onScroll, { passive: true });
    const onPop = () => requestAnimationFrame(() => requestAnimationFrame(jumped)); // Alt+← / Alt+→
    window.addEventListener("popstate", onPop);
    const ro = new ResizeObserver(() => {
      if (viewer.pagesCount && container.clientWidth && container.clientHeight) {
        if (isNaN(Number(viewer.currentScaleValue)))
          withoutNav(() => (viewer.currentScaleValue = viewer.currentScaleValue));
        viewer.update();
      }
      layout();
    });
    ro.observe(container);

    const task = pdfjs.getDocument(url);
    task.promise
      .then((doc) => {
        if (disposed) return;
        eventBus.on("pagesinit", async () => {
          withoutNav(() => (viewer.currentScaleValue = "auto"));
          const outline = await doc.getOutline().catch(() => null);
          if (disposed) return;
          cb.current.onReady(doc.numPages, toOutline(outline));
          layout();
        });
        viewer.setDocument(doc);
        void viewer.pagesPromise?.catch(fail);
        linkService.setDocument(doc);
        // resetHistory: on reload the browser keeps the old history.state, which would jump back over our restore
        history.initialize({ fingerprint: doc.fingerprints[0] ?? url, resetHistory: true, updateUrl: false });
      })
      .catch(fail);
    return () => {
      disposed = true;
      ro.disconnect();
      container.removeEventListener("scroll", onScroll);
      cancelAnimationFrame(frame);
      window.removeEventListener("popstate", onPop);
      pdf.current = null;
      void task.destroy();
    };
  }, [url]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="pdf-stage">
      <div ref={containerRef} className="pdf-viewport" aria-busy={renderState === "loading"}
        onPointerUp={onPointerUp} onPointerMove={onPointerMove} onPointerLeave={onPointerMove}>
        <div ref={viewerRef} className="pdfViewer" />
        <div className="pdf-overlay">{children}</div>
      </div>
      {renderState !== "ready" && (
        <div className="pdf-message" role={renderState === "loading" ? "status" : "alert"}>
          {renderState === "loading" ? "Đang tải bản PDF…" : renderState.error}
        </div>
      )}
    </div>
  );
}
