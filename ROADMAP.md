# Roadmap

What we would improve next, in rough order. This is a prototype: nothing here is a commitment.

## Next

1. **Tidy address names.** Some sources write street names in capitals ("CALLE 23", "POST Road")
   or use codes for streets without a name ("UYCALDS_SN_003"). Title-case the first and drop the
   second.

## Later

2. **Larger areas.** The largest run so far is Japan in Pelias (22.9M records). Next would be
   Germany or France, then a continent.
3. **Better ranking.** Overture's confidence and population do not affect Nominatim's ranking.

## Schema upkeep

Column types are generated from Overture's published models (`tools/generate_types.py`). If Overture
starts publishing column types itself, we can read those and delete the generator. See
[OvertureMaps/schema#724](https://github.com/OvertureMaps/schema/pull/724).

Workarounds that only a change in Nominatim or Pelias can remove are in
[docs/findings.md](docs/findings.md).
