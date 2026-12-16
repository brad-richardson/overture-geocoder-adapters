import csv
import json

import duckdb
import pytest

from overture_geocoder_adapters.changes import diff
from overture_geocoder_adapters.loader import build

PLACES = "SELECT * FROM (VALUES {}) v(id, names, geometry)"


def place(id, name, x=9.5):
    return f"('{id}', {{'primary': '{name}'}}, ST_Point({x}, 47.1))"


@pytest.fixture
def two_builds(tmp_path):
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial")

    def make(name, *places, target="nominatim"):
        con.execute(f"COPY ({PLACES.format(', '.join(places))}) TO '{tmp_path / name}.parquet'")
        cfg = tmp_path / f"{name}.toml"
        cfg.write_text(f'[[source]]\nname = "o"\ntype = "place"\npath = "{name}.parquet"\n')
        build(cfg, tmp_path / name, target)
        return tmp_path / name

    return make


def read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def test_diff_keeps_only_added_changed_and_removed_records(tmp_path, two_builds):
    old = two_builds("old", place("a", "Same"), place("b", "Old name"), place("c", "Gone"))
    new = two_builds("new", place("a", "Same"), place("b", "New name"), place("d", "Added"))
    summary = diff(old, new, tmp_path / "changes")
    assert (summary["added"], summary["changed"], summary["removed"]) == (1, 1, 1)
    assert summary["unchanged"] == 1
    upserts = {
        json.loads(r["extratags"])["overture:id"]: r for r in read(tmp_path / "changes/place.csv")
    }
    assert upserts.keys() == {"b", "d"}
    assert json.loads(upserts["b"]["name"]) == {"name": "New name"}
    (gone,) = read(tmp_path / "changes/delete.csv")
    (before,) = [r for r in read(old / "place.csv") if '"c"' in r["extratags"]]
    assert gone == {k: before[k] for k in ("osm_type", "osm_id", "class", "type")}


def test_diff_of_a_build_with_itself_is_empty(tmp_path, two_builds):
    old = two_builds("old", place("a", "Same"))
    summary = diff(old, old, tmp_path / "changes")
    assert (summary["added"], summary["changed"], summary["removed"]) == (0, 0, 0)
    assert summary["also changed"] == "nothing"
    assert read(tmp_path / "changes/place.csv") == []


def test_pelias_deletes_are_one_bulk_request(tmp_path, two_builds):
    old = two_builds("old", place("a", "Stays"), place("c", "Gone", 9.6), target="pelias")
    new = two_builds("new", place("a", "Stays"), target="pelias")
    summary = diff(old, new, tmp_path / "changes")
    assert summary["target"] == "pelias" and summary["removed"] == 1
    lines = (tmp_path / "changes/delete.ndjson").read_text().splitlines()
    assert [json.loads(x) for x in lines] == [{"delete": {"_index": "pelias", "_id": "o:venue:c"}}]


def test_diff_refuses_builds_of_different_targets(tmp_path, two_builds):
    old = two_builds("old", place("a", "A"))
    new = two_builds("new", place("a", "A"), target="pelias")
    with pytest.raises(ValueError, match="not a pelias build"):
        diff(old, new, tmp_path / "changes")
