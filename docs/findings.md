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

## What Pelias would need

The CSV importer already accepts string ids, custom sources and a ready-made hierarchy, so it needs
far fewer workarounds than Nominatim.

| Gap | What we do today | Upstream change |
|---|---|---|
| Placeholder only takes integer ids and labels every town `whosonfirst` | Hash division ids; write `division_ids.parquet` to map them back. **Town results carry the wrong source** | String ids and a configurable source |
| Placeholder's build input is undocumented Who's On First JSON | Write that JSON from Overture divisions | A documented input format |
| The CSV importer has no unit field, though the Pelias data model does | Units are dropped (2.0M Dutch addresses have one) | Pass `unit` through |
| No postcode records in Overture | "1012LG Amsterdam" finds nothing (Nominatim derives postcodes from addresses) | None; could be derived here |

Without Placeholder, Pelias ignores the town when it ranks addresses, so repeated street names tie.
Some invented names parse badly: "Acme Campusweg 2, Schaan" is read as a business called "Acme",
while "2 Acme Campusweg, Schaan" works.

## Overture data

- 416,365 Dutch addresses (4.2%) have no postcode, all from BAG Light. 232,354 of them share a street,
  number and town with a record that has one.
- Town names can differ between addresses and divisions ("Gamprin-Bendern" vs "Gamprin"). The Pelias
  target learns such names when at least 90% of the addresses using one lie in a single locality.
- The top "Rijksmuseum" place has the right street address, but its point is about 2 km away.

- The addresses and transportation themes disagree on some street names ("Allmeindstrasse" vs
  "Almeindstrasse"), and some address streets have no road nearby. In Liechtenstein, 287 of 12,966
  addresses had no road with a matching name within about 1 km. `profile.sql` flags these.
- A division's point can fall outside every land polygon (Zeeland and six Dutch coastal counties), and
  many hamlets have only a point. The published `hierarchies` column connects both to their parents.
- Municipalities can be `region` divisions, so admin levels need per-country settings.

## Not handled yet

- "Restaurant in Vaduz" returns nothing: Nominatim needs a phrase list for Overture categories.
- Names that apply to only part of a segment are skipped.
- A division's curated label point is dropped when it also has an area. When Nominatim links a
  town to its municipality, only the municipality's id is returned.
- Duplicates across sources with different ids are kept.
- Base theme features (land, water, infrastructure) are not loaded.
- Updates: each change is a full re-import.
- Scale: the Netherlands is the largest area run. A planet has not been tried.
- Countries whose addresses are sparse or use blocks instead of streets have not been tried.
