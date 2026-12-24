"""Turn Overture-schema sources into files Nominatim's loader can read."""

from __future__ import annotations

import contextlib
import json
import re
import sqlite3
import tempfile
import tomllib
from importlib.resources import files
from pathlib import Path

import duckdb

from .schema import TYPES

# Nominatim ids are integers that also travel through JSON, so stay within 2**53.
ID_BITS = 53
# A fill_only source is dropped wherever a regular source of the same type has a feature
# within about 100 m: in the same or a neighbouring cell of this size, in degrees.
FILL_CELL = 0.001

DEFAULT_LEVELS = {
    "country": 2, "dependency": 2, "macroregion": 3, "region": 4, "macrocounty": 5,
    "county": 6, "localadmin": 7, "locality": 8, "borough": 9, "macrohood": 9,
    "neighborhood": 10, "microhood": 11,
}  # fmt: skip

# Overture subtype -> Pelias layer. They share an ancestor in Who's On First.
DEFAULT_LAYERS = {
    "country": "country", "dependency": "dependency", "macroregion": "macroregion",
    "region": "region", "macrocounty": "macrocounty", "county": "county",
    "localadmin": "localadmin", "locality": "locality", "borough": "borough",
    "macrohood": "neighbourhood", "neighborhood": "neighbourhood", "microhood": "neighbourhood",
}  # fmt: skip
# Where a country's Overture subtypes mean something else. A config's own layers for the
# country are added to these.
# - France's 320 localadmin divisions are arrondissements, which hold dozens of communes,
#   not communes. As localadmin, Pelias takes "Cambrai" in "14 rue Neuve, Cambrai" to mean
#   the arrondissement too, and answers with the 14 rue Neuve of a village near Cambrai.
#   Pelias matches a named town against a record's locality, localadmin and macrocounty, and
#   against its county only when no town matched. As county they stay searchable on their
#   own, and records keep the département as their county.
COUNTRY_LAYERS = {"FR": {"localadmin": "county"}}
# Countries where a record inside two towns belongs to the smaller. German municipalities can
# belong to an association (Verbandsgemeinde, VGem) that Overture types as a town as well, but
# the municipality is the town. Elsewhere the larger is: in France the smaller one is a former
# commune, merged into the one around it.
SMALLEST_TOWN = ["DE"]


class SchemaError(ValueError):
    """A source cannot be read, or does not follow the parts of the Overture schema we rely on."""


def nominatim_id(feature_type: str, feature_id: str, con=None) -> int:
    """Integer id for a string id. Stable across rebuilds (barring a hash collision)."""
    con = con or duckdb.connect()
    return con.execute(
        f"SELECT {_hash_sql('?::VARCHAR')}", [f"{feature_type}/{feature_id}"]
    ).fetchone()[0]


def _hash_sql(expr: str) -> str:
    return f"(('0x' || left(md5({expr}), 16))::UBIGINT >> {64 - ID_BITS})::BIGINT"


def _sql(name: str) -> str:
    return files("overture_geocoder_adapters.sql").joinpath(name).read_text()


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _relation(src: dict, base: Path) -> str:
    if sum(k in src for k in ("path", "query", "osm")) != 1:
        raise SchemaError(
            f"source {src.get('name')!r}: give exactly one of 'path', 'query' or 'osm'"
        )
    if "query" in src:
        return f"({src['query']})"
    if "osm" in src:
        if src["type"] != "address":
            raise SchemaError(f"source {src['name']!r}: 'osm' can only give addresses so far")
        country = src.get("country")
        if country is not None and not re.fullmatch("[A-Za-z]{2}", country):
            raise SchemaError(f"source {src['name']!r}: country must be a two-letter code")
        sql = (
            _sql("osm_address.sql")
            .replace("{path}", _quote(_local(src["osm"], base)))
            .replace("{country}", _quote(country) if country else "NULL")
        )
        return f"({sql})"
    return f"read_parquet({_quote(_local(src['path'], base))})"


def _local(path: str, base: Path) -> str:
    if "://" not in path and not Path(path).is_absolute():
        path = str(base / path)
    return path


