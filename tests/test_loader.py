import csv
import json
import sqlite3
from pathlib import Path

import duckdb
import pytest

from overture_geocoder_adapters.loader import SchemaError, build, nominatim_id

# addresses.osm.pbf is addresses.osm, converted with: osmium cat addresses.osm -o addresses.osm.pbf
DATA = Path(__file__).parent / "data"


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


def test_category_phrases_find_every_kind_below_them(tmp_path, con):
    write(con, tmp_path / "p.parquet", """SELECT * FROM (VALUES
        ('pizza', {'primary': 'Lio'}, 'restaurant',
         {'primary': 'pizza_restaurant', 'hierarchy': ['food_and_drink', 'restaurant', 'pizza_restaurant']}),
        ('coop', {'primary': 'Coop'}, 'food_and_beverage_store',
         {'primary': 'grocery_store', 'hierarchy': ['shopping', 'grocery_store']}),
        ('old', {'primary': 'Bank'}, 'bank', NULL)) t(id, names, basic_category, taxonomy),
        LATERAL (SELECT ST_Point(9.5, 47.1) AS geometry)""")  # fmt: skip
    (tmp_path / "nl.csv").write_text("phrase,category\nSupermarkt,grocery_store\n")
    cfg = config(tmp_path, ("m", "place", "p.parquet"))
    cfg.write_text('[nominatim]\nphrases = ["nl.csv"]\n' + cfg.read_text())
    build(cfg, tmp_path / "out")
    out = rows(tmp_path / "out")
    assert {k: v["type"] for k, v in out.items()} == {
        "pizza": "pizza_restaurant", "coop": "grocery_store", "old": "bank"}  # fmt: skip
    assert json.loads(out["pizza"]["extratags"])["overture:category"] == "restaurant"
    with open(tmp_path / "out" / "phrases.csv", newline="") as f:
        phrases = {(r["phrase"], r["type"], r["operator"], r["plural"]) for r in csv.DictReader(f)}
    for phrase in [
        ("restaurant", "pizza_restaurant", "-", "N"),
        ("restaurants in", "pizza_restaurant", "in", "Y"),
        ("pizza restaurant near", "pizza_restaurant", "near", "N"),
        ("bank", "bank", "-", "N"),
        ("supermarkets near", "grocery_store", "near", "Y"),  # built-in English word
        ("supermarkt", "grocery_store", "-", "N"),  # from the config, used as it is
    ]:
        assert phrase in phrases
    assert ("supermarkt in", "grocery_store", "in", "N") not in phrases
    assert not any(t == "grocery_store" and p.startswith("restaurant") for p, t, _, _ in phrases)


def test_pelias_filters_by_every_category_above_a_place(tmp_path, con):
    write(con, tmp_path / "p.parquet", """SELECT * FROM (VALUES
        ('pizza', 'restaurant',
         {'primary': 'pizza_restaurant', 'hierarchy': ['food_and_drink', 'restaurant', 'pizza_restaurant']}),
        ('bakery', 'casual_eatery',
         {'primary': 'bakery', 'hierarchy': ['food_and_drink', 'bakery']}),
        ('old', 'bank', NULL), ('none', NULL, NULL)) t(id, basic_category, taxonomy),
        LATERAL (SELECT {'primary': id} AS names, ST_Point(9.5, 47.1) AS geometry)""")  # fmt: skip
    build(config(tmp_path, ("m", "place", "p.parquet")), tmp_path / "out", "pelias")
    with open(tmp_path / "out" / "pelias.csv", newline="") as f:
        found = {r["id"]: r["category_json"] for r in csv.DictReader(f) if r["layer"] == "venue"}
    assert {k: json.loads(v) if v else None for k, v in found.items()} == {
        "pizza": ["food_and_drink", "restaurant", "pizza_restaurant"],
        "bakery": ["food_and_drink", "bakery", "casual_eatery"],
        "old": ["bank"],
        "none": [],
    }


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
    # Reverse geocoding to a town reads only divisions with an area, each part of its own hierarchy.
    db = sqlite3.connect(tmp_path / "out" / "sqlite" / "whosonfirst-data-overture.db")
    found = {r[0]: json.loads(r[1]) for r in db.execute(
        "SELECT placetype, body FROM geojson JOIN spr USING (id)")}  # fmt: skip
    assert found.keys() == {"country", "region"}
    region = found["region"]
    assert region["geometry"]["type"] == "Polygon"
    assert region["properties"]["wof:hierarchy"] == [
        {"country_id": int(by_id["c"]["id"]), "region_id": int(by_id["r"]["id"])}]  # fmt: skip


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


def test_pelias_names_divisions_in_the_languages_it_serves(tmp_path, con):
    # Pelias labels a result in the language asked for from these; without them a search in
    # English says "Deutschland".
    write(
        con,
        tmp_path / "d.parquet",
        """SELECT 'c' AS id, 'country' AS subtype, 'DE' AS country, ST_Point(10, 51) AS geometry,
        {'primary': 'Deutschland', 'common': MAP {'en': 'Germany', 'fr': 'Allemagne', 'es': 'Alemania'}}
        AS names""",
    )
    build(config(tmp_path, ("m", "division", "d.parquet")), tmp_path / "out", "pelias")
    (row,) = (tmp_path / "out" / "wof.extract").read_text().splitlines()
    preferred = {k: v for k, v in json.loads(row).items() if k.endswith("_x_preferred")}
    # Spanish is not one of the languages Pelias is built for here.
    assert preferred == {"name:eng_x_preferred": ["Germany"], "name:fra_x_preferred": ["Allemagne"]}


def test_pelias_does_not_give_a_village_the_translated_name_of_its_town(tmp_path, con):
    # Pelias renames a place to the translation of its parent of the same kind.
    path = pelias_rows(tmp_path, con, [
        ("de", "country", "Deutschland", "DE", None, None, 8, 50, 1.0),
        ("a", "locality", "Alsfeld", "DE", "town", None, 8, 50, 0.4),
        ("v", "locality", "Altenburg", "DE", "village", None, 8.1, 50.1, None),
    ], extra=""", CASE WHEN id = 'v' THEN [[{'division_id': 'de'}, {'division_id': 'a'}, {'division_id': 'v'}]]
        END AS hierarchies""")  # fmt: skip
    text = path.with_name("d.parquet")
    con.execute(f"CREATE TABLE d AS SELECT * REPLACE ({{'primary': names.primary, 'common': "
                f"MAP {{'en': 'English ' || names.primary}}}} AS names) FROM '{text}'")  # fmt: skip
    write(con, text, "FROM d")
    build(path, tmp_path / "out", "pelias")
    records = map(json.loads, (tmp_path / "out" / "wof.extract").read_text().splitlines())
    english = {r["wof:name"]: r.get("name:eng_x_preferred") for r in records}
    assert english == {
        "Deutschland": ["English Deutschland"], "Alsfeld": None, "Altenburg": ["English Altenburg"],
    }  # fmt: skip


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


