"""PdfParser on a synthetic two-page PDF (no copyrighted books in the repo)."""

from dataclasses import asdict

import pymupdf
import pytest

from scholarflow.adapters.pdf_parser import PdfParser
from scholarflow.core.models import BlockKind, book_from_dict

FONTS = {"t": "helv", "m": "symb", "c": "cour", "b": "hebo", "ti": "times-italic"}


def put(page, x, y, runs, size=11):
    """runs: (text, font key, size or None, baseline shift up)."""
    for text, font, sz, up in runs:
        sz = sz or size
        page.insert_text((x, y - up), text, fontname=FONTS[font], fontsize=sz)
        x += pymupdf.get_text_length(text, fontname=FONTS[font], fontsize=sz)


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    put(p, 72, 30, [("CHAPTER 1. TEST BOOK", "t", 8, 0)])
    put(p, 72, 80, [("1.1 Intro", "b", 16, 0)])
    put(p, 90, 110, [("The gradient of ", "t", None, 0), ("x", "m", None, 0),
                     (" is computed by ", "t", None, 0), ("get_grad", "c", None, 0),
                     (" with ", "t", None, 0), ("W", "m", None, 0), ("2", "t", 7, 4),
                     (" and some more words to fill", "t", None, 0)])  # fmt: skip
    put(p, 72, 124, [("the line, as shown in Figure 1.2, and the differ-", "t", None, 0)])
    put(p, 72, 138, [("ence is small.", "t", None, 0)])
    put(p, 90, 152, [("Second paragraph starts here and is long enough to look like body.", "t", None, 0)])  # fmt: skip
    put(p, 250, 180, [("y = W x", "m", None, 0)])
    put(p, 480, 180, [("(1.1)", "t", None, 0)])
    put(p, 90, 210, [("This sentence is cut by a page break and the reader still gets one", "t", None, 0)])  # fmt: skip
    put(p, 72, 224, [("paragraph that runs over the bottom of the page and keeps going", "t", None, 0)])  # fmt: skip
    put(p, 290, 800, [("7", "t", 9, 0)])
    p2 = doc.new_page(width=595, height=842)
    put(p2, 72, 80, [("on the next page with ", "t", None, 0), ("x", "m", None, 0),
                     (" in the same paragraph.", "t", None, 0)])  # fmt: skip
    path = tmp_path_factory.mktemp("pdf") / "synthetic.pdf"
    doc.save(path)
    return PdfParser().parse(str(path))


def texts(book, kind):
    return [b for b in book.blocks if b.kind is kind]


def test_running_header_and_page_number_are_dropped(book):
    joined = " ".join(b.text for b in book.blocks)
    assert "CHAPTER" not in joined
    assert not any(b.text == "7" for b in book.blocks)


def test_heading(book):
    assert [b.text for b in texts(book, BlockKind.HEADING)] == ["1.1 Intro"]


def test_paragraph_with_math_code_ref_script_and_hyphenation(book):
    first = texts(book, BlockKind.TEXT)[0]
    assert first.text == (
        "The gradient of <m1/> is computed by <c1/> with <m2/> and some more words to fill "
        "the line, as shown in <r1/>, and the difference is small."
    )
    assert {k: s.value for k, s in first.spans.items()} == {
        "<m1/>": "x",
        "<c1/>": "get_grad",
        "<m2/>": "W^{2}",
        "<r1/>": "Figure 1.2",
    }


def test_indent_starts_a_new_paragraph(book):
    assert texts(book, BlockKind.TEXT)[1].text.startswith("Second paragraph")


def test_inline_math_keeps_its_glyph_bounds_and_page_across_paragraph_merges(book):
    first = texts(book, BlockKind.TEXT)[0]
    script = first.spans["<m2/>"].source
    assert script.page == 0 and not script.uncertain
    x0, y0, x1, y1 = script.bbox
    assert 0 < x0 < x1 < 1 and 0 < y0 < y1 < 1
    assert (x1 - x0) * 595 < 20  # W and its superscript, not the rest of the line
    assert y0 * 842 < 106 < 110 < y1 * 842
    joined = next(b for b in book.blocks if "on the next page with" in b.text)
    assert joined.page == 0 and joined.spans["<m1/>"].source.page == 1
    assert book_from_dict(asdict(book)) == book


def test_display_equation_is_its_own_untranslated_block(book):
    [display] = texts(book, BlockKind.DISPLAY_MATH)
    assert display.text == "" and not display.kind.translatable
    assert display.bbox[0] > 0.4  # centred, numbered (1.1) at the right


@pytest.mark.parametrize("rotation", [0, 90])
def test_figure_crops_follow_page_objects_and_keep_side_prose(tmp_path, rotation):
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=800)
        page.set_cropbox(pymupdf.Rect(14, 18, 586, 782))
        page.insert_text((72, 78), "A paragraph introducing the illustrations in this section.")
        image = pymupdf.Rect(78, 100, 240, 180)
        pixels = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), False)
        pixels.set_rect(pixels.irect, (36, 96, 180))
        page.insert_image(image, pixmap=pixels, keep_proportion=False)
        page.insert_text((72, 202), "Figure 1: An embedded raster illustration.")

        # The panels are separate paths, and the raster and vector plots have different widths.
        first = pymupdf.Rect(80, 245, 195, 342)
        second = pymupdf.Rect(222, 247, 304, 337)
        page.draw_polyline([first.tl, first.bl, first.br])
        page.draw_line((86, 329), (188, 254))
        page.draw_rect(second)
        page.insert_text((65, 324), "Voltage", fontsize=9, rotate=90)
        page.insert_text((308, 290), "High", fontsize=9)
        page.insert_text((109, 356), "Time (seconds)", fontsize=9)
        page.insert_text((350, 356), "This side paragraph must survive.")
        page.insert_text((350, 370), "Its second line is short.")
        page.insert_text((72, 384), "Figure 2: Two panels showing the measured signal.")
        page.insert_text((250, 430), "y = W x", fontname="symb")
        page.set_rotation(rotation)

        labels = [page.search_for(label)[0] for label in ("Voltage", "High", "Time (seconds)")]
        expected = [(r * page.rotation_matrix) for r in (image, first, second, *labels)]
        side = page.search_for("This side paragraph must survive.")[0] * page.rotation_matrix
        w, h = page.rect.width, page.rect.height
        path = tmp_path / "objects.pdf"
        doc.save(path)

    parsed = PdfParser().parse(str(path))
    raster, vector = texts(parsed, BlockKind.FIGURE)
    raster_box, vector_box = [
        pymupdf.Rect(x0 * w, y0 * h, x1 * w, y1 * h)
        for x0, y0, x1, y1 in (raster.bbox, vector.bbox)
    ]
    assert tuple(raster_box) == pytest.approx(tuple(expected[0]), abs=0.1)
    assert all((vector_box + (-0.1, -0.1, 0.1, 0.1)).contains(r) for r in expected[1:])
    assert not vector_box.intersects(side)
    prose = " ".join(b.text for b in texts(parsed, BlockKind.TEXT))
    assert "This side paragraph must survive. Its second line is short." in prose
    assert "Time (seconds)" not in prose
    assert len(texts(parsed, BlockKind.DISPLAY_MATH)) == 1