def _from_json(column: str, type_: str) -> str:
    """SQL that reads JSON text as a nested type, for databases that keep it as json(b).

    Missing keys are fine. json_transform would also turn values of the wrong shape into
    nulls, so check the shape first and fail instead.
    """
    col, checks = f'"{column}"', []

    def walk(t, path):
        if t.id == "list":
            checks.append((path, "ARRAY"))
            return [walk(dict(t.children)["child"], path + "[*]")]
        if t.id == "map":
            checks.append((path, "OBJECT"))
            return str(t)
        if t.id == "struct":
            checks.append((path, "OBJECT"))
            return {name: walk(child, f"{path}.{name}") for name, child in t.children}
        return str(t)

    structure = _quote(json.dumps(walk(duckdb.type(type_), "$")))

    def fail(message):
        return f'THEN error({_quote(f"{column}{message}, at id ")} || "id"::VARCHAR)'

    cases = [f"WHEN NOT json_valid({col}) {fail(' is not valid JSON')}"]
    for path, kind in checks:
        found = f"json_type({col}, {_quote(path)})"
        if "[*]" not in path:
            found = f"[{found}]"
        cases.append(
            f"WHEN len(list_filter({found}, lambda k: k NOT IN ('{kind}', 'NULL'))) > 0 "
            + fail(f"{path[1:]} should be a JSON {kind.lower()}")
        )
    return f"CASE {' '.join(cases)} ELSE json_transform({col}::JSON, {structure}) END"


def _column(name: str, type_: str, present: dict) -> str:
    if name not in present:
        return f'NULL::{type_} AS "{name}"'
    nested = duckdb.type(type_).id in ("struct", "list", "map")
    if nested and present[name] in ("VARCHAR", "JSON"):
        return f'{_from_json(name, type_)} AS "{name}"'
    return f'"{name}"::{type_} AS "{name}"'


def _load_type(con, ftype: str, sources: list[dict], base: Path) -> list[str]:
    """Create in_<ftype>. Later sources replace earlier ones that share an id."""
    spec = TYPES[ftype]
    columns = {"id": "VARCHAR", **spec["required"], **spec["optional"]}
    parts, errors = [], []
    for rank, src in enumerate(sources):
        label = f"{src['name']}/{ftype}"
        rel = _relation(src, base)
        try:
            described = con.execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()
        except duckdb.Error as exc:
            errors.append(f"{label}: cannot read the source: {exc}")
            continue
        present = {r[0]: r[1] for r in described}
        missing = [c for c in ("id", "geometry", *spec["required"]) if c not in present]
        if missing:
            errors.append(f"{label}: missing required column(s): {', '.join(missing)}")
            continue
        if not present["geometry"].startswith("GEOMETRY"):
            errors.append(f"{label}: geometry is {present['geometry']}, expected GEOMETRY")
            continue
        select = ", ".join(_column(c, t, present) for c, t in columns.items())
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
        nulls, dups, bad, outside = con.execute(
            f"""SELECT count(*) FILTER (id IS NULL OR geometry IS NULL),
                       count(id) - count(DISTINCT id),
                       count(*) FILTER (ST_GeometryType(geometry)::VARCHAR NOT IN ({kinds})),
                       count(*) FILTER (ST_XMin(geometry) < -181 OR ST_XMax(geometry) > 181
                                        OR ST_YMin(geometry) < -91 OR ST_YMax(geometry) > 91)
                FROM {tmp}"""
        ).fetchone()
        if nulls:
            errors.append(f"{label}: {nulls} row(s) without an id or geometry")
        if dups:
            errors.append(f"{label}: {dups} duplicate id(s)")
        if bad:
            errors.append(f"{label}: {bad} row(s) whose geometry is not {kinds}")
        if outside:
            errors.append(f"{label}: {outside} row(s) not in longitude/latitude (EPSG:4326)")
        parts.append(f"SELECT * FROM {tmp}")
    if errors:
        return errors
    _drop_covered(con, ftype, sources)
    if parts:
        con.execute(
            f"CREATE TABLE in_{ftype} AS SELECT * EXCLUDE (rank) FROM ({' UNION ALL '.join(parts)})"
            " QUALIFY row_number() OVER (PARTITION BY id ORDER BY rank DESC) = 1"
        )
    else:
        cols = ", ".join(f'"{c}" {t}' for c, t in columns.items())
        con.execute(f"CREATE TABLE in_{ftype} ({cols}, geometry GEOMETRY, source VARCHAR)")
    return []