def test_pieces_of_a_river_become_one_feature(tmp_path, con):
    # Three touching pieces, one of them a stream; the same name far away; a riverbank polygon;
    # and a class we do not load.
    write(con, tmp_path / "w.parquet", """SELECT id, class, {'primary': name} AS names,
        ST_GeomFromText(g) AS geometry FROM (VALUES
        ('a', 'stream', 'Bach', 'LINESTRING(9.50 47.1, 9.51 47.1)'),
        ('b', 'river', 'Bach', 'LINESTRING(9.51 47.1, 9.54 47.1)'),
        ('c', 'river', 'Bach', 'LINESTRING(9.55 47.1, 9.56 47.1)'),
        ('bank', 'river', 'Bach', 'POLYGON((9.5 47.1, 9.6 47.1, 9.6 47.11, 9.5 47.1))'),
        ('far', 'river', 'Bach', 'LINESTRING(9.9 47.1, 9.91 47.1)'),
        ('pool', 'swimming_pool', 'Bad', 'POINT(9.5 47.1)'),
        ('unnamed', 'river', NULL, 'LINESTRING(9.5 47.1, 9.51 47.1)')) t(id, class, name, g)""")  # fmt: skip
    cfg = config(tmp_path, ("m", "water", "w.parquet"))
    build(cfg, tmp_path / "nom")
    found = rows(tmp_path / "nom")
    assert found.keys() == {"b", "far"}
    assert (found["b"]["osm_type"], found["b"]["class"], found["b"]["type"]) == (
        "W", "waterway", "river")  # fmt: skip
    ids = dict(
        con.execute(f"SELECT id, nominatim_id FROM '{tmp_path}/nom/id_map.parquet'").fetchall()
    )
    assert ids["a"] == ids["b"] == ids["c"] == ids["bank"] != ids["far"]
    build(cfg, tmp_path / "pel", "pelias")
    with open(tmp_path / "pel" / "pelias.csv", newline="") as f:
        found = {r["id"]: json.loads(r["category_json"]) for r in csv.DictReader(f)}
    assert found == {"b": ["waterway", "river"], "far": ["waterway", "river"]}


def test_named_features_use_tags_nominatim_knows(tmp_path, con):
    kinds = {
        "land": [("peak", "natural", "peak"), ("island", "place", "island")],
        "land_use": [("park", "leisure", "park"), ("wilderness_area", "boundary", "protected_area")],
        "infrastructure": [("railway_station", "railway", "station"),
                           ("regional_airport", "aeroway", "aerodrome"),
                           ("bell_tower", "man_made", "tower"), ("viaduct", "man_made", "bridge")],
    }  # fmt: skip
    for ftype, classes in kinds.items():
        values = ", ".join(f"('{c}')" for c, _, _ in classes)
        write(con, tmp_path / f"{ftype}.parquet", f"""SELECT c AS id, c AS class,
            {{'primary': c}} AS names, ST_Point(9.5, 47.1) AS geometry FROM (VALUES {values}) t(c)""")  # fmt: skip
    build(config(tmp_path, *[("m", t, f"{t}.parquet") for t in kinds]), tmp_path / "out")
    found = {k: (v["class"], v["type"]) for k, v in rows(tmp_path / "out").items()}
    assert found == {c: (tag, value) for k in kinds.values() for c, tag, value in k}


def test_buildings_and_bridges_are_left_out_where_something_else_has_the_name(tmp_path, con):
    write(con, tmp_path / "b.parquet", """SELECT * FROM (VALUES
        ('town-hall', 'Rathaus', 'civic', 9.5), ('shop-building', 'Coop', NULL, 9.5),
        ('far-shop', 'Coop', NULL, 9.6)) t(id, n, class, x),
        LATERAL (SELECT {'primary': n} AS names, ST_Buffer(ST_Point(x, 47.1), 0.0001, 1) AS geometry)""")  # fmt: skip
    write(con, tmp_path / "p.parquet", PLACE.format(id="coop", name="Coop"))
    write(con, tmp_path / "i.parquet", """SELECT * FROM (VALUES
        ('own-name', 'Alte Rheinbrücke'), ('road-name', 'St. Georg-Strasse')) t(id, n),
        LATERAL (SELECT 'bridge' AS class, {'primary': n} AS names, ST_Point(9.5, 47.1) AS geometry)""")  # fmt: skip
    write(con, tmp_path / "s.parquet", """SELECT 'road' AS id, 'residential' AS class,
        {'primary': 'Sankt Georg-Strasse'} AS names,
        ST_GeomFromText('LINESTRING(9.5 47.1, 9.501 47.1)') AS geometry""")  # fmt: skip
    cfg = config(tmp_path, ("m", "building", "b.parquet"), ("m", "place", "p.parquet"),
                 ("m", "infrastructure", "i.parquet"), ("m", "segment", "s.parquet"))  # fmt: skip
    build(cfg, tmp_path / "out")
    found = {k: (v["class"], v["type"]) for k, v in rows(tmp_path / "out").items()}
    assert found["town-hall"] == ("building", "civic")
    assert found["far-shop"] == ("building", "yes")
    assert found["own-name"] == ("man_made", "bridge")
    assert "shop-building" not in found and "road-name" not in found


def test_roads_are_found_by_number(tmp_path, con):
    route = "{{'network': '{}', 'ref': '{}', 'between': NULL::DOUBLE[]}}"
    write(con, tmp_path / "s.parquet", f"""SELECT id, 'motorway' AS class, {{'primary': name}} AS names,
        [r] AS routes, ST_GeomFromText('LINESTRING(9.5 47.1, 9.51 47.1)') AS geometry FROM (VALUES
        ('de', NULL, {route.format("BAB", "A 40")}), ('us', 'Main St', {route.format("US:I", "80")}),
        ('county', 'Elm St', {route.format("US:IL:Cook", "34")}),
        ('bare', 'Weg', {route.format("CH:national", "16")})) t(id, name, r)""")  # fmt: skip
    cfg = config(tmp_path, ("m", "segment", "s.parquet"))
    build(cfg, tmp_path / "nom")
    names = {k: json.loads(v["name"]) for k, v in rows(tmp_path / "nom").items()}
    assert names == {
        "de": {"ref": "A 40;A40"},
        "us": {"name": "Main St", "ref": "I 80;I80"},
        "county": {"name": "Elm St"},
        "bare": {"name": "Weg"},
    }
    build(cfg, tmp_path / "pel", "pelias")
    with open(tmp_path / "pel" / "pelias.csv", newline="") as f:
        found = {r["id"]: r for r in csv.DictReader(f)}
    assert found.keys() == {"de#A40", "us", "us#I80", "county", "bare"}
    assert (found["de#A40"]["name"], found["de#A40"]["name_json"]) == ("A 40", '["A40"]')
    assert json.loads(found["us#I80"]["addendum_json_overture"])["id"] == "us"


