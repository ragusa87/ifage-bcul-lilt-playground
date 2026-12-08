import re
import sqlite3
import tomllib
from dataclasses import dataclass
from pathlib import Path

IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class Source:
    name: str
    db: Path
    table: str
    id_column: str
    url_column: str
    language_column: str
    kind_column: str
    raw_dir: Path
    enriched_dir: Path
    data_root: Path
    fetch: bool = True

    def relative(self, path: Path) -> str:
        return str(path.relative_to(self.data_root))


@dataclass(frozen=True)
class Filters:
    ids: tuple[str, ...] = ()
    language: str | None = None
    kind: str | None = None
    limit: int | None = None


@dataclass(frozen=True)
class Document:
    id: str
    url: str
    language: str | None


def load_source(config: Path, name: str, root: Path, data_root: Path) -> Source:
    sources = tomllib.loads(config.read_text())
    if name not in sources:
        raise KeyError(f"unknown source {name!r}, known: {', '.join(sorted(sources))}")
    entry = sources[name]
    for key in ("table", "id_column", "url_column", "language_column", "kind_column"):
        if not IDENTIFIER.match(entry[key]):
            raise ValueError(f"invalid identifier for {key}: {entry[key]!r}")
    return Source(
        name=name,
        db=root / entry["db"],
        table=entry["table"],
        id_column=entry["id_column"],
        url_column=entry["url_column"],
        language_column=entry["language_column"],
        kind_column=entry["kind_column"],
        raw_dir=data_root / entry["raw_dir"],
        enriched_dir=data_root / entry["enriched_dir"],
        data_root=data_root,
        fetch=bool(entry.get("fetch", True)),
    )


def build_query(source: Source, filters: Filters) -> tuple[str, list]:
    sql = (
        f"SELECT {source.id_column}, {source.url_column}, {source.language_column} "
        f"FROM {source.table}"
    )
    where, params = [], []
    if filters.ids:
        where.append(f"{source.id_column} IN ({', '.join('?' for _ in filters.ids)})")
        params.extend(filters.ids)
    if filters.language:
        where.append(f"{source.language_column} = ?")
        params.append(filters.language)
    if filters.kind:
        where.append(f"{source.kind_column} = ?")
        params.append(filters.kind)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" ORDER BY {source.id_column}"
    if filters.limit is not None:
        sql += " LIMIT ?"
        params.append(filters.limit)
    return sql, params


def select(conn: sqlite3.Connection, source: Source, filters: Filters) -> list[Document]:
    sql, params = build_query(source, filters)
    return [Document(id=str(r[0]), url=r[1], language=r[2]) for r in conn.execute(sql, params)]


def read_ids_file(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")]
