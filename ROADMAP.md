# Roadmap

What we would improve next, in rough order. This is a prototype: nothing here is a commitment.

## Next

1. **Reverse geocoding to a town in Pelias** (started, not working yet). "Which town is this point in?"
   returns nothing today. Pelias has a service for it that reads a Who's On First database, so the
   plan is to write our divisions in that format and use the stock image. Two limits are
   already clear: towns that are only points in Overture cannot be found this way, and Pelias will
   label the results `whosonfirst`.
2. **Category search in Nominatim.** "Restaurant in Vaduz" finds nothing. Nominatim needs a list of
   phrases per category, which could be generated from Overture's basic categories (275 occur in the
   Netherlands).
3. **Addresses from places.** The UK has no addresses, but about 2.5M of its places start with a house
   number, such as "21 Ringwood Avenue".

## Needs a design first

4. **Incremental updates.** Every change is a full re-import today: about an hour for Nominatim in
   the Netherlands. The open questions are how to detect changes between releases or in private
   data, and how each geocoder applies them.
5. **Larger areas.** The largest run so far is Japan in Pelias (22.9M records). Next would be
   Germany or France, then a continent.
6. **Better ranking.** Overture's confidence and population do not affect Nominatim's ranking.

## Schema upkeep

Column types are generated from Overture's published models (`tools/generate_types.py`). If Overture
starts publishing column types itself, we can read those and delete the generator. See
[OvertureMaps/schema#724](https://github.com/OvertureMaps/schema/pull/724).

Workarounds that only a change in Nominatim or Pelias can remove are in
[docs/findings.md](docs/findings.md).
