# Smaller countries and single features, measured

All figures are from Overture release 2026-11-18.0. Germany and France are in [comparison.md](comparison.md).

| | Liechtenstein | Netherlands |
|---|---|---|
| **Nominatim** records | 18,794 | 12,601,907 |
| Transform | 2 s | 54 s, 9.3 GB peak memory |
| Import | 14 s | 52 min |
| Database | 114 MB | 23 GB |
| Right address first, of 1,000 | 998 | 999 (993 with postcode) |
| Search time, median / p95 | 18 / 28 ms | 23 / 64 ms |
| **Pelias** records, including derived postcodes | 16,771 | 12,043,262 |
| Transform | 2 s | 120 s, 11.5 GB peak memory |
| Import | 1 s | 16 min |
| Index | 5.7 MB | 4.7 GB |
| Right address first, of 1,000 | 996 | 1,000 (1,000 with postcode) |
| Search time, median / p95 | 6 / 11 ms | 10 / 17 ms |

`tests/known_item.py` looks up loaded addresses by their own text. This shows the adapter is
faithful; it is **not** an accuracy benchmark, because real queries have typos and missing parts.
"Right" means the same street, number and town: when several flats share an address, either engine
may return a different flat. In the Netherlands that happened for about 19% of queries.

The misses with a postcode that we looked at were the right address without one: the source has some
addresses twice. Netherlands times are from a 20-core, 62 GB machine with other work running. The Nominatim
database was on a SATA SSD. Pelias has fewer records because it stores one per
street, not one per road segment.

Germany and France, against a stock Nominatim built from OpenStreetMap on the public
geocoder-tester suites, are in [comparison.md](comparison.md).

## Rivers, parks, stations, bridges, buildings and road numbers

Overture's base theme has many named things that people do not search for, such as fences and street
lamps. `features.sql` lists the classes we load, and leaves schools, campsites and businesses to the
places theme. Bridges named after their road are left out (80% in the Netherlands), and so are named
buildings with a place of the same name nearby. The Netherlands gets 57,782 features from 134,759 Overture records. First result is
the feature, or something within 1 km of it, for "name, town". For road numbers in Nominatim, it is any
stretch of the right road:

| Netherlands, 1,500 of each | Nominatim | Pelias `/search` | Pelias `/autocomplete` |
|---|---|---|---|
| Rivers, parks, stations, bus stops | 95% | 70% | 95% |
| Road numbers: "A2, Utrecht" | 99.9% | 98% | not tested |

Pelias's `/search` often takes "Rutbeek, Enschede" for a street and a city, so use `/autocomplete` to
look things up by name. Photon finds the features as well (99% in Liechtenstein), but not road numbers.

## Category search: "restaurant in Utrecht"

Nominatim needs a phrase list to search by kind. The build generates one from Overture's category
taxonomy: every level becomes an English phrase ("restaurant", "restaurants in", "pizza restaurant
near") that finds all kinds below it. A short built-in list adds common words the taxonomy lacks,
such as "supermarket" and "cinema". For other languages, list `phrase,category` rows in a CSV file and
name it in the config:

```toml
[nominatim]
phrases = ["phrases_nl.csv"]   # e.g. "apotheek,pharmacy"
```

For 1,000 queries such as "bakery in Delft", built from Dutch places, the first result was of the right
kind 99.7% of the time, and within 10 km of the town 98.0%. Misses are mostly town names that occur
more than once. Median time 65 ms, p95 369 ms. The phrase step adds about 30 seconds to the import.
Nominatim fills its results one kind at a time, so "restaurant in Utrecht" may return only Turkish
restaurants first.

Pelias has no phrase list, and its free-text search matches names only: "restaurant in Vaduz" returns
places called "Restaurant ...", "pharmacy in Vaduz" only the one pharmacy with "Pharmacy" in its
name, and "bakery" nothing.
It does know categories, by their Overture id. Each venue gets every level of the taxonomy and the
broad category (`["food_and_drink", "restaurant", "european_restaurant", "mediterranean_restaurant",
"italian_restaurant"]`); base theme features get their class and its group (`["waterway", "river"]`).
Two stock requests use them:

- `categories=italian_restaurant` filters `/v1/nearby`, `/v1/search` and `/v1/autocomplete`.
  `/v1/reverse` rejects it.
- `/v1/search/structured?venue=restaurant&locality=Vaduz` matches `venue` against categories as well
  as names. The id must be exact: lower case, singular, with underscores.

In Liechtenstein, `/v1/nearby` over the whole country found every venue of each category tried, and the
structured search found every one in the town for 14 of 16 pairs of category and town (the other two
hit the 40-result limit):

| Liechtenstein | Restaurant | Italian restaurant | Hotel | Pharmacy | Bakery | Bank |
|---|---|---|---|---|---|---|
| `categories=`, whole country | 114 | 22 | 29 | 6 | 9 | 2 |
| Before, with only the broad category | 114 | 0 | 29 | 0 | 0 | 0 |
| Structured search, Vaduz | 30 of 30 | 6 of 6 | 8 of 8 | 1 of 1 | 2 of 2 | 2 of 2 |

Overture files bakeries under the broad category `casual_eatery`, which is why `bakery` found nothing
before.

## Which town is this point in?

Nominatim answers this with `/reverse?zoom=10`. Pelias answers with `/v1/reverse?layers=coarse` or
`layers=locality`, and falls back to the town when nothing else is within 1 km. Its stock
point-in-polygon service reads the division areas we write, so it only finds towns that have an area:

| Share of the land with a town area | |
|---|---|
| Netherlands | 100% (hamlets are points, inside villages) |
| Japan | 100% |
| Slovakia | 100%, as `localadmin`: ask for `layers=coarse`, not `locality` |
| UK | 62%, but many of these are parishes rather than towns, such as "Castle" in central Cardiff. Elsewhere the answer is the county |

In the Netherlands it loads in under a second in 340 MB. For 1,663 random addresses it gave the same
town, municipality, province and country as the search index. Town results are labelled
`whosonfirst`, and `/v1/place` cannot look them up; `division_ids.parquet` maps their ids back.

## Harder countries

Right address first, for 500 or 1,000 lookups written the way the column says:

| | Nominatim | Pelias | Photon |
|---|---|---|---|
| Liechtenstein | 99.8% | 99.7% | 100% |
| Slovakia, villages without streets: "Vlky 99" | 99.4% | 96.1% | 99.8% |
| Slovakia, street number only: "Mierová 171" | 98.1% | 96.6% | 82.3% |
| Slovakia, full number: "Mierová 18717/171" | 100% | 2.3% | 98.4% |
| Tokyo, with separators: "丸の内一丁目 9, 千代田区" | 89.6% | 66.0% | 97.6% |
| Tokyo, written together: "東京都千代田区丸の内一丁目9" | 0% | 0% | 0% |
| The same with a space before the number | 97.6% | not tested | not tested |

The UK has no Overture addresses, so these 500 lookups use what its places say about themselves. First
result within 200 m of the place:

| UK | Nominatim | Pelias | Nominatim with [OSM addresses](guide.md#addresses-from-openstreetmap-where-overture-has-none) |
|---|---|---|---|
| Postcode: "B74 4NX" | 77% | 94% | 79% |
| Business name and town | 92% | 73% | 92% |
| House number, street and town | 45% | 26% | 62% |

Postcode points are derived from these same places, so that row is somewhat flattering.

In Slovakia and Tokyo the weak spots come from how each engine reads queries, not from missing
records: reverse geocoding returned the right record every time there. [findings.md](findings.md) has the causes.
