import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import unquote
from pathlib import Path

import pymupdf

BASE = "https://patrinum.ch"
TOKEN = os.environ["PATRINUM_TOKEN"]
OUT = Path(os.environ["IFAGE_DATA_DIR"]) / "patrinum" / "smoke"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 3


def get(url: str, accept: str = "application/json") -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, headers={"Authorization": f"Token {TOKEN}", "Accept": accept,
                                               "User-Agent": "ifage-smoke-test"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), err.read()


def shape(value, depth=0):
    if isinstance(value, dict):
        return {k: shape(v, depth + 1) for k, v in value.items()} if depth < 2 else "dict"
    if isinstance(value, list):
        return [f"list[{len(value)}]", shape(value[0], depth + 1) if value else None]
    return type(value).__name__


status, headers, body = get(f"{BASE}/api/v1/search?c=DNLBooks&format=id&size={N}")
print("search", status, headers.get("Content-Type"))
if status != 200:
    sys.exit(1)
data = json.loads(body)
print("search shape", shape(data))
ids = data.get("hits") if isinstance(data, dict) else data
print("total", data.get("total") if isinstance(data, dict) else None, "ids", ids[:N])

OUT.mkdir(parents=True, exist_ok=True)
for recid in ids[:N]:
    time.sleep(5)
    status, _, body = get(f"{BASE}/api/v1/record/{recid}/files")
    print(f"\nrecord {recid} files", status)
    if status != 200:
        continue
    files = json.loads(body)
    print("files shape", shape(files))
    entries = files if isinstance(files, list) else files.get("files", [])
    pdfs = [f for f in entries if str(f.get("format", f.get("name", ""))).lower().endswith("pdf")]
    print("files", len(entries), "pdf", len(pdfs))
    if not pdfs:
        continue
    url = unquote(pdfs[0].get("url") or pdfs[0].get("download_url") or "")
    if not url:
        print("no url field; keys:", sorted(pdfs[0]))
        continue
    print("meta", {k: pdfs[0].get(k) for k in ("restricted", "status", "location", "validated", "format", "subformat")})
    time.sleep(5)
    status, headers, body = get(url if url.startswith("http") else BASE + url, accept="application/pdf")
    print("download", status, headers.get("Content-Type"), len(body), "bytes")
    if status != 200 and "json" in (headers.get("Content-Type") or ""):
        print("error", body[:300].decode(errors="replace"))
    if status != 200 or not body.startswith(b"%PDF"):
        continue
    digest = hashlib.sha256(body).hexdigest()
    (OUT / f"{digest}.pdf").write_bytes(body)
    with pymupdf.open(stream=body, filetype="pdf") as doc:
        chars = sum(len(p.get_text().strip()) > 0 for p in doc)
        print("saved", digest[:12], "pages", doc.page_count, "pages with text", chars,
              "checksum field", "checksum" in pdfs[0], "size field", pdfs[0].get("size") == len(body))
