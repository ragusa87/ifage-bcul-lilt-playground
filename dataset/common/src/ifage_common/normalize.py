import re
import unicodedata

NON_ALNUM = re.compile(r"[^a-z0-9]")


def norm(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return NON_ALNUM.sub("", stripped.casefold().replace("ß", "ss"))


def norm_words(text: str) -> list[str]:
    return [n for n in (norm(w) for w in text.split()) if n]