def _drop_covered(con, ftype: str, sources: list[dict]) -> None:
    """Keep fill_only sources only where no regular source has a feature nearby."""
    fill = [r for r, s in enumerate(sources) if s.get("fill_only")]
    regular = [r for r, s in enumerate(sources) if not s.get("fill_only")]
    if not fill:
        return
    x = f"floor(ST_XMin(geometry) / {FILL_CELL})::BIGINT"
    y = f"floor(ST_YMin(geometry) / {FILL_CELL})::BIGINT"
    near = " UNION ".join(
        f"SELECT DISTINCT {x} + dx AS x, {y} + dy AS y FROM src_{ftype}_{r},"
        " range(-1, 2) a(dx), range(-1, 2) b(dy)"
        for r in regular
    )
    for r in fill:
        tmp = f"src_{ftype}_{r}"
        before = con.execute(f"SELECT count(*) FROM {tmp}").fetchone()[0]
        if near:
            con.execute(f"DELETE FROM {tmp} WHERE ({x}, {y}) IN (SELECT x, y FROM ({near}))")
        after = con.execute(f"SELECT count(*) FROM {tmp}").fetchone()[0]
        con.execute(
            "INSERT INTO fill_report VALUES (?, ?, ?, ?)",
            [sources[r]["name"], ftype, after, before - after],
        )


def _has_osm(con, sources: list[dict], base: Path) -> bool:
    """Whether any source holds OpenStreetMap data, by Overture's own `sources` column.

    Stops at the first record found. A source without that column cannot be checked.
    """
    if any("osm" in src for src in sources):
        return True
    for src in sources:
        rel = _relation(src, base)
        if any(r[0] == "sources" for r in con.execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()):
            # As text, because databases may keep the column as json(b).
            found = f"SELECT 1 FROM {rel} WHERE sources::VARCHAR LIKE '%OpenStreetMap%' LIMIT 1"
            if con.execute(found).fetchone():
                return True
    return False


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


def build(config_path: Path, out: Path, target: str = "nominatim", memory: str = "12GB") -> dict:
    """Validate sources and write load files for `target`. Returns a summary."""
    config = tomllib.loads(config_path.read_text())
    sources = config.get("source", [])
    unknown = {s.get("type") for s in sources} - TYPES.keys()
    if unknown:
        raise SchemaError(f"unknown source type(s): {sorted(map(str, unknown))}")
    if any("name" not in s for s in sources) or not sources:
        raise SchemaError("need at least one [[source]], each with a name")

    # Temporary files can be several times the size of the input, so keep them on the output's disk.
    out.absolute().parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".work-", dir=out.absolute().parent) as work:
        con = duckdb.connect(f"{work}/work.duckdb")
        try:
            # Large inputs spill to disk instead of growing without limit.
            con.execute(f"SET memory_limit = {_quote(memory)}")
            con.execute("SET preserve_insertion_order = false")
            return _run(con, config, config_path, out, target)
        finally:
            con.close()


def _run(con, config: dict, config_path: Path, out: Path, target: str) -> dict:
    sources = config["source"]
    con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs;")
    con.execute("SET s3_region = 'us-west-2'")
    con.execute(
        "CREATE TABLE fill_report (source VARCHAR, feature_type VARCHAR, kept BIGINT, dropped BIGINT)"
    )
    for statement in config.get("setup", []):  # e.g. attach a Postgres database
        try:
            con.execute(statement)
        except duckdb.Error as exc:
            raise SchemaError(f"setup statement failed: {exc}") from None

    errors = []
    for ftype in TYPES:
        errors += _load_type(
            con, ftype, [s for s in sources if s["type"] == ftype], config_path.parent
        )
    if errors:
        raise SchemaError("input does not match the Overture schema:\n  - " + "\n  - ".join(errors))

    con.execute(
        f"SET VARIABLE min_confidence = {float(config.get('places', {}).get('min_confidence', 0))}"
    )
    con.execute(_sql("profile.sql"))
    con.execute(_sql("features.sql"))
    out.mkdir(parents=True, exist_ok=True)
    summary = TARGETS[target](con, config, out, config_path.parent)
    for name, ftype, kept, dropped in con.execute("SELECT * FROM fill_report").fetchall():
        summary[f"{name}/{ftype} kept where no other source has any"] = kept
        summary[f"{name}/{ftype} dropped as covered"] = dropped
    if _has_osm(con, sources, config_path.parent):
        summary["license"] = (
            "includes OpenStreetMap data, which is under the ODbL. Credit © OpenStreetMap contributors"
            " and your other sources, such as Overture. Before sharing the database, see"
            " docs/licenses.md"
        )
    return summary


def _per_country(con, table: str, column: str, default: dict, overrides: dict) -> None:
    con.execute(f"CREATE TABLE {table} (country VARCHAR, subtype VARCHAR, {column} VARCHAR)")
    con.executemany(
        f"INSERT INTO {table} VALUES (?, ?, ?)",
        [
            (c.lower(), s, str(v))
            for c, m in {"*": default, **overrides}.items()
            for s, v in m.items()
        ],
    )


