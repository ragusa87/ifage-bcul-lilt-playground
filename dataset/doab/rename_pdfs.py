import argparse
import os
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

from ifage_common import datadir, sources

import store

DEFAULT_DB = str(Path(__file__).parent / "doab.db")


def plan(rows: list[tuple[str, str]], present: set[str]) -> list[tuple[str, str, str]]:
    by_sha = defaultdict(list)
    for id, sha in rows:
        by_sha[sha].append(id)
    steps = []
    for sha, ids in sorted(by_sha.items()):
        source = f"{sha}.pdf"
        todo = [i for i in sorted(ids) if f"{i}.pdf" not in present]
        if source not in present or not todo:
            continue
        for n, id in enumerate(todo):
            steps.append(("move" if n == len(todo) - 1 else "copy", source, f"{id}.pdf"))
    return steps


def apply_local(steps, folder: Path) -> None:
    for action, source, target in steps:
        if action == "copy":
            shutil.copy2(folder / source, folder / target)
        else:
            os.replace(folder / source, folder / target)


def remote_names(target: str) -> set[str]:
    out = subprocess.run(["rclone", "lsf", target, "--include", "*.pdf"], check=True, capture_output=True, text=True)
    return {line.strip() for line in out.stdout.splitlines() if line.strip()}


def apply_remote(steps, target: str) -> None:
    for action, source, name in steps:
        verb = "copyto" if action == "copy" else "moveto"
        subprocess.run(["rclone", verb, f"{target}/{source}", f"{target}/{name}", "--s3-no-check-bucket"], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Rename DOAB PDFs from <sha256>.pdf to <record_id>.pdf")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--data-dir", default=os.environ.get(datadir.ENV_VAR))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-remote", action="store_true")
    args = parser.parse_args()
    rows = [(r[0], r[1]) for r in store.connect(args.db).execute(
        "SELECT id, sha256 FROM pdf_files WHERE error IS NULL AND sha256 IS NOT NULL")]
    folder = sources.raw_dir(datadir.resolve(args.data_dir), "doab")
    local = plan(rows, {p.name for p in folder.glob("*.pdf")})
    print(f"local: {sum(a == 'copy' for a, _, _ in local)} copies, {sum(a == 'move' for a, _, _ in local)} renames")
    entry = sources.entry("doab")
    target = f"{entry['remote'].rstrip('/')}/{entry['raw_dir']}"
    remote = [] if args.no_remote else plan(rows, remote_names(target))
    print(f"remote {target}: {sum(a == 'copy' for a, _, _ in remote)} copies, {sum(a == 'move' for a, _, _ in remote)} moves")
    if args.dry_run:
        return
    apply_local(local, folder)
    apply_remote(remote, target)


if __name__ == "__main__":
    main()
