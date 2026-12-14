def hf_row(record_id="r1", **overrides):
    row = {
        "record_id": record_id,
        "title": "Synthetic title /",
        "subtitle": "a subtitle",
        "statement_of_responsibility": "Jane Doe",
        "authors": ["Doe, Jane"],
        "editors": None,
        "publisher": "Example Press",
        "publication_year": "c2019",
        "language": "fre",
        "series": None,
        "physical_description": "1 online resource (120 p.)",
        "num_pages": 120,
        "license_type": "CC BY",
        "url_pdf": f"https://example.org/{record_id}.pdf",
        "raw_marc": '{"leader": "synthetic"}',
    }
    return {**row, **overrides}


def tiny_pdf(text="synthetic") -> bytes:
    import pymupdf

    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), text)
        return doc.tobytes()
