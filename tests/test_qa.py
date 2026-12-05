import unicodedata

from scholarflow.core.glossary import Term
from scholarflow.core.models import Block, BlockKind
from scholarflow.core.qa import check, is_hard_issue


def _block(text: str) -> Block:
    return Block("b0", 0, 0, BlockKind.TEXT, (0, 0, 1, 1), text)


def test_nfc_normalization_accepts_decomposed_vietnamese_term():
    b = _block("Add a regularization term <m1/>.")
    terms = [Term("regularization term", "số hạng chính quy hóa")]
    translated = unicodedata.normalize(
        "NFD", "Ta thêm số hạng chính quy hóa <m1/> vào hàm mục tiêu."
    )
    assert check(b, translated, terms) == []


def test_cjk_leakage_is_flagged_unless_present_in_source():
    b = _block("The loss <m1/> decreases monotonically over training.")
    leaked = "Hàm mất mát <m1/> giảm 的 đơn điệu theo quá trình huấn luyện."
    issues = check(b, leaked, [])
    assert any("Han" in issue for issue in issues)

    b_cjk = _block("The phrase 机器学习 means machine learning.")
    ok = "Cụm từ 机器学习 nghĩa là học máy."
    assert check(b_cjk, ok, []) == []


def test_is_hard_issue_distinguishes_structural_vs_soft_terminology():
    assert is_hard_issue("missing <m1/>") is True
    assert is_hard_issue("extra <c2/> tag in output") is True
    assert is_hard_issue("unexpected Han characters in Vietnamese translation") is True
    assert is_hard_issue("length ratio 0.40 looks like an omission or addition") is True
    assert is_hard_issue('glossary: "bias" must be "độ chệch"') is False


def test_cjk_target_is_not_leakage_and_its_density_is_expected():
    b = _block("The gradient <m1/> points in the direction of steepest ascent of the loss.")
    assert check(b, "梯度 <m1/> 指向损失函数上升最快的方向。", [], "en", "zh") == []
    assert check(b, "梯度 <m1/> 指向损失函数上升最快的方向。", [], "en", "vi") != []


def test_chinese_source_to_vietnamese_allows_the_longer_output():
    b = _block("梯度 <m1/> 指向损失函数上升最快的方向，因此我们沿着它的反方向更新参数。")
    vi = "Gradient <m1/> chỉ theo hướng hàm mất mát tăng nhanh nhất, vì vậy ta cập nhật tham số theo hướng ngược lại."
    assert check(b, vi, [], "zh", "vi") == []


def test_kana_leak_into_french_is_flagged():
    b = _block("The model is trained on <m1/> examples drawn from the data distribution.")
    fr = "Le modèle est entraîné sur <m1/> exemples です tirés de la distribution des données."
    assert any("Kana" in i for i in check(b, fr, [], "en", "fr"))


def test_code_line_in_a_chinese_book_is_not_judged_by_chinese_density():
    b = _block("a = np.random.normal() a.attach_grad() with autograd.record():")
    out = "a = np.random.normal()\na.attach_grad()\nwith autograd.record():"
    assert check(b, out, [], "zh", "vi") == []
