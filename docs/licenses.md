# Licenses and credit

What applies to the code, the geocoders, the data and the answers. Read on December 24, 2026, from the
publishers' own pages, which are linked and decide if this page differs.

**This is not legal advice.** It is what we read and how we understand it. [What we could not
confirm](#what-we-could-not-confirm) is listed at the end. Ask a lawyer before you build a product on it.

## In short

- **The code here** is MIT.
- **Running it for yourself or inside your organization** asks the least of you.
- **Offering search to the public** means crediting OpenStreetMap, Overture and the address sources.
- **Giving someone the database** means the parts from OpenStreetMap stay under the ODbL, and mixing your own
  private data into it needs care.

## The code

This repository is under the [MIT license](../LICENSE). It contains no geocoder code and no map data. Its one
runtime dependency, DuckDB, is [MIT](https://github.com/duckdb/duckdb/blob/main/LICENSE) too. The column types in
`overture_types.json` are generated from Overture's
[`overture-schema` package](https://pypi.org/project/overture-schema/), also MIT.

## The geocoders

You download these yourself, as published images or files. We change none of them.

| Software | License | How we use it |
|---|---|---|
| [Nominatim 5.3.3](https://github.com/osm-search/Nominatim/blob/v5.3.3/README.md#license) | "The Python source code is available under a GPL license version 3 or later." Other files are under GPLv2, and some under Apache 2.0 | `docker/bootstrap.py` and `docker/update.py` run inside its container and call its Python functions |
| [mediagis/nominatim](https://github.com/mediagis/nominatim-docker/blob/master/LICENSE), the image | CC0 1.0 for the image's recipe. The software inside keeps its own licenses | Started as it is |
| Pelias: [api](https://github.com/pelias/api/blob/master/LICENSE), [schema](https://github.com/pelias/schema/blob/master/LICENSE), [csv-importer](https://github.com/pelias/csv-importer/blob/master/LICENSE), [placeholder](https://github.com/pelias/placeholder/blob/master/LICENSE), [pip-service](https://github.com/pelias/pip-service/blob/master/LICENSE), [libpostal-service](https://github.com/pelias/libpostal-service/blob/master/LICENSE) | MIT | Reads files we write |
| [libpostal](https://github.com/openvenues/libpostal/blob/master/LICENSE), used by Pelias | MIT for the software | Not called by us |
| Elasticsearch 8.19.25, used by Pelias | The image is labeled Elastic License 2.0 | Not called by us, except to delete records in an update |
| [Photon 1.3.0](https://github.com/komoot/photon/blob/master/LICENSE) | Apache 2.0 | Copies the Nominatim database |

- **Nominatim:** our two scripts are MIT, but they only run together with Nominatim's GPL code. If you give someone
  an image or a bundle with both, the GPL applies to Nominatim's part, and may reach the scripts.
- **Elasticsearch:** the [Elastic License 2.0](https://www.elastic.co/licensing/elastic-license) says "You may not
  provide the software to third parties as a hosted or managed service, where the service provides users with access to
  any substantial set of the features or functionality of the software." Read it before you sell hosted Pelias.

## The data

`examples/fetch.py` downloads all six Overture themes. [Overture's attribution
page](https://docs.overturemaps.org/attribution/) gives these licenses:

| Theme | We load | License | Sources Overture names |
|---|---|---|---|
| Divisions | Towns, regions, countries | **ODbL** | OpenStreetMap, geoBoundaries, Esri Community Maps, Land Information New Zealand |
| Transportation | Roads | **ODbL** | OpenStreetMap, TomTom |
| Base | Rivers, parks, stations and so on | **ODbL** | OpenStreetMap and others |
| Buildings | Buildings with a name | **ODbL** | OpenStreetMap, Microsoft, Google, Esri and others |
| Places | Businesses and other places | By source: CDLA Permissive 2.0, Apache 2.0 (Foursquare), CC0 (AllThePlaces) | Meta, Microsoft, Foursquare and others |
| Addresses | House numbers | By country, and sometimes by state or county | National and local governments, mostly through OpenAddresses |

So **every normal build contains OpenStreetMap data**, even if you never add an OpenStreetMap file. If you do add one
for [missing addresses](guide.md#addresses-from-openstreetmap-where-overture-has-none), the addresses come under the
ODbL as well.

The build prints a license note when it finds OpenStreetMap named in the data's own `sources` column, or when you add an
OpenStreetMap file. It cannot tell if your copy of the data leaves that column out.

Of the addresses, Overture says: "All carry permissive open licenses. Some have special terms or require attribution."
For example, Luxembourg is CC0, France is Licence Ouverte 2.0, Austria is CC BY 4.0, and Germany differs by state.
Look up every country you load.

## What the ODbL asks

OpenStreetMap [sums it up](https://www.openstreetmap.org/copyright): "You are free to copy, distribute, transmit and
adapt our data, as long as you credit OpenStreetMap and its contributors. If you alter or build upon our data, you may
distribute the result only under the same license." The [full text](https://opendatacommons.org/licenses/odbl/1-0/) and
the OpenStreetMap Foundation's [geocoding
guideline](https://osmfoundation.org/wiki/Licence/Community_Guidelines/Geocoding_-_Guideline) go further:

**You run it only inside your organization.** Section 4.5 says use of a derivative database "internally within an
organisation is not to the public and therefore does not fall under the requirements of Section 4.4", the share-alike
section.

**You offer search to the public.** Two things:

- *Credit.* "Geocoders that use OpenStreetMap data must credit OpenStreetMap", and so must "applications that
  incorporate a geocoder".
- *Share-alike.* The guideline says that if the geocoder uses a modified version of the OpenStreetMap database, "then
  Publicly Using the Geocoder will trigger share-alike obligations on the Derivative Database". We join river pieces,
  change capitals and combine sources, so plan for this. Section 4.6 then asks you to offer people a copy of that
  database or of your changes.

**Someone stores the answers.** "Individual Geocoding Results are insubstantial database extracts", which can be kept
with other data without share-alike. That ends when they are "used to create a new database that contains the whole
or a substantial part" of OpenStreetMap: collecting every street of a city is not an answer to a search.

**You share the database, a build folder or an index.** Share it under the ODbL, with a link to the license and the
credits below. If your own records are in it, sort out first whether they can go along.

**You mix in private data.** Whether your records must be shared depends on whether the result is one "derivative"
database or a "collective" one of independent parts. The [collective database
guideline](https://osmfoundation.org/wiki/Licence/Community_Guidelines/Collective_Database_Guideline_Guideline)
says it stays collective "so long as the data used for a particular data type is either all OSM or all non-OSM within
the same regional cut." Adding your streets to Overture's streets, for example, does not meet that.

## The credit to show

Put this where people see the search results, or one click away, with links:

> © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
> [Overture Maps Foundation](https://docs.overturemaps.org/attribution/)

The words are the ones [Overture uses](https://docs.overturemaps.org/attribution/) in its own Explore tool. Then add the
address sources of the countries you load, in Overture's wording. For Austria: "© Austrian Address Register. Available
under CC BY 4.0."

**The geocoders do not do this for you.** Nominatim's answers always say "Data © OpenStreetMap contributors", which is due
but leaves out the rest. We have not checked what Pelias and Photon answer.

If you pass on the data itself, two place sources ask for more. The [CDLA Permissive
2.0](https://cdla.dev/permissive-2-0/) lets you share data "so long as the Data Recipient makes available the text of
this agreement with the shared Data", and Overture's page links a notice file for Foursquare's.

## What we could not confirm

- Whether a loaded database is a derivative or a collective database under the ODbL. We found nothing from Overture or
  the OpenStreetMap Foundation about a geocoder built from Overture's mix.
- Whether every address and place license may be combined with ODbL data in one shared database.
- The terms for TomTom's data in the transportation theme: Overture's page names it without a license. The same goes for
  Portugal's addresses.
- Whether the GPL reaches our two Nominatim scripts.
- A license for libpostal's trained model. The software is MIT; its README says the model was trained on OpenStreetMap
  and OpenAddresses.
- The license of everything inside the Docker images, such as the operating system and PostgreSQL.
- Nominatim's optional Wikipedia ranking file: we found no license for it, so we do not use it.