def test_osm_addresses_fill_cells_other_sources_leave_empty(tmp_path, con):
    write(con, tmp_path / "a.parquet", """SELECT 'ov' AS id, '6' AS number, 'Covered Lane' AS street,
        ST_Point(-1.999, 51.001) AS geometry""")  # fmt: skip
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        '[[source]]\nname = "overture"\ntype = "address"\npath = "a.parquet"\n'
        f'[[source]]\nname = "openstreetmap"\ntype = "address"\nosm = "{DATA / "addresses.osm.pbf"}"\n'
        'fill_only = true\ncountry = "GB"\n'
    )
    summary = build(cfg, tmp_path / "out")
    found = {k: json.loads(v["address"]) for k, v in rows(tmp_path / "out").items()}
    assert found.keys() == {"ov", "n1", "n2#1", "n2#2", "n2#3", "n3", "w20", "r30"}
    assert found["n1"] == {"housenumber": "21", "place": "Ringwood Avenue", "postcode": "DT1 1AA",
                           "city": "Dorchester", "country": "gb"}  # fmt: skip
    assert [found[f"n2#{i}"]["housenumber"] for i in (1, 2, 3)] == ["88", "90", "92"]
    assert found["n3"]["place"] == "Little Puddle"
    assert found["w20"]["place"] == 'Quay "Road"'
    assert found["r30"]["place"] == "Castle Street"
    assert summary["openstreetmap/address dropped as covered"] == 1
    assert "ODbL" in summary["license"]


@pytest.mark.parametrize(
    "extra, noted",
    [
        ("[{'dataset': 'meta'}, {'dataset': 'OpenStreetMap'}] AS sources", True),
        ("""'[{"dataset": "OpenStreetMap"}]' AS sources""", True),  # json from a database
        ("[{'dataset': 'meta'}] AS sources", False),
        ("NULL AS sources", False),
        ("'mine' AS remark", False),
    ],
)
def test_license_note_when_the_data_names_openstreetmap(tmp_path, con, extra, noted):
    write(con, tmp_path / "own.parquet", PLACE.format(id="a", name="Own"))
    write(con, tmp_path / "p.parquet", f"SELECT *, {extra} FROM ({PLACE.format(id='b', name='B')})")
    cfg = config(tmp_path, ("mine", "place", "own.parquet"), ("other", "place", "p.parquet"))
    summary = build(cfg, tmp_path / "out")
    assert ("OpenStreetMap contributors" in summary.get("license", "")) == noted


def test_osm_building_points_do_not_depend_on_the_order_of_rows(tmp_path, con):
    """Points are averaged as whole numbers of 1e-7 degrees: decimals add up differently each time."""
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        f'[[source]]\nname = "o"\ntype = "address"\nosm = "{DATA / "addresses.osm.pbf"}"\n'
    )
    build(cfg, tmp_path / "out")
    found = rows(tmp_path / "out")
    nodes = {
        "w20": ([-2.2, -2.199, -2.199, -2.2, -2.2], [50.6, 50.6, 50.601, 50.601, 50.6]),
        "r30": ([-2.1, -2.098, -2.098, -2.1, -2.1], [50.5, 50.5, 50.502, 50.502, 50.5]),
    }
    for id, axes in nodes.items():
        exact = tuple(sum(round(v * 1e7) for v in axis) / len(axis) / 1e7 for axis in axes)
        point = "SELECT ST_X(g), ST_Y(g) FROM (SELECT ST_GeomFromHEXWKB(?) AS g)"
        assert con.execute(point, [found[id]["geometry"]]).fetchone() == exact


