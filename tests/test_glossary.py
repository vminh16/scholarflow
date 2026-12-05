import json
import unicodedata
from pathlib import Path

from scholarflow.core.glossary import Glossary, Policy, Term, parse_terms

SEED = [
    Term("regularization term", "số hạng chính quy hóa"),
    Term("regularization", "chính quy hóa"),
    Term("minibatch", "", Policy.KEEP_EN),
    Term("policy", "chính sách", Policy.PARENTHETICAL),
]


def test_longest_match_and_word_boundary():
    g = Glossary(SEED)
    found = g.match("Add a regularization term per minibatch; minibatches differ.")
    assert [t.source for t in found] == ["regularization term", "minibatch"]


def test_user_overrides_seed_and_renderings():
    g = Glossary(SEED, user=[Term("minibatch", "lô nhỏ")])
    (t,) = g.match("one minibatch")
    assert t.rendering() == "lô nhỏ"
    assert Term("policy", "chính sách", Policy.PARENTHETICAL).rendering() == "chính sách (policy)"


def test_plural_matches_singular_entry():
    g = Glossary([Term("deep feedforward network", "mạng truyền thẳng sâu"), *SEED])
    found = g.match("6 Deep Feedforward Networks use regularizations")
    assert [t.source for t in found] == ["deep feedforward network", "regularization"]


def test_short_terms_do_not_take_plurals():
    g = Glossary([Term("mean", "trung bình")])
    assert g.match("by means of a proof") == []
    assert [t.source for t in g.match("the mean of x")] == ["mean"]


def test_parse_terms_normalizes_nfd_to_nfc():
    terms = parse_terms(
        [{"source": "hidden layer", "target": unicodedata.normalize("NFD", "tầng ẩn")}]
    )
    assert terms[0].target == "tầng ẩn"


def test_consonant_y_plural_matches_singular_entry():
    g = Glossary([Term("query", "truy vấn"), Term("policy", "chính sách", Policy.PARENTHETICAL)])
    found = g.match("Queries and policies differ from delays.")
    assert [t.source for t in found] == ["query", "policy"]
    assert [t.source for t in Glossary([Term("delay", "độ trễ")]).match("many delays")] == ["delay"]


def test_seed_glossary_covers_attention_terms_without_polysemous_key_or_value():
    seed_path = Path(__file__).resolve().parents[1] / "src/scholarflow/data/glossary_seed.json"
    seed = parse_terms(json.loads(seed_path.read_text("utf-8")))
    g = Glossary(seed)
    found = g.match(
        "In multi-head self-attention, queries attend via scaled dot-product attention with positional encoding, residual connections, and layer normalization."
    )
    assert [t.source for t in found] == [
        "multi-head self-attention",
        "query",
        "scaled dot-product attention",
        "positional encoding",
        "residual connection",
        "layer normalization",
    ]
    assert g.match("A key insight is that the p-value is small.") == []


def test_user_plural_override_beats_seed_singular_on_tie():
    g = Glossary(
        seed=[Term("queries", "seed_p"), Term("query", "truy vấn")],
        user=[Term("queries", "các truy vấn")],
    )
    assert [(t.source, t.target) for t in g.match("Queries differ.")] == [
        ("queries", "các truy vấn")
    ]
    g2 = Glossary(seed=[Term("queries", "seed_p")], user=[Term("query", "truy vấn mới")])
    assert [(t.source, t.target) for t in g2.match("Queries differ.")] == [
        ("query", "truy vấn mới")
    ]
