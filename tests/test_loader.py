import csv
import json

import duckdb
import pytest

from overture_geocoder_adapters.loader import SchemaError, build, nominatim_id


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute("INSTALL spatial; LOAD spatial")
    return c


def write(con, path, query):
    con.execute(f"COPY ({query}) TO '{path}' (FORMAT parquet)")


def config(tmp_path, *sources):
    text = "".join(f'[[source]]\nname = "{n}"\ntype = "{t}"\npath = "{f}"\n' for n, t, f in sources)
    path = tmp_path / "config.toml"
    path.write_text(text)
    return path


def rows(out):
    with open(out / "place.csv", newline="") as f:
        return {json.loads(r["extratags"])["overture:id"]: r for r in csv.DictReader(f)}


PLACE = "SELECT '{id}' AS id, {{'primary': '{name}'}} AS names, ST_Point(9.5, 47.1) AS geometry"


def test_single_type_with_only_required_columns(tmp_path, con):
    write(con, tmp_path / "p.parquet", PLACE.format(id="shop/ä 1", name="Shop"))
    build(config(tmp_path, ("mine", "place", "p.parquet")), tmp_path / "out")
    row = rows(tmp_path / "out")["shop/ä 1"]
    assert json.loads(row["name"]) == {"name": "Shop"}
    assert int(row["osm_id"]) == nominatim_id("place", "shop/ä 1") < 2**53


def test_later_source_replaces_same_id(tmp_path, con):
    write(con, tmp_path / "a.parquet", PLACE.format(id="x", name="Old"))
    write(con, tmp_path / "b.parquet", PLACE.format(id="x", name="New"))
    cfg = config(tmp_path, ("base", "place", "a.parquet"), ("mine", "place", "b.parquet"))
    build(cfg, tmp_path / "out")
    (row,) = rows(tmp_path / "out").values()
    assert json.loads(row["name"])["name"] == "New"
    assert json.loads(row["extratags"])["overture:source"] == "mine"


@pytest.mark.parametrize(
    "query, message",
    [
        ("SELECT 'x' AS id, ST_Point(0, 0) AS geometry", "missing required column(s): names"),
        ("SELECT 'x' AS id, 'Shop' AS names, ST_Point(0, 0) AS geometry", "does not match"),
        (PLACE.format(id="x", name="A") + " FROM range(2)", "1 duplicate id(s)"),
        (PLACE.format(id="x", name="A")
         + " UNION ALL SELECT 'y', {'primary': 'B'}, NULL::GEOMETRY",
         "1 row(s) without an id or geometry"),
        ("SELECT 'x' AS id, {'primary': 'A'} AS names, ST_Point(1057000, 5960000) AS geometry",
         "1 row(s) not in longitude/latitude"),
    ],
)  # fmt: skip
def test_bad_input_fails_before_import(tmp_path, con, query, message):
    write(con, tmp_path / "p.parquet", query)
    with pytest.raises(SchemaError) as err:
        build(config(tmp_path, ("mine", "place", "p.parquet")), tmp_path / "out")
    assert message in str(err.value) and "mine/place" in str(err.value)
    assert not (tmp_path / "out").exists()


JSON_PLACE = "SELECT 'x' AS id, $j${}$j$ AS names, ST_Point(9.5, 47.1) AS geometry"


def test_nested_columns_stored_as_json(tmp_path, con):
    names = """{"primary": "Laden", "common": {"en": "The \\"Shop\\""},
                "rules": [{"value": "L", "variant": "short"}]}"""
    write(con, tmp_path / "p.parquet", JSON_PLACE.format(names))
    build(config(tmp_path, ("db", "place", "p.parquet")), tmp_path / "out")
    assert json.loads(rows(tmp_path / "out")["x"]["name"]) == {
        "name": "Laden", "name:en": 'The "Shop"', "short_name": "L"}  # fmt: skip


