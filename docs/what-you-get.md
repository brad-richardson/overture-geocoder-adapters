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
| Germany, 408 | 76%¹ | 73% | 67% |
| France, 8,994 | 63% | 46% | 68% |
| France, without 135 unfair searches² | 64% | 46% | 69% |

¹ 310 of 408, in the newest full import; 305 in the one before.<br>
² 105 expect a village that has since merged into another, and 30 expect the French "Dunkerque" without
asking for French. They are left out for all three.

**These are not "64% of addresses are found".** The tests are deliberately hard, and some cannot be passed by
anyone: about a quarter of the French address searches that failed in a sample have a mistake in the test
itself. In Germany most of the tests are towns and stations, and the difference between 76% and 73% could
be chance. OpenStreetMap does better there on house numbers and regions, Overture on stations and towns.

If you search for an address exactly as Overture writes it, both engines find it more than 99 times in 100
(Liechtenstein and the Netherlands).

## Known weak spots

| What you may see | Where | How often | What helps |
|---|---|---|---|
| **No house numbers at all** | Countries without addresses in Overture: the UK, Ireland, Sweden, Turkey, India, South Korea, Indonesia and most others. 41 countries and territories have them. In Germany, Bavaria has none | Every address there | [Add OpenStreetMap's addresses](guide.md#addresses-from-openstreetmap-where-overture-has-none) |
| **UK postcodes work, addresses don't** | UK. Postcodes come from the businesses that use them | A postcode finds the right spot for 77% (Nominatim) to 94% (Pelias), a business's street address for 26% to 45% | As above: Nominatim then finds 62% of those street addresses |
| **A town without a postcode** | Everywhere: Overture's towns have none. We add one if nearly all addresses in the town share it | Pelias never shows one when you search for the town alone. Big cities have several, so they get none | Search for an address or the postcode itself |
| **An address without a postcode** | Germany, where only 21% of Overture's addresses have one. Italy, Japan, Chile, Colombia, New Zealand, Serbia and Taiwan have none | Most addresses there | Nominatim fills in the nearest one it knows, which can be wrong |
| **A city's point is away from its centre** | German cities in Nominatim | 5 of 82 cities: four by 1 to 2.5 km, and Bremen by 11 km, as the middle of the state | – |
| **A city's name gives another place of that name** | French towns in Nominatim, such as "Clermont" or "Vienne". Most cities used to give the district around them; that is fixed | 8 of 305 towns that share their name with their district; 304 before | Add the département |
| **No city in the address** | The port of Bremen in Bremerhaven, in Nominatim | 74 of 77 streets there, 28 of 100 house numbers | – |
| **Something obscure before something famous** | Nominatim: "tour eiffel" can give a bus stop near Nantes | Names that several places share | Add the town |
| **A station under another name** | German stations in Pelias | You get the right station, but called "Dortmund Hbf" or "Berlin Südkreuz". The right one comes first for 353 of 400 random stations | Compare places, not names |
| **The wrong station** | Pelias, for some names: "Frankfurt (Main) Süd", "Hamm (Westfalen)". In Nominatim, a station listed a second time in the wrong city: "Köln Hauptbahnhof" gives Hamburg | 47 of the same 400 in Pelias | – |
| **The town next door** | A street and number that several towns have, searched with only a postcode they share | Common in rural France | Add the town's name |
| **An English name** | Pelias, if you don't say which language: "Dunkirk", "Munich" | Places with an English name | Ask with `lang=fr` or `lang=de` |
| **A former village is now part of a larger one** | France, where many communes have merged | The answer names today's commune | – |
| **Nothing after a typo or half a word** | Nominatim | Always | Pelias completes half-typed names. [Photon](../README.md#photon-for-search-as-you-type), beside Nominatim, does that and forgives typos |
| **No flat numbers** | Both engines | Always: a flat gives the building's address | – |
| **"pharmacy in Vaduz" finds only places called "Pharmacy"** | Pelias | Free-text search | Filter by category, or use Nominatim |
| **An incomplete credit line** | Nominatim always says "© OpenStreetMap contributors". That is due, but Overture and the address sources are missing | Every answer | Show [the full credit](licenses.md#the-credit-to-show) yourself |

## Before you rely on it

- **License:** most of Overture's themes contain OpenStreetMap data under the ODbL. A public geocoder must credit it,
  and sharing the database has conditions. See [licenses and credit](licenses.md).
- **Size:** Germany and France are the largest countries tried. The whole world has not been.
- **Machine:** a small country runs on a laptop. For Germany plan on 64 GB of memory, 150 GB of fast disk per
  engine and half a day; [what it took](guide.md#a-large-country).
- **New data:** Overture publishes about once a month. Nominatim and Pelias can take only the changes
  ([how](guide.md#updating-to-a-new-release)).
- **Other countries** can need a setting or two. In Andorra or Slovenia, for example, the towns are what
  Overture calls regions; `fetch.py` sees that and writes the setting. Even so, Nominatim gives "Andorra la
  Vella" 1.8 km from its centre. Search for a few towns you know before you trust the rest.

[features.md](features.md) lists every feature by engine, and [gaps.md](gaps.md) what is missing in the data and why.
