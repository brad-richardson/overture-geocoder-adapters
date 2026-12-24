# Findings

## What Nominatim would need for supported external data

Each item is something this prototype ran into with 5.3.3.

| Gap | What we do today | Upstream change |
|---|---|---|
| Without osm2pgsql's property table, Nominatim assumes its old table layout and fails on waterways that are areas | Create that table with `db_format` 2 | Assume the current layout when the tables use it |
| Table setup is tied to the osm2pgsql step | Call internal setup functions from `docker/bootstrap.py` | A way to set up the database without an OSM file |
| `place` is internal and changes (a `categories` column is on the development branch) | Pin to 5.3 and refuse other versions | A documented, versioned input format |
| Ids must be integers with type N, W or R | Hash string ids to 53 bits; return the original in `extratags` | String external ids in results and `/lookup` |
| Responses always say "Data © OpenStreetMap contributors" | Nothing. **It is incomplete for this data:** Overture and the address sources are missing | Configurable attribution |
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
| The point-in-polygon service reads only a Who's On First SQLite database, and the API labels its answers `whosonfirst` | Write the two tables it reads (`geojson`, `spr`). **Town results from reverse geocoding carry the wrong source, and `/v1/place` cannot find them** | A documented input and a configurable source |
| The CSV importer has no unit field, though the Pelias data model does | Units are dropped (2.0M Dutch addresses have one). Slovak "18717/171" is also read as unit 18717, so it finds nothing | Pass `unit` through |

Without Placeholder, Pelias ignores the town when it ranks addresses, so repeated street names tie.
Some invented names parse badly: "Acme Campusweg 2, Schaan" is read as a business called "Acme",
while "2 Acme Campusweg, Schaan" works.

## What Photon would need

Photon imports our Nominatim database as it is and returns the original ids through `-extra-tags`, so
there is no Photon-specific code here. It stores a Slovak "298/112" as one number, so "112" alone
fails when the street name also has a generic word ("Hlavná ulica 112"). It also ignores Nominatim's
`ref` names, so road numbers such as "A2" are not found.

## Japanese queries

Overture's Japanese addresses fit well: 93% of their "streets" are neighbourhoods that Overture also has
as divisions, and reverse geocoding works. Queries are the problem. Addresses are normally written
without separators, and none of the three engines finds "東京都大田区西糀谷三丁目17".

- **Nominatim** splits off the prefecture and city but not the block number. A space before the
  number takes 500 Tokyo lookups from 0 found to 488, so a small change to its Japanese query
  splitter would too. It also splits after 町, so a query starting with 小杉御殿町二丁目 fails.
- **Pelias** often reads the block number as part of the neighbourhood name.

## Overture data

- Only 41 countries and territories have addresses. The UK, India, South Korea, Sweden, Ireland, Turkey
  and Indonesia have none, and Bavaria is missing from Germany.
- Italy, Japan, Taiwan, Colombia, Chile, New Zealand and Serbia have addresses but no postcodes. 21% of German
  addresses have one.
- 7.0M addresses have a number but no street, mostly villages in Poland, Czechia, Slovakia and the Baltics.
  They are attached to their town.
- 34M addresses have no house number, mostly in Brazil and Mexico. They are skipped.
- Overture has no postcode features. Nominatim derives its own. For Pelias we take the middle of the
  addresses that use a postcode, or of the places where a country's addresses have none.
- Pelias reads "1012 LG" on its own as house 1012 on a street called LG. "1012LG" and "1012 LG Amsterdam" work.
- UK places alone give 939,021 postcodes. Compared with other places sharing a postcode, a place is
  typically 40 to 65 m from their middle, and 90% are within about 1.2 km.
- Slovakia is the only country with combined house numbers ("298/112": building, then street number).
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
- Rivers come in pieces: the Maas is 112 records in the Netherlands and the Dommel 58. Pieces with the
  same name within about 2 km are joined. Bus stops are usually one record per side of the road, plus
  a separate stop position.
- Schools, campsites, parks and stadiums are in both the base and places themes, often with different
  names. Between 23% and 52% of the base records for schools, campsites, golf courses and stadiums
  have a place with the same name nearby. Parks are loaded from both, so some appear twice.
- Municipalities can be `region` divisions, so admin levels need per-country settings.
- In the UK, 28,255 of 50,183 localities are points only, including Cardiff, Swindon and most towns.
  Another 12,558 localities have no class but do have an area. They appear to be parishes, Welsh
  communities and Northern Irish townlands ("Chard Town", "Castle" in central Cardiff), which would
  fit `localadmin` better. Towns are not linked to these areas: of 720 point-only towns, 159 lie in
  one and 74 nearly share its name, and Cardiff, Swindon and Birmingham lie in a council area of the
  same name typed `county`. Reverse geocoding in Pelias would therefore answer "Castle" in central
  Cardiff (not yet run on the UK).

## Not handled yet

- Category search phrases are English, generated from Overture's category names. Other languages
  need a phrase file in the config.
- Names that apply to only part of a segment are skipped.
- A division's curated label point is dropped when it also has an area. When Nominatim links a
  town to its municipality, only the municipality's id is returned.
- Duplicates across sources with different ids are kept.
- A road number without letters, such as Japan's 246 or Ontario's 401, is skipped: in a search it
  looks like a house number. US numbers get their letters from the network ("I 80", "US 101").
- A long river or road has one label point, so a river that crosses many towns belongs to only one.
- Updates: Nominatim and Pelias apply a diff of two builds; Photon has to be imported again, because its
  updates never delete a place.
- Scale: a planet has not been tried. The largest runs are Germany and France (both engines; France
  is 33.2M Pelias records), compared with OpenStreetMap in [comparison.md](comparison.md).