@pytest.mark.parametrize(
    "names, message",
    [
        ('{"primary": "A", "common": [["en", "B"]]}', "names.common should be a JSON object"),
        (
            '{"primary": "A", "rules": [{"value": "B"}, 1]}',
            "names.rules[*] should be a JSON object",
        ),
        ('["A"]', "names should be a JSON object"),
    ],
)
def test_json_of_the_wrong_shape_is_not_dropped(tmp_path, con, names, message):
    write(con, tmp_path / "p.parquet", JSON_PLACE.format(names))
    with pytest.raises(SchemaError) as err:
        build(config(tmp_path, ("db", "place", "p.parquet")), tmp_path / "out")
    assert message in str(err.value) and "at id x" in str(err.value)


def test_address_without_matching_road_keeps_its_street_name(tmp_path, con):
    write(con, tmp_path / "s.parquet", """SELECT 'r' AS id, 'residential' AS class,
        {'primary': 'Sankt Georg-Strasse'} AS names,
        ST_GeomFromText('LINESTRING(9.5 47.1, 9.501 47.1)') AS geometry""")  # fmt: skip
    write(
        con,
        tmp_path / "a.parquet",
        """SELECT * FROM (VALUES
        ('hit', '1', 'St. Georg-Strasse', ST_Point(9.5, 47.1)),
        ('miss', '2', 'Elsewhere', ST_Point(9.5, 47.1))) t(id, number, street, geometry)""",
    )
    build(config(tmp_path, ("m", "segment", "s.parquet"), ("m", "address", "a.parquet")),
          tmp_path / "out")  # fmt: skip
    out = rows(tmp_path / "out")
    assert json.loads(out["hit"]["address"])["street"] == "St. Georg-Strasse"
    assert json.loads(out["miss"]["address"])["place"] == "Elsewhere"


def test_pelias_hierarchy_comes_from_divisions(tmp_path, con):
    box = "ST_GeomFromText('POLYGON((9 47, 10 47, 10 48, 9 48, 9 47))')"
    write(con, tmp_path / "d.parquet", """SELECT * FROM (VALUES
        ('c', 'country', {'primary': 'Land'}, 'LI', ST_Point(9.5, 47.1)),
        ('r', 'region', {'primary': 'Region'}, 'LI', ST_Point(9.5, 47.1)),
        ('v', 'locality', {'primary': 'Dorf'}, 'LI', ST_Point(9.51, 47.1)))
        t(id, subtype, names, country, geometry)""")  # fmt: skip
    write(
        con,
        tmp_path / "da.parquet",
        f"""SELECT id || '-area' AS id, id AS division_id, subtype,
        names, {box} AS geometry FROM '{tmp_path / "d.parquet"}' WHERE subtype <> 'locality'""",
    )
    write(
        con,
        tmp_path / "a.parquet",
        """SELECT 'my-addr' AS id, '1' AS number, 'Weg' AS street,
        'Dorf' AS postal_city, 'LI' AS country, ST_Point(9.5, 47.1) AS geometry""",
    )
    cfg = config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet"),
                 ("m", "address", "a.parquet"))  # fmt: skip
    build(cfg, tmp_path / "out", "pelias")
    with open(tmp_path / "out" / "pelias.csv", newline="") as f:
        by_id = {json.loads(r["addendum_json_overture"])["id"]: r for r in csv.DictReader(f)}

    def parents(row):
        return {k: v[0]["name"] for k, v in json.loads(row["parent_json"] or "{}").items()}

    assert by_id["my-addr"]["id"] == "my-addr"
    # Dorf has no polygon; it is found through the address's own town name.
    assert parents(by_id["my-addr"]) == {"country": "Land", "region": "Region", "locality": "Dorf"}
    assert parents(by_id["r"]) == {"country": "Land"}
    assert parents(by_id["c"]) == {}
    extract = [json.loads(x) for x in (tmp_path / "out" / "wof.extract").read_text().splitlines()]
    assert {str(x["wof:id"]) for x in extract} == {by_id[k]["id"] for k in "crv"}
    ids = con.execute(f"SELECT pelias_id, id FROM '{tmp_path / 'out' / 'division_ids.parquet'}'")
    assert {v: str(k) for k, v in ids.fetchall()} == {k: by_id[k]["id"] for k in "crv"}


