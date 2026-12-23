# What you get and what you don't

For anyone deciding whether to use this. All figures are from Overture release 2026-11-18.0, tested on
two whole countries. The details are in [comparison.md](comparison.md).

## In short

- **You get** a working Nominatim or Pelias from open Overture data and your own: addresses, towns, streets,
  businesses, stations, rivers and parks, forwards and in reverse.
- **It is about as good as the same Nominatim with OpenStreetMap in Germany, and better in France,** where
  Overture has many more house numbers.
- **You don't get** addresses where Overture has none, such as the UK. Check your country first.
- It is a prototype. Someone has to run it, and nobody offers support.

## How often the answer is right

These are public test searches written by others, not by us
([geocoder-tester](https://github.com/geocoders/geocoder-tester)). Every engine got the same ones.

| Searches answered as expected | Overture in Nominatim | OpenStreetMap in Nominatim | Overture in Pelias |
|---|---|---|---|
| Germany, 408 | 75% (77% in a trial of the latest changes¹) | 73% | 67% |
| France, 8,994 | 63% | 46% | 68% |
| France, without 135 unfair searches² | 64% | 46% | 69% |

¹ 314 of 408, against 305 before. Tried on the loaded database; Germany has had no full import with them.<br>
² 105 expect a village that has since merged into another, and 30 expect the French "Dunkerque" without
asking for French. They are left out for all three.

**These are not "64% of addresses are found".** The tests are deliberately hard, and some cannot be passed by
anyone: about a quarter of the French address searches that failed in a sample have a mistake in the test
itself. In Germany most of the tests are towns and stations, and the difference between 75% and 73% could
be chance. OpenStreetMap does better there on house numbers and regions, Overture on stations and towns.

If you search for an address exactly as Overture writes it, both engines find it more than 99 times in 100
(Liechtenstein and the Netherlands).

## Known weak spots

| What you may see | Where | How often | What helps |
|---|---|---|---|
| **No house numbers at all** | Countries without addresses in Overture: the UK, Ireland, Sweden, Turkey, India, South Korea, Indonesia and most others. 41 countries and territories have them. In Germany, Bavaria has none | Every address there | [Add OpenStreetMap's addresses](../README.md#addresses-from-openstreetmap-where-overture-has-none). The result then falls under OpenStreetMap's licence |
| **UK postcodes work, addresses don't** | UK. Postcodes come from the businesses that use them | A postcode finds the right spot for 77% (Nominatim) to 94% (Pelias), a business's street address for 26% to 45% | As above: Nominatim then finds 62% of those street addresses |
| **A town without a postcode** | Everywhere: Overture's towns have none. We add one if nearly all addresses in the town share it | Pelias never shows one when you search for the town alone. Big cities have several, so they get none | Search for an address or the postcode itself |
| **An address without a postcode** | Germany, where only 21% of Overture's addresses have one. Italy, Japan, Chile, Colombia, New Zealand, Serbia and Taiwan have none | Most addresses there | Nominatim fills in the nearest one it knows, which can be wrong |
| **A city's point is away from its centre** | German cities in Nominatim | 5 of 82 cities: four by 1 to 2.5 km, and Bremen by 11 km, as the middle of the state | – |
| **A large city's name gives the district around it** | French cities in Nominatim: "Toulouse" and "Ajaccio" give the arrondissement of that name. The same Nominatim with OpenStreetMap does this too | 292 of the 307 cities and towns that share their name with their arrondissement; the point is typically 10 km off | Ask for five results: the city was always among them, mostly second. Nominatim's optional Wikipedia ranking might help; we have not tried it |
| **Something obscure before something famous** | Nominatim: "tour eiffel" can give a bus stop near Nantes | Names that several places share | Add the town |
| **A station under another name** | German stations in Pelias | You get the right station, but called "Dortmund Hbf" or "Berlin Südkreuz". The right one comes first for 353 of 400 random stations | Compare places, not names |
| **The wrong station** | Pelias, for some names: "Frankfurt (Main) Süd", "Hamm (Westfalen)". In Nominatim, a station listed a second time in the wrong city: "Köln Hauptbahnhof" gives Hamburg | 47 of the same 400 in Pelias | – |
| **The town next door** | A street and number that several towns have, searched with only a postcode they share | Common in rural France | Add the town's name |
| **An English name** | Pelias, if you don't say which language: "Dunkirk", "Munich" | Places with an English name | Ask with `lang=fr` or `lang=de` |
| **A former village is now part of a larger one** | France, where many communes have merged | The answer names today's commune | – |
| **Nothing after a typo or half a word** | Nominatim | Always | Pelias completes half-typed names. [Photon](../README.md#photon-for-search-as-you-type), beside Nominatim, does that and forgives typos |
| **No flat numbers** | Both engines | Always: a flat gives the building's address | – |
| **"pharmacy in Vaduz" finds only places called "Pharmacy"** | Pelias | Free-text search | Filter by category, or use Nominatim |
| **The wrong credit line** | Nominatim always says "© OpenStreetMap contributors" | Every answer | Show [Overture's attribution](https://docs.overturemaps.org/attribution/) yourself |

## Before you rely on it

- **Size:** Germany and France are the largest countries tried. The whole world has not been.
- **Machine:** a small country runs on a laptop. For Germany plan on 64 GB of memory, 150 GB of fast disk per
  engine and half a day; [what it took](../README.md#a-large-country).
- **New data:** Overture publishes about once a month. Nominatim and Pelias can take only the changes
  ([how](../README.md#updating-to-a-new-release)).
- **Other countries** can need a setting or two. In Andorra or Slovenia, for example, the towns are what
  Overture calls regions; `fetch.py` sees that and writes the setting. Even so, Nominatim gives "Andorra la
  Vella" 1.8 km from its centre. Search for a few towns you know before you trust the rest.

[features.md](features.md) lists every feature by engine, and [gaps.md](gaps.md) what is missing in the data and why.
