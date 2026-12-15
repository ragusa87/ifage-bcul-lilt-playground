import sqlite3

import pytest

import data
from tests.fixtures import SOURCE, corpus, make_export, write_doc


def test_export_files_and_windows(tmp_path):
    db = make_export(tmp_path, corpus())
    files = data.export_files(sqlite3.connect(db), SOURCE, "s1", tmp_path, ("train",))
    assert [f.id for f in files] == ["1", "2"]
    dataset = data.WindowDataset(files)
    assert len(dataset) == 4 and set(dataset[0]) == {"input_ids", "bbox", "labels"}
    assert dataset[0]["bbox"].dtype.itemsize == 2 and dataset[0]["bbox"].shape[1] == 4
    batch = data.collate([dataset[0], dataset[1]], pad_id=1)
    assert batch["bbox"].dtype == batch["input_ids"].dtype == batch["labels"].dtype == data.torch.int64
    test = data.export_files(sqlite3.connect(db), SOURCE, "s1", tmp_path, ("test",))
    assert test[0].pinned and data.read_words(test[0].path)[2] == ["fin", "du", "livre"]


def test_files_with_doc_labels_are_refused(tmp_path):
    path = tmp_path / "1.parquet"
    write_doc(path, "1", [(["a"], ["O"])], extra={"title": "secret"})
    with pytest.raises(data.LeakError):
        data.read_windows(path)


def test_collate_pads():
    batch = data.collate([{"input_ids": [0, 5, 2], "bbox": [[0, 0, 0, 0]] * 3, "labels": [-100, 1, -100]},
                          {"input_ids": [0, 2], "bbox": [[0, 0, 0, 0]] * 2, "labels": [-100, -100]}], pad_id=1)
    assert batch["input_ids"].tolist() == [[0, 5, 2], [0, 2, 1]]
    assert batch["attention_mask"].tolist() == [[1, 1, 1], [1, 1, 0]]
    assert batch["labels"][1].tolist() == [-100, -100, -100] and batch["bbox"].shape == (2, 3, 4)