def test_pelias_learns_town_names_missing_from_divisions(tmp_path, con):
    box = "ST_GeomFromText('POLYGON((9 47, 10 47, 10 48, 9 48, 9 47))')"
    write(
        con,
        tmp_path / "d.parquet",
        """SELECT 'v' AS id, 'locality' AS subtype,
        {'primary': 'Gamprin'} AS names, 'LI' AS country, ST_Point(9.5, 47.1) AS geometry""",
    )
    write(
        con,
        tmp_path / "da.parquet",
        f"""SELECT 'va' AS id, 'v' AS division_id, 'locality' AS subtype,
        {{'primary': 'Gamprin'}} AS names, {box} AS geometry""",
    )
    # "Elsewhere" lies half outside the locality, so it is not a name for it.
    write(
        con,
        tmp_path / "a.parquet",
        """SELECT * FROM (VALUES
        ('a1', 'Gamprin-Bendern', ST_Point(9.5, 47.1)), ('a2', 'Elsewhere', ST_Point(9.5, 47.1)),
        ('a3', 'Elsewhere', ST_Point(11, 47.1))) t(id, postal_city, geometry),
        (SELECT '1' AS number, 'Weg' AS street, 'LI' AS country)""",
    )
    cfg = config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet"),
                 ("m", "address", "a.parquet"))  # fmt: skip
    build(cfg, tmp_path / "out", "pelias")
    (row,) = (tmp_path / "out" / "wof.extract").read_text().splitlines()
    assert sorted(json.loads(row)["name:und_x_variant"]) == ["Gamprin", "Gamprin-Bendern"]


def test_pelias_uses_the_hierarchy_a_division_declares(tmp_path, con):
    # The hamlet lies outside its village's polygon, and both are localities. Location
    # alone could not connect them; the declared hierarchy does.
    box = "ST_GeomFromText('POLYGON((9 47, 10 47, 10 48, 9 48, 9 47))')"
    write(
        con,
        tmp_path / "d.parquet",
        """SELECT id, 'locality' AS subtype, {'primary': id} AS names,
        'NL' AS country, ST_Point(x, 47.1) AS geometry,
        [list_transform(h, lambda i: {'division_id': i, 'subtype': 'locality', 'name': i})] AS hierarchies
        FROM (VALUES ('village', 9.5, ['village']), ('hamlet', 11, ['village', 'hamlet'])) t(id, x, h)""",
    )
    write(con, tmp_path / "da.parquet", f"""SELECT 'a' AS id, 'village' AS division_id,
        'locality' AS subtype, {{'primary': 'village'}} AS names, {box} AS geometry""")  # fmt: skip
    cfg = config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet"))
    build(cfg, tmp_path / "out", "pelias")
    with open(tmp_path / "out" / "pelias.csv", newline="") as f:
        parents = {r["name"]: json.loads(r["parent_json"] or "{}") for r in csv.DictReader(f)}
    assert [p["name"] for p in parents["hamlet"]["locality"]] == ["village"]
    assert parents["village"] == {}


def test_addresses_without_a_street_belong_to_their_town(tmp_path, con):
    write(
        con,
        tmp_path / "a.parquet",
        """SELECT id, number, street, [{'value': town}] AS address_levels, 'SK' AS country,
        ST_Point(17.3, 48.2) AS geometry FROM (VALUES
        ('village', '99', NULL, 'Vlky'), ('blank', '7', ' ', 'Vlky'), ('no-town', '1', NULL, NULL),
        ('double', '18717/171', 'Mierová', 'Bratislava')) t(id, number, street, town)""",
    )
    cfg = config(tmp_path, ("m", "address", "a.parquet"))
    build(cfg, tmp_path / "nom")
    found = {k: json.loads(v["address"]) for k, v in rows(tmp_path / "nom").items()}
    assert found.keys() == {"village", "blank", "double"}
    assert found["village"]["place"] == found["blank"]["place"] == "Vlky"
    assert "street" not in found["village"]
    assert found["double"]["housenumber"] == "18717/171"
    assert found["double"]["streetnumber"] == "171"
    build(cfg, tmp_path / "pel", "pelias")
    with open(tmp_path / "pel" / "pelias.csv", newline="") as f:
        names = {r["id"]: (r["name"], r["street"]) for r in csv.DictReader(f)}
    assert names["village"] == ("99 Vlky", "Vlky")


