from recase import apply_case, mostly_upper, restore_case


def test_mostly_upper():
    assert mostly_upper("LES OISEAUX DU LAC")
    assert not mostly_upper("Les oiseaux du lac")
    assert not mostly_upper("A")


def test_apply_case_keeps_the_token_punctuation():
    assert apply_case("LAC,", "lac") == "lac,"
    assert apply_case("L'ÉTÉ", "l’été") == "l'été"


def test_restores_case_from_a_mixed_case_copy():
    pages = {1: ["LES", "OISEAUX", "DU", "LAC"], 4: ["Les", "oiseaux", "du", "Lac", "Léman", "12"]}
    assert restore_case("LES OISEAUX DU LAC", pages) == "Les oiseaux du Lac"


def test_takes_the_first_mixed_case_copy_in_page_order():
    pages = {7: ["Les", "Oiseaux"], 2: ["LES", "OISEAUX", "les", "oiseaux"]}
    assert restore_case("LES OISEAUX", pages) == "les oiseaux"


def test_ignores_punctuation_when_matching():
    assert restore_case("ELKE SUMFLETH.", {1: ["(Elke", "Sumfleth)"]}) == "Elke Sumfleth."


def test_keeps_the_raw_text_without_a_copy():
    assert restore_case("LES OISEAUX DU LAC", {1: ["LES", "OISEAUX", "DU", "LAC"], 2: ["Les", "oiseaux"]}) == \
        "LES OISEAUX DU LAC"


def test_leaves_mixed_case_text_alone():
    assert restore_case("Les oiseaux du lac", {1: ["les", "oiseaux", "du", "lac"]}) == "Les oiseaux du lac"


def test_leaves_numbers_and_punctuation_only_text_alone():
    assert restore_case("2019", {1: ["2019"]}) == "2019"


def test_skips_punctuation_tokens_when_matching():
    assert restore_case("UN — DEUX : TROIS", {1: ["Un", "deux.", "Trois"]}) == "Un — deux : Trois"
