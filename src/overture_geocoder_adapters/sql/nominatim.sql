-- Nominatim mapping: profile records -> rows for Nominatim's `place` table.
-- Input: geo_* tables, admin_level(country, subtype, level).

CREATE OR REPLACE MACRO clean(m) AS
    map_from_entries(list_filter(map_entries(m), lambda e: e.value IS NOT NULL AND e.value <> ''));

-- Overture class -> the OSM tag that Nominatim's ranking knows. `*` is any other class.
CREATE OR REPLACE TABLE feature_tag AS
SELECT feature_type, unnest(classes) AS class, tag, value
FROM (VALUES
    ('water', 'waterway', NULL, ['river', 'stream', 'canal', 'ditch', 'drain', 'tidal_channel', 'waterfall']),
    ('water', 'natural', NULL, ['bay', 'cape', 'geyser', 'hot_spring', 'shoal', 'spring', 'strait']),
    ('water', 'natural', 'sea', ['sea', 'ocean']),
    ('water', 'water', NULL, ['*']),
    ('land', 'place', NULL, ['archipelago', 'island', 'islet']),
    ('land', 'natural', 'wood', ['forest', 'wood']),
    ('land', 'natural', NULL, ['*']),
    ('land_use', 'leisure', NULL, ['garden', 'marina', 'nature_reserve', 'park', 'recreation_ground']),
    ('land_use', 'leisure', 'park', ['village_green']),
    ('land_use', 'place', 'square', ['pedestrian', 'plaza']),
    ('land_use', 'landuse', NULL, ['allotments', 'commercial', 'industrial', 'residential']),
    ('land_use', 'landuse', 'cemetery', ['cemetery', 'grave_yard']),
    ('land_use', 'landuse', 'military', ['airfield', 'barracks', 'base', 'military', 'naval_base', 'training_area']),
    ('land_use', 'boundary', 'national_park', ['national_park', 'state_park']),
    ('land_use', 'boundary', 'protected_area', ['*']),
    ('infrastructure', 'railway', 'station', ['railway_station', 'subway_station']),
    ('infrastructure', 'railway', 'halt', ['railway_halt']),
    ('infrastructure', 'amenity', NULL, ['bus_station', 'ferry_terminal']),
    ('infrastructure', 'highway', NULL, ['bus_stop', 'motorway_junction']),
    ('infrastructure', 'aerialway', 'station', ['aerialway_station']),
    ('infrastructure', 'tourism', NULL, ['artwork', 'viewpoint']),
    ('infrastructure', 'man_made', 'bridge', ['bridge', 'movable', 'viaduct']),
    ('infrastructure', 'man_made', 'tower', ['bell_tower', 'defensive', 'lighting', 'monitoring',
        'observation', 'radar', 'watchtower']),
    ('infrastructure', 'man_made', 'communications_tower', ['communication_tower']),
    ('infrastructure', 'man_made', NULL, ['pier', 'water_tower']),
    ('building', 'building', NULL, ['*']),
    ('infrastructure', 'waterway', NULL, ['dam']),
    ('infrastructure', 'aeroway', 'aerodrome', ['*'])
) AS t(feature_type, tag, value, classes);

-- Two names Nominatim takes for one: Udine's province is "'Udine" in Catalan, with a stray quote.
CREATE OR REPLACE MACRO plain_name(s) AS
    trim(regexp_replace(lower(strip_accents(s)), '[[:punct:][:space:]’]+', ' ', 'g'));
CREATE OR REPLACE MACRO words_of(s) AS string_split(plain_name(s), ' ');

