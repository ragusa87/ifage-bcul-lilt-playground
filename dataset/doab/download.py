DEFAULT_LANGUAGES = ("fre", "eng", "ger", "ita")


def caps(per_language: int | None, per_publisher: int | None) -> dict[str, int | None]:
    return {"language": per_language, "publisher": per_publisher}


def filters(languages: list[str], commercial_only: bool) -> dict[str, list]:
    return {"language": languages, "commercial": [1] if commercial_only else []}


def fetch(get_bytes):
    return lambda row: get_bytes(row["pdf_url"])
