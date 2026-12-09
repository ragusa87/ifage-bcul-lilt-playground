from functools import cache

from bio import LABEL_IDS

IGNORE = -100
EMPTY_BOX = (0, 0, 0, 0)


@cache
def load_tokenizer(name: str):
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(name)


def windows(tokenizer, words: list[str], boxes: list[tuple], tags: list[str], max_length: int, stride: int) -> list[dict]:
    if not words:
        return []
    enc = tokenizer(list(words), is_split_into_words=True, truncation=True, max_length=max_length, stride=stride,
                    return_overflowing_tokens=True)
    result = []
    for index, input_ids in enumerate(enc["input_ids"]):
        word_ids = enc.word_ids(index)
        bbox, labels, previous = [], [], None
        for word in word_ids:
            bbox.append(list(EMPTY_BOX if word is None else boxes[word]))
            labels.append(IGNORE if word is None or word == previous else LABEL_IDS[tags[word]])
            previous = word
        result.append({"input_ids": list(input_ids), "bbox": bbox, "labels": labels,
                       "word_ids": [-1 if w is None else w for w in word_ids]})
    return result