-- A district with the name, the Wikidata id and the area of a town in it is that town, recorded
-- twice: Paris is a county and a locality. Nominatim would put the district first, as the larger
-- kind, so only the town is kept. (An area lent to a town point is that town's own, and stays.)
CREATE OR REPLACE TABLE town_twice AS
SELECT DISTINCT d.id
FROM geo_division d JOIN division_shape s USING (id) JOIN geo_division t
  ON t.names['name'] = d.names['name'] AND t.wikidata = d.wikidata AND t.country = d.country
WHERE d.subtype IN ('macrocounty', 'county', 'localadmin') AND d.is_area AND NOT s.lent
  AND t.subtype = 'locality' AND t.is_area AND ST_Intersects(d.geometry, t.label_point)
  AND ST_Area(t.geometry) BETWEEN 0.95 * ST_Area(d.geometry) AND 1.05 * ST_Area(d.geometry);

-- A district with exactly the name of a town in it: 307 of France's 320 arrondissements, such as
-- "Toulouse". Nominatim ranks the larger of two equal names first, so the city was never the
-- first answer. Such a district is called what its country calls it, "Arrondissement de Toulouse",
-- and keeps no name that is the town's in any language. It is still found by "Toulouse", as part of
-- its name, but after the city. (A plain name kept as an alternative would count in full.)
-- The words come from the data, from names without a language, which Overture leaves out where it is
-- the local one: from the district's own official name, or else from those of the
-- country's other districts of that kind, if at least 3 have one and they agree. In Germany they
-- do not, as "Landkreis" and "Kreisfreie Stadt" are both common, so nothing is guessed there.
-- The own name may bend the short one, as "Provincia dell'Aquila" does "L'Aquila", but has to
-- start with a word that is not in it, unlike "Weiden i.d.OPf.". Where two languages are official
-- all names have a language, so there one of those counts if it starts as others in the country do:
-- "Provincia di Oristano", not the Sardinian "Provìntzia de Aristanis".
CREATE OR REPLACE MACRO starts_with_vowel(s) AS regexp_matches(lower(strip_accents(s)), '^[aeiouy]');

CREATE OR REPLACE TABLE district_name AS
WITH district AS (
    SELECT d.id, d.country, d.subtype, d.geometry, d.names['name'] AS name, d.names, s.lent
    FROM geo_division d JOIN division_shape s USING (id)
    WHERE d.subtype IN ('macrocounty', 'county', 'localadmin') AND d.is_area
),
form AS (
    -- "Arrondissement de " from "Arrondissement de Lens"
    SELECT id, country, subtype, starts_with_vowel(name) AS vowel,
           left(value, length(value) - length(name)) AS words
    FROM (SELECT id, country, subtype, name, 1 AS choice, unnest(string_split(names['official_name'], ';')) AS value
          FROM district
          UNION ALL
          SELECT id, country, subtype, name, 2, unnest(string_split(names['alt_name'], ';')) FROM district)
    WHERE ends_with(value, name) AND regexp_matches(left(value, length(value) - length(name)), '\w.*[\s''’]$')
    QUALIFY row_number() OVER (PARTITION BY id ORDER BY choice, value) = 1
),
first_word AS (
    SELECT country, subtype, string_split(words, ' ')[1] AS word, count(DISTINCT id) AS n
    FROM form GROUP BY country, subtype, word HAVING n >= 3
),
own AS (
    SELECT id, value
    FROM (SELECT id, country, subtype, name, 1 AS choice, unnest(string_split(names['official_name'], ';')) AS value
          FROM district
          UNION ALL
          SELECT id, country, subtype, name, 2, unnest(string_split(e.value, ';'))
          FROM (SELECT *, unnest(map_entries(names)) AS e FROM district) WHERE starts_with(e.key, 'official_name:')) o
    WHERE NOT list_contains(words_of(name), words_of(value)[1])
      AND list_has_any(list_filter(words_of(name), lambda w: length(w) > 2), words_of(value))
      AND (choice = 1 OR EXISTS (FROM first_word f WHERE f.country = o.country AND f.subtype = o.subtype
                                 AND f.word = string_split(o.value, ' ')[1]))
    QUALIFY row_number() OVER (PARTITION BY id ORDER BY choice, value) = 1
),
word AS (
    SELECT f.* FROM first_word f
    WHERE n >= 0.8 * (SELECT count(DISTINCT id) FROM form a WHERE a.country = f.country AND a.subtype = f.subtype)
),
usual AS (
    -- "d'" before a vowel in French: the form most used for names that begin alike.
    SELECT * FROM (SELECT f.country, f.subtype, f.vowel, f.words, count(*) AS n
                   FROM form f JOIN word w ON w.country = f.country AND w.subtype = f.subtype
                       AND w.word = string_split(f.words, ' ')[1]
                   GROUP BY f.country, f.subtype, f.vowel, f.words)
    QUALIFY row_number() OVER (PARTITION BY country, subtype, vowel ORDER BY n DESC, words) = 1
),
shared AS (
    SELECT d.id, any_value(d.name) AS name, any_value(d.names) AS names, any_value(d.country) AS country,
           any_value(d.subtype) AS subtype,
           flatten(flatten(list(list_transform(map_values(t.names), lambda v: string_split(v, ';'))))) AS town_names
    FROM district d JOIN geo_division t ON t.names['name'] = d.name AND t.country = d.country
    WHERE NOT d.lent AND t.subtype = 'locality' AND (t.is_area OR t.class IN ('city', 'town'))
      AND ST_Intersects(d.geometry, t.label_point)
    GROUP BY d.id
),
called AS (
    SELECT s.*, coalesce((SELECT o.value FROM own o WHERE o.id = s.id), coalesce(
        (SELECT f.words FROM form f WHERE f.id = s.id),
        (SELECT any_value(u.words ORDER BY u.vowel = starts_with_vowel(s.name) DESC, u.n DESC) FROM usual u
         WHERE u.country = s.country AND u.subtype = s.subtype)) || s.name) AS new_name
    FROM shared s
)
SELECT id, new_name, clean(map_concat(
           map_from_entries(list_transform(map_entries(names), lambda e: {'key': e.key, 'value':
               array_to_string(list_filter(string_split(e.value, ';'), lambda v: NOT list_contains(
                   list_transform(town_names, lambda t: plain_name(t)),
                   plain_name(regexp_replace(v, '\s*\([^()]+\)\s*$', '')))), ';')})),
           MAP {'name': new_name})) AS names
FROM called WHERE new_name IS NOT NULL;

CREATE OR REPLACE TABLE nominatim_raw AS
WITH district_word AS (
    -- Nominatim also indexes a name without its brackets, so "Augsburg (district)", the English
    -- name of Landkreis Augsburg, made that district as good an answer for "Augsburg" as the
    -- city. Such a name keeps its words and loses the brackets. Only where a town in or beside
    -- the district has that name: "Ammerland (arrondissement)" is still Ammerland.
    SELECT DISTINCT d.id, d.value
    FROM (SELECT id, geometry, unnest(map_values(names)) AS value FROM geo_division
          WHERE subtype IN ('macrocounty', 'county') AND is_area AND NOT contains(names['name'], '(')) d
    JOIN (SELECT label_point, unnest(map_values(names)) AS value FROM geo_division
          WHERE subtype = 'locality' AND class IN ('city', 'town')) t
      ON regexp_replace(d.value, '\s*\([^()]+\)\s*$', '') = regexp_replace(t.value, '\s*\([^()]+\)\s*$', '')
    WHERE regexp_matches(d.value, '\([^()]+\)\s*$') AND ST_Intersects(ST_Envelope(d.geometry), t.label_point)
),
renamed AS (
    SELECT d.id, map_from_entries(list_transform(map_entries(any_value(d.names)), lambda e: {
               'key': e.key, 'value': CASE WHEN list_contains(list(w.value), e.value)
                   THEN regexp_replace(e.value, '\s*\(([^()]+)\)\s*$', ' \1') ELSE e.value END})) AS names
    FROM geo_division d JOIN district_word w USING (id) GROUP BY d.id
),
division_kind AS (
    -- A city district typed as a town is a suburb (see division_shape.sql).
    SELECT d.* REPLACE (CASE WHEN s.lent THEN d.names ELSE coalesce(n.names, r.names, d.names) END AS names),
           s.lent, s.lent_to, CASE WHEN s.subtype = 'borough' THEN 'suburb'
                WHEN d.subtype = 'locality' THEN coalesce(d.class, 'village')
                WHEN d.subtype IN ('macrohood', 'borough') THEN 'suburb'
                WHEN d.subtype IN ('neighborhood', 'microhood') THEN 'neighbourhood'
                WHEN d.subtype = 'dependency' THEN 'country'
                WHEN d.subtype IN ('macroregion', 'region') THEN 'state'
                WHEN d.subtype IN ('macrocounty', 'county') THEN 'county'
                WHEN d.subtype = 'localadmin' THEN 'municipality'
                ELSE d.subtype END AS place,
           tp.postcode AS town_postcode
    FROM geo_division d JOIN division_shape s USING (id) LEFT JOIN geo_town_postcode tp USING (id)
         LEFT JOIN renamed r USING (id) LEFT JOIN district_name n USING (id)
    WHERE d.id NOT IN (FROM town_twice)
),
division AS (
    SELECT CASE WHEN is_area THEN 'R' ELSE 'N' END AS osm_type, d.id, source, 'division' AS feature_type,
           CASE WHEN is_area THEN 'boundary' ELSE 'place' END AS class,
           CASE WHEN is_area THEN 'administrative' ELSE place END AS type,
           names AS name,
           CASE WHEN is_area THEN coalesce(own.level, dflt.level, 15) ELSE 15 END AS admin_level,
           clean(MAP {'country': d.country, 'postcode': town_postcode}) AS address,
           -- An area also names its kind of place, which with the node below lets Nominatim
           -- link the two, as it links an OSM boundary to its town's node. An area lent to a
           -- town point (a German city's county) names none and gets no node: Nominatim then
           -- links it to that town's point by their shared wikidata id. If only their names are
           -- the same, it names the town's kind of place and no wikidata id, as Nominatim links by
           -- name only when the ids do not differ.
           MAP {'wikidata': CASE WHEN lent_to IS NULL THEN wikidata END, 'population': population::VARCHAR,
                'place': CASE WHEN is_area AND NOT lent THEN place ELSE lent_to END} AS extra,
           geometry
    FROM division_kind d
    LEFT JOIN admin_level own ON own.country = d.country AND own.subtype = d.subtype
    LEFT JOIN admin_level dflt ON dflt.country = '*' AND dflt.subtype = d.subtype
    -- The town's own point, for an area: Nominatim then shows the area at the town centre, not
    -- at the middle of its shape, and ranks it as a town rather than by its admin level.
    UNION ALL
    SELECT 'N', id, source, 'division', 'place', place, names, 15,
           clean(MAP {'country': country, 'postcode': town_postcode}),
           MAP {'wikidata': wikidata, 'population': population::VARCHAR}, label_point
    FROM division_kind WHERE is_area AND NOT lent AND ST_Intersects(geometry, label_point)  -- else no link
),
street AS (
    -- Same rule Nominatim applies to its own input: minor ways need a name.
    SELECT 'W' AS osm_type, id, source, 'segment' AS feature_type, 'highway' AS class,
           CASE class WHEN 'unknown' THEN 'road' ELSE class END AS type,
           -- Segments without a name carry a null "name" entry, which clean() drops.
           nullif(clean(map_concat(names, MAP {'ref': array_to_string(refs, ';')})), MAP {}) AS name, 15 AS admin_level,
           NULL::MAP(VARCHAR, VARCHAR) AS address, NULL::MAP(VARCHAR, VARCHAR) AS extra, geometry
    FROM geo_street
    WHERE is_named OR refs <> [] OR class IN ('motorway', 'trunk', 'primary', 'secondary', 'tertiary',
                                'residential', 'living_street', 'unclassified')
),
address AS (
    SELECT 'N' AS osm_type, id, source, 'address' AS feature_type, 'place' AS class, 'house' AS type,
           NULL::MAP(VARCHAR, VARCHAR) AS name, 15 AS admin_level,
           -- `place` keeps the street name searchable when no road carries it;
           -- with `street`, Nominatim would silently use the nearest road instead.
           -- An address without a street belongs to its town or village in the same way.
           clean(MAP {'housenumber': number, 'conscriptionnumber': number_parts[1],
                      'streetnumber': number_parts[2], 'street': CASE WHEN has_road THEN street END,
                      'place': CASE WHEN NOT has_road THEN coalesce(street, city) END, 'unit': unit, 'postcode': postcode,
                      'city': city, 'country': country}) AS address,
           NULL::MAP(VARCHAR, VARCHAR) AS extra, geometry
    FROM geo_address
),
poi AS (
    SELECT 'N' AS osm_type, id, source, 'place' AS feature_type, 'poi' AS class, kind AS type,
           names AS name, 15 AS admin_level,
           clean(MAP {'postcode': postcode, 'city': city, 'country': country}) AS address,
           MAP {'website': website, 'phone': phone, 'overture:freeform': freeform,
                'overture:confidence': confidence::VARCHAR, 'overture:category': category} AS extra,
           geometry
    FROM geo_place
),
feature AS (
    SELECT CASE ST_Dimension(geometry) WHEN 0 THEN 'N' WHEN 1 THEN 'W' ELSE 'R' END AS osm_type,
           id, source, f.feature_type, coalesce(own.tag, other.tag) AS class,
           CASE WHEN own.tag IS NULL THEN coalesce(other.value, f.class) ELSE coalesce(own.value, f.class) END AS type,
           names AS name, 15 AS admin_level, NULL::MAP(VARCHAR, VARCHAR) AS address,
           MAP {'wikidata': wikidata, 'overture:class': f.class} AS extra, geometry
    FROM geo_feature f
    LEFT JOIN feature_tag own ON own.feature_type = f.feature_type AND own.class = f.class
    LEFT JOIN feature_tag other ON other.feature_type = f.feature_type AND other.class = '*'
)
SELECT *, feature_type || '/' || id AS key
FROM (FROM division UNION ALL FROM street UNION ALL FROM address UNION ALL FROM poi
      UNION ALL FROM feature);

-- Category search ("restaurant in Vaduz"). Every category a place belongs to becomes an English
-- phrase that finds all kinds below it: "restaurant" also finds pizza_restaurant. extra_phrase
-- adds words the categories do not have ("supermarket") and other languages.
CREATE OR REPLACE MACRO plural(p) AS CASE
    WHEN regexp_matches(p, '[^aeiou]y$') THEN p[:-2] || 'ies'
    WHEN regexp_matches(p, '(s|x|z|ch|sh)$') THEN p || 'es'
    ELSE p || 's' END;

CREATE OR REPLACE VIEW nominatim_phrase AS
WITH kind_of AS (
    SELECT DISTINCT unnest(kinds) AS category, kind FROM geo_place WHERE kind <> 'unknown'
),
word AS (
    SELECT DISTINCT category, replace(category, '_', ' ') AS phrase, true AS english FROM kind_of
    UNION SELECT category, phrase, english FROM extra_phrase
),
form AS (
    SELECT category, phrase AS label, 'N' AS plural, english FROM word
    UNION SELECT category, plural(phrase), 'Y', english FROM word WHERE english
)
SELECT DISTINCT label || suffix AS phrase, 'poi' AS class, kind AS type, operator, plural
FROM form JOIN kind_of USING (category),
     (VALUES ('', '-'), (' in', 'in'), (' near', 'near')) AS op(suffix, operator)
WHERE english OR operator = '-'
ORDER BY ALL;

