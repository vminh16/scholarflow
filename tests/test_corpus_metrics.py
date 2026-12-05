"""Corpus crop-overlap accounting, including page and edge boundaries."""

import importlib.util
from dataclasses import replace
from pathlib import Path

import pymupdf

from scholarflow.adapters.pdf_parser import PdfParser
from scholarflow.core.models import BlockKind

spec = importlib.util.spec_from_file_location(
    "corpus_metrics", Path(__file__).parents[1] / "experiments/figures/corpus_metrics.py"
)
corpus_metrics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(corpus_metrics)


def test_overlap_metric_counts_displays_once_and_excludes_touching_edges_and_other_pages(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "The following expression is displayed separately:")
    p.insert_text((220, 140), "x = y", fontname="symb")
    path = tmp_path / "overlap-metric.pdf"
    doc.save(path)
    [equation] = [
        b for b in PdfParser().parse(str(path)).blocks if b.kind is BlockKind.DISPLAY_MATH
    ]
    figure = replace(equation, kind=BlockKind.FIGURE, id="figure")
    assert corpus_metrics.overlapping_display_crops([equation, figure, figure]) == 1
    assert corpus_metrics.overlapping_display_crops([equation, replace(figure, page=1)]) == 0
    x0, y0, x1, y1 = equation.bbox
    touching = replace(figure, bbox=(x0, y1, x1, y1 + 0.05))
    assert corpus_metrics.overlapping_display_crops([equation, touching]) == 0
    assert corpus_metrics.overlapping_display_crops([figure, figure]) == 0