def test_short_prose_is_preserved_without_graphics(tmp_path):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 120), "A short paragraph stays in the text.")
        page.insert_text((72, 200), "Figure 1: A caption without an image or drawing.")
        page.insert_text((72, 260), "Algorithm 6.3 shows how to compute the answer.")
        page.insert_text((72, 274), "This sentence is part of that paragraph.")
        path = tmp_path / "prose.pdf"
        doc.save(path)

    parsed = PdfParser().parse(str(path))
    assert not texts(parsed, BlockKind.FIGURE)
    prose = " ".join(b.text for b in texts(parsed, BlockKind.TEXT))
    assert "A short paragraph stays in the text." in prose
    assert "shows how to compute the answer. This sentence is part of that paragraph." in prose


def test_paragraph_cut_by_a_page_break_is_joined(book):
    last = texts(book, BlockKind.TEXT)[-1]
    assert last.page == 0
    assert last.text.endswith("keeps going on the next page with <m1/> in the same paragraph.")
    assert not any(b.page == 1 for b in book.blocks)


def test_ids_order_and_bbox(book):
    assert [b.index for b in book.blocks] == list(range(len(book.blocks)))
    assert len({b.id for b in book.blocks}) == len(book.blocks)
    assert all(0 <= v <= 1 for b in book.blocks for v in b.bbox)
    assert book.page_count == 2 and len(book.id) == 64


