import subprocess
from collections.abc import Callable, Sequence

Runner = Callable[[Sequence[str]], None]
FLAGS = ("--s3-no-check-bucket",)


def run(args: Sequence[str]) -> None:
    subprocess.run(["rclone", *args, *FLAGS], check=True)
