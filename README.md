# overture-geocoder-adapters

> **Prototype.** Not a service, and not an official Overture Maps Foundation project.

Load data that follows the [Overture schema](https://docs.overturemaps.org/schema/) into an
**unmodified** [Nominatim](https://nominatim.org) or [Pelias](https://pelias.io): Overture's own
releases, your own data, or both. There is no OSM file or OSM-format conversion involved, and Pelias
runs without Who's On First data.

The project maintains an open adapter. It does not run a geocoder or serve anyone's data.

## Try it

Needs Docker and [uv](https://docs.astral.sh/uv/).

```bash
uv run python examples/fetch.py LI                       # public Overture data, a few MB
uv run python examples/make_acme.py                      # made-up customer data
uv run overture-geocoder-adapters build examples/liechtenstein.toml
docker compose up -d                                     # stock mediagis/nominatim:5.3.3
curl 'http://127.0.0.1:8180/search?q=Acme+Testladen&format=jsonv2&extratags=1'
```

The result's `extratags` hold the original record: `overture:id = acme-store-0001`,
`overture:source = acme`.

After changing inputs, run `docker compose down -v` before `up` to import again.

### Pelias

```bash
uv run overture-geocoder-adapters build examples/liechtenstein.toml --target pelias
docker compose -f compose.pelias.yml up -d               # stock Pelias images
curl 'http://127.0.0.1:4180/v1/search?text=Acme+Testladen+Schaan'
```

`up` repeats the import every time. To restart a loaded stack, `docker start` its elasticsearch,
libpostal, placeholder and api containers instead.

### A whole country

```bash
uv run python examples/fetch.py NL                       # about 1 GB
uv run overture-geocoder-adapters build examples/netherlands.toml --out build-nl
LOAD=./build-nl THREADS=10 PG_SHARED=4GB PG_MAINTENANCE=4GB PG_CACHE=16GB docker compose -p nominatim-nl up -d
```

For Pelias, set `PROJECT`, `PORT`, `LOAD` and `ES_HEAP=4g` in the same way.

## How it works

1. **Validate.** Each source is checked against the Overture columns we need. Missing optional
   columns are fine. Schema errors stop the build before any import starts. The column types are
   generated from [Overture's published models](https://pypi.org/project/overture-schema/).
2. **`sql/profile.sql`** turns the inputs into plain geocoding records. It knows nothing about
   Nominatim, so other geocoders can reuse it.
3. **`sql/nominatim.sql`** maps those records to Nominatim's input table. `docker/` then prepares
   the database and runs `nominatim import --continue load-data`.
4. **`sql/hierarchy.sql`** and **`sql/pelias.sql`** work out which divisions contain each record
   (divisions themselves use the hierarchy Overture publishes), then write a file for the standard CSV importer and one to build Placeholder, the Pelias service
   that resolves town names.

Sources can be GeoParquet paths or any DuckDB `query`. `setup` statements can attach a database
such as Postgres (not tested yet). Any string id works; GERS ids are not required. Later sources
replace earlier ones with the same id.

## Results, Overture 2026-11-18.0

| | Liechtenstein | Netherlands |
|---|---|---|
| **Nominatim** records | 18,388 | 12,544,115 |
| Transform | 1 s | 32 s, 9.1 GB peak memory |
| Import | 13 s | 58 min |
| Database | 112 MB | 23 GB |
| Right address first, of 1,000 | 998 | 1,000 (995 with postcode) |
| Search time, median / p95 | 18 / 39 ms | 22 / 62 ms |
| **Pelias** records | 16,346 | 11,514,847 |
| Transform | 2 s | 101 s, 11.6 GB peak memory |
| Import | 1 s | 14 min |
| Index | 5.5 MB | 3.8 GB |
| Right address first, of 1,000 | 997 | 1,000 (1,000 with postcode) |
| Search time, median / p95 | 6 / 11 ms | 10 / 17 ms |

`tests/known_item.py` looks up loaded addresses by their own text. This shows the adapter is
faithful; it is **not** an accuracy benchmark, because real queries have typos and missing parts.
"Right" means the same street, number and town: when several flats share an address, either engine
may return a different flat. In the Netherlands that happened for about 19% of queries.

Netherlands times are from a 20-core, 62 GB machine that was running both imports and other work at
once, so treat them as rough upper bounds. Pelias has fewer records because it stores one per
street, not one per road segment.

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
