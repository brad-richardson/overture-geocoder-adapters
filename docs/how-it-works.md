# How it works

1. **Validate.** Each source is checked against the Overture columns we need. Missing optional
   columns are fine. Schema errors stop the build before any import starts. The column types are
   generated from [Overture's published models](https://pypi.org/project/overture-schema/).
2. **`sql/profile.sql`** turns the inputs into plain geocoding records. It knows nothing about
   Nominatim, so other geocoders can reuse it. Street and town names written in capitals or lower
   case get ordinary capitals ("VIA DELL'ORTO" becomes "Via dell'Orto"), and placeholder names
   such as "CALLE NINGUNO" are dropped ([gaps.md](gaps.md#addresses)).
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
[Postgres tables](guide.md#from-postgres), and address sources can be
[OpenStreetMap files](guide.md#addresses-from-openstreetmap-where-overture-has-none). Any string id works; GERS ids are not required. Later sources
replace earlier ones with the same id.

## Updating to a new Overture schema

```bash
uv lock --upgrade-package overture-schema && uv sync
uv run python tools/generate_types.py                    # then review the diff
uv run pytest
```

Only columns listed in `columns.py` are generated, so a diff means something we read has changed.
