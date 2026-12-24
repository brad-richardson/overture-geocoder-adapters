# overture-geocoder-adapters

Load [Overture Maps](https://overturemaps.org) data into open geocoders you run yourself.

> **Prototype.** Not a service, not supported, and not an official Overture Maps Foundation project.

A geocoder turns "1 Place d'Armes, Luxembourg" into a point on the map, and a point back into an address.
Most open ones expect OpenStreetMap files. This project turns data in the
[Overture schema](https://docs.overturemaps.org/schema/) (Overture's releases, your own data, or both)
into the input that the **unmodified** geocoders already read. Nothing is converted to OSM's format on the way.

## What it works with

| Geocoder | What this project does | Good for | Largest area tried |
|---|---|---|---|
| [Nominatim](https://nominatim.org) 5.3.3 | Writes its input table and starts its import | Whole addresses, reverse geocoding, "restaurant in Utrecht" | Germany, France |
| [Pelias](https://pelias.io) | Writes files for its standard importer and town lookup. No Who's On First data needed | Search as you type, half-typed names | Germany, France |
| [Photon](https://github.com/komoot/photon) 1.3.0 | Nothing special: it copies the Nominatim database above | Search as you type, typos | Slovakia, Tokyo |

You can search for addresses, towns, streets, businesses, stations, rivers and parks, and look up what is at
a point. You can add your own records and load a new Overture release without starting over.
[features.md](docs/features.md) lists every feature by engine.

## Try it

Luxembourg, from nothing to a first answer. You need git, Docker with Compose, and
[uv](https://docs.astral.sh/uv/) (it brings its own Python). For Nominatim allow 4 GB of memory and
4 GB of disk; for Pelias 8 GB of memory and 10 GB of disk. The first `up` downloads 0.4 GB for Nominatim and
2.6 GB for Pelias. All images also come for ARM.

```bash
git clone https://github.com/brad-richardson/overture-geocoder-adapters.git
cd overture-geocoder-adapters
uv run python examples/fetch.py LU                       # Overture's data and a config, 46 MB, 1 minute
```

For another country, use its two-letter code (GB for the UK) in place of LU and lu. Check
[what you get and what you don't](docs/what-you-get.md) first: many countries have no addresses in Overture.

### Nominatim

```bash
uv run overture-geocoder-adapters build data/lu.toml
docker compose up -d                                     # stock mediagis/nominatim:5.3.3
until curl -sf http://127.0.0.1:8180/status; do sleep 5; done       # the import: 2 to 3 minutes
curl "http://127.0.0.1:8180/search?q=1+Place+d'Armes,+Luxembourg&format=jsonv2"
```

The answer is "1, Place d'Armes, Ville-Haute, Luxembourg, …". `docker compose logs -f` shows how far the
import is, and why if it never ends.

### Pelias

```bash
uv run overture-geocoder-adapters build data/lu.toml --target pelias
docker compose -f compose.pelias.yml up -d               # stock Pelias images; returns after the import
until curl -sf "http://127.0.0.1:4180/v1/search?text=Luxembourg" -o /dev/null; do sleep 2; done
curl "http://127.0.0.1:4180/v1/search?text=1+Place+d'Armes,+Luxembourg"
```

### Photon, for search-as-you-type

Nominatim has no autocomplete or typo tolerance. [Photon](https://github.com/komoot/photon) adds both
by copying from a Nominatim database, and it works on ours unchanged. With the Nominatim above running:

```bash
docker compose -f compose.photon.yml up -d --build
curl 'http://127.0.0.1:2322/api?q=acme+tesl'             # half a name, or a typo, is enough
```

For another Nominatim, set `NOMINATIM` to its compose project name, plus `PROJECT` and `PORT`. After
re-importing or [updating](docs/guide.md#updating-to-a-new-release) Nominatim, run `down -v` here as well. Results carry the original id in `extra`.

### Start again, or remove it

**Before loading other data, delete the old database.** Nominatim keeps the first import without a word,
and Pelias adds the new records to the old ones.

```bash
docker compose down -v
docker compose -f compose.pelias.yml down -v
```

`up` repeats the Pelias import every time. To restart a loaded stack, `docker start` its elasticsearch,
libpostal, placeholder, pip and api containers instead.

### Go further

The [guide](docs/guide.md) covers [your own data](docs/guide.md#with-your-own-data),
[Postgres](docs/guide.md#from-postgres),
[addresses from OpenStreetMap](docs/guide.md#addresses-from-openstreetmap-where-overture-has-none) where
Overture has none, [a large country](docs/guide.md#a-large-country) and
[updating to a new release](docs/guide.md#updating-to-a-new-release).

## How good are the answers?

Public test searches written by others ([geocoder-tester](https://github.com/geocoders/geocoder-tester)), the
same ones for every engine:

| Searches answered as expected | Overture in Nominatim | OpenStreetMap in Nominatim | Overture in Pelias |
|---|---|---|---|
| Germany, 408 | 310 (76%) | 298 (73%) | 273 (67%) |
| France, 8,994 | 5,705 (63%) | 4,113 (46%) | 6,107 (68%) |

- **How it was measured:** full imports of each country, Overture release 2026-11-18.0, against stock
  Nominatim with OpenStreetMap extracts from December 16 and 17, 2026. Neither Nominatim had its optional
  Wikipedia ranking. [comparison.md](docs/comparison.md) has the method and every failure group.
- **These are not "63% of addresses are found".** The tests are deliberately hard, and some are wrong.
- **The German difference could be chance.** The German Overture build also uses OpenStreetMap addresses where
  Overture has none, mostly in Bavaria.
- **Photon has no score:** it has not been run on these tests.

Looking up loaded addresses by their own text finds the right one first more than 99 times in 100
(Liechtenstein and the Netherlands). That shows the loading is faithful, not that real searches do as well.
[results.md](docs/results.md) has those figures and the harder countries.

## Known limits

- **No house numbers in many countries.** Overture has addresses for 41 countries and territories, not for the
  UK, Ireland, Sweden, India and most others, nor for Bavaria.
- **Nothing larger than Germany or France has been tried.** Plan on 64 GB of memory, 150 GB of fast disk per
  engine and half a day for a country that size.
- **Nominatim** has no typo tolerance or search as you type, and can put an obscure place before a famous one.
- **Pelias** names the wrong station for some searches, and finds categories only by their Overture id.
- **Photon** keeps places that an update should delete, because of a bug in 1.3.0.
- **The credit line** in Nominatim's answers names only OpenStreetMap. You have to add the others yourself.
- **It leans on internals.** The Nominatim part calls internal functions, so it is pinned to 5.3.

[what-you-get.md](docs/what-you-get.md) says how often each one happens and what helps.

## Documentation

| | |
|---|---|
| [What you get and what you don't](docs/what-you-get.md) | Read this first if you are deciding whether to use it |
| [Guide](docs/guide.md) | Your own data, Postgres, large countries, updates |
| [Features](docs/features.md) | What each engine supports |
| [How it works](docs/how-it-works.md) | The steps from Overture's files to an import |
| [Germany and France](docs/comparison.md), [smaller countries](docs/results.md) | How everything was measured |
| [Gaps](docs/gaps.md), [findings](docs/findings.md) | What is missing in the data and the engines, and our workarounds |
| [Licenses and credit](docs/licenses.md) | What applies to the code, the engines, the data and the answers |
| [Roadmap](ROADMAP.md) | What might come next |

## License

The code is [MIT](LICENSE). The geocoders and the data have their own licenses. **Most of Overture's themes
contain OpenStreetMap data under the ODbL**, so a public geocoder built with this must credit OpenStreetMap, and
sharing its database has conditions. Read [licenses and credit](docs/licenses.md) before you offer either to others.
