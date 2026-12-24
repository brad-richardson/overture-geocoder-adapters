# Gaps

Everything this project has found missing or wrong for geocoding: in Overture's data, how it is
processed, its schema, and the geocoders. Workarounds in the adapters are in
[findings.md](findings.md); what each geocoder supports is in [features.md](features.md).

Evidence comes from Overture release 2026-11-18.0. Where it says "in the sample", it is a comparison
with OpenStreetMap in eight areas: Bremen, Corsica, Dorset, Nepal, Rhode Island, Rwanda, Shikoku
and Uruguay. The OSM extracts are a month newer than Overture's OSM snapshot. Differences that
come only from edits made in that month are left out.

Kinds:
- **Data**: the source does not have it, or has it wrong.
- **Processing**: the source has it, but the release loses or mangles it.
- **Schema**: Overture's schema has no place for it.
- **Tool**: a geocoder cannot use it.

## Divisions (towns)

| Gap | Kind | Evidence | Effect | Possible fix |
|---|---|---|---|---|
| Many towns are points with no area | Processing | UK: 28,255 of 50,183 localities are points only, including Cardiff, Swindon and most towns. Elsewhere in the sample about 0.3% of named places | Reverse geocoding finds no town, or a parish | The causes below |
| A town and its OSM boundary stay separate when the names differ only in case or accents | Processing | "Punta del Este" / "Punta Del Este", "Estación Tapia" / "Estacion Tapia": 15 places in Uruguay, although the boundary names the town as its `label` | Point and area kept apart | Compare names without case and accents |
| … or when the boundary's name has an administrative suffix | Processing | 532 UK localities end in " CP" ("Chard Town CP"); 379 Nepalese localities end in नगरपालिका or गाउँपालिका ("municipality"); "Wareham" / "Wareham Town" | Not linked, and the suffix is shown to users | Per-country suffix list, keeping the full name as an alternate. Level words such as "District" must stay: Rwanda's districts are larger than their namesake towns |
| … or when the boundary names the town as `label` under another spelling | Processing | "Hipódromo" / "Barrio Hipódromo", "Cuchilla de Fuego" / "Chuchilla de Fuego": 11 in the sample | Not linked | Trust the OSM `label` role when the types agree |
| UK parishes, Welsh communities and Northern Irish townlands are typed `locality` | Processing | 12,558 UK areas with no class ("Castle" in central Cardiff); UK council areas are `neighborhood` or `county` | Reverse geocoding answers a parish, not the town | Type them `localadmin` |
| A city and its same-named council or district area have different types | Processing | Cardiff, Swindon, Birmingham, Bremerhaven: the city is a `locality` point, its area a `county`. In Germany, 71 of 85 cities have no area; for 104 cities and towns a `county` or `region` of the same name covers the point (Köln, Leipzig, Dortmund; Berlin and Hamburg are regions), and 93 of those share its wikidata id. In OSM they are one boundary with the town as its label | The city has no area. Pelias then gives Köln's addresses the town "Innenstadt"; Nominatim links them by wikidata | Give the town the area when both share a wikidata id, keeping the county. The Pelias adapter does this |
| City districts typed `locality` | Processing | Inside 70 of those 93 German cities, 675 district areas are `locality` divisions: Köln's Stadtbezirk "Innenstadt" (Q446857), and districts of Düsseldorf, Potsdam and Berlin | Pelias names the district as the town of every address in it | Type them `borough` or `macrohood`. The Pelias adapter makes a town whose point lies in a city's area a borough |
| A city lists its own district as an ancestor | Processing | In Germany the city is a point, so its `hierarchies` name the district around it: Münster's end in "Münster-Mitte", then "Münster". Also Berlin (Mitte), München (Altstadt-Lehel) and Köln (Innenstadt); 712 towns name a city district this way | A hierarchy puts the city inside its own district | Leave out divisions that lie inside the city. The Pelias adapter skips a parent of a smaller kind |
| France's arrondissements are typed `localadmin` | Processing | All 320 French `localadmin` divisions are arrondissements (Cambrai's holds 117 towns and villages), the level Who's On First calls `macrocounty`. Communes are `locality` | Pelias read "Cambrai" in "14 rue Neuve, Cambrai" as the arrondissement too and answered with a village's 14 rue Neuve: the adapter now gives them Pelias's `county` layer, which Pelias compares with a town's name only when no town matched. Nominatim ranks them as OSM's `admin_level=7` | A subtype between county and localadmin |
| Areas from geoBoundaries cannot be linked to OSM town points | Processing | All UK counties; "Punta del Este" county in Uruguay | As above | Match by name and containment across sources |
| A few same-name, same-type pairs stay unmerged, or merge but keep the point too | Processing | 16 in the UK, 5 in the sample; "Agraciada" (Uruguay) is both an area and a separate point | Duplicates | Investigate |
| Some OSM boundary levels are absent | Processing (or a choice) | Nepal admin level 6, Shikoku level 9: 10 towns in the sample point to a boundary that is not in Overture | Not linked | Check whether these levels are dropped on purpose |
| Municipalities can be `region` divisions | Schema | Varies by country | Admin levels need per-country settings in the adapters | Documented per-country meaning of subtypes |
| A division's point can lie outside every land polygon | Data | Zeeland and six Dutch coastal counties | Point-in-polygon misses them | None needed: `hierarchies` links them to their parents |

