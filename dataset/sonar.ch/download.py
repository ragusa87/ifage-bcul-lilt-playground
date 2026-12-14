import store


def caps(per_kind: int | None) -> dict[str, int | None]:
    return {"kind": per_kind}


def fetch(get_bytes):
    return lambda row: get_bytes(row["pdf_url"])


def after(conn) -> int:
    filled = store.fill_pages_from_pdfs(conn)
    conn.commit()
    return filled
