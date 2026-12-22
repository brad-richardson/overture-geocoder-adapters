# Overture and OpenStreetMap in the same geocoders

The public [geocoder-tester](https://github.com/geocoders/geocoder-tester) suites for Germany and
France, run against Nominatim loaded from Overture, a stock Nominatim loaded from OpenStreetMap for
the same country, and Pelias loaded from Overture.

## How these were run

- Overture release 2026-11-18.0 through this adapter. OpenStreetMap extracts from Geofabrik,
  16 and 17 December 2026, through stock `mediagis/nominatim:5.3.3`. Neither Nominatim has
  Wikipedia importance, so neither gets that help with ranking.
- geocoder-tester 5384d15 with `--loose-compare`. One local change: Pelias's `locality` is read
  as the city when `city` is absent, so Pelias is not failed for naming the town in another field.
- **Pelias ran more checks than Nominatim.** geocoder-tester skips checks that carry a focus point
  when it talks to Nominatim, which has no location bias. Pelias runs them, so its totals include
  3,249 more checks in France and 11 more in Germany. Its pass rate is not directly comparable
  with Nominatim's until it is counted on the same checks.
- Germany's Overture build fills addresses from OpenStreetMap where Overture has none (2.6M,
  mostly Bavaria). France's is Overture only, and leaves out the overseas départements: their
  addresses say FR but their divisions have their own codes (see [gaps.md](gaps.md)).
- A 20-core, 62 GB machine shared with other work, so times are approximate.

## France

| | Overture → Nominatim | OSM → Nominatim | Overture → Pelias |
|---|---|---|---|
| Checks passed | 5,619 of 8,994 (62%) | 4,113 of 8,994 (46%) | 8,406 of 12,242 (69%), a larger set |
| Import | 2 h 31 min | 2 h 9 min | 35 min |
| Database or index | 76 GB | 106 GB | 17.8 GB |
| Peak memory | 26.8 GiB, including file cache | 10.7 GiB | 12.2 GiB (Elasticsearch) |

Failures by test file (Pelias counts include its extra checks):

| File | Overture → Nominatim | OSM → Nominatim | Overture → Pelias |
|---|---|---|---|
| addresses | 1,661 | 3,210 | 2,188 |
| addresses, fuzzy | 626 | 626 | 752 |
| public buildings' addresses | 552 | 535 | 327 |
| postal relays' addresses | 145 | 180 | 172 |
| from user input | 100 | 101 | 81 |
| typos | 40 | 40 | 36 |
| towns and regions (`test_admin`) | 33 | 13 | 34 |
| culture buildings and their POIs | 78 | 66 | 70 |
| other POIs, theatres, tourism | 56 | 48 | 71 |
| everything else | 84 | 62 | 105 |
| **total** | **3,375** | **4,881** | **3,836** |

Overture's lead is house numbers: OpenStreetMap lacks many rural ones. For "11 Rue de la Caverne
Bernardswiller" it returns only the street, while Overture has the house. OpenStreetMap does
better on towns.

## Germany

Without the town fix described below:

| | Overture → Nominatim | OSM → Nominatim | Overture → Pelias |
|---|---|---|---|
| Checks passed | 238 of 408 (58%) | 298 of 408 (73%) | 221 of 419 (53%), a larger set |
| Import | 2 h 40 min | 2 h 45 min | 31 min |
| Database or index | 74 GB | 107 GB | 15 GB |
| Peak memory | not logged | 12.3 GiB | 9.1 GiB (Elasticsearch) |

| File | Overture → Nominatim | OSM → Nominatim | Overture → Pelias |
|---|---|---|---|
| towns | 59 | 23 | 10 |
| villages | 24 | 8 | 12 |
| cities | 18 | 13 | 5 |
| regions | 4 | 0 | 4 |
| train stations | 19 | 37 | 94 |
| from user input | 20 | 11 | 28 |
| Hannover house numbers | 13 | 6 | 14 |
| autocomplete | 6 | 6 | 7 |
| location bias | 0 | 0 | 10 |
| everything else | 7 | 6 | 14 |
| **total** | **170** | **110** | **198** |

Germany's suite is mostly places. 89 of Overture's 170 Nominatim misses were towns found at the
middle of their boundary, not at the town centre, because a town with an area lost its point.
The build now keeps the point and lets Nominatim link the two; the Germany run with that fix is
in progress. Pelias fails stations because most big German cities have no town area (see
[gaps.md](gaps.md#divisions-towns) and the roadmap).
