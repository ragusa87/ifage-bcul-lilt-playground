from xml.sax.saxutils import escape

MARC_NS = "http://www.loc.gov/MARC21/slim"

DLN_FIELDS = [
    ("037", "  ", [("a", "BOOK_B")]),
    ("040", "  ", [("a", "Books DLN")]),
    ("041", "  ", [("a", "fre")]),
    ("100", "1 ", [("a", "Doe, Jane")]),
    ("245", "10", [("a", "Synthetic title :"), ("b", "a subtitle /"), ("c", "Jane Doe")]),
    ("260", "  ", [("a", "Lausanne :"), ("b", "Example Press,"), ("c", "2021")]),
    ("300", "  ", [("a", "120 p.")]),
    ("336", "  ", [("a", "Brochures")]),
    ("336", "  ", [("a", "Natifs numériques")]),
    ("490", "  ", [("a", "Example series ;"), ("v", "7")]),
    ("700", "1 ", [("a", "Roe, Richard")]),
    ("856", "0 ", [("f", "staff@example.org")]),
    ("856", "4 ", [("u", "https://patrinum.ch/record/1/files/a.pdf"), ("9", "uuid-1"), ("s", "1409408")]),
    ("951", "  ", [("a", "staff@example.org")]),
    ("972", "  ", [("a", "vdbcul")]),
    ("983", "  ", [("b", "Dépôt légal numérique")]),
]


def marc_xml(recid="1", fields=None, fixed="210101s2021    sz            000 0 fre d", drop=(), extra=()):
    rows = [f for f in (fields or DLN_FIELDS) if f[0] not in drop] + list(extra)
    parts = [
        f'<controlfield tag="001">{recid}</controlfield>',
        '<controlfield tag="005">20211201120000.0</controlfield>',
        f'<controlfield tag="008">{fixed}</controlfield>',
    ]
    for tag, ind, subs in rows:
        inner = "".join(f'<subfield code="{c}">{escape(v)}</subfield>' for c, v in subs)
        parts.append(f'<datafield tag="{tag}" ind1="{ind[0]}" ind2="{ind[1]}">{inner}</datafield>')
    return f'<record xmlns="{MARC_NS}">{"".join(parts)}</record>'


def tind_page(xmls, total=None, search_id="s1"):
    parts = [f"<total>{total if total is not None else len(xmls)}</total>"]
    if search_id:
        parts.append(f"<search_id>{search_id}</search_id>")
    body = "".join(x.replace(f' xmlns="{MARC_NS}"', "") for x in xmls)
    parts.append(f'<collection xmlns="{MARC_NS}">{body}</collection>')
    return f"<response>{''.join(parts)}</response>".encode()
