# Geocoding features: supported, missing, and in Overture or not

What the adapters support today with stock Nominatim 5.3.3, Pelias and Photon 1.3.0, against Overture release
2026-11-18.0.

- **Yes**: works with these adapters, and was checked on loaded data.
- **Partial**: works with a limit, given in the last column.
- **No**: not supported yet.
- **Not tested**: should work, but nobody has checked.

## Forward search

| Feature | Nominatim | Pelias | Photon | In Overture today | Missing, and why |
|---|---|---|---|---|---|
| Addresses: number, street, town | Yes | Yes | Yes | Partial: 41 countries | The UK, India, South Korea, Sweden, Ireland, Turkey, Indonesia and Bavaria have no addresses. OpenStreetMap's can fill the gaps as an option |
| Addresses without a street ("Vlky 99") | Yes | Yes | Yes | Yes | |
| Postcodes | Yes, derived | Yes, derived | Not tested | Partial: on addresses only, and many countries have none | Overture has no postcode areas or points, so they are derived from the addresses or places that use them |
| Flat or unit numbers | No | No | No | Yes (`unit`) | The geocoders: Nominatim has no unit field, and Pelias's CSV importer drops it |
| Interpolated house numbers | No | No | No | No | Overture has address points, not number ranges along streets |
| Places and businesses by name | Yes | Yes | Yes | Yes | |
| Categories: "restaurant in Vaduz" | In testing | Partial | Not tested | Yes (taxonomy) | Pelias finds categories only by their Overture id ("italian_restaurant"), with the `categories` filter or a structured search (`venue=restaurant&locality=Vaduz`). Its free-text search matches names only |
| Towns and other divisions | Yes | Yes | Yes | Yes | |
| Streets | Yes | Yes | Yes | Yes | |
| Road numbers: "A2" | Yes | Yes | No | Partly (`routes`) | Photon ignores Nominatim's `ref`. Numbers without letters ("401") are skipped, because they look like house numbers. Overture's `routes` come from OSM route relations only, so a number tagged only on the road itself is missing: none of Corsica's numbered roads ("D 69") have one, and a third of Dorset's ("A35") |
| Rivers, lakes, parks, stations, peaks | Yes | Yes | Yes | Yes (base theme) | |
| Bridges, towers, artwork, piers | Yes | Yes | Yes | Yes (base theme) | Bridges named after their road are left out: the road covers them |
| Named buildings | Yes | Yes | Yes | Partial: few buildings have a name | Left out where a place with the same name is nearby |
| Translated names: "Rhine" | Yes | Partial | Not tested | Yes | Pelias returns translations but does not search them |
| Alternative and short names | Yes | Yes | Yes | Yes | |
| Search as you type | No | Yes | Yes | n/a | Nominatim has no autocomplete. Photon adds it on the same database |
| Typos | No | Not tested | Yes | n/a | |
| Japanese addresses written without spaces | No | No | No | Yes | How each engine splits the query, not the data |

## Reverse geocoding

| Feature | Nominatim | Pelias | Photon | In Overture today | Missing, and why |
|---|---|---|---|---|---|
| Nearest address, street or place | Yes | Yes | Not tested | Yes | |
| Town for a point | Yes | Partial | Not tested | Partial: divisions include town areas, but some towns are only points | Pelias finds only towns with an area. They cover all the land in the Netherlands, Japan and Slovakia, but in the UK only 21,928 of 50,183 localities have one (869 of 1,589 towns, 1,660 of 20,702 hamlets), and 12,558 of those areas are parishes or communities typed as localities, so central Cardiff would get "Castle". See [findings.md](findings.md). Nominatim works out towns itself. Pelias labels its results `whosonfirst` |
| Town, county and country of each result | Yes | Yes | Yes | Yes | |

## Running a service

| Feature | Nominatim | Pelias | Photon | In Overture today | Missing, and why |
|---|---|---|---|---|---|
| Your own data merged with Overture's | Yes | Yes | Yes | n/a | |
| Original ids in results | Partial | Yes | Yes | Yes (GERS ids) | Nominatim returns them in `extratags`, but `/lookup` needs its own integer ids. `id_map.parquet` maps them |
| Ranking by importance | No | Yes | No | Partial: confidence, population, Wikidata | Nominatim ranks by Wikipedia links it does not have here. Photon uses Nominatim's ranking |
| Complete attribution in responses | No | Not tested | Not tested | n/a | Nominatim always says "Data © OpenStreetMap contributors", without Overture and the address sources. See [licenses.md](licenses.md#the-credit-to-show) |
| Updates without a full re-import | Yes | Yes | Partial | Yes: stable GERS ids and a changelog with each release | `diff` compares two builds, so it works for any source. Photon 1.3.0 never deletes in an update |
| Larger areas | Partial | Partial | Partial | Yes | The largest runs are Germany and France (Nominatim and Pelias; France is 33.2M Pelias records). Photon has been run on Liechtenstein, Slovakia and Tokyo. A planet has not been tried |

[gaps.md](gaps.md) lists what is missing in Overture and the geocoders, [findings.md](findings.md) explains the
workarounds and what upstream changes would remove them, and
[ROADMAP.md](../ROADMAP.md) lists what comes next.
