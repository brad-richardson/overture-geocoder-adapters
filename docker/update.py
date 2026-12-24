"""Apply a diff from `overture-geocoder-adapters diff` to a Nominatim database that is in use.

This is what Nominatim does with OpenStreetMap changes after osm2pgsql has written them:
removed rows are deleted from `place`, where a trigger queues them; new and changed rows are
inserted, and the insert trigger turns a row it already has into an update; then the queue is
flushed. `nominatim index`, run next, redoes only the records this marked.
"""

import sys
from pathlib import Path

from bootstrap import config, copy_into_place
from nominatim_db.db.connection import connect

changes = Path(sys.argv[1])
with connect(config().get_libpq_dsn()) as conn, conn.cursor() as cur:
    cur.execute("TRUNCATE place_to_be_deleted")
    cur.execute("CREATE TEMP TABLE gone (osm_type CHAR(1), osm_id BIGINT, class TEXT, type TEXT)")
    with cur.copy("COPY gone FROM STDIN (FORMAT csv, HEADER)") as out:
        out.write((changes / "delete.csv").read_bytes())
    cur.execute(
        """DELETE FROM place p USING gone g
           WHERE p.osm_type = g.osm_type AND p.osm_id = g.osm_id
             AND p.class = g.class AND p.type = g.type"""
    )
    cur.execute("SELECT count(*) FROM place_to_be_deleted")
    print(f"removing {cur.fetchone()[0]} rows from place")
    print(f"added or changed {copy_into_place(cur, str(changes / 'place.csv'))} rows in place")
    cur.execute("SELECT flush_deleted_places()")
    # flush_deleted_places only marks records for deletion. A point whose type changed is then there
    # twice, and an area that is indexed before the old one has gone may join that one and keep its
    # old rank. So delete them now, as the indexer would: a trigger marks what depended on them.
    cur.execute("DELETE FROM placex WHERE indexed_status = 100")
    conn.commit()
