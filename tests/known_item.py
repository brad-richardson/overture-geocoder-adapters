"""Sanity check, not a benchmark: can we find records we loaded, by their own text?

Usage: uv run python tests/known_item.py examples/liechtenstein.toml [n]
"""

import json
import sys
import tomllib
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

BASE = "http://127.0.0.1:8180/"


def call(path, **params):
    query = urllib.parse.urlencode({"format": "jsonv2", "extratags": 1, **params})
    with urllib.request.urlopen(f"{BASE}{path}?{query}", timeout=60) as resp:
        return json.load(resp)


def ids(results):
    return [(r.get("extratags") or {}).get("overture:id") for r in results]


def main():
    config = Path(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 500
    srcs = tomllib.loads(config.read_text())["source"]
    path = {s["type"]: config.parent / s["path"] for s in srcs if s["name"] == "overture"}
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial")
    addresses = con.execute(
        f"""SELECT id, street || ' ' || number || ', ' || address_levels[-1].value,
                   ST_Y(geometry), ST_X(geometry)
            FROM '{path["address"]}' ORDER BY md5(id) LIMIT {n}"""
    ).fetchall()

    def check(row):
        fid, text, lat, lon = row
        forward = ids(call("search", q=text, limit=10))
        reverse = ids([call("reverse", lat=lat, lon=lon, layer="address")])
        rank = "top1" if forward[:1] == [fid] else "top10" if fid in forward else "miss"
        return rank, fid in reverse, text, bool(forward)

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(check, addresses))
    print("forward:", dict(Counter(r[0] for r in results)))
    print("reverse exact:", sum(r[1] for r in results), "of", len(results))
    for r in [r for r in results if r[0] != "top1"][:15]:
        print("  ", r[0], "|", r[2], "| got other results" if r[3] else "| no results")


main()
