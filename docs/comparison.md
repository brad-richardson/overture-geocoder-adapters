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
  3,249 more checks in France and 11 more in Germany. For France, Pelias is also counted on
  exactly the checks Nominatim ran, which is the figure to compare.
- Germany's Overture build fills addresses from OpenStreetMap where Overture has none (2.6M,
  mostly Bavaria). France's is Overture only, and leaves out the overseas départements: their
  addresses say FR but their divisions have their own codes (see [gaps.md](gaps.md)).
- A 20-core, 62 GB machine shared with other work, so times are approximate.

## France

| | Overture → Nominatim | OSM → Nominatim | Overture → Pelias |
|---|---|---|---|
| Checks passed, the same 8,994 | 5,619 (62%) | 4,113 (46%) | 6,091 (68%) |
| With the 3,249 checks that have a focus point | skipped | skipped | 8,406 of 12,242 (69%) |
| Import | 2 h 31 min | 2 h 9 min | 35 min |
| Database or index | 76 GB | 106 GB | 17.8 GB |
| Peak memory | 26.8 GiB, including file cache | 10.7 GiB | 12.2 GiB (Elasticsearch) |

Failures by test file, on the same 8,994 checks:

| File | Overture → Nominatim | OSM → Nominatim | Overture → Pelias |
|---|---|---|---|
| addresses | 1,661 | 3,210 | 1,458 |
| addresses, fuzzy | 626 | 626 | 566 |
| public buildings' addresses | 552 | 535 | 327 |
| postal relays' addresses | 145 | 180 | 172 |
| from user input | 100 | 101 | 81 |
| typos | 40 | 40 | 36 |
| towns and regions (`test_admin`) | 33 | 13 | 34 |
| culture buildings and their POIs | 78 | 66 | 70 |
| other POIs, theatres, tourism | 56 | 48 | 71 |
| everything else | 84 | 62 | 88 |
| **total** | **3,375** | **4,881** | **2,903** |

Overture's lead is house numbers: OpenStreetMap lacks many rural ones. For "11 Rue de la Caverne
Bernardswiller" it returns only the street, while Overture has the house. OpenStreetMap does
better on towns. Pelias, from the same Overture data, fails 203 fewer addresses than Nominatim
and 225 fewer public buildings' addresses, but more theatres, tourist sites and other POIs (71 to 56).

### Some checks cannot be passed

All three scores are low partly because some checks are wrong. We sorted a random 150 of Pelias's
1,458 address failures and 150 of its 327 public-building failures by cause, before any change was
made and without removing any check. A quarter of the address failures (38, 95% interval 19–33%)
and a fifth of the building failures (32, 16–29%) are checks that no engine should pass:

- postcodes that lost their leading zero ("3110" for 03110);
- communes merged or renamed since the check was written (Olonne-sur-Mer, Malesherbes, Segré);
- Cedex postcodes that no address uses;
- building checks without a house number that expect a point within 100 m.

From the sample, between 330 and 930 of the 8,994 checks are of this kind. The lower figure counts
only the sorted files; the upper also assumes the unsorted files (fuzzy addresses, postal relays,
POIs) have as many as the address file at most. So no engine can score more than about 90–96%. If
these checks fail in every engine, as a wrong postcode must, the score on the sound checks is likely
to be:

| | Overture → Nominatim | OSM → Nominatim | Overture → Pelias |
|---|---|---|---|
| Measured, all 8,994 | 62% | 46% | 68% |
| On the sound checks, likely range | 65–70% | 48–51% | 70–76% |

The ranking does not change. The checks stay in every count above.

Of the rest of Pelias's sampled failures, 35% of addresses are missing from Overture, and from
France's own address base (BAN) too: for each sampled address, BAN's geocoder finds the street but
not the number. 36% are written another way, such as "Rue Florimont" and "Rue du Florimont". 2%,
and 3% of public buildings, were faults in this adapter, since fixed.

### Pelias after the fixes

Pelias was rebuilt with the three fixes the failure sample pointed to:
- France's arrondissements, which Overture types `localadmin`, are now Pelias's `county`;
- a town gets the postcode most of its addresses use;
- a city that is only a point gets its county's area, and districts inside it become boroughs.

