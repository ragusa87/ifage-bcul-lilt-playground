import pytest

from ifage_common.window import PageWindow, from_env


@pytest.mark.parametrize(("count", "expected"), [
    (20, [1, 2, 3, 4, 5, 18, 19, 20]),
    (8, [1, 2, 3, 4, 5, 6, 7, 8]),
    (6, [1, 2, 3, 4, 5, 6]),
    (2, [1, 2]),
    (0, []),
])
def test_pages_first_five_last_three(count, expected):
    assert PageWindow(5, 3).pages(count) == expected


def test_pages_without_tail():
    assert PageWindow(2, 0).pages(10) == [1, 2]


def test_from_env_defaults_and_overrides():
    assert from_env({}) == PageWindow(5, 3)
    assert from_env({"IFAGE_FIRST_PAGES": "4", "IFAGE_LAST_PAGES": " 2 "}) == PageWindow(4, 2)
    assert from_env({"IFAGE_FIRST_PAGES": "", "IFAGE_LAST_PAGES": "0"}) == PageWindow(5, 0)


@pytest.mark.parametrize("env", [
    {"IFAGE_FIRST_PAGES": "five"}, {"IFAGE_LAST_PAGES": "-1"}, {"IFAGE_FIRST_PAGES": "0", "IFAGE_LAST_PAGES": "0"},
])
def test_from_env_rejects_bad_values(env):
    with pytest.raises(ValueError):
        from_env(env)
