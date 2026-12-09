from bio import LABEL_IDS
from windows import IGNORE, windows


class FakeEncoding(dict):
    def __init__(self, ids, word_ids):
        super().__init__(input_ids=ids)
        self._word_ids = word_ids

    def word_ids(self, index):
        return self._word_ids[index]


class FakeTokenizer:
    def __call__(self, words, **kwargs):
        assert kwargs["is_split_into_words"] and kwargs["return_overflowing_tokens"]
        return FakeEncoding([[0, 10, 11, 12, 2], [0, 12, 13, 2]], [[None, 0, 0, 1, None], [None, 1, 2, None]])


def test_labels_only_on_first_sub_token_and_boxes_per_token():
    boxes = [(1, 1, 2, 2), (3, 3, 4, 4), (5, 5, 6, 6)]
    result = windows(FakeTokenizer(), ["Les", "oiseaux", "lac"], boxes, ["B-TITLE", "I-TITLE", "O"], 5, 1)
    first, second = result
    assert first["labels"] == [IGNORE, LABEL_IDS["B-TITLE"], IGNORE, LABEL_IDS["I-TITLE"], IGNORE]
    assert first["bbox"] == [[0, 0, 0, 0], [1, 1, 2, 2], [1, 1, 2, 2], [3, 3, 4, 4], [0, 0, 0, 0]]
    assert second["labels"] == [IGNORE, LABEL_IDS["I-TITLE"], LABEL_IDS["O"], IGNORE]
    assert second["word_ids"] == [-1, 1, 2, -1]


def test_no_words_no_windows():
    assert windows(FakeTokenizer(), [], [], [], 512, 128) == []