| | Overture → Pelias, before | after the fixes |
|---|---|---|
| Checks passed, the same 8,994 | 6,091 (68%) | 6,160 (68%) |
| With the 3,249 checks that have a focus point | 8,406 of 12,242 (69%) | 8,475 of 12,242 (69%) |
| Build, then import | 11 min, then 35 min | 21 min, then 47 min |
| Peak memory | 12.2 GiB (Elasticsearch) | 10.1 GiB (Elasticsearch) |

Failures on the same 8,994 checks, where they changed: addresses 1,458 → 1,407, public buildings'
addresses 327 → 317, postal relays' addresses 172 → 165, from user input 81 → 80; total 2,903 →
2,834. 101 checks got better and 32 worse:

- **59 are ties, 37 better and 22 worse.** For "2 Rue des Rosiers 61250", Damigny, Lonrai and
  Condé-sur-Sarthe all have that address with that postcode, and Pelias scores them the same. The
  rebuilt index puts them in another order, so these 15 net checks are chance, not a fix.
- **41 better: a street and a town that is also an arrondissement** ("20 Rue des Coquelicots
  Strasbourg", Caen, Lille, Le Mans, Cambrai). Pelias had matched the town name to the
  arrondissement and searched all of it. No check got worse from this change.
- **13 better, 5 worse: a street and a postcode, where the address now takes the smaller town
  around it.** The rule was made for Germany's Verbandsgemeinden. In France it gives the former
  communes inside a merged one. Most of the 13 expect such a former commune, as the checks predate
  the mergers (Malesherbes, Segré, Percy); the 5 expect the larger town (Gap, not Romette;
  Héricourt, not Bussurel).
- **15 others, 10 better and 5 worse.** The better ones are fuzzy spellings, public buildings and
  a town hall. The worse ones are a postcode Overture's Grenoble does not use (38000), a street
  Overture names differently, a misspelled town, a theatre and a public building.

The towns did not gain from their postcode: Pelias answers a search for a town alone from its
placeholder service, which has no postcodes. Searches that go through Elasticsearch, and Nominatim,
can use it.

## Germany

"Town points" is the build that keeps a town's point beside its area (see below). Pelias is the
build before its city fix; its 11 extra checks all fail, so it passes 221 of these 408 too (54%).

| | Overture → Nominatim | with town points | OSM → Nominatim | Overture → Pelias |
|---|---|---|---|---|
| Checks passed | 238 of 408 (58%) | 231 of 408 (57%) | 298 of 408 (73%) | 221 of 419 (53%), a larger set |
| Import | 2 h 40 min | 4 h 25 min, on a busy server | 2 h 45 min | 31 min |
| Database or index | 74 GB | 74 GB | 107 GB | 15 GB |
| Peak memory | not logged | 26.0 GiB | 12.3 GiB | 9.1 GiB (Elasticsearch) |

Failures by file:

| File | Overture → Nominatim | with town points | OSM → Nominatim | Overture → Pelias |
|---|---|---|---|---|
| towns | 59 | 13 | 23 | 10 |
| villages | 24 | 9 | 8 | 12 |
| cities | 18 | 46 | 13 | 5 |
| regions | 4 | 4 | 0 | 4 |
| train stations | 19 | 55 | 37 | 94 |
| from user input | 20 | 24 | 11 | 28 |
| Hannover house numbers | 13 | 13 | 6 | 14 |
| autocomplete | 6 | 6 | 6 | 7 |
| location bias | 0 | 0 | 0 | 10 |
| everything else | 7 | 7 | 6 | 14 |
| **total** | **170** | **177** | **110** | **198** |

Germany's suite is mostly places. 89 of Overture's 170 Nominatim misses were towns found at the
middle of their boundary, not at the town centre, because a town with an area lost its point.
Keeping the point fixed 46 towns and 15 villages, but broke 33 cities and 37 main stations: where
Overture's city is a point and its area a county or state with the same Wikidata id (Dortmund,
Berlin), the county got a point of its own, so Nominatim no longer linked it to the city's point,
and city districts that Overture types as towns ("Innenstadt West") became the station's city.
Both are fixed in the build (ff3217f) but not yet measured: a Germany import takes 3 to 4 hours.
Pelias fails stations because most big German cities have no town area (see
[gaps.md](gaps.md#divisions-towns)); its build now borrows the county's area, measured below.
