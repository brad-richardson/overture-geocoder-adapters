# Findings

## What Nominatim would need for supported external data

Each item is something this prototype ran into with 5.3.3.

| Gap | What we do today | Upstream change |
|---|---|---|
| Table setup is tied to the osm2pgsql step | Call internal setup functions from `docker/bootstrap.py` | A way to set up the database without an OSM file |
| `place` is internal and changes (a `categories` column is on the development branch) | Pin to 5.3 and refuse other versions | A documented, versioned input format |
| Ids must be integers with type N, W or R | Hash string ids to 53 bits; return the original in `extratags` | String external ids in results and `/lookup` |
| Responses always say "Data © OpenStreetMap contributors" | Nothing. **It is wrong for this data** | Configurable attribution |
| Importance comes from Wikipedia or a default | Overture confidence and population are stored but do not affect ranking | Accept an importance value per record |

The insert trigger has an `osm_type = 'X'` branch for external records, but nothing else uses it,
and the standard load does not copy the rank columns it would need.

## Overture data

- The addresses and transportation themes disagree on some street names ("Allmeindstrasse" vs
  "Almeindstrasse"), and some address streets have no road nearby. In Liechtenstein, 287 of 12,966
  addresses had no road with a matching name within about 1 km. `profile.sql` flags these.
- Municipalities can be `region` divisions, so admin levels need per-country settings.

## Not handled yet

- "Restaurant in Vaduz" returns nothing: Nominatim needs a phrase list for Overture categories.
- Names that apply to only part of a segment are skipped.
- A division's curated label point is dropped when it also has an area. When Nominatim links a
  town to its municipality, only the municipality's id is returned.
- Duplicates across sources with different ids are kept.
- Base theme features (land, water, infrastructure) are not loaded.
- Updates: each change is a full re-import.
- Scale: only Liechtenstein has been run.
