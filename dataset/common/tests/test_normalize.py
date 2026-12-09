import pytest

from ifage_common.normalize import norm, norm_words


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Économie", "economie"), ("l'État,", "letat"), ("ﬁnance", "finance"), ("Straße", "strasse"), ("—", ""),
     ("transfor-", "transfor"), ("N°30", "n30")],
)
def test_norm(text, expected):
    assert norm(text) == expected


def test_norm_words_drops_empty():
    assert norm_words("La  vie — d'Ernest") == ["la", "vie", "dernest"]