## Addresses

| Gap | Kind | Evidence | Effect | Possible fix |
|---|---|---|---|---|
| No addresses in many countries | Data | 41 countries and territories have addresses. None in the UK, India, South Korea, Sweden, Ireland, Turkey, Indonesia, Nepal or Rwanda, nor in Bavaria | No house-number search | New sources. This project plans OSM addresses as an option |
| No postcodes in several countries | Data | Italy, Japan, Taiwan, Colombia, Chile, New Zealand and Serbia have none; 21% of German addresses have one; 4.2% of Dutch addresses lack one | Postcode search is weaker | New sources |
| Street names in capitals | Data, not normalised | Sources for 225M of 468M addresses write nearly every street in capitals: Brazil, Mexico, Italy, Spain, Australia, Colombia, Portugal, Chile, Serbia, Uruguay, Hong Kong, Singapore and several US states ("VIA GIUSEPPE GARIBALDI"). The US National Address Database often capitalises only the name ("HANCOCK ELM Street"), in sources for 48M more. A few French sources use lower case ("route d'amanzé") | Search works; results look wrong | The adapters give such names ordinary capitals. Better at the source, where the publisher knows its abbreviations |
| Placeholder street names | Data, not filtered | Names that mean "no name": "CALLE NINGUNO" and similar on 3.4M Mexican addresses, "RUA SEM DENOMINACAO" (often numbered) on 2.4M Brazilian ones, "DISEMINADOS" on 132k Spanish ones, and codes such as "UYCALDS_SN_003" for 4,799 Uruguayan streets | Shown as a street name; matches nothing | The adapters drop them, so the address belongs to its town. A null street at the source would be clearer |
| Addresses and divisions disagree on the country of France's overseas départements | Data | 756k addresses in Réunion, Guadeloupe, Martinique, Guyane and Mayotte say FR, but their divisions are `dependency` divisions with their own codes (RE, GP, MQ, GF, YT), and France's country area covers only the mainland and Corsica | Fetched by country, these addresses come without the towns, roads and places around them: 770k of the 2026-12-16.0 French Pelias records had no parent | Use one convention in all themes. The example fetcher takes `FR,RE,GP,MQ,GF,YT` |
| House-number letters in `unit` | Data | Three German state sources put the letter of "11a" in `unit`: 127k addresses in Baden-Württemberg, 82k in Sachsen-Anhalt, 24k in Saarland. Baden-Württemberg also puts 267k numeric additions there (unit "1", probably "11/1"). The other twelve write "29A" in `number` | "Hornacker 11a" finds number 11 or only the street; a geocoder reads `unit` as a flat | Keep the whole house number in `number`, as the other states do. The adapters could join them for Germany |
| District qualifiers in street names | Data | "Phloxweg (Hohweg)" in Bremen (777 OSM addresses in the sample), "ECUADOR (BARRIO TRIANGULO)" in Uruguay | Mostly harmless for search, odd in results | Move the qualifier to an address level |
| Addresses without a house number, or without a street | Data | 34M addresses without a number (mostly Brazil, Mexico); 7.0M with no street (villages in Poland, Czechia, Slovakia, the Baltics) | The first kind is skipped; the second is attached to its town | None needed for the second |
| Street spelled differently from the road it lies on | Data | "Allmeindstrasse" / "Almeindstrasse"; 287 of 12,966 Liechtenstein addresses have no road with their street name within about 1 km | Address and street results disagree | Cross-theme checks |
| No postcode features | Schema | Postcodes exist only as an attribute | The adapters derive postcode points from addresses and places | Postcode areas or points |
| Towns have no postcode | Schema | Divisions carry no postcode, where OSM boundaries and places often have `postal_code`. 29 of 34 French town checks Pelias failed asked only for it (Arras 62000, Chamonix 74400) | A town search returns no postcode | A postcode on divisions. Meanwhile the adapters give a town the postcode that 80% or more of its addresses use: 34,476 French towns |
| No number ranges along streets | Schema | Address points only | No interpolation between known numbers | n/a where points are complete |

## Places

