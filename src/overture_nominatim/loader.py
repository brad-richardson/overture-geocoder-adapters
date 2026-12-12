"""Turn Overture-schema sources into files Nominatim's loader can read."""

from __future__ import annotations

import tomllib
from importlib.resources import files
from pathlib import Path

import duckdb

from .schema import TYPES

# Nominatim ids are integers that also travel through JSON, so stay within 2**53.
ID_BITS = 53
DEFAULT_LEVELS = {
    "country": 2, "dependency": 2, "macroregion": 3, "region": 4, "macrocounty": 5,
    "county": 6, "localadmin": 7, "locality": 8, "borough": 9, "macrohood": 9,
    "neighborhood": 10, "microhood": 11,
}  # fmt: skip


class SchemaError(ValueError):
    """Input does not follow the parts of the Overture schema we rely on."""


def nominatim_id(feature_type: str, feature_id: str, con=None) -> int:
    """Integer id for a string id. Stable across rebuilds (barring a hash collision)."""
    con = con or duckdb.connect()
    return con.execute(
        f"SELECT {_hash_sql('?::VARCHAR')}", [f"{feature_type}/{feature_id}"]
    ).fetchone()[0]


def _hash_sql(expr: str) -> str:
    return f"(('0x' || left(md5({expr}), 16))::UBIGINT >> {64 - ID_BITS})::BIGINT"


def _sql(name: str) -> str:
    return files("overture_nominatim.sql").joinpath(name).read_text()


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _relation(src: dict, base: Path) -> str:
    if ("path" in src) == ("query" in src):
        raise SchemaError(f"source {src.get('name')!r}: give exactly one of 'path' or 'query'")
    if "query" in src:
        return f"({src['query']})"
    path = src["path"]
    if "://" not in path and not Path(path).is_absolute():
        path = str(base / path)
    return f"read_parquet({_quote(path)})"


def _load_type(con, ftype: str, sources: list[dict], base: Path) -> list[str]:
    """Create in_<ftype>. Later sources replace earlier ones that share an id."""
    spec = TYPES[ftype]
    columns = {"id": "VARCHAR", **spec["required"], **spec["optional"]}
    parts, errors = [], []
    for rank, src in enumerate(sources):
        label = f"{src['name']}/{ftype}"
        rel = _relation(src, base)
        present = {r[0]: r[1] for r in con.execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()}
        missing = [c for c in ("id", "geometry", *spec["required"]) if c not in present]
        if missing:
            errors.append(f"{label}: missing required column(s): {', '.join(missing)}")
            continue
        if not present["geometry"].startswith("GEOMETRY"):
            errors.append(f"{label}: geometry is {present['geometry']}, expected GEOMETRY")
            continue
        select = ", ".join(
            f'"{c}"::{t} AS "{c}"' if c in present else f'NULL::{t} AS "{c}"'
            for c, t in columns.items()
        )
        tmp = f"src_{ftype}_{rank}"
        try:
            con.execute(
                f"CREATE TEMP TABLE {tmp} AS SELECT {select}, geometry::GEOMETRY AS geometry, "
                f"{_quote(src['name'])} AS source, {rank} AS rank FROM {rel}"
            )
        except duckdb.Error as exc:
            errors.append(f"{label}: a column does not match the Overture type: {exc}")
            continue
        kinds = ", ".join(_quote(k) for k in sorted(spec["geometry"]))
        nulls, dups, bad = con.execute(
            f"""SELECT count(*) FILTER (id IS NULL OR geometry IS NULL),
                       count(id) - count(DISTINCT id),
                       count(*) FILTER (ST_GeometryType(geometry)::VARCHAR NOT IN ({kinds}))
                FROM {tmp}"""
        ).fetchone()
        if nulls:
            errors.append(f"{label}: {nulls} row(s) without an id or geometry")
        if dups:
            errors.append(f"{label}: {dups} duplicate id(s)")
        if bad:
            errors.append(f"{label}: {bad} row(s) whose geometry is not {kinds}")
        parts.append(f"SELECT * FROM {tmp}")
    if errors:
        return errors
    if parts:
        con.execute(
            f"CREATE TABLE in_{ftype} AS SELECT * EXCLUDE (rank) FROM ({' UNION ALL '.join(parts)})"
            " QUALIFY row_number() OVER (PARTITION BY id ORDER BY rank DESC) = 1"
        )
    else:
        cols = ", ".join(f'"{c}" {t}' for c, t in columns.items())
        con.execute(f"CREATE TABLE in_{ftype} ({cols}, geometry GEOMETRY, source VARCHAR)")
    return []


