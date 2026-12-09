import json
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import urlencode

BASE = "https://patrinum.ch"


def search_url(collection: str, size: int) -> str:
    return f"{BASE}/api/v1/search?" + urlencode({"c": collection, "format": "id", "size": size})


def get(url: str, token: str) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"Authorization": f"Token {token}", "Accept": "application/json",
                                               "User-Agent": "ifage-search"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def shape(value, depth=0):
    if isinstance(value, dict):
        return {k: shape(v, depth + 1) for k, v in value.items()} if depth < 2 else "dict"
    if isinstance(value, list):
        return [f"list[{len(value)}]", shape(value[0], depth + 1) if value else None]
    return type(value).__name__


def main(collection: str, size: int) -> int:
    status, body = get(search_url(collection, size), os.environ["PATRINUM_TOKEN"])
    print("collection", collection, "status", status)
    if status != 200:
        print("error", body[:300].decode(errors="replace"))
        return 1
    data = json.loads(body)
    print("shape", shape(data))
    if isinstance(data, dict):
        print("total", data.get("total"), "ids", data.get("hits", [])[:size])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 10))