def test_osm_needs_an_address_source(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[[source]]\nname = "o"\ntype = "place"\nosm = "x.osm"\n')
    with pytest.raises(SchemaError, match="only give addresses"):
        build(cfg, tmp_path / "out")


def test_address_names_get_ordinary_capitals(tmp_path, con):
    write(
        con,
        tmp_path / "a.parquet",
        """SELECT id, '1' AS number, street, [{'value': town}] AS address_levels, country,
        ST_Point(9.5, 47.1) AS geometry FROM (VALUES
        ('it', 'VIA DELL''ORTO', 'ROMA', 'IT'), ('mx', 'CALLE 5 DE MAYO', 'PUEBLA', 'MX'),
        ('us', 'HANCOCK ELM Street', 'Dallas', 'US'), ('us-route', 'SW 18TH PL', 'Miami', 'US'),
        ('fr', 'route d''amanzé', 'Mâcon', 'FR'), ('roman', 'VIA XX SETTEMBRE', 'Roma', 'IT'),
        ('none', 'CALLE NINGUNO', 'PUEBLA', 'MX'), ('code', 'UYCALDS_SN_003', 'Canelones', 'UY'),
        ('clean', 'EMS T34C Lane', 'Warsaw', 'US')) t(id, street, town, country)""",
    )
    build(config(tmp_path, ("m", "address", "a.parquet")), tmp_path / "out")
    found = {k: json.loads(v["address"]) for k, v in rows(tmp_path / "out").items()}
    named = {k: a.get("street", a.get("place")) for k, a in found.items()}
    assert named == {
        "it": "Via dell'Orto", "mx": "Calle 5 de Mayo", "us": "Hancock Elm Street",
        "us-route": "SW 18th Pl", "fr": "Route d'Amanzé", "roman": "Via XX Settembre",
        "none": "Puebla", "code": "Canelones", "clean": "EMS T34C Lane",
    }  # fmt: skip
    assert found["it"]["city"] == "Roma"


def test_a_town_with_an_area_keeps_its_point(tmp_path, con):
    box = "ST_GeomFromText('POLYGON((9 47, 10 47, 10 48, 9 48, 9 47))')"
    write(con, tmp_path / "d.parquet", """SELECT * FROM (VALUES
        ('in', 'locality', 'town', {'primary': 'Stadt'}, 'Q1', ST_Point(9.2, 47.3)),
        ('out', 'locality', 'city', {'primary': 'Insel'}, NULL, ST_Point(11.0, 47.5)))
        t(id, subtype, class, names, wikidata, geometry)""")  # fmt: skip
    write(con, tmp_path / "da.parquet", f"""SELECT id || '-area' AS id, id AS division_id, subtype,
        names, {box} AS geometry FROM '{tmp_path / "d.parquet"}'""")  # fmt: skip
    build(config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet")),
          tmp_path / "out")  # fmt: skip
    with open(tmp_path / "out" / "place.csv", newline="") as f:
        found = sorted((json.loads(r["extratags"])["overture:id"], r["osm_type"], r["class"], r["type"],
                        json.loads(r["extratags"]).get("place")) for r in csv.DictReader(f))  # fmt: skip
    # Nominatim links the boundary to the node of the same kind of place inside it, as it does
    # for OSM. A point outside the area could not be linked, so it is left out.
    assert found == [
        ("in", "N", "place", "town", None),
        ("in", "R", "boundary", "administrative", "town"),
        ("out", "R", "boundary", "administrative", "city"),
    ]
    with open(tmp_path / "out" / "place.csv", newline="") as f:
        node = next(r for r in csv.DictReader(f) if r["osm_type"] == "N")
    assert con.execute(f"SELECT ST_AsText(ST_GeomFromHEXWKB('{node['geometry']}'))").fetchone()[0] == (
        "POINT (9.2 47.3)")  # fmt: skip


def test_nominatim_links_a_city_to_its_county_and_makes_districts_suburbs(tmp_path, con):
    # As in Germany: the city Köln is a point, its area the county Köln with the same wikidata
    # id, and the district Innenstadt is typed as a town with an area of its own.
    county = "ST_GeomFromText('POLYGON((6.8 50.8, 7.1 50.8, 7.1 51.1, 6.8 51.1, 6.8 50.8))')"
    district = (
        "ST_GeomFromText('POLYGON((6.93 50.92, 6.97 50.92, 6.97 50.96, 6.93 50.96, 6.93 50.92))')"
    )
    write(con, tmp_path / "d.parquet", """SELECT id, subtype, class, {'primary': name} AS names, wikidata,
        'DE' AS country, ST_Point(x, y) AS geometry FROM (VALUES
        ('k', 'locality', 'city', 'Köln', 'Q365', 6.95, 50.94),
        ('kc', 'county', NULL, 'Köln', 'Q365', 6.90, 50.90),
        ('i', 'locality', NULL, 'Innenstadt', 'Q446857', 6.95, 50.94))
        t(id, subtype, class, name, wikidata, x, y)""")  # fmt: skip
    write(con, tmp_path / "da.parquet", f"""SELECT id || '-area' AS id, id AS division_id, subtype, names,
        CASE id WHEN 'kc' THEN {county} ELSE {district} END AS geometry
        FROM '{tmp_path / "d.parquet"}' WHERE id <> 'k'""")  # fmt: skip
    build(config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet")),
          tmp_path / "out")  # fmt: skip
    with open(tmp_path / "out" / "place.csv", newline="") as f:
        found = sorted((json.loads(r["extratags"])["overture:id"], r["osm_type"], r["type"],
                        json.loads(r["extratags"]).get("place")) for r in csv.DictReader(f))  # fmt: skip
    # The county gets no node and names no kind of place, so Nominatim links it to the city's
    # node by wikidata, and the city is found at its centre. Innenstadt is a suburb, not the town.
    assert found == [
        ("i", "N", "suburb", None),
        ("i", "R", "administrative", "suburb"),
        ("k", "N", "city", None),
        ("kc", "R", "administrative", None),
    ]


def test_a_town_mostly_inside_a_city_is_part_of_it_wherever_its_point_is(tmp_path, con):
    # Bremen-Mitte includes a port 50 km away, and its point is there. Its neighbour Weyhe only
    # overlaps the city's edge, and Hafen, mostly outside, has its point in the city.
    def box(*corners):
        x0, y0, x1, y1 = corners
        return f"(({x0} {y0}, {x1} {y0}, {x1} {y1}, {x0} {y1}, {x0} {y0}))"

    write(con, tmp_path / "d.parquet", """SELECT id, 'locality' AS subtype, class, {'primary': name} AS names,
        'DE' AS country, ST_Point(x, y) AS geometry FROM (VALUES
        ('c', 'city', 'Bremen', 8.81, 53.08), ('m', NULL, 'Bremen-Mitte', 8.55, 53.57),
        ('w', NULL, 'Weyhe', 8.85, 52.97), ('h', NULL, 'Hafen', 8.71, 53.15))
        t(id, class, name, x, y)""")  # fmt: skip
    write(con, tmp_path / "da.parquet", f"""SELECT id || '-area' AS id, id AS division_id, 'locality' AS subtype,
        {{'primary': id}} AS names, ST_GeomFromText('MULTIPOLYGON(' || shape || ')') AS geometry FROM (VALUES
        ('c', '{box(8.7, 53.0, 8.9, 53.2)}'),
        ('m', '{box(8.78, 53.06, 8.84, 53.1)}, {box(8.54, 53.56, 8.56, 53.58)}'),
        ('w', '{box(8.8, 52.94, 8.9, 53.01)}'),
        ('h', '{box(8.6, 53.1, 8.72, 53.18)}')) t(id, shape)""")  # fmt: skip
    build(config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet")),
          tmp_path / "out")  # fmt: skip
    with open(tmp_path / "out" / "place.csv", newline="") as f:
        kinds = {json.loads(r["extratags"])["overture:id"]: r["type"]
                 for r in csv.DictReader(f) if r["osm_type"] == "N"}  # fmt: skip
    assert kinds == {"c": "city", "m": "suburb", "w": "village", "h": "suburb"}


def test_nominatim_gives_a_district_no_name_that_is_only_its_city(tmp_path, con):
    # Nominatim indexes "Augsburg (district)" as "Augsburg" too, as good a match as the city.
    square = "ST_GeomFromText('POLYGON((10 48, 11 48, 11 49, 10 49, 10 48))')"
    write(con, tmp_path / "d.parquet", """SELECT id, subtype, class,
        {'primary': name, 'common': MAP {'en': english}} AS names, wikidata, 'DE' AS country,
        ST_Point(10.5, 48.5) AS geometry FROM (VALUES
        ('land', 'county', NULL, 'Landkreis Augsburg', 'Augsburg (district)', 'Q10414'),
        ('town', 'locality', 'town', 'Verden (Aller)', 'Verden (Aller)', 'Q1'),
        ('halle', 'locality', 'city', 'Halle (Saale)', 'Halle (Saale)', 'Q2814'),
        ('halle-area', 'county', NULL, 'Halle', 'Halle (Saale)', 'Q2814'),
        ('city', 'locality', 'city', 'Augsburg', 'Augsburg', 'Q2749'),
        ('moor', 'county', NULL, 'Landkreis Ammerland', 'Ammerland (district)', 'Q5881'),
        ('hamlet', 'locality', 'village', 'Ammerland', 'Ammerland', 'Q3'),
        ('fuerth', 'locality', 'city', 'Fürth', 'Fürth', 'Q117336700'),
        ('fuerth-area', 'county', NULL, 'Fürth', 'Fürth', 'Q3075'))
        t(id, subtype, class, name, english, wikidata)""")  # fmt: skip
    write(con, tmp_path / "da.parquet", f"""SELECT id || '-area' AS id, id AS division_id, subtype, names,
        {square} AS geometry FROM '{tmp_path / "d.parquet"}' WHERE subtype = 'county'""")  # fmt: skip
    build(config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet")),
          tmp_path / "out")  # fmt: skip
    with open(tmp_path / "out" / "place.csv", newline="") as f:
        read = [
            (json.loads(r["extratags"]), r["osm_type"], json.loads(r["name"]))
            for r in csv.DictReader(f)
        ]
    found = {(extra["overture:id"], kind): name for extra, kind, name in read}
    # The district keeps the words, on its area and on its point. A town keeps its brackets,
    # and so does the county that is a city's own area.
    for kind in "NR":
        assert found["land", kind]["name"] == "Landkreis Augsburg"
        assert found["land", kind]["name:en"] == "Augsburg district"
    # Ammerland is no town's name but a village's, so the district keeps it.
    assert found["moor", "R"]["name:en"] == "Ammerland (district)"
    assert found["town", "N"]["name"] == found["town", "N"]["name:en"] == "Verden (Aller)"
    assert found["halle", "N"]["name:en"] == found["halle-area", "R"]["name:en"] == "Halle (Saale)"
    # Fürth and its area have different wikidata ids. The area gets no point of its own, and
    # names the city's kind of place and no id, so that Nominatim links the two by name.
    places = {(extra["overture:id"], kind): extra.get("place") for extra, kind, _ in read}
    assert places["fuerth-area", "R"] == "city" and ("fuerth-area", "N") not in places
    assert [e.get("wikidata") for e, kind, _ in read if e["overture:id"] == "fuerth-area"] == [None]
    assert places["halle-area", "R"] is None and places["land", "R"] == "county"


def test_nominatim_names_a_district_as_its_country_does_if_a_town_in_it_has_its_name(tmp_path, con):
    # Of two places named "Lens" Nominatim gives the larger, so the district hid the town.
    def square(x):
        return f"ST_MakeEnvelope({x}, 45, {x} + 1, 46)"

    districts = [
        # id, name, country, x, official name, English name
        ("lens", "Lens", "FR", 1, "Arrondissement de Lens", "Lens (district)"),
        ("agen", "Agen", "FR", 2, "Arrondissement d'Agen", None),
        (
            "dax",
            "Dax",
            "FR",
            3,
            "Arrondissement de Dax",
            "''DAX",
        ),  # "'DAX", which Nominatim reads as "Dax"
        ("nice", "Nice", "FR", 4, None, "Nice"),
        ("albi", "Albi", "FR", 5, None, "Albi and around"),
        ("rural", "Rural", "FR", 6, None, None),  # only a hamlet has its name
        ("a", "Aa", "DE", 7, "Landkreis Aa", None),
        ("b", "Bb", "DE", 8, "Landkreis Bb", None),
        ("c", "Cc", "DE", 9, "Landkreis Cc", None),
        ("d", "Dd", "DE", 10, "Kreisfreie Stadt Dd", None),  # the town's own area, as is Ee's
        ("e", "Ee", "DE", 11, "Kreisfreie Stadt Ee", None),
        ("f", "Ff", "DE", 12, None, None),  # the words in Germany do not agree
        ("g", "Gg", "IT", 13, None, None),  # none known in Italy
        ("h", "Hh", "IT", 14, "Free City Hh", None),  # the town is called that too, by mistake
        ("spezia", "La Spezia", "IT", 15, "Provincia della Spezia", None),
        (
            "weiden",
            "Weiden in der Pfalz",
            "IT",
            16,
            "Weiden i.d.Pf.",
            None,
        ),  # only short for the name
        ("quimper", "Kemper/Quimper", "FR", 17, None, None),  # official names only with a language
    ]
    rows = ", ".join(
        f"""('{i}', '{n}', '{c}', {x}, {"NULL" if o is None else "'" + o.replace("'", "''") + "'"},
             {"NULL" if e is None else f"'{e}'"})"""
        for i, n, c, x, o, e in districts
    )
    write(con, tmp_path / "d.parquet", f"""WITH t(id, name, country, x, official, english) AS (VALUES {rows})
        SELECT id, if(country = 'DE', 'county', 'localadmin') AS subtype, NULL AS class, country, id AS wikidata,
            {{'primary': name,
            'common': CASE WHEN english IS NOT NULL THEN MAP {{'en': english}} END, 'rules': CASE WHEN official
            IS NOT NULL THEN [{{'variant': 'official', 'language': NULL, 'value': official, 'between': NULL}},
                {{'variant': 'official', 'language': 'pl', 'value': 'Arrondissement ' || name, 'between': NULL}}]
            WHEN id = 'quimper' THEN [{{'variant': 'official', 'language': 'br', 'value': 'Arondisamant Kemper', 'between': NULL}},
                {{'variant': 'official', 'language': 'fr', 'value': 'Arrondissement de Quimper', 'between': NULL}}] END
            }} AS names, ST_Point(x + 0.5, 45.5) AS geometry FROM t
        UNION ALL SELECT id || '-town', 'locality', CASE id WHEN 'rural' THEN 'hamlet' ELSE 'town' END, country, id || '-town',
            {{'primary': name, 'common': MAP {{'en': name}}, 'rules': CASE id WHEN 'h' THEN [{{'variant': 'official',
                'language': NULL, 'value': official, 'between': NULL}}] END}}, ST_Point(x + 0.4, 45.4) FROM t""")  # fmt: skip
    areas = " UNION ALL ".join(
        f"SELECT '{i}-area' AS id, '{i}' AS division_id, '{'county' if c == 'DE' else 'localadmin'}' AS subtype, '{c}' AS country, {square(x)} AS geometry"
        for i, _, c, x, *_ in districts
    )
    # Towns with an area of their own do not take their district's.
    areas += " UNION ALL ".join(
        [
            "",
            *(
                f"SELECT '{i}-town-area', '{i}-town', 'locality', 'DE', ST_Buffer(ST_Point({x}.4, 45.4), 0.05)"
                for i, x in (("a", 7), ("b", 8), ("c", 9), ("f", 12))
            ),
        ]
    )
    write(con, tmp_path / "da.parquet", f"""SELECT a.*, d.names FROM ({areas}) a
        JOIN '{tmp_path / "d.parquet"}' d ON d.id = a.division_id""")  # fmt: skip
    build(config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet")),
          tmp_path / "out")  # fmt: skip
    with open(tmp_path / "out" / "place.csv", newline="") as f:
        read = [(json.loads(r["extratags"])["overture:id"], r["osm_type"], json.loads(r["name"]))
                for r in csv.DictReader(f)]  # fmt: skip
    found = {(i, kind): name for i, kind, name in read}
    for kind in "NR":  # not the Polish "Arrondissement Lens"
        assert found["lens", kind]["name"] == "Arrondissement de Lens"
        assert "name:en" not in found["lens", kind]  # "Lens (district)" is found as "Lens" too
        assert found["agen", kind]["name"] == "Arrondissement d'Agen"
        assert "name:en" not in found["dax", kind]
        assert found["nice", kind] == {"name": "Arrondissement de Nice"}
        # As its vowel asks, and what is not the town's name stays.
        assert found["albi", kind] == {
            "name": "Arrondissement d'Albi",
            "name:en": "Albi and around",
        }
        assert found["rural", kind]["name"] == "Rural"
        # A district's own official name is known, whatever the others are called.
        assert found["a", kind]["name"] == "Landkreis Aa"
        assert found["f", kind]["name"] == "Ff" and found["g", kind]["name"] == "Gg"
        assert found["h", kind]["name"] == "Free City Hh"
        assert found["spezia", kind]["name"] == "Provincia della Spezia"
        assert found["weiden", kind]["name"] == "Weiden in der Pfalz"
        assert found["quimper", kind]["name"] == "Arrondissement de Quimper"
    assert found["d", "R"]["name"] == "Dd" and ("d", "N") not in found
    assert found["nice-town", "N"]["name"] == "Nice"


def test_nominatim_keeps_only_the_town_of_a_district_that_is_the_same_place(tmp_path, con):
    # Paris is a county and a locality with the same name, id and area.
    write(con, tmp_path / "d.parquet", """SELECT id, subtype, CASE subtype WHEN 'locality' THEN 'city' END AS class,
        {'primary': name} AS names, wikidata, 'FR' AS country, ST_Point(x + 0.5, 45.5) AS geometry, x, w
        FROM (VALUES ('paris', 'locality', 'Paris', 'Q90', 1, 1.0), ('75', 'county', 'Paris', 'Q90', 1, 1.0),
            ('mayenne', 'locality', 'Mayenne', 'Q1', 3, 0.6), ('53', 'county', 'Mayenne', 'Q1', 3, 1.0),
            ('metz', 'locality', 'Metz', 'Q2', 5, 1.0), ('57', 'county', 'Metz', 'Q3', 5, 1.0))
        t(id, subtype, name, wikidata, x, w)""")  # fmt: skip
    write(con, tmp_path / "da.parquet", f"""SELECT id || '-area' AS id, id AS division_id, subtype, names, country,
        ST_MakeEnvelope(x, 45, x + w, 46) AS geometry FROM '{tmp_path / "d.parquet"}'""")  # fmt: skip
    build(config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet")),
          tmp_path / "out")  # fmt: skip
    with open(tmp_path / "out" / "place.csv", newline="") as f:
        read = list(csv.DictReader(f))
    areas = {json.loads(r["extratags"])["overture:id"] for r in read if r["osm_type"] == "R"}
    assert areas == {"paris", "mayenne", "53", "metz", "57"}
    # The loader names an area's own point as its label by their common number.
    number = {(json.loads(r["extratags"])["overture:id"], r["osm_type"]): r["osm_id"] for r in read}
    assert all(number[i, "N"] == number[i, "R"] for i in areas)


def test_a_town_gets_the_postcode_its_addresses_use(tmp_path, con):
    write(con, tmp_path / "d.parquet", """SELECT id, 'locality' AS subtype, {'primary': name} AS names,
        'FR' AS country, ST_Point(x, 45.0) AS geometry FROM (VALUES
        ('one', 'Arras', 5.0), ('far', 'Arras', 9.0), ('many', 'Toulouse', 6.0)) t(id, name, x)""")  # fmt: skip
    # Arras: 9 of 10 addresses use 62000. Toulouse: no postcode is used by most of them. The
    # other Arras is 4 degrees away, so it counts none of these.
    write(con, tmp_path / "a.parquet", """SELECT town || i AS id, '1' AS number, 'Rue' AS street,
        CASE WHEN town = 'Toulouse' THEN '3' || (i % 3) || '000' WHEN i = 0 THEN '62001'
             ELSE '62000' END AS postcode, town AS postal_city, 'FR' AS country,
        ST_Point(CASE town WHEN 'Arras' THEN 5.01 ELSE 6.01 END, 45.0) AS geometry
        FROM range(10) r(i), (VALUES ('Arras'), ('Toulouse')) t(town)""")  # fmt: skip
    cfg = config(tmp_path, ("m", "division", "d.parquet"), ("m", "address", "a.parquet"))
    build(cfg, tmp_path / "nom")
    found = {k: json.loads(v["address"]).get("postcode") for k, v in rows(tmp_path / "nom").items()}
    assert (found["one"], found["far"], found["many"]) == ("62000", None, None)
    build(cfg, tmp_path / "pel", "pelias")
    with open(tmp_path / "pel" / "pelias.csv", newline="") as f:
        towns = {r["id"]: r["postcode"] for r in csv.DictReader(f) if r["layer"] == "locality"}
    assert sorted(towns.values()) == ["", "", "62000"]


def test_pelias_gives_a_city_its_county_area_and_makes_districts_boroughs(tmp_path, con):
    # As in Germany: the town Köln is a point, its area is the county Köln with the same
    # wikidata id, and the district Innenstadt is typed as a town with an area of its own.
    county = "ST_GeomFromText('POLYGON((6.8 50.8, 7.1 50.8, 7.1 51.1, 6.8 51.1, 6.8 50.8))')"
    district = (
        "ST_GeomFromText('POLYGON((6.93 50.92, 6.97 50.92, 6.97 50.96, 6.93 50.96, 6.93 50.92))')"
    )
    village = "ST_GeomFromText('POLYGON((8 50, 8.1 50, 8.1 50.1, 8 50.1, 8 50))')"
    # A Verbandsgemeinde is typed as a town too, but the villages in it are real towns.
    group = "ST_GeomFromText('POLYGON((7.9 49.9, 8.2 49.9, 8.2 50.2, 7.9 50.2, 7.9 49.9))')"
    write(con, tmp_path / "d.parquet", """SELECT id, subtype, {'primary': name} AS names, wikidata,
        'DE' AS country, ST_Point(x, y) AS geometry FROM (VALUES
        ('k', 'locality', 'Köln', 'Q365', 6.95, 50.94), ('kc', 'county', 'Köln', 'Q365', 6.95, 50.94),
        ('i', 'locality', 'Innenstadt', 'Q446857', 6.95, 50.94),
        ('v', 'locality', 'Dorf', NULL, 8.05, 50.05), ('g', 'locality', 'Land', NULL, 8.15, 50.15))
        t(id, subtype, name, wikidata, x, y)""")  # fmt: skip
    write(con, tmp_path / "da.parquet", f"""SELECT id || '-area' AS id, id AS division_id, subtype, names,
        CASE id WHEN 'kc' THEN {county} WHEN 'i' THEN {district} WHEN 'v' THEN {village}
                ELSE {group} END AS geometry
        FROM '{tmp_path / "d.parquet"}' WHERE id <> 'k'""")  # fmt: skip
    write(con, tmp_path / "a.parquet", """SELECT id, '1' AS number, 'Weg' AS street, town AS postal_city,
        'DE' AS country, ST_Point(x, y) AS geometry FROM (VALUES
        ('a', 'Köln', 6.95, 50.94), ('b', NULL, 6.85, 50.85), ('c', NULL, 8.05, 50.05)) t(id, town, x, y)""")  # fmt: skip
    cfg = config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet"),
                 ("m", "address", "a.parquet"))  # fmt: skip
    build(cfg, tmp_path / "out", "pelias")
    with open(tmp_path / "out" / "pelias.csv", newline="") as f:
        found = {r["id"]: r for r in csv.DictReader(f)}

    def parents(key):
        return {k: [p["name"] for p in v] for k, v in json.loads(found[key]["parent_json"]).items()}

    by_overture_id = {json.loads(r["addendum_json_overture"])["id"]: r for r in found.values()}
    assert by_overture_id["i"]["layer"] == "borough"
    assert by_overture_id["v"]["layer"] == "locality"
    assert parents("a")["locality"] == ["Köln"] and parents("a")["borough"] == ["Innenstadt"]
    # Outside the district, and naming no town, it is still in Köln.
    assert parents("b")["locality"] == ["Köln"] and "borough" not in parents("b")
    # Dorf stays a town, and the smaller of the two towns around the address is its town.
    assert by_overture_id["g"]["layer"] == "locality" and parents("c")["locality"] == ["Dorf"]
    db = sqlite3.connect(tmp_path / "out" / "sqlite" / "whosonfirst-data-overture.db")
    names = {r[0] for r in db.execute("SELECT name FROM spr WHERE placetype = 'locality'")}
    assert names == {"Köln", "Dorf", "Land"}


