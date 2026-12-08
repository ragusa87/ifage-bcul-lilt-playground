import copy

MARCXML = """<record xmlns="http://www.loc.gov/MARC21/slim">
<leader>00000nam a2200000 c 4500</leader>
<controlfield tag="001">991000000000005501</controlfield>
<controlfield tag="008">260101s2026    sz |||||om    000 0 fre d</controlfield>
<datafield tag="100" ind1="1" ind2=" "><subfield code="a">Dupont, Jeanne</subfield></datafield>
<datafield tag="245" ind1="1" ind2="0"><subfield code="a">Un titre :</subfield><subfield code="b">un sous-titre /</subfield><subfield code="c">Jeanne Dupont</subfield></datafield>
<datafield tag="264" ind1=" " ind2="1"><subfield code="a">Fribourg</subfield><subfield code="c">[2026]</subfield></datafield>
<datafield tag="300" ind1=" " ind2=" "><subfield code="a">1 Online-Ressource (212 Seiten)</subfield></datafield>
</record>"""

SRU_RESPONSE = f"""<?xml version="1.0" encoding="UTF-8"?>
<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">
<version>1.2</version><numberOfRecords>1</numberOfRecords>
<records><record><recordSchema>marcxml</recordSchema><recordData>{MARCXML}</recordData></record></records>
</searchRetrieveResponse>""".encode()

SRU_EMPTY = b"""<?xml version="1.0" encoding="UTF-8"?>
<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"><numberOfRecords>0</numberOfRecords><records/></searchRetrieveResponse>"""

BASE = {
    "pid": "1001",
    "documentType": "coar:c_db06",
    "title": [{"type": "bf:Title", "mainTitle": [{"value": "Un titre", "language": "fre"}], "subtitle": [{"value": "un sous-titre"}]}],
    "contribution": [
        {"role": ["cre"], "agent": {"type": "bf:Person", "preferred_name": "Dupont, Jeanne"}},
        {"role": ["dgs"], "agent": {"type": "bf:Person", "preferred_name": "Martin, Paul"}},
    ],
    "organisation": [{"pid": "unifr", "code": "unifr", "name": "Université de Fribourg"}],
    "language": [{"type": "bf:Language", "value": "fre"}, {"type": "bf:Language", "value": "ger"}],
    "provisionActivity": [
        {
            "type": "bf:Publication",
            "startDate": "2026-03-01",
            "statement": [
                {"type": "bf:Place", "label": [{"value": "Fribourg"}]},
                {"type": "bf:Agent", "label": [{"value": "Academic Press"}]},
            ],
        }
    ],
    "series": [{"name": "Travaux de recherche", "number": "n° 30"}],
    "extent": "XII, 212 p.",
    "identifiedBy": [{"type": "bf:Local", "source": "swisscovery", "value": "991000000000005501"}],
    "usageAndAccessPolicy": {"license": "CC BY"},
    "_files": [
        {
            "key": "these finale.pdf",
            "type": "file",
            "order": 1,
            "restriction": {"restricted": False, "date": None},
            "links": {"external": None, "download": "/documents/1001/files/these finale.pdf"},
            "thumbnail": "/documents/1001/files/these finale-pdf.jpg",
        },
        {"key": "these finale-pdf.txt", "type": "fulltext"},
    ],
}


def metadata(**changes) -> dict:
    doc = copy.deepcopy(BASE)
    doc.update(changes)
    return doc


def hit(**changes) -> dict:
    return {"id": "x", "metadata": metadata(**changes)}


def pdf_file(**changes) -> dict:
    f = copy.deepcopy(BASE["_files"][0])
    f.update(changes)
    return f
