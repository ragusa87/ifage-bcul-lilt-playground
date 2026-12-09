import hashlib
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

BOX = pa.list_(pa.int16(), 4)
WINDOW = pa.struct([
    ("input_ids", pa.list_(pa.int32())), ("bbox", pa.list_(BOX)), ("labels", pa.list_(pa.int16())),
    ("word_ids", pa.list_(pa.int32())),
])
SCHEMA = pa.schema([
    ("source", pa.string()), ("id", pa.string()), ("layer", pa.string()), ("kind", pa.string()),
    ("language", pa.string()), ("title", pa.string()), ("subtitle", pa.string()), ("authors", pa.list_(pa.string())),
    ("year", pa.int32()), ("page", pa.int32()), ("page_count", pa.int32()), ("width", pa.float32()),
    ("height", pa.float32()), ("words", pa.list_(pa.string())), ("bboxes", pa.list_(BOX)),
    ("tags", pa.list_(pa.string())), ("windows", pa.list_(WINDOW)),
])


class PageWriter:
    def __init__(self, path: Path, metadata: dict, batch_rows: int = 256):
        self.path, self.batch_rows, self.buffer = path, batch_rows, []
        self.rows = self.windows = 0
        schema = SCHEMA.with_metadata({"ifage": json.dumps(metadata, sort_keys=True)})
        self.writer = pq.ParquetWriter(path, schema, compression="zstd")

    def write(self, rows: list[dict]) -> None:
        self.buffer.extend(rows)
        self.rows += len(rows)
        self.windows += sum(len(r["windows"]) for r in rows)
        if len(self.buffer) >= self.batch_rows:
            self.flush()

    def flush(self) -> None:
        if self.buffer:
            self.writer.write_table(pa.Table.from_pylist(self.buffer, schema=self.writer.schema))
            self.buffer = []

    def close(self) -> None:
        self.flush()
        self.writer.close()


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_metadata(path: Path) -> dict:
    return json.loads(pq.read_schema(path).metadata[b"ifage"])