def test_pelias_takes_french_arrondissements_for_what_they_are(tmp_path, con):
    # Overture's French localadmin is the arrondissement: Cambrai's holds Cambrai and Honnecourt.
    arr = "ST_GeomFromText('POLYGON((3 50, 3.4 50, 3.4 50.4, 3 50.4, 3 50))')"
    dep = "ST_GeomFromText('POLYGON((2 49, 4 49, 4 51, 2 51, 2 49))')"
    write(con, tmp_path / "d.parquet", """SELECT id, subtype, {'primary': name} AS names, country,
        ST_Point(x, 50.1) AS geometry
        FROM (VALUES ('arr', 'localadmin', 'Cambrai', 'FR', 3.2), ('h', 'locality', 'Honnecourt', 'FR', 3.1),
                     ('nord', 'county', 'Nord', 'FR', 3.3),
                     ('vaduz', 'localadmin', 'Vaduz', 'LI', 9.5)) t(id, subtype, name, country, x)""")  # fmt: skip
    write(con, tmp_path / "da.parquet", f"""SELECT id || '-area' AS id, id AS division_id, subtype, names,
        country, CASE id WHEN 'arr' THEN {arr} WHEN 'nord' THEN {dep} ELSE ST_Buffer(geometry, 0.02) END
        AS geometry
        FROM '{tmp_path / "d.parquet"}'""")  # fmt: skip
    write(con, tmp_path / "a.parquet", """SELECT 'a' AS id, '14' AS number, 'Rue Neuve' AS street,
        'FR' AS country, ST_Point(3.1, 50.1) AS geometry""")  # fmt: skip
    cfg = config(tmp_path, ("m", "division", "d.parquet"), ("m", "division_area", "da.parquet"),
                 ("m", "address", "a.parquet"))  # fmt: skip
    build(cfg, tmp_path / "out", "pelias")
    with open(tmp_path / "out" / "pelias.csv", newline="") as f:
        found = {json.loads(r["addendum_json_overture"])["id"]: r for r in csv.DictReader(f)}
    assert found["arr"]["layer"] == "county" and found["vaduz"]["layer"] == "localadmin"
    # The address's county is the département; Pelias never compares "Cambrai" with it.
    parents = json.loads(found["a"]["parent_json"])
    assert [p["name"] for p in parents["county"]] == ["Nord"]
    assert "localadmin" not in parents and "macrocounty" not in parents
    assert parents["locality"][0]["name"] == "Honnecourt"


