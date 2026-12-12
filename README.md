# overture-nominatim (prototype)

Load data that follows the [Overture schema](https://docs.overturemaps.org/schema/) into an
**unmodified** [Nominatim](https://nominatim.org): Overture's own releases, your own data, or both.
There is no OSM file or OSM-format conversion involved.

The project maintains an open adapter. It does not run a geocoder or serve anyone's data.

## Try it

Needs Docker and [uv](https://docs.astral.sh/uv/). Put Overture extracts in `data/`, then:

```bash
duckdb < examples/make_acme.sql                          # made-up customer data
uv run overture-nominatim build examples/liechtenstein.toml
docker compose up -d                                     # stock mediagis/nominatim:5.3.3
curl 'http://127.0.0.1:8180/search?q=Acme+Testladen&format=jsonv2&extratags=1'
```

The result's `extratags` hold the original record: `overture:id = acme-store-0001`,
`overture:source = acme`.

After changing inputs, run `docker compose down -v` before `up` to import again.

## How it works

1. **Validate.** Each source is checked against the Overture columns we need. Missing optional
   columns are fine. Schema errors stop the build before any import starts.
2. **`sql/profile.sql`** turns the inputs into plain geocoding records. It knows nothing about
   Nominatim, so other geocoders can reuse it.
3. **`sql/nominatim.sql`** maps those records to Nominatim's input table.
4. **`docker/`** prepares the database and runs `nominatim import --continue load-data`.

Sources can be GeoParquet paths or any DuckDB `query`. `setup` statements can attach a database
such as Postgres (not tested yet). Any string id works; GERS ids are not required. Later sources
replace earlier ones with the same id.

## Result: Liechtenstein, Overture 2026-11-18.0

27,118 records; Nominatim import 16 s; 136 MB database. `tests/known_item.py` looks up 1,000
loaded addresses by their own text: 998 are the first result, and reverse geocoding returns the
exact record for all 1,000. This shows the adapter is faithful. It is not an accuracy benchmark.

See [docs/findings.md](docs/findings.md) for limitations and what upstream support would fix.
