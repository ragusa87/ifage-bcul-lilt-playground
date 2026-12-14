from ifage_common.progress import NullProgress, make_progress


def test_null_progress_accepts_rich_calls():
    progress = NullProgress()
    task = progress.add_task("x", total=3, errors=0)
    progress.update(task, advance=1, errors=1)
    progress.advance(task)


def test_error_columns_render_errors_field():
    with make_progress(errors=True) as progress:
        task = progress.add_task("PDFs", total=2, errors=0)
        progress.update(task, advance=1, errors=1)
        assert progress.tasks[0].fields["errors"] == 1
