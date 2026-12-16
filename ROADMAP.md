# Roadmap

What we would improve next, in rough order. This is a prototype: nothing here is a commitment.

## Next

1. **Incremental updates.** Every change is a full re-import today: about an hour for Nominatim in
   the Netherlands. Overture keeps GERS ids stable between releases and publishes a changelog of
   added, changed and removed ids with each one, so a release could be applied as a diff. Private
   data needs its own way to detect changes. Nominatim updates records through its `place` table,
   Pelias by id in Elasticsearch, and Photon can follow a Nominatim database. Needs a design first.
2. **Category search in Pelias.** Pelias can filter by category, but it gets only Overture's broad
   category. Giving it the detailed one and its parents would match what Nominatim now does.
3. **Tidy address names.** Some sources write street names in capitals ("CALLE 23", "POST Road")
   or use codes for streets without a name ("UYCALDS_SN_003"). Title-case the first and drop the
   second.

## Later

4. **Larger areas.** The largest run so far is Japan in Pelias (22.9M records). Next would be
   Germany or France, then a continent.
5. **Better ranking.** Overture's confidence and population do not affect Nominatim's ranking.

## Schema upkeep

Column types are generated from Overture's published models (`tools/generate_types.py`). If Overture
starts publishing column types itself, we can read those and delete the generator. See
[OvertureMaps/schema#724](https://github.com/OvertureMaps/schema/pull/724).

Workarounds that only a change in Nominatim or Pelias can remove are in
[docs/findings.md](docs/findings.md).
