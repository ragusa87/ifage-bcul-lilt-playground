from collections.abc import Callable

REPO = "datasets/biglam/doab-metadata-extraction"
COLUMNS = (
    "record_id", "title", "subtitle", "statement_of_responsibility", "authors", "editors", "publisher",
    "publication_year", "language", "series", "physical_description", "num_pages", "license_type", "url_pdf",
    "raw_marc",
)


def shard_paths(list_files: Callable[[str], list[str]]) -> list[str]:
    return sorted(p for p in list_files(f"{REPO}/data") if p.endswith(".parquet"))


def read_shard(open_file: Callable, path: str) -> list[dict]:
    import pyarrow.parquet as pq

    with open_file(path) as handle:
        return pq.ParquetFile(handle).read(columns=list(COLUMNS)).to_pylist()


class HfShards:
    def __init__(self, fs=None):
        if fs is None:
            from huggingface_hub import HfFileSystem

            fs = HfFileSystem()
        self.fs = fs

    def paths(self) -> list[str]:
        return shard_paths(lambda p: self.fs.ls(p, detail=False))

    def read(self, path: str) -> list[dict]:
        return read_shard(self.fs.open, path)
