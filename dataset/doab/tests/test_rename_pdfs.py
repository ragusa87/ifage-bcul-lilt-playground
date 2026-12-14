import rename_pdfs


def test_plan_moves_unique_and_copies_shared_hashes():
    rows = [("r1", "a"), ("r2", "b"), ("r3", "b")]
    steps = rename_pdfs.plan(rows, {"a.pdf", "b.pdf"})
    assert steps == [("move", "a.pdf", "r1.pdf"), ("copy", "b.pdf", "r2.pdf"), ("move", "b.pdf", "r3.pdf")]


def test_plan_is_idempotent():
    rows = [("r1", "a"), ("r2", "b"), ("r3", "b")]
    assert rename_pdfs.plan(rows, {"r1.pdf", "r2.pdf", "r3.pdf"}) == []
    assert rename_pdfs.plan(rows, {"b.pdf", "r2.pdf"}) == [("move", "b.pdf", "r3.pdf")]


def test_apply_local(tmp_path):
    (tmp_path / "b.pdf").write_bytes(b"%PDF")
    rename_pdfs.apply_local(rename_pdfs.plan([("r2", "b"), ("r3", "b")], {"b.pdf"}), tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["r2.pdf", "r3.pdf"]