def test_line_break_before_accented_lowercase_does_not_crash(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    put(p, 72, 100, [("This approach is called the na-", "t", None, 0)])
    p.insert_text((72, 114), "ïve method by most authors.", fontsize=11)
    path = tmp_path / "accent.pdf"
    doc.save(path)
    [block] = PdfParser().parse(str(path)).blocks
    assert "na" in block.text and "ve method" in block.text


def test_long_paragraph_is_split_at_sentence_ends(tmp_path):
    """One 2000-character paragraph is minutes of CPU per retry: translate it in pieces."""
    sentence = "Back-propagation computes the gradient of <x> once per node of the graph. "
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    words, line, y = (sentence.replace("<x>", "a cost") * 12).split(), "", 100
    for w in words:
        if pymupdf.get_text_length(line + w, fontsize=11) > 440:
            p.insert_text((72, y), line.strip(), fontsize=11)
            line, y = "", y + 14
        line += w + " "
    p.insert_text((72, y), line.strip(), fontsize=11)
    path = tmp_path / "long.pdf"
    doc.save(path)
    blocks = PdfParser().parse(str(path)).blocks
    assert len(blocks) > 1 and all(b.kind is BlockKind.TEXT for b in blocks)
    assert all(len(b.text) <= 700 and b.text.endswith("graph.") for b in blocks)
    assert " ".join(b.text for b in blocks) == " ".join(words)
    assert [b.bbox[1] for b in blocks] == sorted(b.bbox[1] for b in blocks)


def test_long_paragraph_tail_stub_keeps_sentence_space(tmp_path):
    sentence = "Sentence one has plenty of words to cross six hundred characters. "
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    words, line, y = (sentence * 11).split(), "", 100
    for w in words:
        if pymupdf.get_text_length(line + w, fontsize=11) > 440:
            p.insert_text((72, y), line.strip(), fontsize=11)
            line, y = "", y + 14
        line += w + " "
    p.insert_text((72, y), line.strip(), fontsize=11)
    path = tmp_path / "stub.pdf"
    doc.save(path)
    blocks = PdfParser().parse(str(path)).blocks
    assert "characters. Sentence" in blocks[-1].text
    assert " ".join(b.text for b in blocks) == " ".join(words)


def test_italic_single_letter_variables_are_classified_as_math(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    put(p, 90, 110, [("For any vector ", "t", 11, 0), ("x", "ti", 11, 0),
                     (" in the subset, the cost is minimal and small.", "t", 11, 0)])  # fmt: skip
    put(p, 90, 124, [("Some ", "t", 11, 0), ("emphasis on a word", "ti", 11, 0),
                     (" stays plain text here.", "t", 11, 0)])  # fmt: skip
    path = tmp_path / "italic_var.pdf"
    doc.save(path)
    text = " ".join(b.text for b in PdfParser().parse(str(path)).blocks if b.kind is BlockKind.TEXT)
    blk = next(b for b in PdfParser().parse(str(path)).blocks if "<m1/>" in b.text)
    assert blk.spans["<m1/>"].value == "x"
    assert "emphasis on a word" in text  # italic phrase, incl. lone "a", is not math


def test_unmapped_control_glyphs_do_not_produce_broken_latex():
    from scholarflow.adapters.pdf_parser import Ch, _latex

    chars = [Ch(chr(1), "CMMI10", 10.0, False, 0, 0, 1, 1, 10.0, kind="M"),
             Ch("x", "CMMI10", 10.0, False, 2, 0, 3, 1, 10.0, kind="M")]  # fmt: skip
    latex = _latex(chars, 10.0, 10.0)
    assert chr(1) not in latex and "x" in latex


def test_unmapped_math_run_is_retained_as_uncertain(tmp_path, monkeypatch):
    from scholarflow.adapters import pdf_parser

    extract = pdf_parser._chars

    def with_unmapped_glyph(page, seen):
        chars = extract(page, seen)
        next(c for c in chars if c.font == "Symbol").c = "\ufffd"
        return chars

    monkeypatch.setattr(pdf_parser, "_chars", with_unmapped_glyph)
    with pymupdf.open() as doc:
        page = doc.new_page()
        put(page, 72, 120, [("Let ", "t", None, 0), ("x", "m", None, 0),
                            (" be the original symbol.", "t", None, 0)])  # fmt: skip
        path = tmp_path / "unmapped.pdf"
        doc.save(path)
    [block] = PdfParser().parse(str(path)).blocks
    assert block.text == "Let <m1/> be the original symbol."
    assert block.spans["<m1/>"].source.uncertain


def _two_sections(tmp_path, toc: bool):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    put(p, 72, 80, [("6.4 Architecture Design", "b", 16, 0)])
    put(p, 72, 110, [("Chain-based architectures stack layers one after another in sequence.", "t", None, 0)])  # fmt: skip
    put(p, 72, 160, [("6.5 Back-Propagation", "b", 16, 0)])
    put(p, 72, 190, [("The back-propagation algorithm lets information flow backwards.", "t", None, 0)])  # fmt: skip
    if toc:
        doc.set_toc([[1, "6 Deep Feedforward Networks", 1], [2, "6.4 Architecture Design", 1],
                     [2, "6.5 Backprop", 1]])  # fmt: skip  # shortened title: matched by number
    path = tmp_path / f"sections_{toc}.pdf"
    doc.save(path)
    return [b for b in PdfParser().parse(str(path)).blocks if b.kind is BlockKind.TEXT]


def test_blocks_carry_their_toc_path_even_when_two_sections_share_a_page(tmp_path):
    first, second = _two_sections(tmp_path, toc=True)
    assert first.section == "6 Deep Feedforward Networks > 6.4 Architecture Design"
    assert second.section == "6 Deep Feedforward Networks > 6.5 Backprop"


def test_without_a_toc_the_nearest_heading_names_the_section(tmp_path):
    first, second = _two_sections(tmp_path, toc=False)
    assert (first.section, second.section) == ("6.4 Architecture Design", "6.5 Back-Propagation")


def test_glyph_names_override_a_wrong_tounicode():
    # RLbook2020: CMMI10 subset whose ToUnicode maps theta to a check mark and pi to an arrow,
    # while /Differences names the glyphs correctly; codes mapped to 0 retain their encoding-name fallback
    from scholarflow.adapters.pdf_parser import _glyph_fixes

    diff = "<</Type/Encoding/Differences[33/sigma/lambda/gamma/epsilon/alpha/beta/pi/delta/rho/eta/partialdiff/theta/tau/kappa/omega]>>"
    cmap = """1 begincodespacerange
<00><FF>
endcodespacerange
3 beginbfrange
<21><21><0000>
<25><25><21b5>
<27><27><21e1>
endbfrange
2 beginbfchar
<2c> <2713>
<2f> <0021>
endbfchar"""
    assert _glyph_fixes(diff, cmap) == {"↵": "α", "⇡": "π", "✓": "θ", "!": "ω", "\0!": "σ"}
    # RLbook2020 CMSY10: arrowleft mapped to a space; spaces stay spaces
    assert (
        _glyph_fixes("<</Differences[38/arrowleft]>>", "1 beginbfchar\n<26> <0020>\nendbfchar")
        == {}
    )


def test_ligature_glyph_names_give_plain_letters():
    from scholarflow.adapters.pdf_parser import _glyph_fixes

    # RLbook2020 CMR10: "different" came out as "di↵erent"
    cmap = "1 beginbfchar\n<0b> <21b5>\nendbfchar"
    assert _glyph_fixes("<</Differences[11/ff]>>", cmap) == {"↵": "ff"}


def _algo_pdf(tmp_path, boxed: bool, rules: bool = True):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    body = (
        "Body text before the algorithm is long enough to look like a normal paragraph of a book."
    )
    put(p, 72, 100, [(body, "t", None, 0)])
    if boxed:  # Sutton & Barto: a framed box
        p.draw_rect(pymupdf.Rect(80, 120, 515, 230), color=(0, 0, 0), fill=(0.95, 0.95, 0.95))
        lines = ["Semi-gradient TD(0) for estimating v", "Input: the policy to be evaluated",
                 "Algorithm parameter: step size a > 0", "Loop for each episode:", "    Initialize S"]  # fmt: skip
        y = 140
    else:  # Goodfellow: rule, caption, rule, body, rule
        # Goodfellow's HTML-built PDF: rules live in a page image and a white rect covers the page
        p.draw_rect(p.rect, color=None, fill=(1, 1, 1), overlay=False)
        for y_rule in (115, 133, 230) if rules else ():
            p.draw_line((72, y_rule), (523, y_rule), color=(0, 0, 0), width=0.5)
        lines = ["Algorithm 6.5 The outermost skeleton of back-propagation.", "Require: T, the target set",
                 "Initialize grad_table", "for V in T do", "end for"]  # fmt: skip
        y = 128
    for ln in lines:
        put(p, 90, y, [(ln, "t", None, 0)])
        y += 20 if not boxed and y == 128 else 17
    put(p, 72, 260, [("Body text after the algorithm continues the chapter with more words in it.", "t", None, 0)])  # fmt: skip
    path = tmp_path / f"algo{boxed}{rules}.pdf"
    doc.save(path)
    return PdfParser().parse(str(path))


@pytest.mark.parametrize(("boxed", "rules"), [(True, True), (False, True), (False, False)])
def test_pseudocode_is_one_untranslated_figure(tmp_path, boxed, rules):
    b = _algo_pdf(tmp_path, boxed, rules)
    kinds = [(x.kind, x.text[:12]) for x in b.blocks]
    assert [k for k, _ in kinds] == [BlockKind.TEXT, BlockKind.FIGURE, BlockKind.TEXT], kinds
    fig = b.blocks[1]
    assert fig.bbox[1] < 0.16 and fig.bbox[3] > 0.235  # down to its last line (y = 199 pt)
    assert not any("Initialize" in x.text for x in b.blocks)


def test_body_size_running_header_with_page_number_is_dropped(tmp_path):
    # Sutton & Barto: "104 Chapter 5: Monte Carlo Methods" at 6-7.5% of the page, body size
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    put(p, 72, 60, [("104", "t", None, 0)])
    put(p, 300, 60, [("Chapter 5: Monte Carlo Methods", "t", None, 0)])
    put(
        p,
        72,
        74,
        [("cut by the page break, this line ends a sentence with equation 6", "t", None, 0)],
    )
    put(p, 72, 120, [("Body text of the page is long enough to look like a normal paragraph of a book.", "t", None, 0)])  # fmt: skip
    p2 = doc.new_page(width=595, height=842)
    put(p2, 72, 60, [("5.5. Off-policy Prediction via Importance Sampling", "t", None, 0)])
    put(p2, 505, 60, [("105", "t", None, 0)])
    put(p2, 72, 120, [("More body text of the page, also long enough to look like a normal paragraph.", "t", None, 0)])  # fmt: skip
    put(
        p2, 72, 790, [("2.5. Automatic Differentiation", "t", None, 0)]
    )  # d2l-zh: footer with the number
    put(p2, 505, 790, [("73", "t", None, 0)])
    path = tmp_path / "hdr.pdf"
    doc.save(path)
    b = PdfParser().parse(str(path))
    assert [x.text[:4] for x in b.blocks] == ["cut ", "Body", "More"]


def test_wrapped_chinese_lines_join_without_a_space():
    from scholarflow.adapters.pdf_parser import _join

    a, b = [("t", "执行它的反向传播函数，并访问得")], [("t", "到的梯度。")]
    assert _join(a, b, set(), BlockKind.TEXT) == [("t", "执行它的反向传播函数，并访问得到的梯度。")]
    assert _join([("t", "the")], [("t", "gradient")], set(), BlockKind.TEXT) == [
        ("t", "the gradient")
    ]


def test_two_column_page_is_read_column_by_column(tmp_path):
    # CVPR/AAAI layout: a full-width title, then two columns whose lines share baselines
    doc = pymupdf.open()
    p = doc.new_page(width=612, height=792)
    put(p, 150, 80, [("A Paper Title Across The Whole Page Width", "t", 14, 0)])
    left = "Left column words keep going here and"
    right = "Right column text runs next to it and"
    for k in range(14):
        put(p, 54, 130 + 13 * k, [(f"{left} L{k}", "t", 9, 0)])
        put(p, 320, 130 + 13 * k, [(f"{right} R{k}", "t", 9, 0)])
    path = tmp_path / "two.pdf"
    doc.save(path)
    text = " ".join(b.text for b in PdfParser().parse(str(path)).blocks)
    assert text.index("A Paper Title") < text.index("L0")
    assert text.index("L13") < text.index("R0")  # the whole left column first
    assert "L0 Right" not in text  # no line of one column glued to the other


def test_advent_math_mapping_is_font_scoped():
    from scholarflow.adapters.pdf_parser import _advent_fixes

    assert "".join(_advent_fixes("AdvP4C4E74").get(c, c) for c in "ðjÞ¼þ\x08\x05\\½") == "(|)=+×−≤≥"
    assert _advent_fixes("AdvP4C4E46")["X"] == "∑"
    assert _advent_fixes("AdvP4C4E51")[":"] == "."
    assert _advent_fixes("Times-Roman") == {}
    assert _advent_fixes("AdvP264F") == {}


@pytest.mark.parametrize("punctuation", ["", ":", "."])
def test_caption_without_punctuation_detects_vector_figure(tmp_path, punctuation):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 80), "A body paragraph introduces the drawing below.")
    p.draw_rect(pymupdf.Rect(80, 110, 400, 220))
    p.insert_text((100, 160), "Several words inside the diagram must stay in its crop.")
    p.insert_text((72, 250), f"Figure 1.1{punctuation} A vector diagram")
    path = tmp_path / "caption.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert len(texts(book, BlockKind.FIGURE)) == 1
    assert "Several words" not in " ".join(b.text for b in book.blocks)