def _assign_ids(con) -> int:
    """Add integer ids, rehashing the rare collisions. Returns the number rehashed."""
    con.execute(
        f"CREATE TABLE ids AS SELECT osm_type, key, {_hash_sql('key')} AS osm_id FROM nominatim_raw"
    )
    rehashed = 0
    for attempt in range(1, 20):
        clash = """SELECT key FROM ids QUALIFY row_number()
                   OVER (PARTITION BY osm_type, osm_id ORDER BY key) > 1"""
        n = con.execute(f"SELECT count(*) FROM ({clash})").fetchone()[0]
        if not n:
            return rehashed
        rehashed += n
        salted = _hash_sql(f"key || '#{attempt}'")
        con.execute(f"UPDATE ids SET osm_id = {salted} WHERE key IN ({clash})")
    raise RuntimeError("could not resolve id collisions")


def build(config_path: Path, out: Path) -> dict:
    """Validate sources and write place.csv plus the id map. Returns a summary."""
    config = tomllib.loads(config_path.read_text())
    sources = config.get("source", [])
    unknown = {s.get("type") for s in sources} - TYPES.keys()
    if unknown:
        raise SchemaError(f"unknown source type(s): {sorted(map(str, unknown))}")
    if any("name" not in s for s in sources) or not sources:
        raise SchemaError("need at least one [[source]], each with a name")

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs;")
    con.execute("SET s3_region = 'us-west-2'")
    for statement in config.get("setup", []):  # e.g. attach a Postgres database
        con.execute(statement)

    errors = []
    for ftype in TYPES:
        errors += _load_type(
            con, ftype, [s for s in sources if s["type"] == ftype], config_path.parent
        )
    if errors:
        raise SchemaError("input does not match the Overture schema:\n  - " + "\n  - ".join(errors))

    levels = {"*": DEFAULT_LEVELS, **config.get("admin_levels", {})}
    con.execute("CREATE TABLE admin_level (country VARCHAR, subtype VARCHAR, level INT)")
    con.executemany(
        "INSERT INTO admin_level VALUES (?, ?, ?)",
        [(c.lower(), s, lvl) for c, m in levels.items() for s, lvl in m.items()],
    )
    con.execute(
        f"SET VARIABLE min_confidence = {float(config.get('places', {}).get('min_confidence', 0))}"
    )
    con.execute(_sql("profile.sql"))
    con.execute(_sql("nominatim.sql"))
    rehashed = _assign_ids(con)

    out.mkdir(parents=True, exist_ok=True)
    con.execute(
        f"""COPY (
            SELECT osm_type, osm_id, class, type, to_json(name) AS name, admin_level,
                   to_json(address) AS address,
                   to_json(map_concat(
                       clean(coalesce(extra, MAP {{}}::MAP(VARCHAR, VARCHAR))),
                       MAP {{'overture:id': id, 'overture:type': feature_type,
                             'overture:source': source}})) AS extratags,
                   ST_AsHEXWKB(geometry) AS geometry
            FROM nominatim_raw JOIN ids USING (osm_type, key)
        ) TO {_quote(str(out / "place.csv"))} (HEADER)"""
    )
    con.execute(
        f"""COPY (SELECT feature_type, id, source, osm_type || osm_id AS nominatim_id
                  FROM nominatim_raw JOIN ids USING (osm_type, key))
            TO {_quote(str(out / "id_map.parquet"))}"""
    )
    rows = con.execute(
        "SELECT source, feature_type, count(*) FROM nominatim_raw GROUP BY ALL ORDER BY ALL"
    ).fetchall()
    return {"rows": rows, "rehashed": rehashed}
