# Guide: beyond the first country

Start with [the README](../README.md#try-it), which loads Luxembourg.

- [With your own data](#with-your-own-data)
- [From Postgres](#from-postgres)
- [Addresses from OpenStreetMap](#addresses-from-openstreetmap-where-overture-has-none)
- [A large country](#a-large-country)
- [Updating to a new release](#updating-to-a-new-release)
- [Settings for a country in Pelias](#settings-for-a-country-in-pelias)

## With your own data

The Liechtenstein example adds a made-up customer's shops, addresses and a street to Overture's:

```bash
uv run python examples/fetch.py LI
uv run python examples/make_acme.py                      # made-up customer data
uv run overture-geocoder-adapters build examples/liechtenstein.toml
docker compose down -v && docker compose up -d
until curl -sf http://127.0.0.1:8180/status; do sleep 5; done       # about 1 minute
curl 'http://127.0.0.1:8180/search?q=Acme+Testladen&format=jsonv2&extratags=1'
```

The result's `extratags` hold the original record: `overture:id = acme-store-0001`,
`overture:source = acme`. To add your own, write a `[[source]]` like those in
[examples/liechtenstein.toml](../examples/liechtenstein.toml).

## From Postgres

If your data is already in Postgres with PostGIS, sources can read the tables directly. To try it
without a database of your own:

```bash
uv run python examples/fetch.py LI
docker run -d --name overture-pg -e POSTGRES_PASSWORD=demo -p 127.0.0.1:55440:5432 postgis/postgis:17-3.5
export PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres PGPASSWORD=demo
uv run python examples/load_postgres.py LI               # copies those files
uv run overture-geocoder-adapters build examples/postgres.toml
```

[examples/postgres.toml](../examples/postgres.toml) holds no credentials: it connects with the standard
`PG*` variables, or with `PGSERVICE` and a service file. The connection is read-only.

Tables need Overture's column names. If yours differ, put a view on top:

```sql
CREATE VIEW crm.overture_place AS
SELECT 'shop-' || shop_no AS id,                         -- any unique text
       jsonb_build_object('primary', title) AS names,
       kind AS basic_category,                           -- optional
       ST_Transform(geom, 4326) AS geometry
FROM crm.shops;
```

- Nested columns (`names`, `hierarchies`, `addresses`) can be `json`, `jsonb` or JSON text, shaped as
  in Overture. Write `names.common` as an object, `{"en": "..."}`. Python often writes it as a list
  of pairs, which stops the build with an error.
- Geometry must be PostGIS `geometry` in longitude/latitude. Cast `geography` columns in a view.

The Netherlands gives the same output from Postgres tables as from files. Reading 14 million rows adds
roughly half a minute to each build.

## Addresses from OpenStreetMap where Overture has none

Overture has no addresses for the UK, Ireland, Sweden, Bavaria and several other places
([gaps.md](gaps.md)). An address source can read an OpenStreetMap extract instead of
Overture files, and fill only the gaps:

```toml
[[source]]
name = "openstreetmap"
type = "address"
osm = "../data/bayern-latest.osm.pbf"    # any Geofabrik-style .osm.pbf
fill_only = true    # dropped wherever another address source has an address within about 100 m
country = "DE"      # for addresses without addr:country
```

DuckDB reads the OSM file directly and turns `addr:*` tags into Overture's address columns; nothing
is converted to or from PBF. Buildings get a point from their outline, "88;90" or "88,90" becomes two
addresses, `addr:place` stands in for the street in villages, and a shop and its building carrying
the same address count once.

**This adds OpenStreetMap addresses to the output**, which come under the
[ODbL](https://www.openstreetmap.org/copyright) and must credit © OpenStreetMap contributors. Most Overture
themes contain OpenStreetMap data already, so the credit is due either way: see [licenses.md](licenses.md).

In Lower Franconia, the Bavarian corner next to Hesse and Thuringia, Overture has 423,879
addresses outside Bavaria and none inside. The OSM extract adds 262,137 Bavarian addresses; 546
near an Overture address were dropped, most of them over the border. Nominatim found 99.4% of 500
sampled OSM addresses first ("Brettreichstraße 11, 97074 Würzburg"), and 99.0% of 200 Overture
ones. Reading the OSM file added 8 seconds to the build.

For the whole UK, the 2.3 GB extract gave 5,290,415 addresses in under three minutes, with at most
12 GB of memory, and the Nominatim import took about 85 minutes on 12 threads. Nominatim found 96.4% of 500 sampled OSM
addresses first ("33 Laxton Way, CB4 1FL Cambridge"). Looking up places by number and street rose
from 45% to 62% (table below): OSM has the same number and street within 200 m for only about a
quarter of those places.

## A large country

```bash
uv run python examples/fetch.py DE                       # 5 GB
uv run overture-geocoder-adapters build data/de.toml --out build-de
LOAD=./build-de PORT=8181 THREADS=8 PG_SHARED=4GB PG_MAINTENANCE=8GB PG_CACHE=24GB \
  docker compose -p nominatim-de up -d

uv run overture-geocoder-adapters build data/de.toml --target pelias --out build-de-pelias
PROJECT=pelias-de LOAD=./build-de-pelias PORT=4181 ES_HEAP=8g docker compose -f compose.pelias.yml up -d
```

Give the same variables, or `-p`, to every later `docker compose` command for that country.

What it took, with 8 threads on a 20-core, 62 GB machine shared with other work:

| | Luxembourg | France | Germany |
|---|---|---|---|
| Overture data | 46 MB, 1 min | 5.1 GB, 11 min | 4.9 GB, 6 to 9 min |
| **Nominatim:** build | 6 s, 0.8 GB of memory | 7 to 9 min, 12 to 17 GB | 10 to 25 min, 13 to 25 GB |
| Build folder | 0.1 GB | 17 GB | 15 GB |
| Import | 2 min 20 s | 2 h 31 min to 3 h 42 min | 2 h 40 min to 4 h 25 min |
| Peak memory of the import | 0.8 GiB | 27 to 36 GiB | 26 to 45 GiB |
| Database | 1.5 GB | 76 to 79 GB, 83 GB at its peak | 75 GB, 78 GB at its peak |
| **Pelias:** build | 8 s, 1.1 GB | 11 to 22 min, 13 GB | 16 to 40 min, 12 to 14 GB |
| Build folder | 0.3 GB | 22 GB | 21 GB |
| Import | 1 min | 35 to 47 min | 29 to 49 min |
| Peak memory of Elasticsearch | 2.8 GiB | 10 to 12 GiB | 9 to 10 GiB |
| Index | 0.3 GB | 10 to 18 GB | 15 to 17 GB |

- **Ranges** are from several runs; how busy the machine was explains most of the difference. Luxembourg used
  the default 4 threads. Germany's data here includes OpenStreetMap addresses for Bavaria.
- **Import memory** includes file cache, which Nominatim uses if it is there. Pelias needs about 4 GB more for its
  other services.
- **Build memory:** `--memory 12GB` is the default limit for DuckDB, and the whole build uses somewhat more.
  With a lower limit it writes more to disk.
- **Disk speed matters.** Germany's import wrote over 1 TB, though the database is 75 GB. On a drive that
  slowed down under sustained writes, the Netherlands took twice as long.

To use another disk, create an empty folder there for each database and set `DATA` to its absolute path,
and point `--out` there too (the build keeps its temporary files next to the output). `down -v` does not
delete a `DATA` folder, and Nominatim will not import again until you empty it. If an import stops after
indexing, starting it again keeps the index and carries on from the category phrases.

## Updating to a new release

Overture publishes about once a month. Build the new release into new folders, keep only what changed since
the builds the geocoders were loaded from, and apply that. Here for Germany, loaded as above:

```bash
rm -r data/de                                            # else fetch.py keeps the old release
uv run python examples/fetch.py DE
```

The config `data/de.toml` stays. `diff` needs one folder per engine, as above. Keep the newest build folder for
the next update; the older one can go.

Comparing two builds of Germany took 4 minutes with `--memory 8GB`, and 44 seconds with 24 GB and 8 threads. If you add
OpenStreetMap addresses, the first comparison with a build from before December 25, 2026 also lists many house numbers
that moved by less than a hair's breadth, from a rounding error that is now fixed: 66,911 in Germany. They do no harm.

**Nominatim** restarts for a few seconds to mount the diff, then applies it while answering searches, as it
does with OpenStreetMap changes:

```bash
uv run overture-geocoder-adapters build data/de.toml --out build-de-2
uv run overture-geocoder-adapters diff build-de build-de-2 --out changes-de
LOAD=./build-de-2 CHANGES=./changes-de PORT=8181 THREADS=8 PG_SHARED=4GB PG_MAINTENANCE=8GB PG_CACHE=24GB \
  docker compose -p nominatim-de up -d                   # mounts the diff
docker compose -p nominatim-de exec nominatim /opt/loader/update.sh
```

**Pelias** takes new and changed records through its importer, and deletions as one request:

```bash
uv run overture-geocoder-adapters build data/de.toml --target pelias --out build-de-pelias-2
uv run overture-geocoder-adapters diff build-de-pelias build-de-pelias-2 --out changes-de-pelias
export PROJECT=pelias-de LOAD=./build-de-pelias-2 CHANGES=./changes-de-pelias PORT=4181 ES_HEAP=8g
docker compose -f compose.pelias.yml run --rm --no-deps import
docker compose -f compose.pelias.yml exec -T elasticsearch curl -s -XPOST localhost:9200/_bulk \
    -H 'Content-Type: application/x-ndjson' --data-binary @- < changes-de-pelias/delete.ndjson
# Only if the diff says wof.extract changed: rebuild the town lookups from the new build.
docker compose -f compose.pelias.yml run --rm --no-deps placeholder-build
docker compose -f compose.pelias.yml up -d --no-deps --force-recreate placeholder pip api
unset PROJECT LOAD CHANGES PORT ES_HEAP                  # or the next command hits this Pelias
```

Records are matched by the geocoder's id for them, which comes from each source's own id, so the diff
works for any source. Overture keeps its ids stable between releases, which keeps it small. It also
covers records that change because something else did, such as a place whose town was renamed.

Photon follows Nominatim: `curl 127.0.0.1:2322/nominatim-update` after Nominatim's update.
**Photon 1.3.0 does not delete places in an update**, because of a bug
([gaps.md](gaps.md#geocoders)), so new and changed places arrive but removed ones stay
searchable. Until that is fixed, import Photon again from the updated Nominatim
(`down -v`, then `up -d`).

From Overture 2026-10-21.0 to 2026-11-18.0:

| Slovakia | Nominatim | Pelias |
|---|---|---|
| Records in the new build | 2,119,519 | 1,937,128 |
| Added, changed, removed | 8,883, 95,347, 5,692 | 6,772, 92,068, 3,786 |
| Build, then diff | 30 s, then 10 s | 40 s, then 16 s |
| Full import | 7 minutes | 2 minutes |
| Applying the diff | 1 minute 46 s | 23 s |

Nominatim used 12 threads. Most of an update's time goes on indexing the changed places again.

In Liechtenstein, the updated Pelias index was identical to a fresh import of the new release, all
17,099 records. The updated Nominatim had the same records with the same names, addresses and
geometry; 80 of 19,122 kept an older nearest street or postcode where they had none of their own,
as Nominatim does with OpenStreetMap updates. 967 of 1,000 searches gave the same first answer as a
fresh import; most of the rest are street names found in several towns, where Nominatim breaks the
tie differently.

In Slovakia, three quarters of the places that changed (67,429 of 90,745) changed only their
confidence. Overture's own changelog leaves confidence out, so it is not a substitute for comparing
builds.

## Settings for a country in Pelias

Two settings adapt Pelias to a country. The values shown are the defaults:

```toml
[pelias]
# Where a record lies in two towns, the smaller one is its town. For countries whose municipalities
# belong to associations that Overture types as towns too. Elsewhere it is the larger one: in France
# the smaller is a former commune, since merged.
smallest_town = ["DE"]

[pelias.layers.FR]          # Overture subtype -> Pelias layer
localadmin = "county"       # France's are arrondissements, which hold dozens of towns
```
