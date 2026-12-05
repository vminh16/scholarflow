// pdf_viewer.mjs reads the core library from globalThis.pdfjsLib when it is evaluated,
// so this module must be imported before it (ES modules evaluate in import order).
import * as pdfjs from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;
(globalThis as { pdfjsLib?: typeof pdfjs }).pdfjsLib = pdfjs;
export { pdfjs };