def test_pelias_finds_the_district_an_address_names(tmp_path, con):
    write(con, tmp_path / "d.parquet", """SELECT 'k' AS id, 'macrohood' AS subtype,
        {'primary': 'Kanaš'} AS names, 'SK' AS country, ST_Point(21.2, 49.0) AS geometry""")  # fmt: skip
    write(con, tmp_path / "a.parquet", """SELECT 'a' AS id, '11' AS number, 'Slávičia' AS street,
        'Kanaš' AS postal_city, 'SK' AS country, ST_Point(21.2, 49.0) AS geometry""")  # fmt: skip
    cfg = config(tmp_path, ("m", "division", "d.parquet"), ("m", "address", "a.parquet"))
    build(cfg, tmp_path / "out", "pelias")
    with open(tmp_path / "out" / "pelias.csv", newline="") as f:
        parents = {r["id"]: json.loads(r["parent_json"] or "{}") for r in csv.DictReader(f)}
    assert parents["a"]["neighbourhood"][0]["name"] == "Kanaš"


def test_pelias_derives_postcodes(tmp_path, con):
    # LI has postcodes in its addresses, so its places are ignored. GB has no addresses.
    write(con, tmp_path / "a.parquet", """SELECT id, '1' AS number, 'Weg' AS street, pc AS postcode,
        'LI' AS country, ST_Point(x, 47.1) AS geometry FROM (VALUES
        ('a', '9490', 9.50), ('b', '9490', 9.52), ('c', ' 9490 ', 11), ('d', NULL, 9.5)) t(id, pc, x)""")  # fmt: skip
    write(con, tmp_path / "p.parquet", """SELECT id, {'primary': id} AS names,
        [{'freeform': NULL, 'locality': NULL, 'postcode': pc, 'region': NULL, 'country': cc}] AS addresses,
        ST_Point(0, 52) AS geometry FROM (VALUES ('p', '9999', 'LI'), ('q', 'b74 4nx', 'GB'),
        ('r', 'B744NX', 'GB'), ('s', '<<not-applicable>>', 'GB')) t(id, pc, cc)""")  # fmt: skip
    cfg = config(tmp_path, ("m", "address", "a.parquet"), ("m", "place", "p.parquet"))
    build(cfg, tmp_path / "out", "pelias")
    with open(tmp_path / "out" / "pelias.csv", newline="") as f:
        found = {r["id"]: r for r in csv.DictReader(f) if r["layer"] == "postalcode"}
    assert found.keys() == {"li-9490", "gb-B744NX"}
    assert float(found["li-9490"]["lon"]) == 9.52
    assert json.loads(found["li-9490"]["parent_json"])["postalcode"][0]["name"] == "9490"
    uk = found["gb-B744NX"]
    assert {uk["name"], *json.loads(uk["name_json"])} >= {"B74 4NX", "B744NX"}


def test_pelias_uses_the_town_a_place_names(tmp_path, con):
    write(con, tmp_path / "d.parquet", """SELECT 'l' AS id, 'locality' AS subtype,
        {'primary': 'London'} AS names, 'GB' AS country, ST_Point(-0.13, 51.5) AS geometry""")  # fmt: skip
    write(con, tmp_path / "p.parquet", """SELECT 'p' AS id, {'primary': 'Palace'} AS names,
        [{'freeform': NULL, 'locality': 'LONDON', 'postcode': 'SW1A 1AA', 'region': NULL, 'country': 'GB'}]
        AS addresses, ST_Point(-0.14, 51.5) AS geometry""")  # fmt: skip
    build(config(tmp_path, ("m", "division", "d.parquet"), ("m", "place", "p.parquet")),
          tmp_path / "out", "pelias")  # fmt: skip
    with open(tmp_path / "out" / "pelias.csv", newline="") as f:
        towns = {
            r["id"]: json.loads(r["parent_json"] or "{}").get("locality") for r in csv.DictReader(f)
        }
    assert towns["p"][0]["name"] == towns["gb-SW1A1AA"][0]["name"] == "London"
