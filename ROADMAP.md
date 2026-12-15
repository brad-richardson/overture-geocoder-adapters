# Roadmap

What we would improve next, in rough order. This is a prototype: nothing here is a commitment.

## Next

1. **OSM addresses where Overture has none, as an option.** The UK, India, South Korea, Sweden,
   Ireland, Turkey and Indonesia have no Overture addresses, and Bavaria is missing from Germany.
   DuckDB reads OSM files directly, so OSM addresses could be another source, used only in areas
   without Overture address coverage. The result would fall under OSM's licence (ODbL), which the
   option has to make clear. Guessing addresses from place names ("21 Ringwood Avenue") is the
   fallback.
2. **Category search in Pelias.** Pelias can filter by category, but it gets only Overture's broad
   category. Giving it the detailed one and its parents would match what Nominatim now does.

## Needs a design first

3. **Incremental updates.** Every change is a full re-import today: about an hour for Nominatim in
   the Netherlands. The open questions are how to detect changes between releases or in private
   data, and how each geocoder applies them.
4. **Larger areas.** The largest run so far is Japan in Pelias (22.9M records). Next would be
   Germany or France, then a continent.
5. **Better ranking.** Overture's confidence and population do not affect Nominatim's ranking.

## Schema upkeep

Column types are generated from Overture's published models (`tools/generate_types.py`). If Overture
starts publishing column types itself, we can read those and delete the generator. See
[OvertureMaps/schema#724](https://github.com/OvertureMaps/schema/pull/724).

Workarounds that only a change in Nominatim or Pelias can remove are in
[docs/findings.md](docs/findings.md).
