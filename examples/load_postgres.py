"""Copy fetched Overture files, and the made-up Acme data, into Postgres tables.

Only for trying the Postgres source without a database of your own. Nested columns become
jsonb and geometry becomes PostGIS geometry. Connects with the standard PG* variables, and
stops if a table already exists.

Usage: uv run python examples/load_postgres.py LI
"""

import sys
import time
from pathlib import Path

import duckdb

cc = sys.argv[1].lower()
con = duckdb.connect()
con.execute("INSTALL spatial; LOAD spatial; INSTALL postgres; LOAD postgres")
con.execute("ATTACH '' AS pg (TYPE postgres)")


def run(sql: str) -> None:
    con.execute("CALL postgres_execute('pg', ?)", [sql])


def load(schema: str, table: str, path: Path) -> None:
    start = time.time()
    columns = {r[0]: r[1] for r in con.execute(f"DESCRIBE FROM '{path}'").fetchall()}
    types, select = [], []
    for name, type_ in columns.items():
        if type_.startswith("GEOMETRY"):
            pg_type, value = "geometry(Geometry, 4326)", f'"{name}"::GEOMETRY'
        elif type_.startswith(("STRUCT", "MAP")) or type_.endswith("]"):
            pg_type, value = "jsonb", f'to_json("{name}")'
        else:
            pg_type, value = {"VARCHAR": "text", "DOUBLE": "float8"}.get(type_, type_), f'"{name}"'
        types.append(f'"{name}" {pg_type}')
        select.append(value)
    run(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    run(f"CREATE TABLE {schema}.{table} ({', '.join(types)})")
    con.execute("CALL postgres_clear_cache()")
    con.execute(f"INSERT INTO pg.{schema}.{table} SELECT {', '.join(select)} FROM '{path}'")
    n = con.execute(f"SELECT count(*) FROM '{path}'").fetchone()[0]
    print(f"{schema}.{table:<16}{n:>12,}  {time.time() - start:.0f}s", flush=True)


run("CREATE EXTENSION IF NOT EXISTS postgis")
BASE = ("water", "land", "land_use", "infrastructure", "building")
for ftype in ("division", "division_area", "segment", "address", "place", *BASE):
    load("overture", ftype, Path("data") / cc / f"{ftype}.parquet")
for ftype in ("segment", "address", "place"):
    load("acme", ftype, Path("data") / f"acme_{ftype}.parquet")
