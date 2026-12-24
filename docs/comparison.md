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

### Pelias rebuilt again, France

France was built and imported once more with the later changes, which are listed under
[Germany](#pelias-rebuilt-again).

| | Overture → Pelias, first fixes | now | now, asked in French |
|---|---|---|---|
| Checks passed, the same 8,994 | 6,160 (68%) | 6,107 (68%) | 6,132 (68%) |
| With the 3,249 checks that have a focus point | 8,475 of 12,242 (69%) | 8,422 of 12,242 (69%) | 8,447 of 12,242 (69%) |
| Build, then import | 21 min, then 47 min | 22 min, then 39 min | |
| Peak memory | 10.1 GiB (Elasticsearch) | 11.2 GiB (Elasticsearch) | |

The score went down by 53: 86 checks got worse and 33 better. Of the 86, 53 are the check's fault and
33 are not:

| Checks | Fault | Cause |
|---|---|---|
| 28 | the check | **It expects a former commune.** The address found is right, and is now in the merged commune (Le Malesherbois, not Malesherbes; Sèvremoine, not Torfou). This is the intended effect of taking the smaller town only in Germany. The former commune is still in the record, as the neighbourhood. |
| 25 | the check | **It names no language and expects a French name.** All are in Dunkerque, whose English name in Overture is "Dunkirk", and Pelias answers in English unless asked otherwise. Asked in French, all 25 pass and no other check changes. |
| 24 | neither | **Ties.** Several towns have the same number and street, and the search has only a postcode they share, or one that Overture gives to none of them. The expected address is among the results, not first. |
| 9 | not sorted | 5 misspelled towns or cut-off postcodes, 3 public buildings and one street. |

**Without the checks at fault, for all three.** Leaving out only checks that Pelias fails would favour
Pelias. So the last row leaves out every check of these two kinds, whoever passes it: 105 that expect
a town that is no commune of that name today, and all 30 that expect Dunkerque.

| Checks passed | Overture → Nominatim, first | [now](#cities-and-their-arrondissements) | OSM → Nominatim | Overture → Pelias, now |
|---|---|---|---|---|
| All 8,994 | 5,619 (62.5%) | 5,705 (63.4%) | 4,113 (45.7%) | 6,107 (67.9%) |
| Without the 53 above: 8,941 | 5,602 (62.7%) | 5,688 (63.6%) | 4,096 (45.8%) | 6,107 (68.3%) |
| Without all 135 of both kinds: 8,859 | 5,599 (63.2%) | 5,685 (64.2%) | 4,094 (46.2%) | 6,105 (68.9%) |

Each gains between half a point and one point, and the order stays the same. The former communes cost all
three alike: of those 105 checks, OpenStreetMap passes 1, and Overture 2 in either engine. The
language costs only Pelias, as Nominatim answers with local names when no language is given. Other
faults, such as wrong postcodes, are still in these counts (see
[above](#some-checks-cannot-be-passed)).

Of the 33 better, many are ties too, so those that moved either way say little. The others include
streets found by their new postcode ("Rue du Sénéchal 59163 Condé-sur-l'Escaut") and "Parigi",
which now finds Paris by its Italian name.

### Nominatim rebuilt, France

France was built and imported into Nominatim a second time, with every fix made for
[Germany](#nominatim-after-both-fixes), including the two rules for names. A
[third import](#cities-and-their-arrondissements) adds one more rule, and a [fourth](#areas-and-their-points) has all of them.

| | Overture → Nominatim, first | second | OSM → Nominatim |
|---|---|---|---|
| Checks passed, the same 8,994 | 5,619 (62.5%) | 5,662 (63.0%) | 4,113 (45.7%) |
| Import | 2 h 31 min | 3 h 42 min, beside other work | 2 h 9 min |
| Database | 76 GB | 79 GB, 83 GB at its peak | 106 GB |
| Peak memory, including file cache | 26.8 GiB | 36.4 GiB | 10.7 GiB |

78 checks got better and 35 worse.

- **Most of the gain is towns, because they now have a postcode.** "Royan" gave the right town before,
  but without the 17200 that the check asks for. `test_admin` went from 33 failures to 12, user input from
  100 to 94, and "everything else" from 84 to 77: 34 of the 43.
- **Addresses did not change:** 1,661 failures before, 1,659 now.
- **Of the 35 worse, 27 are ties:** the same address or street in another town, often with the same postcode.
  5 give the right street but not the house, and 1 has the district in the street's name.
- **The other 2 are the Eiffel Tower.** For "tour eiffel" Nominatim can put a bus stop of that name near
  Nantes first. To it they are equally important, as neither build has Wikipedia's ranking.

### Cities and their arrondissements

**A city that shares its name with its arrondissement was not found first.** The checks hardly show this, so
we searched for all 307 arrondissements that have a town of the same name inside. For 292, "Toulouse" or
"Ajaccio" gave the middle of the arrondissement, more than 2 km from the town and typically 10 km. The first
build did the same, **and so does the one from OpenStreetMap**, also for 292: without Wikipedia's ranking,
Nominatim puts the larger area first.

**The rule.** A district with exactly the name of a town in it is now called what its country calls it:
"Arrondissement de Toulouse". There is no list of words. The name is the district's own official one in
Overture, or else the form that at least 3 others of that kind in the country have, if at least 80% agree. The
plain name is not kept beside it, as Nominatim counts every name of a place in full. "Toulouse" still finds
the arrondissement as part of its name, after the city.

Tried first on the second import's database, by renaming the 306 districts the rule applies to and taking the
old name off their streets. Then France was imported a third time, with the rule in the build.

| France | Second import | Trial | Third import, with the rule |
|---|---|---|---|
| "Toulouse" gives the town first, of 305 | 1 | 297 | 296 |
| "arrondissement de Toulouse" gives it first | 14 | 305 | 305 |
| "arrondissement Toulouse", without "de" | 0 | 1; the town for 292 | 2; the town for 291 |
| Checks passed, of 8,994 | 5,662 (63.0%) | 5,701 (63.4%) | 5,708 (63.5%) |
| Without the 135 at fault, of 8,859 | 5,642 (63.7%) | 5,681 (64.1%) | 5,688 (64.2%) |
| Searches that timed out | 0 | 0 | 0 |

The third import took 5 h 13 min with 8 cores and at most 32 GB, beside other work. The database is 78 GB, 82 GB
at its peak.

- **In the trial 39 checks got better and none worse, and all 39 pass in the third import too:** 8 cities (Toulouse, Tours, Aix-en-Provence) and 31 streets
  in a city. "10 Rue François Chénieux Limoges" gave that street in Nexon, a small
  town in the arrondissement.
- **The third import against the trial: 32 better, 25 worse, none of it from the rule.** 52 are ties: the same
  number and street in another town, or another piece of the same street, too far from the expected point. 2 more
  have no good answer in either ("31 Metz" has no street). 1 building was put on the next street, 14 m away
  rather than 13. 1 house stands on a street that two towns share. The last is Héricourt, below.
- **The 9 towns not first in the third import:** another place of that name comes first, not the arrondissement. For "Paris",
  "Vienne" and "Mayenne" it is the département, for "Clermont" a village.
- **"Paris" is by chance.** The city and the département have the same Wikidata id, and Nominatim uses that id to
  join an area to its point. In the second import it joined them crosswise, which gave the city the rank of the
  département and put it first. In the third, each got its own, and the larger one comes first. Both are the same
  area on the map, with points 2 km apart. No other French district shares an id with its town.
- **The same chance costs a few towns their label.** Where a quarter has the id of its town, the town can be
  joined to the quarter's point. "3 Chemin des Combes 70400" in Héricourt then names no town. 7 towns and
  villages are joined like this in the third import, and about as many in the second. Both are fixed in the
  fourth import, [below](#areas-and-their-points).
- **305, not 307:** counted only where the town has an area of its own in Overture.

How far it reaches elsewhere, from Overture's divisions alone, without an import:

| Districts | All | With the name of a town in them | Renamed | The town's own area, left | No agreed form, left |
|---|---|---|---|---|---|
| France, arrondissements | 320 | 307 | 306 | 0 | 1 |
| Italy, provinces | 109 | 94 | 87 | 0 | 7 |
| Spain, provinces | 50 | 34 | 34 | 0 | 0 |
| Germany, districts | 399 | 110 | 5 | 102 | 3 |

**Tried on searches in Italy.** All Italian divisions, 128,536 records and no streets, were imported with the
rule and without it, and we searched for the 94 provinces that share their name with a town.

| Italy | Without the rule | With it |
|---|---|---|
| "Perugia" gives the town first, of the 87 renamed | 0 | 87 |
| The same, of the 7 not renamed, such as "La Spezia" | 0 | 0 |
| "Provincia di Perugia", its official name, gives the province first, of 87 | 87 | 87 |

The first run gave 86: Udine's province is also called "'Udine" in Catalan, with a stray quote, which the rule
did not see as the town's name. It now ignores punctuation, accents and capitals. In France that takes one Occitan
spelling from each of 3 arrondissements and changes nothing else.

**Since then the rule also reads a district's own official name when it bends the short one** ("Provincia
dell'Aquila") or, where two languages are official, when it only comes with a language ("Provincia di Oristano").
With that, all 94 Italian towns come first, and all 94 official names give the province. In Germany it renames
Görlitz too, in Spain it corrects "Provincia de A Coruña" to "Provincia da Coruña", and in France it changes nothing.

In Germany nothing is guessed, because "Landkreis" and "Kreisfreie Stadt" are both common.

Nominatim's optional Wikipedia ranking was not tried: we found no license stated for that data, only for the
scripts that make it.

### Areas and their points

Nominatim joins an area to a point in it: first by Wikidata id, then by name. Where a quarter has its town's
id, or two hamlets have like names, it took one of them by chance. Before both it looks for the point the area
names as its label, as OpenStreetMap's areas do, and the loader now fills that in. **No guessing is needed:** area
and point come from the same Overture record. The area of a town that
Overture has only as a point ([Germany](#germany)) has none of its own and is still joined by id.

**Paris was in the way of itself.** Overture has it as a county and as a town, with the same name, id and area.
Such a district is the town recorded twice, and is now left out. In France, Germany, Italy and Spain that is
Paris and Bremen, and in the Netherlands 71 of 342 municipalities. The price: an address in Paris no longer names
a county. In Bremen it brought out [another fault](#bremen-mitte-is-part-of-bremen), since mended. "Bremen" still
gives the state.

Tried first on a part of France: all its divisions, and the streets and addresses of Paris with its surroundings and
of Haute-Saône, 1.75 million records, imported before and after.

| | Before | After |
|---|---|---|
| Areas joined to the point of another record | 116 | 0 |
| "Paris" gives | the département | the city |
| "3 Chemin des Combes 70400" names its town, Héricourt | no | yes |
| "Toulouse" gives the town first, of 305 | 296 | 297 |
| Checks passed, of 1,754 for Île-de-France and Franche-Comté | 400 | 402 |

Most of these checks fail in both, as the extract lacks businesses and much of the two regions. 4 changed:
Héricourt's address, and 3 ties.

**Then all of France was imported a fourth time, with every rule on this page.**

| France | Third import | Fourth import |
|---|---|---|
| Areas joined to the point of another record | about 137 | 0 |
| "Paris" gives | the département | the city |
| "Toulouse" gives the town first, of 305 | 296 | 297 |
| "arrondissement de Toulouse" gives it first | 305 | 305 |
| Checks passed, of 8,994 | 5,708 (63.5%) | 5,705 (63.4%) |
| Without the 135 at fault, of 8,859 | 5,688 (64.2%) | 5,685 (64.2%) |

- **The checks are level.** 24 got better and 27 worse. Héricourt's address is the one gain from the rules. The
  other 50 are ties, which fall differently at each import: the same number and street in another town, or
  another piece of the same street.
- **8 towns are still not first:** Clermont, Langon, Le Vigan, Mayenne, Moulins, Prades, Torcy and Vienne.
- **970 areas are joined to a town's point on purpose:** the town has no area of its own in Overture.
- **Import:** 4 h 50 min with 8 cores and at most 32 GB, beside other work. The database is 78 GB.
- **The checks took 26 min, and 24 min when repeated,** as the database does not fit in 32 GB of memory and is
  read from disk both times. In the repeat 3 searches timed out within a minute, beside other work. Those 3 checks
  had passed before, and passed again when their region was run once more. All other results were the same.

An update keeps the points right too: a town removed from Italy's database
and added again was joined to its own point. A database imported before this has to be imported again to
gain from it.

## Germany

"Town points" is the build that keeps a town's point beside its area (see below). Pelias is the
build before its fixes; its 11 extra checks all fail, so it passes 221 of these 408 too (54%).
Germany's checks were not sorted by cause as France's were, so there is no estimate here of how
many are wrong; two kinds are known (see the 11 extra checks below).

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
Both are fixed in the build (ff3217f). A full Germany import takes 3 to 4 hours, so the fix was
checked on a small build of all German divisions and areas, plus places named as stations (a
5-minute import). There, 14 cities fail rather than 46, and 13 towns, as with town points. That
build lacks the infrastructure data where most stations come from; the full run is below.

### Nominatim after both fixes

Germany was built and imported once more, with everything, stations included.

| | Overture → Nominatim, first | with town points | with both fixes | OSM → Nominatim |
|---|---|---|---|---|
| Checks passed, the same 408 | 238 (58%) | 231 (57%) | **305 (75%)** | 298 (73%) |
| Import | 2 h 40 min | 4 h 25 min, on a busy server | 3 h 24 min, on a faster disk | 2 h 45 min |
| Database | 74 GB | 74 GB | 75 GB, 78 GB at its peak | 107 GB |
| Peak memory | not logged | 26.0 GiB | 44.6 GiB | 12.3 GiB |

Failures by file:

| File | First | With town points | With both fixes | OSM → Nominatim |
|---|---|---|---|---|
| towns | 59 | 13 | 13 | 23 |
| villages | 24 | 9 | 10 | 8 |
| cities | 18 | 46 | 14 | 13 |
| regions | 4 | 4 | 4 | 0 |
| train stations | 19 | 55 | 16 | 37 |
| from user input | 20 | 24 | 20 | 11 |
| Hannover house numbers | 13 | 13 | 13 | 6 |
| autocomplete | 6 | 6 | 6 | 6 |
| everything else | 7 | 7 | 7 | 6 |
| **total** | **170** | **177** | **103** | **110** |

- **Against the first run, 70 checks got better and 3 worse:** 46 towns, 15 villages, 5 cities and 4
  main stations better. Cities and towns fail as often as the small build said they would.
- **Overture and OpenStreetMap are about level here, not Overture ahead.** Overture passes 38 checks
  that OpenStreetMap fails, and fails 30 that it passes, a gap that could be chance. Overture does
  better on stations and towns, OpenStreetMap on house numbers, user input and regions.
- **The 3 worse:** "Remscheid" now gives the middle of the city's area, 2.4 km off. "Fichtelberg" gives
  the middle of the village's area, 4 km off. "Berlin Hauptbahnhof" is a tie: Overture has places of
  that name in Hannover and München too, all with the same importance, and one of them came first.
- **The 14 cities:** 6 give the district around them (Landkreis Augsburg, Fürth, Göttingen, Hildesheim,
  Osnabrück; Städteregion Aachen). 7 give the right name at the middle of an area, 1.1 to 2.4 km
  off, or 11 km for the state of Bremen. "Mülheim" gives Mülheim an der Ruhr, 3 m from the expected
  point, and fails on the name.
- **The database was measured once a minute,** so a shorter peak would be missed.

**Two rules for names, added after that import.** Both concern Overture's data for German cities:

- **"Augsburg (district)"** is Landkreis Augsburg's English name in Overture. Nominatim also indexes a
  name without its brackets, so the district was as good an answer for "Augsburg" as the city. The
  brackets now go ("Augsburg district") where a town in or beside the district has that name: 27
  districts. The others keep theirs, or "Ammerland" would find a village elsewhere.
- **11 cities have another Wikidata id than their own area** (Fürth, Erlangen, Würzburg, Straubing), so
  they were not linked. In Germany they are now matched by name.

These were tried on the imported database, by changing the rows that the new build changes and
indexing them again. The [next full import](#germany-with-every-rule) has them.

| Germany, the same 408 | As imported | With the two rules | OSM → Nominatim |
|---|---|---|---|
| Checks passed | 305 (75%) | 314 (77%) | 298 (73%) |
| Cities that fail, of 82 | 14 | 6 | 13 |
| Towns that fail, of 80 | 13 | 12 | 23 |

9 checks got better and none worse. Of the 14 cities, the 6 that gave a district are right, and so are
Erlangen and Würzburg. OpenStreetMap passes 30 checks that this fails, and fails 47 that it passes.

### Germany with every rule

Germany was then imported in full once more, with the two rules above and those for
[districts](#cities-and-their-arrondissements) and [points](#areas-and-their-points). "Before" is the
database in which the two rules were tried.

| Germany | Before | Full import, every rule |
|---|---|---|
| Checks passed, of 408 | 314 (77%) | 310 (76%) |
| Areas joined to the point of another record | 323 | 0 |
| "Görlitz" gives the town first, of 110 that share their name with their district | 101 | 107 |
| "Innenstadt, Göttingen" gives that part of the city first, of 400 at random | 342 | 361 |
| A town comes before a village or city part of the same name near it, of 354 | 319 | 321 |

- **Fewer checks pass.** 5 got worse and 1 better. The better one and 4 of the worse are ties, which fall
  differently at each import: "Göttingen" now gives a village of that name, "Bahnhof Weimar" a station near
  Kassel, and the stations of Leipzig and Mannheim another record beside the right one.
- **The fifth is a fault of our rule: "Bremen Hauptbahnhof" is now in the city of "Bremen-Mitte".** Overture has
  Bremen as a state, a county and a city, and the county is left out as the city recorded twice. It has the
  borough Bremen-Mitte as a village, unlike the city's other four, so Nominatim takes both for a town, and
  without the county the borough can win. Of 500 streets in all of Bremen 33 now name it as their city, and all
  of 500 in the borough itself; of 500 house numbers in all of Bremen none, and of 500 in the borough 5. Bremen's
  is the only district that is left out in Germany. [Mended since](#bremen-mitte-is-part-of-bremen).
- **"Bremen" still gives the state,** 11 km from the city's centre, as do "Bremen, Deutschland" and "Freie
  Hansestadt Bremen". State and city are different records, and the larger comes first. "Berlin", "Hamburg" and
  "Bremerhaven" give the city.
- **3 of the 110 towns are still not first:** Bremen, Remscheid and Neustadt an der Weinstraße.
- **1,340 areas are joined to a town's point on purpose,** as the town has no area of its own in Overture; 11 of
  them by name, as town and area have different Wikidata ids.
- **Import:** 4 h 35 min with 8 cores and at most 32 GB, of which it used up to 24, beside other work. The
  database is 79 GB. The checks ran twice with the same result, and no search timed out.

### Bremen-Mitte is part of Bremen

A town inside a city's area is taken as a part of the city, but only its point was looked at. Bremen-Mitte
includes port land in Bremerhaven, 50 km away, and its point is there. So it stayed a town. Now a town is also
part of a city if more than half of its area is in the city's; for Bremen-Mitte that is 78%.

Bremen, Bremerhaven and their surroundings, 480,000 records, were imported with the old rule, with Bremen's county
kept, and with the new rule. How many of up to 500 name "Bremen-Mitte" as their city:

| | Old rule | County kept | New rule |
|---|---|---|---|
| Streets in all of Bremen | 33 | 33 | 0 |
| Streets in Bremen-Mitte, without the port | 500 | 500 | 0 |
| House numbers there | 2 | 2 | 0 |
| Businesses and other places there | 22 | 22 | 0 |
| The check for "Bremen Hauptbahnhof" | fails | fails | passes |

- **The port land in Bremerhaven now mostly names no city:** 74 of its 77 streets and 28 of 100 house numbers. They
  named "Bremen-Mitte" before. It belongs to the city of Bremen, but the city's area in Overture leaves it out.
- **Nothing else changes.** All divisions of Germany, France, the Netherlands and Austria were built with the old
  and the new rule, and Bremen-Mitte is the only one that differs. The next nearest is at 47%, a place beside
  Paderborn.
- **An update is enough, since a bug in ours was fixed.** The database of all of Germany got the 2 changed records of
  Bremen-Mitte. At first nothing changed: its area had joined the point that the update was about to delete, and kept
  its old rank. Once that area was indexed again, none of 500 streets, houses or places named "Bremen-Mitte" as the
  city, and 312 of the 408 checks passed instead of 310: "Bremen Hauptbahnhof", and "Mühlhausen", which is a tie
  between towns of that name. `update.sh` now deletes replaced points first. In a test around Bremen with 16 towns
  changed, 4 kept their old state with the old script and none with the new one.
- **An update can hide a level of district.** About 40 of 400 parts of cities, mostly in Hannover and Bremen, then
  showed one district less ("Linden-Mitte, Hannover" without "Linden-Limmer"). The city stayed right. This is not from
  the 2 records: an update also refreshes Nominatim's postcodes, which made it rank 3,798 areas again.

### Pelias after the fixes

Pelias was rebuilt with the same three fixes as France's.

| | Overture → Pelias, before | after the fixes |
|---|---|---|
| Checks passed, the same 408 | 221 (54%) | 228 (56%) |
| With the 11 extra checks | 221 of 419 (53%) | 228 of 419 (54%) |
| Build, then import | 16 min, then 31 min | 40 min, then 37 min, beside other work |
| Peak memory | 9.1 GiB (Elasticsearch) | 10.4 GiB (Elasticsearch) |

Failures that changed: train stations 94 → 93, from user input 28 → 24, Hannover house numbers
14 → 12, villages 12 → 11, cities 5 → 6; total 198 → 191. 8 checks got better and 1 worse:

- **6 better: an address or a station in a big city that had no area of its own** (Lister Meile
  29 and 29 C Hannover, Frankfurt (Main) Hauptbahnhof, "oeder weg 1, frankfurt", Leipziger Str.
  56 Berlin, Lembacher Str. 26 Mannheim-Friedrichsfeld). The city now has its county's area, so
  the address is in it.
- **2 better whose town changed in the same rebuild:** Fichtenstraße 5 Oberwolfach and the
  village Gestorf (Springe).
- **1 worse: "Münster" now gives Stuttgart's district Münster** instead of the city of Münster.
  The district had become a borough, and Pelias puts every borough before every town under 500,000
  people. Fixed since, see below.

**Stations fail for another reason:** 88 of the 93 failing station searches return a street.
Pelias's parser reads "Dortmund Hauptbahnhof" or "Berlin Ostbahnhof" as a street name, and
Pelias answers with a street called "Hauptbahnhof", "Bahnhof" or "Berlin" somewhere else. Overture
has 340 road segments in Germany named Bahnhof, Hauptbahnhof, Berlin or Karlsruhe, mostly
residential and service roads, taken from OpenStreetMap. The stations are in the index: "Dortmund Hbf" finds Dortmund's station, and autocomplete
puts "Dortmund Hauptbahnhof" first. The other 5 are a wrong station (Berlin Friedrichstraße gives
Hohenschönhausen), the town instead of its station (Aschaffenburg), and three where the town is
missing or named otherwise than the check expects (Fürth's station has no town; "Ludwigshafen am
Rhein" for "Ludwigshafen"; "Münster" for "Münster (Westfalen)").

**The 11 extra checks**, which only Pelias runs, all still failed in that build:

- `test_berlin_2` (Rosa-Luxemburg-Straße 22): expects OpenStreetMap node 736787797, so only an
  OpenStreetMap build can pass it. Pelias finds the address.
- The other 10 come from the location bias file, which asks in English and expects "Germany". Pelias
  answered "Deutschland" in every one, as the build gave it no English names (fixed in 8635fb4,
  measured below). Besides that:
  - Bautzener, near Hoyerswerda: gives the Bautzener Brücke, 500 m from the focus point, not Bautzener Allee.
  - Bautzener, in Berlin: right street and postcode; fails only on the country.
  - Dresden, from near Freiburg: right city; fails only on the country.
  - Erlanger, in Berlin: gives a venue, Erlanger Hof, on the same spot as Erlanger Straße; streets
    in this build have no postcode, so the street would fail on 12053 as well.
  - Erlange: no answer. Pelias's town search does not correct a missing letter.
  - Bautzen, from Berlin: right town; no postcode, as Pelias answers a town alone without one.
  - Berlin, from Bremen: right city; no postcode, for the same reason.
  - Berliner, in Bremen: right venue, Berliner Bär; Overture gives it no postcode.
  - Bahnhof, in Bremen: gives a hamlet called Bahnhof 300 km away. Pelias answers a single word
    that names a place from its town list, ignoring the focus point; Lloyd-Bahnhof is in the index.
  - München, from Bremen: expects "Munich", which Overture has as the city's English name.

Apart from the country, most need postcodes on streets and town answers, or changes in Pelias.

### Pelias rebuilt again

Germany was built and imported once more, with five changes:

- A railway station gets the names people type ("Dortmund Hauptbahnhof" for "Dortmund Hbf",
  "Bahnhof Bamberg" for "Bamberg") and its station word as its street, which is what Pelias looks
  for. In a trial, the names alone changed nothing.
- A district no longer outranks a larger town of its name.
- A street has the postcode of its addresses, if they all share one.
- Places have preferred names in the languages Pelias is built for.
- The smaller of two towns is taken only in Germany, where municipalities belong to associations. In
  France the merged commune is the town, even where a check still expects the former one.

| | Overture → Pelias, first fixes | now |
|---|---|---|
| Checks passed, the same 408 | 228 (56%) | 271 (66%) |
| With the 11 extra checks | 228 of 419 (54%) | 274 of 419 (65%) |
| Build, then import | 40 min, then 37 min | 29 min, then 49 min, beside other work |
| Peak memory | 10.4 GiB (Elasticsearch) | 9.2 GiB (Elasticsearch) |

45 of the 408 got better and 2 worse. Failures that changed: train stations 93 → 60, everything else
13 → 7, cities 6 → 4, from user input 24 → 23, Hannover house numbers 12 → 11. Villages (11), towns
(10), autocomplete (7) and regions (4) did not change in number.

- **Worse: "oeder weg 1, frankfurt"** finds the right address. The check asks in English and
  expects "Frankfurt am Main"; Overture's English name for the city is "Frankfurt", and the build now
  passes English names on. In German the label is "Frankfurt am Main".
- **Worse: "Lister Meile 29 C Hannover"** gives number 29, while 29 D, which failed before, passes.
- **Same-named pairs:** for Münster, Plauen, Bergheim, Altenburg, Grefrath, Steinheim, Rheinau,
  Hasbergen, Neustadt and Burgau the district came first; now the town does in all ten.
- **The 60 stations that still fail:** 30 answers are the right station, mostly under Overture's
  own name ("Dortmund Hbf") or without the city the check expects. For 10, Pelias's parser drops the
  town and searches for "Hauptbahnhof" alone, so "Magdeburg Hauptbahnhof" gives Dessau's; no data
  can fix that. The other 20 are another station, a street or a place nearby.
- **Of the 11 extra checks, 3 pass:** Dresden, München and one of the two named Bautzener.

**The 20 stations that gave another place.** Pelias splits a search into a name and a rest. The
name must match; the rest is compared only with the areas a record lies in, never with its name. Of
"Bahnhof Berlin Südkreuz" only "Bahnhof" had to match, so all of Berlin's stations tied. The
build now also enters a station's own name as a second area, which Pelias searches but does not show.

| Search | Answer | Distance | Why | With the rule |
|---|---|---|---|---|
| Bahnhof Berlin Gesundbrunnen | S Anhalter Bahnhof | 5 km | stations of a town tie | right |
| Bahnhof Berlin Südkreuz | S Anhalter Bahnhof | 3 km | same | right |
| Bahnhof Hamburg-Altona | Othmarschen | 3 km | same | right |
| Bahnhof Hamburg Dammtor | Schnelsen | 10 km | same | right |
| Bahnhof Köln Messe/Deutz | Tanzbrunnen, a park railway | 0.7 km | same | right |
| Bahnhof München-Pasing | München (Bad Berka) | 303 km | same | right |
| Bahnhof Berlin Zoologischer Garten | Bahnhof Zoo, Dresden, a park railway | 166 km | same | right |
| Bahnhof Kassel-Wilhelmshöhe | a street, Bahnhof | 15 km | same | right |
| Bahnhof Dresden-Neustadt | Bahnhof Zoo, Dresden, a park railway | 3 km | the parser takes Neustadt as the town | no change |
| Bahnhof Frankfurt (Main) Süd | Mühlberg | 1 km | the parser takes Süd as the region | wrong, 36 km |
| Bahnhof Hamm (Westfalen) | Maximilianpark, a museum railway | 5 km | Overture's name is "Hamm (Westf) Hbf", without "Bahnhof" | wrong, 79 km |
| Bahnhof Cottbus | Zoo, a park railway | 2 km | same, "Cottbus Hauptbahnhof" | no change |
| Bahnhof Weimar | Weimar Berkaer Bahnhof | 1.5 km | both names fit | no change |
| Bahnhof Bietigheim-Bissingen | a street, Bahnhof | 0.2 km | the street's name is exactly the search | no change |
| Aschaffenburg Hauptbahnhof | Aschaffenburg Hbf | 1.6 km | a second record of the station, in the wrong spot | no change |
| Bahnhof Berlin-Lichtenberg | a street, Berlin | 347 km | the parser drops "Bahnhof" and looks for a street | no change |
| Bahnhof Hamburg-Harburg | a street, Hamburg | 198 km | same | no change |
| Bahnhof Berlin Potsdamer Platz | a street, Potsdamer Platz | 387 km | same | another street, 261 km |
| Bahnhof Düsseldorf Flughafen | a street in Düsseldorf | 8 km | the parser drops "Bahnhof", looks for "Düsseldorf" | no change |
| Bahnhof Berlin Friedrichstraße | Bahnhof Berlin-Hohenschönhausen | 10 km | read as "Bahnhof Berlin" on the street Friedrichstraße | no change |

This was tried on a copy of the full index, and then built and imported in full:

| | Without the rule | Trial on a copy | Full build |
|---|---|---|---|
| Checks passed, the same 408 | 271 (66%) | 271 | 273 (67%) |
| With the 11 extra checks | 274 of 419 | | 276 of 419 (66%) |
| Right station first, the 95 station checks | 65 | 73 | 73 |
| Right station first, 400 random German stations | 229 (57%) | 352 to 358 (88 to 90%) | 353 (88%) |
| Build, then import | 29 min, then 49 min | | 17 min, then 29 min |
| Peak memory | 9.2 GiB (Elasticsearch) | | 9.3 GiB (Elasticsearch) |

The 2 checks more are "Fürth (Bayern) Hauptbahnhof" and an address in Aschaffenburg. Both cities have
another Wikidata id than their area, and the full build matches those by name (see
[Nominatim after both fixes](#nominatim-after-both-fixes)). No check got worse.

- **The checks also compare names,** so they do not show the gain: "Berlin Südkreuz" is the right
  station, but not the expected "Bahnhof Berlin Südkreuz". The checks are used as they are.
- **The 400** have a Deutsche Bahn station category in Overture and were searched as "Bahnhof" and
  their name. An answer is right if it is a venue within 800 m. The range is from five runs: Pelias
  orders equal results differently each time the records are written. No station that was right
  without the rule was wrong with it, in any run or in the full build.
- **Two of the 95 were wrong before and are now farther off:** "Bahnhof Frankfurt (Main) Süd"
  (Aschaffenburg Süd, 36 km, from 1 km) and "Bahnhof Hamm (Westfalen)" (Westheim (Westfalen), 79 km,
  from 5 km, in most runs). In the full build Frankfurt gives Griesheim, 6 km away. A few wrong ones
  among the 400 moved too. The brackets are not the cause; without them the answers are the same.
  Pelias reads "Süd" as a region, which favours stations without a town, whose name is entered with
  their county. Hamm's station is "Hamm (Westf) Hbf", so "Westfalen" only matches others.
- **Two changes for these were tried and left out.** Not entering a name with the county still gives
  a wrong station for Frankfurt, 6 km away, and gains one of the 400 for one lost. Leaving out the
  brackets loses about 20 of the 400, as "(Pfalz)" or "(Lech)" often tells two towns apart.
- **Ranking stations by Deutsche Bahn's category** was tried too and changed nothing.