| Gap | Kind | Evidence | Effect | Possible fix |
|---|---|---|---|---|
| Public facilities are thin | Data | Share of named OSM POIs with a place of a similar name nearby (sample, excluding Nepal and Rwanda): restaurants 71%, post offices 82%, but schools 37%, places of worship 29%, kindergartens 24%, police 18% | "School in X" or "police near me" misses many | More sources for public facilities. The base theme already has some schools |
| Little coverage in some countries | Data | Nepal 7% and Rwanda 9% of named OSM POIs, including branded banks | Most POIs unsearchable | New sources |
| The changelog leaves out confidence | Processing | 78,494 of 103,827 Slovak places that the 2026-11-18.0 changelog calls unchanged have a new confidence (median change 0.01). It also leaves out `sources`, which changes for every place | A geocoder that ranks by confidence and trusts the changelog keeps old scores. The adapters compare their own output instead, so they are not affected | List every changed column, or say in the docs which ones are left out |
| Names in another script or language | Data | Some Japanese places are romanised ("Yamazaki Kizawa Bussan" for 木沢物産センター); about 300 of 104,000 Bremen places translated into English ("Robert Koch Pharmacy") | Search in the local language misses them | Keep the local name as primary, the other as a translation |
| Odd broad categories | Schema | OSM bakeries become `casual_eatery` (83% of matches), post offices `shipping_or_delivery_service` (84%) | Broad-category search ("bakery") misses them | `taxonomy` is finer; the adapters use it |
| Some places sit far from the right point | Data | The top "Rijksmuseum" place has the right address, but its point is about 2 km away | Wrong reverse results | Source quality |
| Copies of big stations far from them | Data | 72 of 287 German places called "… Hbf" or "… Hauptbahnhof" with category `train_station` lie more than 5 km from the best place of that name, across 21 stations: "Köln Hbf" near Frankfurt, "Köln Hauptbahnhof" in Munich. 17 of the copies have confidence 0.8 or more | Without a ranking signal, Nominatim returns a copy: "Köln Hauptbahnhof" finds a place in Hamburg | Drop such copies at the source. Ranking by confidence would hide most |
| The same school, campsite or park in both places and base | Data | 23%-52% of base schools, campsites, golf courses and stadiums have a same-named place nearby | Duplicates in results | Cross-theme linking |

## Roads and base

| Gap | Kind | Evidence | Effect | Possible fix |
|---|---|---|---|---|
| Road numbers come only from OSM route relations | Processing | A number tagged on the road itself is lost. In the sample, 0% of Corsica's numbered roads keep it ("D 69"; 8,298 major segments, none with `routes`), Rwanda 4%, Dorset 34% ("A35"); 87%-99% elsewhere | "A35" or "D 69" not found | Add each way `ref` to `routes` when no relation gives it, without a network |
| Most lighthouses and some towers missing | Processing | 111 of 148 named OSM lighthouses missing; 78 of 291 `man_made=tower`, 13 of 24 communication towers | Landmarks not found | Add them to the base theme |
| Some named protected areas missing | Processing (or a choice) | 89 of 258 in the sample, such as water-protection zones and biosphere buffer zones | Minor | Check whether intended |
| Rivers and roads come in pieces | Schema | The Maas is 112 records in the Netherlands | Duplicate results unless joined | The adapters join same-named pieces within about 2 km |
| Names on only part of a segment | Schema | `names.rules` with `between` | Skipped by the adapters | n/a |

Everything else that comes from OSM is copied faithfully. In the sample, 94%-100% of named rivers,
lakes, parks, land use, peaks, islands, piers, artwork, rail lines, named buildings and named roads
keep their names.

## Geocoders

Details in [findings.md](findings.md).

| Gap | Tool | Effect |
|---|---|---|
| No documented input format for external data; ids must be OSM-style integers | Nominatim | The adapter pins to 5.3 and hashes ids |
| Updates never delete a place | Photon | 1.3.0 and the current code check that a document exists, then delete the next one (`Updater.deleteSubset`). In Liechtenstein, 72 of 94 named places removed in an update were still found. Until it is fixed, import Photon again after an update |
| Attribution always says "© OpenStreetMap contributors" | Nominatim | Incomplete: Overture and the address sources are missing |
| Ranking only from Wikipedia | Nominatim | Overture's confidence and population are unused |
| Category search finds one category at a time | Nominatim | "restaurant in Utrecht" may return only Turkish restaurants |
| Free-text search ignores categories | Pelias | "pharmacy in Vaduz" finds places named "Pharmacy"; callers must pass the category id |
| No unit field in the CSV importer | Pelias | Units are dropped (2.0M Dutch addresses have one) |
| Placeholder and the point-in-polygon service take only Who's On First input, with integer ids | Pelias | Town results are labelled `whosonfirst`; `/v1/place` cannot find them |
| Road numbers (`ref`) ignored | Photon | "A2" not found |
| Japanese addresses written without spaces are not split | All three | "東京都大田区西糀谷三丁目17" finds nothing |
| No incremental updates from Overture's changelog | All three (and the adapters) | Each release is a full re-import |
