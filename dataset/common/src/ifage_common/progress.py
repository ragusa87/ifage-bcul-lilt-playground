from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn

COLUMNS = (TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), TimeElapsedColumn())
ERROR_COLUMNS = (*COLUMNS, TextColumn("[red]{task.fields[errors]} errors"))


class NullProgress:
    def add_task(self, *args, **kwargs):
        return 0

    def update(self, *args, **kwargs):
        pass

    def advance(self, *args, **kwargs):
        pass


def make_progress(console: Console | None = None, errors: bool = False) -> Progress:
    return Progress(*(ERROR_COLUMNS if errors else COLUMNS), console=console)