def test_captioned_full_width_path_with_loose_bounds_is_one_figure(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page(width=612, height=792)
    shape = p.new_shape()
    shape.draw_rect(pymupdf.Rect(54, 60, 558, 290))
    # A stray path endpoint makes the path bounds extend into the caption.
    shape.draw_line((54, 330), (54, 330))
    shape.finish(color=(0, 0, 0))
    shape.commit()
    for k in range(12):
        p.insert_text(
            (70, 80 + 16 * k),
            "assert Semantically_similar EventObject internal diagram text",
            fontsize=9,
        )
    p.insert_text((54, 320), "Figure 3: Overview of the proposed framework", fontsize=10)
    for k in range(14):
        for x in [54, 320]:
            p.insert_text((x, 370 + 13 * k), "Body column words continue here.", fontsize=9)
    path = tmp_path / "wide.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    [fig] = texts(book, BlockKind.FIGURE)
    assert fig.bbox[1] < 0.08 and fig.bbox[3] > 0.36
    assert "EventObject" not in " ".join(b.text for b in book.blocks)


def test_affiliation_markers_above_body_threshold_are_text(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    put(p, 90, 150, [("Alice Smith", "t", 12, 0), ("1*", "t", 8, 4)])
    put(p, 72, 175, [("1", "t", 8, 4), ("Sun Yat-sen University", "t", 12, 0)])
    for k in range(15):
        put(
            p,
            72,
            240 + 13 * k,
            [("Normal body text with enough words to set the body size.", "t", 10, 0)],
        )
    path = tmp_path / "authors.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert not texts(book, BlockKind.DISPLAY_MATH)
    assert "1Sun Yat-sen University" in " ".join(b.text for b in book.blocks)


def test_footnote_urls_are_text_and_markers_do_not_leak_latex(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    for k in range(15):
        put(
            p,
            72,
            100 + 14 * k,
            [("Normal body text with enough words to set the body size.", "t", 11, 0)],
        )
    put(p, 72, 720, [("1", "t", 6, 3), ("Respectively available from these web sites:", "t", 8, 0)])
    put(
        p, 72, 732, [("freebase.com, cyc.com/opencyc, wordnet.princeton.edu, wikiba.se", "c", 8, 0)]
    )
    put(p, 72, 744, [("2", "t", 6, 3), ("geneontology.org", "c", 8, 0)])
    path = tmp_path / "footnotes.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert not texts(book, BlockKind.CODE)
    [foot] = [b for b in book.blocks if b.bbox[1] > 0.8]
    assert " 2<c2/>" in foot.text and foot.spans["<c2/>"].value == "geneontology.org"
    assert all(span.kind.value == "c" for span in foot.spans.values())


def test_compact_uppercase_running_title_with_number_is_dropped(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page(width=443, height=664)
    put(p, 54, 42, [("FORECAST: BAYESIAN ACCUMULATION OF EVIDENCE 65", "t", 9, 0)])
    put(p, 54, 90, [("Body prose survives below the running title.", "t", 9, 0)])
    path = tmp_path / "compact-header.pdf"
    doc.save(path)
    [block] = PdfParser().parse(str(path)).blocks
    assert block.text == "Body prose survives below the running title."


def test_advent_equation_limit_and_numeric_result_are_display_lines():
    from scholarflow.adapters.pdf_parser import Ch, Line

    parser = PdfParser()
    parser.body, parser.roman_is_math = 9, True
    for text in ["k=1", "=0"]:
        chars = [
            Ch(c, "AdvP4C4E74" if c == "=" else "AdvP264F", 9, False, k * 5, 20, k * 5 + 5, 30, 28)
            for k, c in enumerate(text)
        ]
        line = Line(chars, 28, 9)
        parser._classify(line)
        assert line.role == "display"


def test_indirect_font_encoding_is_resolved():
    from scholarflow.adapters.pdf_parser import _page_fixes

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "A")
    font = page.get_fonts()[0][0]
    enc = doc.get_new_xref()
    doc.update_object(enc, "<</Type/Encoding/Differences[65/minus]>>")
    cmap = doc.get_new_xref()
    doc.update_object(cmap, "<<>>")
    doc.update_stream(cmap, b"1 beginbfchar\n<41> <00f0>\nendbfchar")
    doc.xref_set_key(font, "Encoding", f"{enc} 0 R")
    doc.xref_set_key(font, "ToUnicode", f"{cmap} 0 R")
    assert _page_fixes(page, {}) == {"Helvetica": {"ð": "−"}}


def test_short_caption_anchors_centered_thin_vector_panels(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 80), "This body line establishes the full column width for a short caption.")
    p.draw_rect(pymupdf.Rect(240, 110, 450, 140))
    p.draw_line((240, 150), (450, 150))
    p.insert_text((280, 162), "Panel labels", fontsize=8)
    p.insert_text((72, 185), "Figure 1.1", fontsize=9)
    path = tmp_path / "thin-panels.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    [fig] = texts(book, BlockKind.FIGURE)
    assert fig.bbox[0] * p.rect.width > 230
    assert fig.bbox[3] * p.rect.height >= 162
    assert "Panel labels" not in " ".join(b.text for b in book.blocks)


def test_program_containing_url_remains_code(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 80), "Body prose introduces the following program.")
    p.insert_text((72, 120), 'print("https://example.org")', fontname="cour")
    path = tmp_path / "url-program.pdf"
    doc.save(path)
    [code] = texts(PdfParser().parse(str(path)), BlockKind.CODE)
    assert code.text == 'print("https://example.org")'


def test_sentence_starting_with_figure_reference_is_not_a_caption(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 80), "Body text above an equation.")
    p.draw_rect(pymupdf.Rect(80, 110, 400, 140))
    p.insert_text((72, 175), "Figure 3.2 shows samples from a Gaussian mixture model.")
    path = tmp_path / "reference.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert not texts(book, BlockKind.FIGURE)
    assert "shows samples" in " ".join(b.text for b in book.blocks)


