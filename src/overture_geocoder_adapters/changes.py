"""Compare two builds and keep only what changed, to update a geocoder that is already running.

The comparison is between finished load files, not between source releases: it covers sources
without a changelog of their own, and records that change because something else did, such as
an address whose town was renamed. Records are matched by their key in the geocoder, which
comes from the source's own id, so this stays small only while sources keep their ids stable.
"""

from __future__ import annotations

import filecmp
import shutil
import tempfile
from pathlib import Path

import duckdb

# Each target's load file, the columns that identify a record in the geocoder, and other
# files that are copied when they differ: Nominatim's category phrases, and the divisions
# that Pelias's Placeholder is built from.
TARGETS = {
    "nominatim": ("place.csv", ["osm_type", "osm_id", "class", "type"], ["phrases.csv"]),
    "pelias": ("pelias.csv", ["source", "layer", "id"], ["wof.extract"]),
}

# The longest record we read, in bytes: the outline of a large country. DuckDB otherwise takes 16
# times this for each buffer, and has several per thread: Germany ran out of memory at 12 GB.
LINE = 100_000_000


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def diff(old: Path, new: Path, out: Path, memory: str = "12GB") -> dict:
    """Write the records of `new` that are not in `old`, and the keys that `new` no longer has."""
    found = [t for t, (name, _, _) in TARGETS.items() if (new / name).exists()]
    if len(found) != 1:
        raise ValueError(f"{new} should hold the load files of one target: found {found or 'none'}")
    target = found[0]
    name, key, whole = TARGETS[target]
    if not (old / name).exists():
        raise ValueError(f"{old} has no {name}: it is not a {target} build")
    out.mkdir(parents=True, exist_ok=True)
    for stale in (name, "delete.csv", "delete.ndjson", *whole):  # from an earlier diff
        (out / stale).unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        con = duckdb.connect(f"{scratch}/diff.duckdb")
        con.execute(f"SET memory_limit = '{memory}'; SET preserve_insertion_order = false")
        for alias, folder in (("old", old), ("new", new)):
            con.execute(
                f"""CREATE TABLE {alias} AS FROM read_csv({_quote(str(folder / name))},
                    header = true, all_varchar = true, max_line_size = {LINE}, buffer_size = {LINE})"""
            )
        keys = ", ".join(key)
        # A record whose key is new is added, otherwise changed: both are written in full.
        con.execute("CREATE TABLE upsert AS FROM new EXCEPT FROM old")
        con.execute(f"COPY upsert TO {_quote(str(out / name))} (HEADER)")
        con.execute(f"CREATE TABLE gone AS SELECT {keys} FROM old EXCEPT SELECT {keys} FROM new")
        if target == "pelias":
            # One Elasticsearch bulk request; Pelias's document id is source:layer:id.
            con.execute(
                f"""COPY (SELECT json_object('delete', json_object(
                              '_index', 'pelias', '_id', concat_ws(':', source, layer, id))) FROM gone)
                    TO {_quote(str(out / "delete.ndjson"))}
                    (FORMAT csv, HEADER false, QUOTE '', ESCAPE '', DELIMITER '\x01')"""
            )
        else:
            con.execute(f"COPY gone TO {_quote(str(out / 'delete.csv'))} (HEADER)")
        added, removed, unchanged = con.execute(
            f"""SELECT (SELECT count(*) FROM (SELECT {keys} FROM upsert EXCEPT SELECT {keys} FROM old)),
                       (SELECT count(*) FROM gone),
                       (SELECT count(*) FROM new) - (SELECT count(*) FROM upsert)"""
        ).fetchone()
        total = con.execute("SELECT count(*) FROM upsert").fetchone()[0]
        con.close()
    copied = []
    for extra in whole:
        if (new / extra).exists() and not (
            (old / extra).exists() and filecmp.cmp(old / extra, new / extra, shallow=False)
        ):
            shutil.copy(new / extra, out / extra)
            copied.append(extra)
    return {
        "target": target,
        "added": added,
        "changed": total - added,
        "removed": removed,
        "unchanged": unchanged,
        "also changed": ", ".join(copied) or "nothing",
    }
