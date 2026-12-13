"""Sanity check, not a benchmark: can we find records we loaded, by their own text?

Usage: uv run python tests/known_item.py CONFIG [--engine nominatim|pelias|photon] [-n 500] [--url URL] [--postcode]
           [--where SQL] [--number SQL] [--text SQL]

Addresses without a street are looked up as "town number".

"same address" counts any record sharing the queried text, such as another flat
in the same building. "exact" needs the very record the query was made from.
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


class Photon:
    url = "http://127.0.0.1:2322"

    def ids(self, body):
        return [f["properties"].get("extra", {}).get("overture:id") for f in body["features"]]

    def search(self, text):
        return self.ids(get(f"{self.url}/api", {"q": text, "limit": 10}))

    def reverse(self, lat, lon):
        return self.ids(get(f"{self.url}/reverse", {"lat": lat, "lon": lon, "layer": "house"}))


ENGINES = {"nominatim": Nominatim, "pelias": Pelias, "photon": Photon}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("--engine", choices=list(ENGINES), default="nominatim")
    parser.add_argument("-n", type=int, default=500)
    parser.add_argument("--url", help="API base URL, if not the default")
    parser.add_argument("--postcode", action="store_true", help="include the postcode in queries")
    parser.add_argument("--where", default="true", help="SQL filter on the address file")
    parser.add_argument("--number", default="number", help="SQL for the house number people type")
    parser.add_argument("--text", help="SQL for the whole query, instead of the default format")
    args = parser.parse_args()
    engine = ENGINES[args.engine]()
    engine.url = args.url or engine.url
    sources = tomllib.loads(args.config.read_text())["source"]
    path = next(s["path"] for s in sources if s["name"] == "overture" and s["type"] == "address")
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial")
    town = city = "coalesce(postal_city, address_levels[-1].value)"
    where = f"number IS NOT NULL AND ({args.where})"
    if args.postcode:
        where += " AND postcode IS NOT NULL"
        city = f"concat_ws(' ', postcode, {city})"
    text = f"""CASE WHEN street IS NULL THEN concat_ws(', ', {town} || ' ' || {args.number},
                                                   {"postcode" if args.postcode else "NULL"})
                    ELSE concat_ws(', ', street || ' ' || {args.number}, {city}) END"""
    text = args.text or text
    con.execute(
        f"""CREATE TABLE addr AS
            SELECT id, {text} AS text, ST_X(geometry) AS x, ST_Y(geometry) AS y
            FROM '{args.config.parent / path}' WHERE {where}"""
    )
    sample = con.execute(
        f"""WITH s AS MATERIALIZED (FROM addr ORDER BY md5(id) LIMIT {args.n}),
            same AS (SELECT s.id, list(a.id) AS ids FROM s JOIN addr a USING (text) GROUP BY ALL),
            here AS (SELECT s.id, list(a.id) AS ids FROM s JOIN addr a
                     ON a.x BETWEEN s.x - 1e-6 AND s.x + 1e-6 AND a.y BETWEEN s.y - 1e-6 AND s.y + 1e-6
                     GROUP BY ALL)
            SELECT s.id, s.text, s.y, s.x, same.ids, here.ids FROM s JOIN same USING (id) JOIN here USING (id)"""
    ).fetchall()

    def rank(found, wanted):
        return "top1" if set(found[:1]) & wanted else "top10" if set(found) & wanted else "miss"

    def check(row):
        fid, text, lat, lon, same, colocated = row
        start = time.perf_counter()
        forward = engine.search(text)
        elapsed = time.perf_counter() - start
        back = engine.reverse(lat, lon)
        return (rank(forward, set(same)), rank(forward, {fid}), rank(back, set(colocated)) == "top1",
                elapsed, text, len(forward))  # fmt: skip

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(check, sample))
    times = sorted(r[3] for r in results)
    print("forward, same address:", dict(Counter(r[0] for r in results)))
    print("forward, exact record:", dict(Counter(r[1] for r in results)))
    print("reverse, record at that point:", sum(r[2] for r in results), "of", len(results))
    print(
        f"forward p50 {times[len(times) // 2] * 1000:.0f} ms, p95 {times[int(len(times) * 0.95)] * 1000:.0f} ms"
    )
    for hit, _, _, _, text, n in [r for r in results if r[0] != "top1"][:12]:
        print(f"  {hit:<6}{text} ({n} results)")


main()