def test_wrapped_inline_code_and_superscript_url_footnotes_through_parse(tmp_path):
    from scholarflow.cli import load_book

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    for k in range(12):
        put(
            page,
            72,
            100 + 14 * k,
            [("Body words establish the normal font and line spacing.", "t", 11, 0)],
        )
    put(
        page,
        84,
        300,
        [
            ("For example, apply the ", "t", 11, 0),
            ("has_fur", "c", 11, 0),
            (" attribute to entities like", "t", 11, 0),
        ],
    )
    put(page, 72, 314, [("dog", "c", 11, 0), (".", "t", 11, 0)])
    put(page, 72, 360, [('print("https://example.org")', "c", 11, 0)])
    put(
        page,
        84,
        720,
        [
            ("1", "t", 6, 3),
            ("Respectively available from these web sites: ", "t", 8, 0),
            ("freebase.com, wordnet.", "c", 8, 0),
        ],
    )
    put(page, 72, 732, [("princeton.edu, wikiba.se", "c", 8, 0)])
    put(page, 84, 744, [("2", "t", 6, 3), ("geneontology.org", "c", 8, 0)])
    path = tmp_path / "wrapped-code-and-footnotes.pdf"
    doc.save(path)

    book = PdfParser().parse(str(path))
    paragraph = next(b for b in book.blocks if "For example" in b.text)
    assert paragraph.text.endswith("entities like <c2/>.")
    assert paragraph.spans["<c2/>"].value == "dog"
    [code] = texts(book, BlockKind.CODE)
    assert code.text == 'print("https://example.org")'
    [footnote] = [b for b in book.blocks if b.bbox[1] > 0.8]
    assert footnote.kind is BlockKind.TEXT
    assert footnote.text.startswith("1Respectively") and " 2<c" in footnote.text
    assert all(span.kind.value == "c" for span in footnote.spans.values())
    values = " ".join(span.value for span in footnote.spans.values())
    assert "wordnet.princeton.edu" in values and "geneontology.org" in values
    assert "{}^" not in values
    assert load_book(path, tmp_path / "cache") == book
    assert load_book(path, tmp_path / "cache") == book


@pytest.mark.parametrize("raster", [False, True], ids=["stacked-vector", "raster-labels"])
def test_caption_region_includes_disconnected_panels_and_labels(tmp_path, raster):
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=800)
        page.insert_text(
            (60, 80), "This paragraph introduces the performance comparison shown below."
        )
        expected = []
        if raster:
            pixels = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), False)
            pixels.set_rect(pixels.irect, (36, 96, 180))
            area = pymupdf.Rect(180, 200, 480, 440)
            page.insert_image(area, pixmap=pixels, keep_proportion=False)
            expected.append(area)
            labels = [
                (75, 200, "#Examples"),
                (100, 250, "10"),
                (100, 300, "40"),
                (100, 350, "160"),
                (100, 400, "640"),
                (160, 470, "Narrow features"),
                (300, 470, "Broad features"),
            ]
        else:
            for y in (160, 340):
                area = pymupdf.Rect(180, y, 480, y + 80)
                page.draw_polyline([area.tl, area.bl, area.br])
                page.draw_line((185, y + 60), (470, y + 10))
                expected.append(area)
            labels = [
                (75, 190, "Average"),
                (75, 210, "reward"),
                (160, 250, "0 250 500 750 1000"),
                (300, 270, "Steps"),
                (75, 370, "% Optimal action"),
                (300, 450, "Steps"),
            ]
        for x, y, label in labels:
            page.insert_text((x, y), label, fontsize=10)
            expected.extend(page.search_for(label))
        page.insert_text((60, 510), "Figure 1: Performance comparison.")
        page.insert_text((60, 550), "The explanation after the caption must remain a paragraph.")
        path = tmp_path / "region.pdf"
        doc.save(path)
    book = PdfParser().parse(str(path))
    [figure] = texts(book, BlockKind.FIGURE)
    crop = pymupdf.Rect(*(v * s for v, s in zip(figure.bbox, (600, 800) * 2, strict=True)))
    assert all((crop + (-0.1, -0.1, 0.1, 0.1)).contains(r) for r in expected)
    assert not texts(book, BlockKind.DISPLAY_MATH)
    prose = " ".join(b.text for b in book.blocks)
    assert "introduces the performance" in prose and "explanation after" in prose
    assert all(label not in prose for _, _, label in labels)


@pytest.mark.parametrize("intervening", ["prose", "equation"])
def test_figure_does_not_absorb_intervening_body_or_equation(tmp_path, intervening):
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=800)
        page.insert_text(
            (60, 80), "This body paragraph introduces the illustration and its derivation."
        )
        page.draw_rect(pymupdf.Rect(100, 130, 480, 220))
        page.insert_text((140, 170), "Internal label")
        if intervening == "equation":
            page.insert_text((240, 280), "y = W x", fontname="symb")
        else:
            page.insert_text(
                (60, 280), "This is genuine explanatory prose that must remain readable."
            )
        page.insert_text((60, 330), "Figure 1: The measured signal.")
        path = tmp_path / "intervening.pdf"
        doc.save(path)
    book = PdfParser().parse(str(path))
    if intervening == "equation":
        assert len(texts(book, BlockKind.DISPLAY_MATH)) == 1
        [fig] = texts(book, BlockKind.FIGURE)
        assert fig.bbox[3] * 800 < 250
    else:
        assert "genuine explanatory prose" in " ".join(b.text for b in texts(book, BlockKind.TEXT))


def test_caption_beside_wrapped_prose_keeps_separate_lane(tmp_path):
    with pymupdf.open() as doc:
        p = doc.new_page(width=600, height=800)
        p.insert_text(
            (60, 80), "A full width paragraph introduces the wrapped text and figure below."
        )
        for k, line in enumerate(
            (
                "This prose sits beside the plot",
                "and explains the learning result",
                "without becoming a chart label",
                "even beside its figure caption.",
            )
        ):
            p.insert_text((60, 140 + 30 * k), line)
        p.draw_rect(pymupdf.Rect(360, 130, 540, 190))
        p.insert_text((300, 160), "Error", fontsize=9)
        p.insert_text((300, 210), "Figure 1: A measured result", fontsize=9)
        p.insert_text((300, 222), "with a second caption line.", fontsize=9)
        path = tmp_path / "wrapped.pdf"
        doc.save(path)
    book = PdfParser().parse(str(path))
    [figure] = texts(book, BlockKind.FIGURE)
    assert figure.bbox[0] >= 0.49
    prose = " ".join(b.text for b in texts(book, BlockKind.TEXT))
    assert "This prose sits beside the plot" in prose
    assert "without becoming a chart label" in prose
    assert "Error" not in prose
    assert any("A measured result with a second caption line." in b.text for b in book.blocks)


def test_small_terminal_paths_extend_diagram_region_over_math_labels(tmp_path):
    with pymupdf.open() as doc:
        p = doc.new_page(width=600, height=800)
        p.insert_text((60, 80), "This paragraph introduces a backup diagram with terminal states.")
        p.draw_rect(pymupdf.Rect(120, 140, 480, 210))
        p.draw_rect(pymupdf.Rect(450, 300, 456, 306), fill=(0, 0, 0))
        p.insert_text((180, 300), "y = W x", fontname="symb")
        p.insert_text((60, 340), "Figure 1: Backup diagram.")
        path = tmp_path / "terminals.pdf"
        doc.save(path)
    book = PdfParser().parse(str(path))
    assert not texts(book, BlockKind.DISPLAY_MATH)
    [figure] = texts(book, BlockKind.FIGURE)
    assert figure.bbox[3] * 800 >= 306


