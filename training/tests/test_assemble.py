import numpy as np
import pytest

import assemble
from config import LABELS


def onehot(tags, strength=0.9):
    probs = np.full((len(tags), len(LABELS)), (1 - strength) / (len(LABELS) - 1))
    for row, tag in enumerate(tags):
        probs[row, LABELS.index(tag)] = strength
    return probs


def test_word_probs_uses_first_subtoken_and_averages_windows():
    logits_a = np.log(onehot(["O", "B-TITLE", "B-DATE", "O"]))
    logits_b = np.log(onehot(["O", "I-TITLE", "O"]))
    probs = assemble.word_probs([[-1, 0, 0, -1], [-1, 0, -1]], [logits_a, logits_b], 2)
    assert probs[0, LABELS.index("B-TITLE")] == pytest.approx((0.9 + 0.1 / 6) / 2)
    assert probs[1, 0] == 1


def test_spans_split_on_b_and_field_change():
    words = ["Les", "oiseaux", "Marie", "Curie", "texte", "2019"]
    probs = onehot(["B-TITLE", "I-TITLE", "B-AUTHOR", "I-AUTHOR", "O", "B-DATE"])
    found = assemble.spans(words, probs, page=1)
    assert [(s.field, s.text) for s in found] == [("title", "Les oiseaux"), ("author", "Marie Curie"),
                                                 ("date", "2019")]
    assert found[0].confidence == pytest.approx(0.9 + 0.1 / 6)


def test_spans_restart_on_new_b():
    found = assemble.spans(["A", "B"], onehot(["B-AUTHOR", "B-AUTHOR"]), 1)
    assert [s.text for s in found] == ["A", "B"]


@pytest.mark.parametrize(("text", "year"), [
    ("Lausanne, 2019", 2019), ("©1998", 1998), ("22/9/95", 1995), ("1.2.05", 2005), ("31.13.95", None), ("sans", None),
])
def test_year_from(text, year):
    assert assemble.year_from(text) == year


def test_pick_best_title_and_authors_and_dated_span():
    spans = [assemble.Span("title", 1, 0, 2, "Les oiseaux", 0.9), assemble.Span("title", 3, 0, 1, "Oiseaux", 0.4),
             assemble.Span("author", 1, 2, 4, "Marie Curie", 0.8), assemble.Span("author", 2, 0, 2, "marie curie", 0.7),
             assemble.Span("author", 2, 5, 6, "Bruit", 0.2), assemble.Span("date", 1, 5, 6, "juillet", 0.95),
             assemble.Span("date", 3, 5, 6, "2008", 0.6)]
    fields = assemble.pick(spans)
    assert fields["title"].text == "Les oiseaux" and [a.text for a in fields["authors"]] == ["Marie Curie"]
    assert fields["year"] == 2008


def test_pick_keeps_one_low_confidence_author():
    fields = assemble.pick([assemble.Span("author", 1, 0, 1, "Seul", 0.3)])
    assert [a.text for a in fields["authors"]] == ["Seul"] and fields["title"] is None and fields["year"] is None
