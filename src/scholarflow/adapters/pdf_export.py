"""Write the reader's annotations into a COPY of the PDF (docs/04 R5). The original is never touched."""

from pathlib import Path

import pymupdf

from scholarflow.core.annotations import Annotation

RGB = {
    "yellow": (1.0, 0.92, 0.23),
    "green": (0.55, 0.85, 0.45),
    "blue": (0.55, 0.75, 1.0),
    "pink": (1.0, 0.6, 0.75),
}


def export_annotated(pdf_path: Path, annotations: list[Annotation]) -> bytes:
    doc = pymupdf.open(pdf_path)
    try:
        for a in annotations:
            page = doc[a.page]
            w, h = page.rect.width, page.rect.height
            rects = [pymupdf.Rect(x0 * w, y0 * h, x1 * w, y1 * h) for x0, y0, x1, y1 in a.rects]
            if a.kind == "highlight":
                annot = page.add_highlight_annot([r.quad for r in rects])
                annot.set_colors(stroke=RGB[a.color])
            else:
                annot = page.add_text_annot(rects[0].tl, a.note or a.quote, icon="Note")
                annot.set_colors(stroke=RGB[a.color])
            if a.note:
                annot.set_info(content=a.note, title="ScholarFlow")
            annot.update()
        return doc.tobytes(garbage=1, deflate=True)
    finally:
        doc.close()