def test_unanchored_caption_keeps_all_continuation_lines(tmp_path):
    with pymupdf.open() as doc:
        p = doc.new_page()
        p.insert_text((60, 100), "Figure 1: A description without any drawing on this page.")
        p.insert_text((60, 114), "Each neuron has two weights that determine its position.")
        p.insert_text((60, 128), "These explanations must all remain readable as ordinary text.")
        path = tmp_path / "unanchored.pdf"
        doc.save(path)
    book = PdfParser().parse(str(path))
    prose = " ".join(b.text for b in book.blocks)
    assert "Each neuron has two weights" in prose
    assert "all remain readable" in prose


def test_two_column_figure_keeps_neighboring_table_and_short_prose(tmp_path):
    with pymupdf.open() as doc:
        p = doc.new_page(width=600, height=800)
        p.insert_text((60, 80), "A full width introduction establishes the layout of this page.")
        p.draw_rect(pymupdf.Rect(60, 90, 540, 105))
        p.insert_text(
            (60, 120),
            "This full width paragraph separates the earlier table from all the material below.",
        )
        p.draw_rect(pymupdf.Rect(60, 130, 270, 190))
        p.insert_text(
            (60, 210), "Table 1: These results must remain in their own column.", fontsize=9
        )
        p.insert_text((60, 280), "More prose.")
        p.draw_rect(pymupdf.Rect(360, 130, 540, 250))
        p.insert_text((320, 280), "Figure 1: Measured signal.", fontsize=9)
        path = tmp_path / "neighboring-table.pdf"
        doc.save(path)
    book = PdfParser().parse(str(path))
    [fig] = texts(book, BlockKind.FIGURE)
    assert fig.bbox[0] >= 0.5
    prose = " ".join(b.text for b in book.blocks)
    assert "These results must remain" in prose
    assert "More prose." in prose


@pytest.mark.parametrize("interruption", ["gap", "figure", "page"])
def test_general_sentence_continues_across_layout_interruptions(tmp_path, interruption):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 100), "The observation continues through a layout interruption and")
    if interruption == "figure":
        p.draw_rect(pymupdf.Rect(120, 125, 300, 210))
        p.insert_text((72, 230), "FIGURE 7.2 A diagram.", fontsize=9)
    if interruption == "page":
        p = doc.new_page()
    p.insert_text(
        (72, 260 if interruption != "page" else 100), "remains part of the same sentence."
    )
    path = tmp_path / "flow.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert any("and remains part of the same sentence." in b.text for b in book.blocks)


@pytest.mark.parametrize("caption", [None, "FIGURE 7.2 Diagram.", "Fig. 7 Diagram."])
def test_general_grid_without_caption_and_caption_above(tmp_path, caption):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 100), "A complete introductory sentence describes the experiment.")
    if caption:
        p.insert_text((72, 130), caption, fontsize=9)
    for x in (120, 160, 200, 240):
        p.draw_line((x, 160), (x, 280))
    for y in (160, 200, 240, 280):
        p.draw_line((120, y), (240, y))
    p.insert_text((130, 185), "1")
    p.insert_text((170, 225), "2")
    p.insert_text((72, 320), "The surrounding prose must remain available to the translator.")
    path = tmp_path / "grid.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    figures = texts(book, BlockKind.FIGURE)
    assert len(figures) == 1
    assert figures[0].bbox[1] * p.rect.height <= 160
    assert figures[0].bbox[3] * p.rect.height >= 280
    assert not any(b.text in ("1", "2") for b in book.blocks)
    assert "surrounding prose" in " ".join(b.text for b in book.blocks)


def test_general_aligned_table_is_crop_but_program_is_code(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 100), "The measurements are listed below for comparison.")
    for row, cells in enumerate(
        [
            ["state", "action", "reward"],
            ["high", "search", "1"],
            ["low", "wait", "0"],
            ["high", "wait", "2"],
        ]
    ):
        for col, cell in enumerate(cells):
            p.insert_text((80 + 100 * col, 150 + row * 18), cell)
    p.insert_text((72, 280), "for i in range(10):\n    print(i)", fontname="cour")
    path = tmp_path / "table.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert len(texts(book, BlockKind.FIGURE)) == 1
    assert any("print(i)" in b.text for b in texts(book, BlockKind.CODE))
    assert not any("search" in b.text for b in texts(book, BlockKind.TEXT))


def test_general_wrap_around_grid_keeps_sentence_and_removes_labels(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    for x in (400, 430, 460, 490):
        p.draw_line((x, 110), (x, 200))
    for y in (110, 140, 170, 200):
        p.draw_line((400, y), (490, y))
    p.insert_text((410, 130), "X")
    for i, text in enumerate(
        [
            "The players choose moves and",
            "then continue the game until",
            "one of them wins or the board",
            "is full, which means that",
            "the game ends in a draw.",
        ]
    ):
        p.insert_text((72, 125 + i * 16), text)
    path = tmp_path / "wrap.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert len(texts(book, BlockKind.FIGURE)) == 1
    assert len(texts(book, BlockKind.TEXT)) == 1
    assert "X" not in texts(book, BlockKind.TEXT)[0].text


def test_general_inline_delimiters_and_scripts_share_complete_math_source(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    put(
        p,
        72,
        100,
        [
            ("The squared error ", "t", None, 0),
            ("(", "t", 18, 0),
            ("x", "m", 11, 0),
            ("t", "t", 7, -3),
            (" - ", "t", 11, 0),
            ("r", "m", 11, 0),
            (")", "t", 18, 0),
            ("2", "t", 7, 7),
            (" is minimized.", "t", 11, 0),
        ],
    )
    path = tmp_path / "delimiters.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    block = next(b for b in texts(book, BlockKind.TEXT) if "squared" in b.text)
    math = [s for s in block.spans.values() if s.kind.value == "m"]
    assert len(math) == 1
    assert "(" in math[0].value and ")" in math[0].value
    assert math[0].source.bbox[2] - math[0].source.bbox[0] > 0.05


def test_unknown_cmap_delimiter_uses_encoding_before_unicode_collision():
    from scholarflow.adapters.pdf_parser import _glyph_fixes

    fixes = _glyph_fixes(
        "/Differences [35 /parenleftbig 49 /bracketrightBigg]",
        "beginbfchar <23> <0000> <31> <0023> endbfchar",
    )
    assert fixes["\0#"] == "("
    assert fixes["#"] == "]"


def test_general_display_continuation_keeps_preceding_prose_context(tmp_path):
    from scholarflow.core.events import EventBus
    from scholarflow.core.pipeline import build_user_prompt
    from scholarflow.core.scheduler import ReadingScheduler

    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 100), "The estimate is given by the following expression")
    put(p, 240, 140, [("x = y", "m", 11, 0)])
    p.insert_text((72, 180), "where the variable denotes the measured state.")
    path = tmp_path / "equation-context.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert [b.kind for b in book.blocks] == [BlockKind.TEXT, BlockKind.DISPLAY_MATH, BlockKind.TEXT]
    from scholarflow.adapters.llm_fake import FakeTranslator
    from scholarflow.adapters.sqlite_cache import MemoryCache
    from scholarflow.core.glossary import Glossary
    from scholarflow.core.pipeline import TranslationService

    scheduler = ReadingScheduler(
        book, TranslationService(FakeTranslator(), MemoryCache(), Glossary([])), EventBus()
    )
    previous = scheduler._previous(book.blocks[-1])
    assert previous is book.blocks[0]
    prompt = build_user_prompt(book.blocks[-1], previous, [], [])
    assert "context only" in prompt and "The estimate is given" in prompt


