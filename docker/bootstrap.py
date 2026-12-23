"""Prepare a stock Nominatim 5.3 database for data that does not come from osm2pgsql.

Nominatim can resume an import after its osm2pgsql step (`--continue load-data`),
but the table setup is tied to that step. This runs the same setup functions and
creates, empty, the input tables that osm2pgsql would have created.
Nominatim's own code is not changed, but these are internal functions.
"""

import os
import sys
from pathlib import Path

from nominatim_db.clicmd.setup import SetupAll
from nominatim_db.config import Configuration
from nominatim_db.data import country_info
from nominatim_db.db.connection import connect
from nominatim_db.version import NOMINATIM_VERSION

INPUT_TABLES = """
CREATE TABLE place (osm_type CHAR(1) NOT NULL, osm_id BIGINT NOT NULL,
    class TEXT NOT NULL, type TEXT NOT NULL, admin_level SMALLINT,
    name HSTORE, address HSTORE, extratags HSTORE, geometry GEOMETRY(Geometry, 4326) NOT NULL);
CREATE TABLE place_entrance (osm_id BIGINT NOT NULL, type TEXT NOT NULL, extratags HSTORE,
    geometry GEOMETRY(Geometry, 4326) NOT NULL);
CREATE TABLE place_postcode (osm_type CHAR(1) NOT NULL, osm_id BIGINT NOT NULL,
    postcode TEXT NOT NULL, country_code TEXT, centroid GEOMETRY(Point, 4326) NOT NULL,
    geometry GEOMETRY(Geometry, 4326));
CREATE TABLE place_interpolation (osm_id BIGINT NOT NULL, type TEXT NOT NULL, address HSTORE,
    nodes BIGINT[] NOT NULL, geometry GEOMETRY(LineString, 4326) NOT NULL);
CREATE TABLE place_associated_street (relation_id BIGINT NOT NULL, member_type TEXT NOT NULL,
    member_id BIGINT NOT NULL, member_role TEXT NOT NULL);
-- osm2pgsql bookkeeping that Nominatim's triggers query. Empty but for LABELS below.
CREATE TABLE planet_osm_ways (id BIGINT PRIMARY KEY, nodes BIGINT[] NOT NULL, tags JSONB);
CREATE TABLE planet_osm_rels (id BIGINT PRIMARY KEY, members JSONB NOT NULL, tags JSONB);
-- Without this, Nominatim expects the older layout of the two tables above and fails on the first
-- waterway that is an area, at the very end of the import.
CREATE TABLE osm2pgsql_properties (property TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO osm2pgsql_properties VALUES ('db_format', '2');
"""

LOAD = """
CREATE TEMP TABLE staging (osm_type TEXT, osm_id BIGINT, class TEXT, type TEXT, name JSONB,
    admin_level SMALLINT, address JSONB, extratags JSONB, geometry TEXT);
COPY staging FROM STDIN (FORMAT csv, HEADER);
"""

# An area and the point of the same record have the same id. Named as the area's label, as in OSM,
# that point is the one Nominatim joins to it. Otherwise it takes any point inside with the same
# wikidata id or a like name: one of several, by chance.
LABELS = """
CREATE TEMP TABLE labelled ON COMMIT DROP AS
    SELECT DISTINCT osm_id FROM staging WHERE class IN ('boundary', 'place') AND type <> 'house';
ANALYZE labelled;
DELETE FROM planet_osm_rels USING labelled WHERE id = osm_id;
INSERT INTO planet_osm_rels
    SELECT DISTINCT r.osm_id, jsonb_build_array(jsonb_build_object('type', 'N', 'ref', r.osm_id, 'role', 'label'))
    FROM labelled JOIN place r USING (osm_id) JOIN place n USING (osm_id)
    WHERE r.osm_type = 'R' AND r.class = 'boundary' AND n.osm_type = 'N' AND n.class = 'place';
"""

HSTORE = "(SELECT hstore(array_agg(key), array_agg(value)) FROM jsonb_each_text({}))"


def config() -> Configuration:
    if (NOMINATIM_VERSION.major, NOMINATIM_VERSION.minor) != (5, 3):
        sys.exit(f"written for Nominatim 5.3, found {NOMINATIM_VERSION}: check INPUT_TABLES")
    return Configuration(Path(os.environ["PROJECT_DIR"]))


def copy_into_place(cur, path: str) -> int:
    """Insert the rows of a place.csv into `place`. Returns how many the file had."""
    create, copy = LOAD.strip().rsplit("\n", 1)
    cur.execute(create)
    with cur.copy(copy) as out, open(path, "rb") as src:
        while chunk := src.read(1 << 20):
            out.write(chunk)
    cur.execute("SELECT count(*) FROM staging")
    count = cur.fetchone()[0]
    cur.execute(
        f"""INSERT INTO place
            SELECT osm_type, osm_id, class, type, admin_level, {HSTORE.format("name")},
                   {HSTORE.format("address")}, {HSTORE.format("extratags")},
                   ST_SetSRID(geometry::geometry, 4326)
            FROM staging"""
    )
    cur.execute(LABELS)
    cur.execute("DROP TABLE staging")
    return count


def main() -> None:
    cfg = config()
    dsn = cfg.get_libpq_dsn()
    country_info.setup_country_config(cfg)
    country_info.setup_country_tables(dsn, cfg.lib_dir.data)
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(INPUT_TABLES)
        print(f"loaded {copy_into_place(cur, sys.argv[1])} rows into place")
        conn.commit()
    SetupAll()._setup_tables(cfg, reverse_only=False)


if __name__ == "__main__":
    main()
