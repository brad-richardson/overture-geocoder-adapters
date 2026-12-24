# Roadmap

What we would improve next, in rough order. This is a prototype: nothing here is a commitment.

## Next

1. **Larger areas.** Germany and France build in 7 to 16 minutes each (about 37M Nominatim
   records for France). Memory is not the limit: France's build took 411 s with 24 GB and 525 s
   with 12 GB, spilling the rest to disk. Importing Germany into Nominatim takes three to
   five hours. Next: a continent.
2. **Comparison with OpenStreetMap.** Run the public
   [geocoder-tester](https://github.com/geocoders/geocoder-tester) suites against these builds
   and against a stock Nominatim built from OSM for the same country, so results have a baseline.
   France and Germany are done ([docs/comparison.md](docs/comparison.md)): Overture leads on French
   addresses, and the two are about level in Germany (310 and 298 of 408, from 238 before the
   town centre and city fixes). In France, Nominatim
   went from 5,619 to 5,662 of 8,994 with all of them, and to 5,705 with a rule for the 292 cities
   that gave the arrondissement of the same name first. Areas are now joined to
   their own points, and Paris is no longer hidden by its département; full imports of France
   and Germany have all of these rules. Streets in the middle of Bremen named "Bremen-Mitte" as their
   city; [that is mended](docs/comparison.md#bremen-mitte-is-part-of-bremen), and the German database has it by an update, not yet by a full import.
3. **Big cities in Pelias.** In Germany most cities are a town point whose area is a county or
   region with the same wikidata id, and hundreds of their districts are typed as towns. So Pelias
   gave Köln's addresses the town "Innenstadt". The adapter now
   gives such a town that area and makes a town inside a city a borough; France's arrondissements,
   typed as communes, are now a Pelias `county`, and towns get the postcode their addresses
   use ([docs/gaps.md](docs/gaps.md#divisions-towns)). Measured: Germany's checks went
   from 221 to 273 of 408, France's from 6,091 to 6,107 of 8,994
   (6,160 while addresses still went to former communes).

## Later

4. **Better ranking.** Overture's confidence and population do not affect Nominatim's ranking.

## Schema upkeep

Column types are generated from Overture's published models (`tools/generate_types.py`). If Overture
starts publishing column types itself, we can read those and delete the generator. See
[OvertureMaps/schema#724](https://github.com/OvertureMaps/schema/pull/724).

Workarounds that only a change in Nominatim or Pelias can remove are in
[docs/findings.md](docs/findings.md).
