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


def oai_page(records, token=None, size=None):
    body = []
    for recid, xml, deleted in records:
        status = ' status="deleted"' if deleted else ""
        header = (
            f"<header{status}><identifier>oai:bcu.tind.io:{recid}</identifier>"
            "<datestamp>2026-01-01T00:00:00Z</datestamp></header>"
        )
        body.append(f"<record>{header}" + ("" if deleted else f"<metadata>{xml}</metadata>") + "</record>")
    if token is not None or size is not None:
        body.append(f'<resumptionToken completeListSize="{size}" cursor="0">{token or ""}</resumptionToken>')
    return (
        '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><ListRecords>'
        + "".join(body)
        + "</ListRecords></OAI-PMH>"
    ).encode()


def oai_error(code):
    return f'<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><error code="{code}">x</error></OAI-PMH>'.encode()