def test_general_thin_graphic_fragment_joins_neighboring_crop(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 100), "A complete sentence introduces the diagram below.")
    p.draw_rect(pymupdf.Rect(150, 160, 350, 250))
    p.draw_line((155, 259), (345, 259))
    put(p, 200, 258, [("x = y", "m", 6, 0)])
    p.insert_text((72, 290), "Figure 2.1 A measured diagram.", fontsize=9)
    path = tmp_path / "sliver.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    crops = [b for b in book.blocks if b.kind in (BlockKind.FIGURE, BlockKind.DISPLAY_MATH)]
    assert len(crops) == 1
    assert crops[0].bbox[3] * p.rect.height >= 259


def test_general_isolated_math_limit_attaches_to_expression(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "The action is selected from this expression:")
    put(p, 160, 150, [("x = ", "m", 11, 0), ("argmax", "t", 11, 0), (" y", "m", 11, 0)])
    put(p, 180, 158, [("a", "m", 9, 0)])
    p.insert_text((72, 190), "where the action is optimal.")
    path = tmp_path / "limit.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    crops = texts(book, BlockKind.DISPLAY_MATH)
    assert len(crops) == 1
    assert crops[0].bbox[3] * p.rect.height >= 158
    x0, x1 = crops[0].bbox[0] * p.rect.width, crops[0].bbox[2] * p.rect.width
    assert x0 <= 161 and x1 >= 220  # 'x = argmax y' at 11pt spans ~160..222


def test_invisible_white_fill_is_not_a_figure(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 100), "A complete sentence of body text sits on this page.")
    p.draw_rect(pymupdf.Rect(270, 746, 342, 760), color=None, fill=(1, 1, 1))
    p.insert_text((296, 756), "40187", fontsize=9)
    path = tmp_path / "footer.pdf"
    doc.save(path)
    assert not texts(PdfParser().parse(str(path)), BlockKind.FIGURE)


def test_monospace_table_with_math_cells_is_a_figure_not_code(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "The dynamics are given in the following table of transitions.")
    for i, (s, a, prob) in enumerate(
        [
            ("high", "search", "a"),
            ("high", "wait", "b"),
            ("low", "search", "c"),
            ("low", "wait", "d"),
        ]
    ):
        y = 130 + 14 * i
        p.insert_text((100, y), s, fontname="cour", fontsize=10)
        p.insert_text((160, y), a, fontname="cour", fontsize=10)
        put(p, 240, y, [(prob, "m", 10, 0)])
    p.insert_text((72, 220), "Note that every row is a possible combination of state and action.")
    path = tmp_path / "mono-table.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert not texts(book, BlockKind.CODE)
    assert texts(book, BlockKind.FIGURE)


def test_boxed_uncaptioned_diagram_keeps_paths_and_adjacent_labels(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.draw_rect(pymupdf.Rect(50, 65, 540, 400), fill=(0.94, 0.94, 0.94))
    p.insert_text((72, 100), "This boxed example contains prose above an uncaptioned diagram.")
    p.insert_text((72, 116), "The background frame must not hide the individual vector paths.")
    for row in range(3):
        for x, value in [(80, "state"), (140, "action"), (200, "reward")]:
            p.insert_text((x, 210 + row * 18), value, fontsize=9)
    p.draw_rect(pymupdf.Rect(250, 180, 400, 290))
    p.draw_bezier((400, 220), (465, 160), (465, 310), (400, 250))
    p.insert_text((240, 171), "1, reward", fontsize=9)
    p.insert_text((400, 304), "a, search", fontsize=9)
    p.insert_text((72, 360), "The explanation below the diagram remains translatable prose.")
    path = tmp_path / "boxed-diagram.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    [fig] = texts(book, BlockKind.FIGURE)
    assert fig.bbox[2] * p.rect.width >= 449  # curve extrema, not just node rectangles
    assert fig.bbox[1] * p.rect.height <= 162
    assert fig.bbox[3] * p.rect.height >= 306
    assert not any("reward" in b.text or "search" in b.text for b in texts(book, BlockKind.TEXT))
    assert any("explanation below" in b.text for b in texts(book, BlockKind.TEXT))


def test_aligned_equations_with_notes_are_one_display_not_a_table(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "The following calculation updates the estimated weights:")
    put(p, 120, 140, [("w = x + y", "ti", 11, 0)])
    p.insert_text((350, 140), "(the general update rule)", fontsize=11)
    for y, op in [(164, "="), (188, "="), (212, "=")]:
        put(p, 132, y, [(op + " x + y", "m", 11, 0)])
        put(p, 235, y, [("x", "ti", 11, 0)])
        put(p, 280, y, [("y", "ti", 11, 0)])
        p.insert_text((460, y), "(2.1)", fontsize=11)
    p.insert_text((72, 250), "where the estimate is computed from these measurements.")
    path = tmp_path / "aligned-notes.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    [eq] = texts(book, BlockKind.DISPLAY_MATH)
    assert not texts(book, BlockKind.FIGURE)
    assert eq.bbox[1] * p.rect.height < 135
    assert eq.bbox[3] * p.rect.height > 212
    assert not any("general update" in b.text for b in texts(book, BlockKind.TEXT))
    assert any(b.text.startswith("where") for b in texts(book, BlockKind.TEXT))


def test_repeated_footer_does_not_break_cross_page_sentence(tmp_path):
    doc = pymupdf.open()
    for i in range(3):
        p = doc.new_page()
        if i == 0:
            p.insert_text((72, 100), "The sequence begins with an observation that continues")
        elif i == 1:
            p.insert_text(
                (72, 100), "across the page boundary without losing its original meaning."
            )
        else:
            p.insert_text((72, 100), "A separate paragraph closes this example.")
        p.insert_text((72, 795), "Freely available from the publisher", fontsize=9)
    path = tmp_path / "running-footer.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert not any("publisher" in b.text for b in book.blocks)
    assert any("continues across the page boundary" in b.text for b in book.blocks)


@pytest.mark.parametrize("numerator", ["x", "1"])
def test_fraction_equality_and_tag_between_math_rows_join_display(tmp_path, numerator):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "A ratio is defined by the following expression:")
    put(p, 220, 131, [(numerator, "t" if numerator == "1" else "ti", 11, 0)])
    p.insert_text((200, 143), "=", fontsize=11)
    p.insert_text((470, 143), "(3)", fontsize=11)
    put(p, 220, 151, [("y", "ti", 11, 0)])
    p.draw_line((216, 139), (235, 139))
    p.insert_text((72, 190), "where both quantities are positive.")
    path = tmp_path / "fraction-equality.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    [eq] = texts(book, BlockKind.DISPLAY_MATH)
    assert eq.bbox[2] * p.rect.width >= 480
    assert not any(b.text.startswith("=") for b in texts(book, BlockKind.TEXT))


