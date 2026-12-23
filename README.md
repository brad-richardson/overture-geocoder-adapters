# overture-geocoder-adapters

> **Prototype.** Not a service, and not an official Overture Maps Foundation project.

Load data that follows the [Overture schema](https://docs.overturemaps.org/schema/) into an
**unmodified** [Nominatim](https://nominatim.org) or [Pelias](https://pelias.io): Overture's own
releases, your own data, or both. There is no OSM file or OSM-format conversion involved, and Pelias
runs without Who's On First data.

The project maintains an open adapter. It does not run a geocoder or serve anyone's data.

## Try it

Luxembourg, from nothing to a first answer. You need git, Docker with Compose, and
[uv](https://docs.astral.sh/uv/) (it brings its own Python). For Nominatim allow 4 GB of memory and
4 GB of disk; for Pelias 8 GB of memory and 10 GB of disk. The first `up` downloads 0.4 GB for Nominatim and
2.6 GB for Pelias. All images also come for ARM.

```bash
git clone https://github.com/brad-richardson/overture-geocoder-adapters.git
cd overture-geocoder-adapters
uv run python examples/fetch.py LU                       # Overture's data and a config, 46 MB, 1 minute
```

For another country, use its two-letter code (GB for the UK) in place of LU and lu.
[What you get and what you don't](docs/what-you-get.md) says what to expect.

### Nominatim

```bash
uv run overture-geocoder-adapters build data/lu.toml
docker compose up -d                                     # stock mediagis/nominatim:5.3.3
until curl -sf http://127.0.0.1:8180/status; do sleep 5; done       # the import: 2 to 3 minutes
curl "http://127.0.0.1:8180/search?q=1+Place+d'Armes,+Luxembourg&format=jsonv2"
```

The answer is "1, Place d'Armes, Ville-Haute, Luxembourg, …". `docker compose logs -f` shows how far the
import is, and why if it never ends.

### Pelias

```bash
uv run overture-geocoder-adapters build data/lu.toml --target pelias
docker compose -f compose.pelias.yml up -d               # stock Pelias images; returns after the import
until curl -sf "http://127.0.0.1:4180/v1/search?text=Luxembourg" -o /dev/null; do sleep 2; done
curl "http://127.0.0.1:4180/v1/search?text=1+Place+d'Armes,+Luxembourg"
```

### Start again, or remove it

**Before loading other data, delete the old database.** Nominatim keeps the first import without a word,
and Pelias adds the new records to the old ones.

```bash
docker compose down -v
docker compose -f compose.pelias.yml down -v
```

`up` repeats the Pelias import every time. To restart a loaded stack, `docker start` its elasticsearch,
libpostal, placeholder, pip and api containers instead.

### With your own data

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
[examples/liechtenstein.toml](examples/liechtenstein.toml).

### Photon, for search-as-you-type

Nominatim has no autocomplete or typo tolerance. [Photon](https://github.com/komoot/photon) adds both
by copying from a Nominatim database, and it works on ours unchanged. With the Nominatim above running:

```bash
docker compose -f compose.photon.yml up -d --build
curl 'http://127.0.0.1:2322/api?q=acme+tesl'             # half a name, or a typo, is enough
```

For another Nominatim, set `NOMINATIM` to its compose project name, plus `PROJECT` and `PORT`. After
re-importing or [updating](#updating-to-a-new-release) Nominatim, run `down -v` here as well. Results carry the original id in `extra`.

### From Postgres

If your data is already in Postgres with PostGIS, sources can read the tables directly. To try it
without a database of your own:

```bash
uv run python examples/fetch.py LI
docker run -d --name overture-pg -e POSTGRES_PASSWORD=demo -p 127.0.0.1:55440:5432 postgis/postgis:17-3.5
export PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres PGPASSWORD=demo
uv run python examples/load_postgres.py LI               # copies those files
uv run overture-geocoder-adapters build examples/postgres.toml
```

[examples/postgres.toml](examples/postgres.toml) holds no credentials: it connects with the standard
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

### Addresses from OpenStreetMap where Overture has none

Overture has no addresses for the UK, Ireland, Sweden, Bavaria and several other places
([docs/gaps.md](docs/gaps.md)). An address source can read an OpenStreetMap extract instead of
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

**The output then contains OpenStreetMap data.** The build says so: the result falls under the
[ODbL](https://www.openstreetmap.org/copyright), and must credit © OpenStreetMap contributors.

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

### A large country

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

### Updating to a new release

Overture publishes about once a month. Build the new release into new folders, keep only what changed since
the builds the geocoders were loaded from, and apply that. Here for Germany, loaded as above:

```bash
rm -r data/de                                            # else fetch.py keeps the old release
uv run python examples/fetch.py DE
```

The config `data/de.toml` stays. `diff` needs one folder per engine, as above. Keep the newest build folder for
the next update; the older one can go.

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
([docs/gaps.md](docs/gaps.md#geocoders)), so new and changed places arrive but removed ones stay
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

## How it works

1. **Validate.** Each source is checked against the Overture columns we need. Missing optional
   columns are fine. Schema errors stop the build before any import starts. The column types are
   generated from [Overture's published models](https://pypi.org/project/overture-schema/).
2. **`sql/profile.sql`** turns the inputs into plain geocoding records. It knows nothing about
   Nominatim, so other geocoders can reuse it. Street and town names written in capitals or lower
   case get ordinary capitals ("VIA DELL'ORTO" becomes "Via dell'Orto"), and placeholder names
   such as "CALLE NINGUNO" are dropped ([docs/gaps.md](docs/gaps.md#addresses)).
   **`sql/features.sql`** adds rivers, parks, stations, peaks and other named features, and joins
   the pieces of a river into one record.
3. **`sql/nominatim.sql`** maps those records to Nominatim's input table, and writes the phrases for
   category search. `docker/` then prepares the database, runs `nominatim import --continue load-data`
   and imports the phrases.
4. **`sql/hierarchy.sql`** and **`sql/pelias.sql`** work out which divisions contain each record
   (divisions themselves use the hierarchy Overture publishes), then write a file for the standard CSV importer, one to build Placeholder, the Pelias service
   that resolves town names, and a small Who's On First database of division areas for its
   point-in-polygon service.

Sources can be GeoParquet paths or any DuckDB `query`, including
[Postgres tables](#from-postgres), and address sources can be
[OpenStreetMap files](#addresses-from-openstreetmap-where-overture-has-none). Any string id works; GERS ids are not required. Later sources
replace earlier ones with the same id.

## Results, Overture 2026-11-18.0

| | Liechtenstein | Netherlands |
|---|---|---|
| **Nominatim** records | 18,794 | 12,601,907 |
| Transform | 2 s | 54 s, 9.3 GB peak memory |
| Import | 14 s | 52 min |
| Database | 114 MB | 23 GB |
| Right address first, of 1,000 | 998 | 999 (993 with postcode) |
| Search time, median / p95 | 18 / 28 ms | 23 / 64 ms |
| **Pelias** records, including derived postcodes | 16,771 | 12,043,262 |
| Transform | 2 s | 120 s, 11.5 GB peak memory |
| Import | 1 s | 16 min |
| Index | 5.7 MB | 4.7 GB |
| Right address first, of 1,000 | 996 | 1,000 (1,000 with postcode) |
| Search time, median / p95 | 6 / 11 ms | 10 / 17 ms |

`tests/known_item.py` looks up loaded addresses by their own text. This shows the adapter is
faithful; it is **not** an accuracy benchmark, because real queries have typos and missing parts.
"Right" means the same street, number and town: when several flats share an address, either engine
may return a different flat. In the Netherlands that happened for about 19% of queries.

The misses with a postcode that we looked at were the right address without one: the source has some
addresses twice. Netherlands times are from a 20-core, 62 GB machine with other work running. The Nominatim
database was on a SATA SSD. Pelias has fewer records because it stores one per
street, not one per road segment.

Germany and France, against a stock Nominatim built from OpenStreetMap on the public
geocoder-tester suites, are in [docs/comparison.md](docs/comparison.md).

### Rivers, parks, stations, bridges, buildings and road numbers

Overture's base theme has many named things that people do not search for, such as fences and street
lamps. `features.sql` lists the classes we load, and leaves schools, campsites and businesses to the
places theme. Bridges named after their road are left out (80% in the Netherlands), and so are named
buildings with a place of the same name nearby. The Netherlands gets 57,782 features from 134,759 Overture records. First result is
the feature, or something within 1 km of it, for "name, town". For road numbers in Nominatim, it is any
stretch of the right road:

| Netherlands, 1,500 of each | Nominatim | Pelias `/search` | Pelias `/autocomplete` |
|---|---|---|---|
| Rivers, parks, stations, bus stops | 95% | 70% | 95% |
| Road numbers: "A2, Utrecht" | 99.9% | 98% | not tested |

Pelias's `/search` often takes "Rutbeek, Enschede" for a street and a city, so use `/autocomplete` to
look things up by name. Photon finds the features as well (99% in Liechtenstein), but not road numbers.

### Category search: "restaurant in Utrecht"

Nominatim needs a phrase list to search by kind. The build generates one from Overture's category
taxonomy: every level becomes an English phrase ("restaurant", "restaurants in", "pizza restaurant
near") that finds all kinds below it. A short built-in list adds common words the taxonomy lacks,
such as "supermarket" and "cinema". For other languages, list `phrase,category` rows in a CSV file and
name it in the config:

```toml
[nominatim]
phrases = ["phrases_nl.csv"]   # e.g. "apotheek,pharmacy"
```

For 1,000 queries such as "bakery in Delft", built from Dutch places, the first result was of the right
kind 99.7% of the time, and within 10 km of the town 98.0%. Misses are mostly town names that occur
more than once. Median time 65 ms, p95 369 ms. The phrase step adds about 30 seconds to the import.
Nominatim fills its results one kind at a time, so "restaurant in Utrecht" may return only Turkish
restaurants first.

Pelias has no phrase list, and its free-text search matches names only: "restaurant in Vaduz" returns
places called "Restaurant ...", "pharmacy in Vaduz" only the one pharmacy with "Pharmacy" in its
name, and "bakery" nothing.
It does know categories, by their Overture id. Each venue gets every level of the taxonomy and the
broad category (`["food_and_drink", "restaurant", "european_restaurant", "mediterranean_restaurant",
"italian_restaurant"]`); base theme features get their class and its group (`["waterway", "river"]`).
Two stock requests use them:

- `categories=italian_restaurant` filters `/v1/nearby`, `/v1/search` and `/v1/autocomplete`.
  `/v1/reverse` rejects it.
- `/v1/search/structured?venue=restaurant&locality=Vaduz` matches `venue` against categories as well
  as names. The id must be exact: lower case, singular, with underscores.

In Liechtenstein, `/v1/nearby` over the whole country found every venue of each category tried, and the
structured search found every one in the town for 14 of 16 pairs of category and town (the other two
hit the 40-result limit):

| Liechtenstein | Restaurant | Italian restaurant | Hotel | Pharmacy | Bakery | Bank |
|---|---|---|---|---|---|---|
| `categories=`, whole country | 114 | 22 | 29 | 6 | 9 | 2 |
| Before, with only the broad category | 114 | 0 | 29 | 0 | 0 | 0 |
| Structured search, Vaduz | 30 of 30 | 6 of 6 | 8 of 8 | 1 of 1 | 2 of 2 | 2 of 2 |

Overture files bakeries under the broad category `casual_eatery`, which is why `bakery` found nothing
before.

### Which town is this point in?

Nominatim answers this with `/reverse?zoom=10`. Pelias answers with `/v1/reverse?layers=coarse` or
`layers=locality`, and falls back to the town when nothing else is within 1 km. Its stock
point-in-polygon service reads the division areas we write, so it only finds towns that have an area:

| Share of the land with a town area | |
|---|---|
| Netherlands | 100% (hamlets are points, inside villages) |
| Japan | 100% |
| Slovakia | 100%, as `localadmin`: ask for `layers=coarse`, not `locality` |
| UK | 62%, but many of these are parishes rather than towns, such as "Castle" in central Cardiff. Elsewhere the answer is the county |

In the Netherlands it loads in under a second in 340 MB. For 1,663 random addresses it gave the same
town, municipality, province and country as the search index. Town results are labelled
`whosonfirst`, and `/v1/place` cannot look them up; `division_ids.parquet` maps their ids back.

### Harder countries

Right address first, for 500 or 1,000 lookups written the way the column says:

| | Nominatim | Pelias | Photon |
|---|---|---|---|
| Liechtenstein | 99.8% | 99.7% | 100% |
| Slovakia, villages without streets: "Vlky 99" | 99.4% | 96.1% | 99.8% |
| Slovakia, street number only: "Mierová 171" | 98.1% | 96.6% | 82.3% |
| Slovakia, full number: "Mierová 18717/171" | 100% | 2.3% | 98.4% |
| Tokyo, with separators: "丸の内一丁目 9, 千代田区" | 89.6% | 66.0% | 97.6% |
| Tokyo, written together: "東京都千代田区丸の内一丁目9" | 0% | 0% | 0% |
| The same with a space before the number | 97.6% | not tested | not tested |

The UK has no Overture addresses, so these 500 lookups use what its places say about themselves. First
result within 200 m of the place:

| UK | Nominatim | Pelias | Nominatim with [OSM addresses](#addresses-from-openstreetmap-where-overture-has-none) |
|---|---|---|---|
| Postcode: "B74 4NX" | 77% | 94% | 79% |
| Business name and town | 92% | 73% | 92% |
| House number, street and town | 45% | 26% | 62% |

Postcode points are derived from these same places, so that row is somewhat flattering.

In Slovakia and Tokyo the weak spots come from how each engine reads queries, not from missing
records: reverse geocoding returned the right record every time there. [docs/findings.md](docs/findings.md) has the causes.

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

[docs/features.md](docs/features.md) shows which geocoding features work, which are missing, and whether Overture has the data.
See [docs/findings.md](docs/findings.md) for limitations and what upstream support would fix, and
[ROADMAP.md](ROADMAP.md) for what comes next.

## Updating to a new Overture schema

```bash
uv lock --upgrade-package overture-schema && uv sync
uv run python tools/generate_types.py                    # then review the diff
uv run pytest
```

Only columns listed in `columns.py` are generated, so a diff means something we read has changed.

## License

The code is [MIT](LICENSE). `docker/bootstrap.py` runs inside the Nominatim container and calls
Nominatim's own Python code, which is GPL-3.0-or-later. The data keeps its own licenses: see
[Overture's attribution page](https://docs.overturemaps.org/attribution/).