SQUARE = "ST_MakeEnvelope({0}, {1}, {0} + {2}, {1} + {2})"


def pelias_rows(tmp_path, con, divisions, extra="", **others):
    """Build Pelias from (id, subtype, name, country, class, population, x, y, size) divisions.
    A size of null makes a division without an area."""
    values = ", ".join(str(d).replace("None", "NULL") for d in divisions)
    write(con, tmp_path / "d.parquet", f"""SELECT id, subtype, {{'primary': name}} AS names, country, class,
        population::INT AS population, ST_Point(x + coalesce(size, 0) / 2, y + coalesce(size, 0) / 2)
        AS geometry, x, y, size {extra}
        FROM (VALUES {values}) t(id, subtype, name, country, class, population, x, y, size)""")  # fmt: skip
    write(con, tmp_path / "da.parquet", f"""SELECT id || '-area' AS id, id AS division_id, subtype, names,
        country, {SQUARE.format("x", "y", "size")} AS geometry
        FROM '{tmp_path / "d.parquet"}' WHERE size IS NOT NULL""")  # fmt: skip
    sources = [("m", "division", "d.parquet"), ("m", "division_area", "da.parquet")]
    for kind, query in others.items():
        write(con, tmp_path / f"{kind}.parquet", query)
        sources.append(("m", kind, f"{kind}.parquet"))
    path = config(tmp_path, *sources)
    return path


