import sqlite3

import numpy as np
import pytest

import core
from tests.fixtures import SOURCE, corpus, make_export, write_doc


def test_export_files_and_windows(tmp_path):
    db = make_export(tmp_path, corpus())
    files = core.export_files(sqlite3.connect(db), SOURCE, "s1", tmp_path, ("train",))
    assert [f.id for f in files] == ["1", "2"]
    dataset = core.WindowDataset(files)
    assert len(dataset) == dataset.total == 4 and set(dataset[0]) == {"input_ids", "bbox", "labels"}
    assert dataset[0]["bbox"].dtype.itemsize == 2 and dataset[0]["bbox"].shape[1] == 4
    batch = core.collate([dataset[0], dataset[1]], pad_id=1)
    assert batch["bbox"].dtype == batch["input_ids"].dtype == batch["labels"].dtype == core.torch.int64
    test = core.export_files(sqlite3.connect(db), SOURCE, "s1", tmp_path, ("test",))
    assert test[0].pinned and core.read_words(test[0].path)[2] == ["fin", "du", "livre"]


def test_files_with_doc_labels_are_refused(tmp_path):
    path = tmp_path / "1.parquet"
    write_doc(path, "1", [(["a"], ["O"])], extra={"title": "secret"})
    with pytest.raises(core.LeakError):
        core.read_windows(path)


def test_collate_pads():
    batch = core.collate([{"input_ids": [0, 5, 2], "bbox": [[0, 0, 0, 0]] * 3, "labels": [-100, 1, -100]},
                          {"input_ids": [0, 2], "bbox": [[0, 0, 0, 0]] * 2, "labels": [-100, -100]}], pad_id=1)
    assert batch["input_ids"].tolist() == [[0, 5, 2], [0, 2, 1]]
    assert batch["attention_mask"].tolist() == [[1, 1, 1], [1, 1, 0]]
    assert batch["labels"][1].tolist() == [-100, -100, -100] and batch["bbox"].shape == (2, 3, 4)


def windows(tagged: int, empty: int) -> list[tuple]:
    def item(i, labels):
        return np.array([i]), np.zeros((1, 4)), np.array(labels)
    return [item(i, [-100, 3, 0]) for i in range(tagged)] + [item(tagged + i, [-100, 0, 0]) for i in range(empty)]


def test_keep_windows_keeps_every_tagged_and_a_seeded_share_of_empty():
    items = windows(10, 100)
    kept = core.keep_windows(items, 0.2, seed=1)
    ids = [int(i[0][0]) for i in kept]
    assert len(kept) == 30 and ids[:10] == list(range(10)) and ids == sorted(ids)
    assert ids == [int(i[0][0]) for i in core.keep_windows(items, 0.2, seed=1)]
    assert ids != [int(i[0][0]) for i in core.keep_windows(items, 0.2, seed=2)]
    assert len(core.keep_windows(items, 1.0, 1)) == 110 and len(core.keep_windows(items, 0.0, 1)) == 10


def test_dataset_drops_empty_windows(tmp_path):
    db = make_export(tmp_path, corpus())
    files = core.export_files(sqlite3.connect(db), SOURCE, "s1", tmp_path, ("train",))
    dataset = core.WindowDataset(files, empty_window_ratio=0)
    assert dataset.total == 4 and len(dataset) == 2 and all(core.is_tagged(dataset[i]["labels"]) for i in range(2))


def test_sample_documents_is_seeded_and_ordered():
    files = [core.DocFile(str(i), "train", None, False) for i in range(20)]
    picked = core.sample_documents(files, 5, seed=3)
    assert len(picked) == 5 and picked == core.sample_documents(files, 5, seed=3)
    assert [int(f.id) for f in picked] == sorted(int(f.id) for f in picked)
    assert core.sample_documents(files, 0, 3) == files and core.sample_documents(files, 50, 3) == files
