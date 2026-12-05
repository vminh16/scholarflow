from scholarflow.core.models import SpanKind
from scholarflow.core.tags import TagWriter, tag_problems


def test_writer_numbers_tags_per_kind():
    w = TagWriter()
    w.text("by ")
    w.protect(SpanKind.MATH, r"\boldsymbol{HW}^{(2)}")
    w.text(" using ")
    w.protect(SpanKind.CODE, "cross_entropy")
    w.protect(SpanKind.MATH, "y")
    text, spans = w.result()
    assert text == "by <m1/> using <c1/><m2/>"
    assert spans["<c1/>"].value == "cross_entropy"


def test_tag_problems_reports_missing_and_extra():
    assert tag_problems("a <m1/> b <c1/>", "x <c1/> y <m2/>") == ["missing <m1/>", "extra <m2/>"]
    assert tag_problems("a <m1/>", "<m1/> b") == []