def _summary(con, table: str) -> list:
    return con.execute(
        f"SELECT source, feature_type, count(*) FROM {table} GROUP BY ALL ORDER BY ALL"
    ).fetchall()


def _load_phrases(con, config: dict, base: Path) -> None:
    """Built-in English words for categories, plus any phrase files in the config."""
    builtin = str(files("overture_geocoder_adapters").joinpath("phrases_en.csv"))
    con.execute(
        f"CREATE TABLE extra_phrase AS SELECT category, phrase, true AS english"
        f" FROM read_csv({_quote(builtin)}, header = true, all_varchar = true)"
    )
    for name in config.get("nominatim", {}).get("phrases", []):
        path = base / name
        try:
            con.execute(
                f"INSERT INTO extra_phrase SELECT category, lower(trim(phrase)), false"
                f" FROM read_csv({_quote(str(path))}, header = true, all_varchar = true)"
            )
        except duckdb.Error as exc:
            raise SchemaError(
                f"phrase file {name}: needs columns phrase and category: {exc}"
            ) from None


def _write_nominatim(con, config: dict, out: Path, base: Path) -> dict:
    _per_country(con, "admin_level", "level", DEFAULT_LEVELS, config.get("admin_levels", {}))
    _load_phrases(con, config, base)
    con.execute("ALTER TABLE admin_level ALTER level TYPE INT")
    con.execute(_sql("division_shape.sql"))
    con.execute(_sql("nominatim.sql"))
    rehashed = _assign_ids(con)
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
        # A river made of several Overture features is found by the id of any of them.
        f"""COPY (SELECT feature_type, unnest(coalesce(f.pieces, [r.id])) AS id, r.source,
                         osm_type || osm_id AS nominatim_id
                  FROM nominatim_raw r JOIN ids USING (osm_type, key)
                  LEFT JOIN geo_feature f USING (feature_type, id))
            TO {_quote(str(out / "id_map.parquet"))}"""
    )
    # `nominatim special-phrases` insists on the .csv extension.
    con.execute(f"COPY nominatim_phrase TO {_quote(str(out / 'phrases.csv'))} (HEADER)")
    phrases = con.execute("SELECT count(*) FROM nominatim_phrase").fetchone()[0]
    return {
        "rows": _summary(con, "nominatim_raw"),
        "id collisions resolved": rehashed,
        "category phrases": phrases,
    }


def _write_wof_sqlite(con, path: Path) -> None:
    """The parts of a Who's On First database that Pelias's point-in-polygon service reads."""
    path.parent.mkdir(exist_ok=True)
    path.unlink(missing_ok=True)
    with contextlib.closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE geojson (id INTEGER PRIMARY KEY, body TEXT, is_alt INTEGER)")
        db.execute(
            "CREATE TABLE spr (id INTEGER PRIMARY KEY, placetype TEXT, name TEXT, latitude REAL,"
            " longitude REAL, is_deprecated INTEGER, is_superseded INTEGER)"
        )
        rows = con.execute("SELECT id, layer, name, lat, lon, body FROM wof_area")
        while batch := rows.fetchmany(500):
            db.executemany("INSERT INTO geojson VALUES (?, ?, 0)", [(r[0], r[5]) for r in batch])
            db.executemany("INSERT INTO spr VALUES (?, ?, ?, ?, ?, 0, 0)", [r[:5] for r in batch])


# The ISO 639-3 codes Pelias names languages by.
ISO_639_3 = {"en": "eng", "de": "deu", "fr": "fra", "it": "ita", "es": "spa", "pt": "por",
             "nl": "nld", "pl": "pol", "cs": "ces", "da": "dan", "sv": "swe", "nb": "nob",
             "fi": "fin", "ru": "rus", "uk": "ukr", "ja": "jpn", "zh": "zho", "ko": "kor",
             "ar": "ara", "tr": "tur", "el": "ell", "hu": "hun", "ro": "ron"}  # fmt: skip