def test_caption_label_and_description_in_separate_native_blocks_stay_together(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "The illustration below introduces the next example.")
    p.draw_rect(pymupdf.Rect(100, 120, 350, 220))
    p.insert_text((180, 170), "Node", fontsize=9)
    p.insert_text((72, 245), "Figure 3.1", fontsize=9)
    p.insert_text((130, 245), "The joint probability", fontsize=9)
    p.insert_text((72, 280), "The surrounding paragraph remains available for translation.")
    path = tmp_path / "caption-cells.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    caption = next(b for b in book.blocks if any(s.value == "Figure 3.1" for s in b.spans.values()))
    assert "The joint probability" in caption.text


def test_ohm_sign_unicode_alias_is_greek_math_not_a_text_label(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "The density is specified by the following expression:")
    # MuPDF's bundled font provides U+2126 without depending on a system font.
    p.insert_font(fontname="unicode", fontbuffer=pymupdf.Font("cjk").buffer)
    p.insert_text((220, 140), "\u2126 = ", fontname="unicode", fontsize=11)
    put(p, 255, 140, [("x", "ti", 11, 0)])
    p.insert_text((72, 180), "where the density is constant.")
    path = tmp_path / "ohm-alias.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert len(texts(book, BlockKind.DISPLAY_MATH)) == 1
    assert not any("\u2126" in b.text for b in texts(book, BlockKind.TEXT))


def test_aligned_fraction_rows_share_one_nonoverlapping_crop(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "The consecutive aligned fractions define the model:")
    for y in (140, 174, 208):
        put(p, 230, y - 7, [("x", "ti", 11, 0)])
        put(p, 150, y, [("y = ", "ti", 11, 0)])
        put(p, 230, y + 7, [("z", "ti", 11, 0)])
        p.draw_line((226, y - 3), (246, y - 3))
    p.insert_text((72, 250), "where each ratio represents a conditional probability.")
    path = tmp_path / "aligned-fractions.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    [display] = texts(book, BlockKind.DISPLAY_MATH)
    assert display.bbox[1] * p.rect.height < 133
    assert display.bbox[3] * p.rect.height > 215


def test_long_roman_subscript_does_not_turn_math_expression_into_prose(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "The denominator contains the following density parameter:")
    put(p, 220, 140, [("W", "m", 11, 0), ("matter", "t", 7, -3)])
    p.insert_text((72, 180), "where the density parameter has a fixed value.")
    path = tmp_path / "roman-math-label.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert len(texts(book, BlockKind.DISPLAY_MATH)) == 1
    assert not any("matter" in b.text for b in texts(book, BlockKind.TEXT))


def test_right_margin_equation_tag_keeps_named_function_with_its_fraction(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "The named probability is defined by a ratio:")
    put(p, 240, 133, [("s", "ti", 11, 0)])
    put(p, 150, 140, [("P", "m", 11, 0), ("(success)", "t", 11, 0), (" = ", "m", 11, 0)])
    p.insert_text((470, 140), "(4.2)", fontsize=11)
    put(p, 230, 147, [("s + f", "ti", 11, 0)])
    p.draw_line((226, 136), (260, 136))
    p.insert_text((72, 190), "where the two counts are nonnegative.")
    path = tmp_path / "tagged-function.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    [display] = texts(book, BlockKind.DISPLAY_MATH)
    assert display.bbox[0] * p.rect.width <= 150
    assert display.bbox[2] * p.rect.width > 480
    assert not any("success" in b.text for b in texts(book, BlockKind.TEXT))


@pytest.mark.parametrize(
    "sentence",
    [
        "This explanation remains fully translatable.",
        "This explanation remains fully translatable",
    ],
)
def test_uncaptioned_diagram_does_not_absorb_prose_brushing_label_margin(tmp_path, sentence):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 90), "The diagram below illustrates the result.")
    p.insert_text((72, 175), sentence)
    p.draw_rect(pymupdf.Rect(270, 180, 430, 290))
    p.insert_text((320, 220), "Node")
    path = tmp_path / "adjacent-prose.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert any(sentence in b.text for b in texts(book, BlockKind.TEXT))
    [figure] = texts(book, BlockKind.FIGURE)
    assert figure.bbox[0] * p.rect.width > 260


def test_filled_captioned_diagram_with_long_label_keeps_its_only_vector_path(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 80), "A body paragraph introduces the drawing below.")
    p.draw_rect(pymupdf.Rect(80, 110, 400, 220), fill=(0.94, 0.94, 0.94))
    p.insert_text((100, 160), "Several words inside the diagram must stay in its crop.")
    p.insert_text((72, 250), "Figure 1.1 A vector diagram")
    path = tmp_path / "filled-captioned-diagram.pdf"
    doc.save(path)
    book = PdfParser().parse(str(path))
    assert len(texts(book, BlockKind.FIGURE)) == 1
    assert not any("Several words" in b.text for b in texts(book, BlockKind.TEXT))


def test_inline_fraction_and_trailing_numeric_operand(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "The step-size parameter is")
    put(page, 210, 100, [("1", "t", 7, 4)])
    put(page, 210, 100, [("n", "ti", 7, -3)])
    page.draw_line((209, 98), (215, 98))
    page.insert_text((218, 100), "for this update.")
    put(
        page,
        72,
        128,
        [
            ("After ", "t", 11, 0),
            ("n", "ti", 11, 0),
            (" - 1", "t", 11, 0),
            (" steps see page 23.", "t", 11, 0),
        ],
    )
    page.insert_text((72, 160), "The second ratio is")
    put(page, 210, 160, [("12", "t", 7, 4)])
    put(page, 212, 160, [("n", "ti", 7, -3)])
    page.draw_line((209, 158), (219, 158))
    page.insert_text((224, 160), "in the original figure.")
    path = tmp_path / "inline.pdf"
    doc.save(path)
    blocks = PdfParser().parse(str(path)).blocks
    spans = [s for b in blocks for s in b.spans.values()]
    fraction = next(s for s in spans if s.value == r"\frac{1}{n}")
    assert not fraction.source.uncertain
    assert fraction.source.bbox[0] * page.rect.width <= 209.1
    assert fraction.source.bbox[2] * page.rect.width >= 214.9
    assert any(s.value == "n-1" for s in spans)
    assert any("steps see page 23." in b.text for b in blocks)
    crop = next(s.source for s in spans if s.source and s.source.uncertain)
    assert crop.bbox[0] * page.rect.width <= 209.1
    assert crop.bbox[2] * page.rect.width >= 218.9
    assert crop.bbox[1] * page.rect.height < 156 < 163 < crop.bbox[3] * page.rect.height