def built(tmp_path, path, out="out"):
    build(path, tmp_path / out, "pelias")
    with open(tmp_path / out / "pelias.csv", newline="") as f:
        return {json.loads(r["addendum_json_overture"])["id"]: r for r in csv.DictReader(f)}


def test_pelias_takes_the_smaller_town_only_where_towns_form_associations(tmp_path, con):
    # A German village in its Verbandsgemeinde, and a former French commune in the merged one.
    path = pelias_rows(tmp_path, con, [
        ("vg", "locality", "Land", "DE", None, None, 8, 50, 0.4),
        ("dorf", "locality", "Dorf", "DE", None, None, 8, 50, 0.1),
        ("merged", "locality", "Le Malesherbois", "FR", None, None, 2, 48, 0.4),
        ("former", "locality", "Malesherbes", "FR", None, None, 2, 48, 0.1),
    ], address="""SELECT * FROM (VALUES ('de', 'DE', ST_Point(8.05, 50.05)), ('fr', 'FR', ST_Point(2.05, 48.05)))
        t(id, country, geometry), (SELECT '1' AS number, 'Weg' AS street)""")  # fmt: skip

    def town(out, key):
        return json.loads(built(tmp_path, path, out)[key]["parent_json"])["locality"][0]["name"]

    assert (town("a", "de"), town("a", "fr")) == ("Dorf", "Le Malesherbois")
    path.write_text(path.read_text() + '[pelias]\nsmallest_town = ["FR"]\n')
    assert (town("b", "de"), town("b", "fr")) == ("Land", "Malesherbes")


