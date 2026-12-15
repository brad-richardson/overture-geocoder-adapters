"""Download one country of public Overture data into data/<cc>/.

Usage: uv run python examples/fetch.py NL [RELEASE]

Files that are already there are kept. Delete them to fetch another release.
"""

import sys
import time
from pathlib import Path

import duckdb

cc = sys.argv[1].upper()
release = sys.argv[2] if len(sys.argv) > 2 else "2026-11-18.0"
out = Path("data") / cc.lower()
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect()
con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs")
con.execute("SET s3_region = 'us-west-2'; SET preserve_insertion_order = false")


def fetch(ftype: str, theme: str, where: str) -> None:
    start = time.time()
    target = out / f"{ftype}.parquet"
    if target.exists():
        print(f"{ftype:<14}{'kept':>12}", flush=True)
        return
    con.execute(
        f"""COPY (SELECT * FROM read_parquet(
            's3://overturemaps-us-west-2/release/{release}/theme={theme}/type={ftype}/*') f
            WHERE {where}) TO '{target}' (COMPRESSION zstd)"""
    )
    n = con.execute(f"SELECT count(*) FROM '{target}'").fetchone()[0]
    print(f"{ftype:<14}{n:>12,}  {time.time() - start:.0f}s", flush=True)
    if not n:
        target.unlink()  # Overture has no addresses for many countries: leave that source out


fetch("division", "divisions", f"country = '{cc}'")
fetch("division_area", "divisions", f"country = '{cc}'")
con.execute(
    f"""CREATE TABLE area AS SELECT ST_Simplify(geometry, 0.0005) AS g
        FROM (SELECT unnest(ST_Dump(geometry)).geom AS geometry FROM '{out}/division_area.parquet'
              WHERE subtype = 'country' AND class IS DISTINCT FROM 'maritime')"""
)
x0, y0, x1, y1 = con.execute(
    "SELECT min(ST_XMin(g)), min(ST_YMin(g)), max(ST_XMax(g)), max(ST_YMax(g)) FROM area"
).fetchone()
inside = (
    f"bbox.xmax >= {x0} AND bbox.xmin <= {x1} AND bbox.ymax >= {y0} AND bbox.ymin <= {y1} "
    "AND EXISTS (SELECT 1 FROM area WHERE ST_Intersects(area.g, f.geometry))"
)
fetch("address", "addresses", f"country = '{cc}'")
fetch("place", "places", inside)
fetch("segment", "transportation", f"subtype = 'road' AND {inside}")
for ftype in ("water", "land", "land_use", "infrastructure"):
    fetch(ftype, "base", f'names."primary" IS NOT NULL AND {inside}')  # most have no name
fetch("building", "buildings", f'names."primary" IS NOT NULL AND {inside}')
