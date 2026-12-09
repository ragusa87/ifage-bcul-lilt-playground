from ifage_common.normalize import norm, norm_words

import pytest

from matching import concat, find_spans, find_years, plausible, short_date, trigrams


def spans(page: str, label: str, threshold: float = 90):
    words = page.split()
    return [(" ".join(words[m.start:m.end]), round(m.score)) for m in
            find_spans([norm(w) for w in words], norm_words(label), threshold)]


def test_concat_maps_chars_to_words():
    assert concat(["ab", "", "c"]) == ("abc", [0, 0, 2])


def test_exact_title_found_everywhere():
    page = "Université X Les oiseaux du lac thèse 2019 Les oiseaux du lac page 3"
    assert spans(page, "Les oiseaux du lac") == [("Les oiseaux du lac", 100), ("Les oiseaux du lac", 100)]


def test_accents_case_and_punctuation():
    assert spans("ÉTUDE SUR L'ÉCONOMIE , SUISSE .", "Étude sur l’économie suisse") == [
        ("ÉTUDE SUR L'ÉCONOMIE , SUISSE", 100)]


def test_hyphenated_line_break():
    assert spans("La transfor- mation numérique en Suisse", "La transformation numérique") == [
        ("La transfor- mation numérique", 100)]


def test_ocr_noise_depends_on_threshold():
    assert spans("Les oiseanx du Iac", "Les oiseaux du lac", 85) == [("Les oiseanx du Iac", 87)]
    assert spans("Les oiseanx du Iac", "Les oiseaux du lac", 90) == []


def test_name_inside_longer_word_is_rejected():
    assert spans("Annales de la société", "Anna") == []


def test_inverted_author():
    assert spans("par Dupont Jean , Genève", "Dupont Jean") == [("Dupont Jean", 100)]


def test_missing_label():
    assert spans("Rien à voir ici du tout", "Les oiseaux du lac") == []


def test_years_with_day_and_month():
    words = "Genève , le 15 mars 2019 . © 2019 Thèse 2018-2019 n° 20190".split()
    found = [" ".join(words[m.start:m.end]) for m in find_years(words, [norm(w) for w in words], 2019)]
    assert found == ["15 mars 2019", "2019", "2018-2019"]


@pytest.mark.parametrize(("word", "found"), [
    ("22/9/95", True), ("22.09.95", True), ("9-22-95", True), ("(22/9/95)", True), ("1/1/95,", True),
    ("22/9/96", False), ("45/9/95", False), ("22/13/95", False), ("3.95", False), ("1.2.3.95", False),
    ("22/9/951", False), ("22/9/1995", False),
])
def test_short_date(word, found):
    assert short_date(word, 1995) is found


def test_years_with_a_two_digit_numeric_date():
    words = "Lausanne , le 22/9/95 , tiré 3.95 fr".split()
    found = [" ".join(words[m.start:m.end]) for m in find_years(words, [norm(w) for w in words], 1995)]
    assert found == ["22/9/95"]


def test_plausible_uses_trigram_overlap():
    page = trigrams("lesoiseanxduiac")
    assert plausible(page, "lesoiseauxdulac", 0.4)
    assert not plausible(page, "economiesuisse", 0.4)