def test_pelias_puts_a_town_before_a_district_of_the_same_name(tmp_path, con):
    # Pelias ranks every borough above towns of under 500,000 people.
    path = pelias_rows(tmp_path, con, [
        ("s", "locality", "Stuttgart", "DE", "city", 613392, 9, 48, 0.4),
        ("s-m", "locality", "Münster", "DE", None, None, 9.0, 48, 0.1),
        ("s-w", "locality", "Wangen", "DE", None, None, 9.1, 48, 0.1),
        ("s-o", "locality", "Stuttgart-Ost", "DE", None, None, 9.2, 48, 0.1),
        ("s-b", "locality", "Botnang", "DE", None, 12000, 9.3, 48, 0.1),
        ("m", "locality", "Münster", "DE", "city", 314332, 7, 51, 0.3),
        ("w", "locality", "Wangen", "DE", "town", None, 10, 47, 0.1),
        ("b", "locality", "Botnang", "DE", "village", 300, 11, 47, 0.1),
        ("o2", "locality", "Stuttgart-Ost", "DE", "village", 4999, 12, 47, 0.1),
        ("o", "locality", "Stuttgart-Ost", "FR", "town", 9000, 3, 47, 0.1),
    ])  # fmt: skip
    layers = {k: r["layer"] for k, r in built(tmp_path, path).items()}
    # A larger town, a town without a population; a town in another country, a smaller village.
    assert layers["s-m"] == layers["s-w"] == "neighbourhood"
    assert layers["s-o"] == layers["s-b"] == "borough"
    assert all(layers[k] == "locality" for k in ("s", "m", "w", "b", "o", "o2"))


def test_pelias_never_makes_a_district_the_parent_of_its_city(tmp_path, con):
    # Overture lists the district a city's point lies in among the city's own ancestors.
    path = pelias_rows(tmp_path, con, [
        ("mc", "county", "Münster", "DE", None, None, 7, 51, 0.4),
        ("mm", "locality", "Münster-Mitte", "DE", None, None, 7.1, 51.1, 0.1),
        ("m", "locality", "Münster", "DE", "city", 314332, 7.15, 51.15, None),
    ], extra=""", CASE WHEN id <> 'mm' THEN 'Q2742' END AS wikidata, CASE id
        WHEN 'm' THEN [[{'division_id': 'mc'}, {'division_id': 'mm'}, {'division_id': 'm'}]]
        WHEN 'mm' THEN [[{'division_id': 'mc'}, {'division_id': 'mm'}]] END AS hierarchies""")  # fmt: skip
    found = built(tmp_path, path)
    assert found["mm"]["layer"] == "borough" and found["m"]["layer"] == "locality"
    assert set(json.loads(found["m"]["parent_json"])) == {"county"}


def test_pelias_gives_a_street_the_one_postcode_its_addresses_share(tmp_path, con):
    path = pelias_rows(tmp_path, con, [
        ("a", "locality", "Adorf", "DE", None, None, 8, 50, 0.1),
        ("b", "locality", "Bedorf", "DE", None, None, 9, 50, 0.1),
    ], segment="""SELECT id, {'primary': name} AS names, 'road' AS subtype, 'residential' AS class,
        ST_MakeLine(ST_Point(x, 50.05), ST_Point(x + 0.001, 50.05)) AS geometry
        FROM (VALUES ('one', 'Haupt-Straße', 8.05), ('two', 'Ringweg', 8.05), ('other', 'Ringweg', 9.05),
                     ('none', 'Feldweg', 8.05)) t(id, name, x)""",
        address="""SELECT row_number() OVER ()::VARCHAR AS id, '1' AS number, street, postcode, 'DE' AS country,
        ST_Point(x, 50.05) AS geometry
        FROM (VALUES ('Hauptstraße', '11111', 8.05), ('Haupt-Straße', '11111', 8.05), ('Haupt-Straße', NULL, 8.05),
                     ('Ringweg', '11111', 8.05), ('Ringweg', '11112', 8.05), ('Ringweg', '22222', 9.05),
                     ('Feldweg', NULL, 8.05)) t(street, postcode, x)""")  # fmt: skip
    found = built(tmp_path, path)
    assert {k: found[k]["postcode"] for k in ("one", "two", "other", "none")} == {
        "one": "11111", "two": "", "other": "22222", "none": "",
    }  # fmt: skip


def test_pelias_finds_german_stations_as_people_type_them(tmp_path, con):
    path = pelias_rows(tmp_path, con, [
        ("de", "country", "Deutschland", "DE", None, None, 5, 47, 5.0),
        ("b", "locality", "Bamberg", "DE", None, None, 7, 50, 0.5),
        ("fr", "country", "France", "FR", None, None, 0, 47, 3.0),
    ], infrastructure="""SELECT id, {'primary': name} AS names, 'transit' AS subtype, class,
        ST_Point(x, 50.0 + x / 1000) AS geometry FROM (VALUES
        ('hbf', 'Dortmund Hbf', 'railway_station', 7.1), ('town', 'Bamberg', 'railway_station', 7.2),
        ('bare', 'Hauptbahnhof', 'railway_station', 7.3), ('halt', 'Bamberg Süd', 'railway_halt', 7.4),
        ('bf', 'Bf. Deutz', 'railway_station', 7.45), ('ost', 'Berlin Ostbahnhof', 'railway_station', 7.47), ('bus', 'Bahnhof', 'bus_stop', 7.46),
        ('lyon', 'Gare de Lyon', 'railway_station', 1.0)) t(id, name, class, x)""")  # fmt: skip
    records = built(tmp_path, path)
    found = {
        k: (r["name"], json.loads(r["name_json"] or "[]"), r["street"], r["popularity"])
        for k, r in records.items()
    }
    # Pelias looks for "Süd" of "Bahnhof Bamberg Süd" only among the areas, and shows the first.
    towns = {
        k: [t["name"] for t in json.loads(records[k]["parent_json"] or "{}").get("locality", [])]
        for k in ("hbf", "town", "bare", "halt", "bus", "lyon")
    }
    assert towns == {"hbf": ["Bamberg", "Dortmund"], "town": ["Bamberg"], "bare": ["Bamberg"],
                     "halt": ["Bamberg", "Bamberg Süd"], "bus": ["Bamberg"], "lyon": []}  # fmt: skip
    assert found["hbf"] == (
        "Dortmund Hbf",
        ["Dortmund Hauptbahnhof"],
        "Hauptbahnhof",
        "1000",
    )
    assert found["town"] == ("Bamberg", ["Bahnhof Bamberg"], "Bahnhof", "2000")
    name, others, street, _ = found["bare"]
    assert name == "Hauptbahnhof" and street == "Hauptbahnhof"
    assert sorted(others) == ["Bamberg Hauptbahnhof", "Bamberg Hbf"]
    assert found["halt"] == ("Bamberg Süd", ["Bahnhof Bamberg Süd"], "Bahnhof", "500")
    assert found["bf"] == ("Bf. Deutz", ["Bahnhof Deutz"], "Bahnhof", "1000")
    assert found["ost"] == ("Berlin Ostbahnhof", [], "Ostbahnhof", "1000")
    assert found["bus"] == ("Bahnhof", [], "", "1000") and found["lyon"][1:3] == ([], "")