def _write_pelias(con, config: dict, out: Path, base: Path) -> dict:
    options = config.get("pelias", {})
    layers = {c.upper(): dict(m) for c, m in COUNTRY_LAYERS.items()}
    for country, mapping in options.get("layers", {}).items():
        layers.setdefault(country.upper(), {}).update(mapping)
    _per_country(con, "pelias_layer", "layer", DEFAULT_LAYERS, layers)
    con.execute("CREATE TABLE smallest_town (country VARCHAR)")
    for country in options.get("smallest_town", SMALLEST_TOWN):
        con.execute("INSERT INTO smallest_town VALUES (lower(?))", [country])
    con.execute(f"CREATE MACRO int_id(key) AS {_hash_sql('key')}")
    languages = [x.lower() for x in options.get("languages", ["en", "de", "fr", "it"])]
    if bad := [x for x in languages if not re.fullmatch("[a-z]{2}", x)]:
        raise SchemaError(f"pelias.languages must be two-letter codes: {bad}")
    # Pelias labels a result in the language asked for from these Who's On First names.
    # A null value drops out when merged into the record.
    preferred = ", ".join(
        [f"'name:{ISO_639_3[x]}_x_preferred': CASE WHEN n['name:{x}'] IS NOT NULL THEN [n['name:{x}']] END"
         for x in languages if x in ISO_639_3] or ["'_': NULL"]
    )  # fmt: skip
    con.execute(f"CREATE MACRO preferred_names(n) AS to_json({{{preferred}}})")
    con.execute(_sql("division_shape.sql"))
    con.execute(_sql("hierarchy.sql"))
    con.execute(_sql("pelias.sql"))
    names = ", ".join(f"names['name:{x}'] AS name_{x}" for x in languages)
    con.execute(
        f"""COPY (
            SELECT source, layer,
                   CASE feature_type WHEN 'division' THEN int_id('division/' || id)::VARCHAR
                        ELSE concat_ws('#', id, part) END AS id,
                   names['name'] AS name,
                   to_json(list_filter(aliases(names), lambda x: x <> names['name'])) AS name_json, {names},
                   ST_Y(point) AS lat, ST_X(point) AS lon, housenumber, street, postcode,
                   to_json(categories) AS category_json, popularity,
                   -- Pelias finds a postcode by looking for it among the record's own parents.
                   CASE feature_type WHEN 'postcode' THEN json_merge_patch(coalesce(p.json, '{{}}'), to_json(
                       {{'postalcode': [{{'id': pelias_rows.id, 'name': postcode, 'source': source}}]}}))
                   ELSE coalesce(st.parent_json, p.json) END AS parent_json,
                   to_json({{'id': pelias_rows.id, 'type': feature_type}}) AS addendum_json_overture
            FROM pelias_rows
            LEFT JOIN record_key k USING (feature_type, id)
            LEFT JOIN (SELECT divisions, town_id, to_json(parents) AS json FROM parents) p
                   ON p.divisions IS NOT DISTINCT FROM k.divisions
                  AND p.town_id IS NOT DISTINCT FROM k.town_id
            LEFT JOIN (SELECT id AS station_id, parent_json FROM station) st ON station_id = pelias_rows.id
        ) TO {_quote(str(out / "pelias.csv"))} (HEADER)"""
    )
    con.execute(
        f"""COPY (SELECT properties FROM wof_division) TO {_quote(str(out / "wof.extract"))}
            (FORMAT csv, HEADER false, QUOTE '', ESCAPE '', DELIMITER '\x01')"""
    )
    _write_wof_sqlite(con, out / "sqlite" / "whosonfirst-data-overture.db")
    # Placeholder cannot return our ids, so callers need this to recover them.
    con.execute(
        f"""COPY (SELECT int_id('division/' || id) AS pelias_id, source, id FROM geo_division)
            TO {_quote(str(out / "division_ids.parquet"))}"""
    )
    clashes = con.execute(
        "SELECT count(*) - count(DISTINCT int_id('division/' || id)) FROM geo_division"
    ).fetchone()[0]
    if clashes:
        raise RuntimeError(f"{clashes} division id collision(s)")
    # The API rejects sources and layers that are not declared in pelias.json.
    targets = con.execute(
        "SELECT source, list(DISTINCT layer ORDER BY layer) FROM pelias_rows GROUP BY 1 ORDER BY 1"
    ).fetchall()
    settings = json.loads(files("overture_geocoder_adapters").joinpath("pelias.json").read_text())
    settings["api"]["targets"] = {"layers_by_source": dict(targets)}
    (out / "pelias.json").write_text(json.dumps(settings, indent=2) + "\n")
    orphans = con.execute(
        "SELECT count(*) FROM pelias_rows ANTI JOIN record_key USING (feature_type, id)"
    ).fetchone()[0]
    return {"rows": _summary(con, "pelias_rows"), "records with no parent": orphans}


TARGETS = {"nominatim": _write_nominatim, "pelias": _write_pelias}
