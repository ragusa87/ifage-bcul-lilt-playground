def fetch(get_bytes):
    return lambda row: get_bytes(row["pdf_url"])


def filters(born_digital: bool | None) -> dict[str, list]:
    return {"born_digital": [] if born_digital is None else [int(born_digital)]}
