"""Download one country of public Overture data into data/<cc>/, and write data/<cc>.toml to build it.

Usage: uv run python examples/fetch.py NL [RELEASE]

Several codes, comma-separated, are fetched together into the first one's folder. France's
overseas départements need this: their addresses say FR, but their divisions are dependencies
with their own codes, outside France's country area (FR,RE,GP,MQ,GF,YT).

The newest release is fetched unless you name one. Overture keeps only the last two or so.

Files that are already there are kept. Delete the folder to fetch another release. A config that is
already there is kept too, so you can edit it.
"""

import re
import sys
import time
import urllib.request
from pathlib import Path

import duckdb

if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
    sys.exit(__doc__)
codes = sys.argv[1].upper().split(",")
cc = codes[0]
countries = ", ".join(f"'{c}'" for c in codes)
out = Path("data") / cc.lower()
fetched = out / "RELEASE"  # which release the files are from, so that two are never mixed
kept = fetched.read_text().strip() if fetched.exists() else None
listing = "https://overturemaps-us-west-2.s3.amazonaws.com/?list-type=2&prefix=release/&delimiter=/"
with urllib.request.urlopen(listing, timeout=60) as response:
    releases = sorted(re.findall(r"<Prefix>release/(\d[^/<]*)/</Prefix>", response.read().decode()))
release = sys.argv[2] if len(sys.argv) > 2 else kept or releases[-1]
if not kept and list(out.glob("*.parquet")):
    sys.exit(
        f"{out} does not say which release it holds. Delete it, or write the release to {fetched}."
    )
if kept and kept != release:
    sys.exit(f"{out} holds release {kept}. Delete that folder to fetch {release}.")
if release not in releases:
    sys.exit(f"Overture no longer has release {release}, only {', '.join(releases)}.")
print(f"Overture release {release}", flush=True)
out.mkdir(parents=True, exist_ok=True)
fetched.write_text(release + "\n")
con = duckdb.connect()
con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs")
con.execute("SET s3_region = 'us-west-2'; SET preserve_insertion_order = false")


def fetch(ftype: str, theme: str, where: str) -> None:
    start = time.time()
    target = out / f"{ftype}.parquet"
    if target.exists():
        print(f"{ftype:<14}{'kept':>12}", flush=True)
        return
    part = target.with_suffix(".part")  # renamed when complete, so a stopped run is not kept
    con.execute(
        f"""COPY (SELECT * FROM read_parquet(
            's3://overturemaps-us-west-2/release/{release}/theme={theme}/type={ftype}/*') f
            WHERE {where}) TO '{part}' (FORMAT parquet, COMPRESSION zstd)"""
    )
    n = con.execute(f"SELECT count(*) FROM read_parquet('{part}')").fetchone()[0]
    print(f"{ftype:<14}{n:>12,}  {time.time() - start:.0f}s", flush=True)
    if n:
        part.rename(target)
    else:
        part.unlink()  # Overture has no addresses for many countries: leave that source out


fetch("division", "divisions", f"country IN ({countries})")
if not (out / "division.parquet").exists():
    sys.exit(
        f"Overture has no country {','.join(codes)}. Use the two-letter ISO code: GB for the UK."
    )
fetch("division_area", "divisions", f"country IN ({countries})")
con.execute(
    f"""CREATE TABLE area AS SELECT ST_Simplify(geometry, 0.0005) AS g
        FROM (SELECT unnest(ST_Dump(geometry)).geom AS geometry FROM '{out}/division_area.parquet'
              WHERE subtype IN ('country', 'dependency') AND class IS DISTINCT FROM 'maritime')"""
)
x0, y0, x1, y1 = con.execute(
    "SELECT min(ST_XMin(g)), min(ST_YMin(g)), max(ST_XMax(g)), max(ST_YMax(g)) FROM area"
).fetchone()
inside = (
    f"bbox.xmax >= {x0} AND bbox.xmin <= {x1} AND bbox.ymax >= {y0} AND bbox.ymin <= {y1} "
    "AND EXISTS (SELECT 1 FROM area WHERE ST_Intersects(area.g, f.geometry))"
)
fetch("address", "addresses", f"country IN ({countries})")
fetch("place", "places", inside)
fetch("segment", "transportation", f"subtype = 'road' AND {inside}")
for ftype in ("water", "land", "land_use", "infrastructure"):
    fetch(ftype, "base", f'names."primary" IS NOT NULL AND {inside}')  # most have no name
fetch("building", "buildings", f'names."primary" IS NOT NULL AND {inside}')

types = ("division", "division_area", "segment", "address", "place", "water", "land", "land_use",
         "infrastructure", "building")  # fmt: skip
found = [x for x in types if (out / f"{x}.parquet").exists()]
if "address" not in found:
    print("Overture has no addresses here. OpenStreetMap can fill in: see the README.")
config = out.with_suffix(".toml")
if not config.exists():
    sources = [
        f'[[source]]\nname = "overture"\ntype = "{x}"\npath = "{out.name}/{x}.parquet"\n'
        for x in found
    ]
    text = "# Leaves out places Overture is not sure exist.\n[places]\nmin_confidence = 0.3\n\n"
    # Where regions are the size of towns, and few smaller divisions have an area, the regions are the
    # towns (Andorra, Liechtenstein). The build then has to be told.
    towns = con.execute(f"""
        WITH a AS (SELECT country, subtype, division_id,
                          ST_Area(geometry) * 111.3 ^ 2 * cos(radians(ST_Y(ST_Centroid(geometry)))) AS km2
                   FROM '{out}/division_area.parquet' WHERE class IS DISTINCT FROM 'maritime')
        SELECT country FROM a GROUP BY country
        HAVING sum(km2) FILTER (subtype = 'region') < 150 * count(DISTINCT division_id) FILTER (subtype = 'region')
           AND coalesce(sum(km2) FILTER (subtype IN ('county', 'localadmin', 'locality')), 0)
               < 0.5 * sum(km2) FILTER (subtype = 'region')""").fetchall()
    for (code,) in towns:
        text += (
            f"# The towns of {code} are `region` divisions in Overture.\n"
            f'[admin_levels.{code}]\nregion = 8\n[pelias.layers.{code}]\nregion = "locality"\n\n'
        )
    config.write_text(text + "\n".join(sources))
print(f"Next: uv run overture-geocoder-adapters build {config}")
