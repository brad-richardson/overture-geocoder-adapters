# Roadmap

What we would improve next, in rough order. This is a prototype: nothing here is a commitment.

## Next

1. **Postgres as a source.** Many teams load Overture into their own Postgres tables. A source can
   already be any DuckDB `query`, and `setup` can attach a database, but this is untested. Done when
   an example loads both geocoders from Postgres tables.
2. **Category search in Nominatim.** "Restaurant in Vaduz" finds nothing. Nominatim needs a list of
   phrases per category, which could be generated from Overture's basic categories (275 occur in the
   Netherlands).
3. **Postcode search in Pelias.** "1012LG Amsterdam" finds nothing, because Overture has no postcode
   features. Nominatim derives them from addresses, and we could do the same.

## Needs a design first

4. **Incremental updates.** Every change is a full re-import today: about an hour for Nominatim in
   the Netherlands. The open questions are how to detect changes between releases or in private
   data, and how each geocoder applies them.
5. **Larger areas.** The Netherlands (12.5M records) is the largest run so far. Next would be a
   country with different addressing, such as Japan, then a continent.
6. **Better ranking.** Overture's confidence and population do not affect Nominatim's ranking.

## Schema upkeep

Column types are generated from Overture's published models (`tools/generate_types.py`). If Overture
starts publishing column types itself, we can read those and delete the generator. See
[OvertureMaps/schema#724](https://github.com/OvertureMaps/schema/pull/724).

Workarounds that only a change in Nominatim or Pelias can remove are in
[docs/findings.md](docs/findings.md).
