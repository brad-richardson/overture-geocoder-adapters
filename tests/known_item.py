"""Sanity check, not a benchmark: can we find records we loaded, by their own text?

Usage: uv run python tests/known_item.py CONFIG [--engine nominatim|pelias] [-n 500]
"""

import argparse
import json
import time
import tomllib
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb


def get(url, params):
    with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(params)}", timeout=60) as resp:
        return json.load(resp)


class Nominatim:
    url = "http://127.0.0.1:8180"

    def ids(self, results):
        return [(r.get("extratags") or {}).get("overture:id") for r in results]

    def search(self, text):
        params = {"q": text, "format": "jsonv2", "extratags": 1, "limit": 10}
        return self.ids(get(f"{self.url}/search", params))

    def reverse(self, lat, lon):
        params = {"lat": lat, "lon": lon, "format": "jsonv2", "extratags": 1, "layer": "address"}
        return self.ids([get(f"{self.url}/reverse", params)])


class Pelias:
    url = "http://127.0.0.1:4180/v1"

    def ids(self, body):
        return [f["properties"]["id"] for f in body["features"]]

    def search(self, text):
        return self.ids(get(f"{self.url}/search", {"text": text, "size": 10}))

    def reverse(self, lat, lon):
        params = {"point.lat": lat, "point.lon": lon, "layers": "address", "size": 1}
        return self.ids(get(f"{self.url}/reverse", params))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("--engine", choices=["nominatim", "pelias"], default="nominatim")
    parser.add_argument("-n", type=int, default=500)
    args = parser.parse_args()
    engine = {"nominatim": Nominatim, "pelias": Pelias}[args.engine]()
    sources = tomllib.loads(args.config.read_text())["source"]
    path = next(s["path"] for s in sources if s["name"] == "overture" and s["type"] == "address")
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial")
    sample = con.execute(
        f"""SELECT id, concat_ws(', ', street || ' ' || number,
                                 coalesce(postal_city, address_levels[-1].value)),
                   ST_Y(geometry), ST_X(geometry)
            FROM '{args.config.parent / path}'
            WHERE street IS NOT NULL AND number IS NOT NULL ORDER BY md5(id) LIMIT {args.n}"""
    ).fetchall()

    def check(row):
        fid, text, lat, lon = row
        start = time.perf_counter()
        forward = engine.search(text)
        elapsed = time.perf_counter() - start
        rank = "top1" if forward[:1] == [fid] else "top10" if fid in forward else "miss"
        return rank, engine.reverse(lat, lon) == [fid], elapsed, text, len(forward)

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(check, sample))
    times = sorted(r[2] for r in results)
    print("forward:", dict(Counter(r[0] for r in results)))
    print("reverse exact:", sum(r[1] for r in results), "of", len(results))
    print(
        f"forward p50 {times[len(times) // 2] * 1000:.0f} ms, p95 {times[int(len(times) * 0.95)] * 1000:.0f} ms"
    )
    for rank, _, _, text, n in [r for r in results if r[0] != "top1"][:12]:
        print(f"  {rank:<6}{text} ({n} results)")


main()
