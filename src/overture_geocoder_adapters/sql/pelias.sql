-- Pelias mapping: profile records -> rows for the stock pelias/csv-importer.
-- Input: geo_* tables (profile.sql, hierarchy.sql), pelias_layer(country, subtype, layer).
-- Overture division subtypes and Pelias admin layers share most of their names.
-- Pelias puts any borough before every town under 500,000 people, whatever their populations, so
-- "Münster" would give Stuttgart's district Münster. A district that shares its name with a
-- larger town becomes a neighbourhood, which Pelias puts after towns. Most districts have no
-- population in Overture. Then only a place classed as a town, or with 5,000 people (where Pelias
-- starts to rank towns higher), counts as larger: Wuppertal's Barmen stays before a village.
CREATE OR REPLACE TABLE division_layer AS
WITH layered AS (
    SELECT d.id, coalesce(own.layer, dflt.layer) AS layer, g.country, g.class, g.population,
           lower(g.names['name']) AS name
    FROM geo_division g JOIN division_shape d USING (id)
    LEFT JOIN pelias_layer own ON own.country = g.country AND own.subtype = d.subtype
    LEFT JOIN pelias_layer dflt ON dflt.country = '*' AND dflt.subtype = d.subtype
),
town AS (
    SELECT country, name, max(coalesce(population, 0)) AS population,
           bool_or(coalesce(class IN ('city', 'town'), false)) AS is_town
    FROM layered WHERE layer = 'locality' GROUP BY ALL
)
SELECT l.id, CASE WHEN l.layer = 'borough' AND (t.population > l.population
                       OR (l.population IS NULL AND (t.is_town OR t.population >= 5000))) THEN 'neighbourhood'
                  ELSE l.layer END AS layer
FROM layered l LEFT JOIN town t ON t.name = l.name AND t.country IS NOT DISTINCT FROM l.country;

-- Placeholder, the Pelias service that resolves town names, only takes integer
-- ids, and they must match the parent ids. So divisions use a hashed id here and
-- keep their own id in the addendum. int_id() is defined in loader.py.
CREATE OR REPLACE TABLE division_parent AS
SELECT n.num, d.id, l.layer, d.country, label_point,
       {'id': int_id('division/' || d.id)::VARCHAR, 'name': d.names['name'], 'source': d.source,
        'abbr': CASE WHEN l.layer = 'country' THEN upper(d.country) END} AS parent
FROM geo_division d JOIN division_num n USING (id) JOIN division_layer l USING (id);

CREATE OR REPLACE TABLE contained AS
WITH one AS (
    SELECT s.divisions, p.layer, p.parent FROM geo_division_set s JOIN division_parent p USING (num)
    QUALIFY row_number() OVER (PARTITION BY s.divisions, p.layer ORDER BY s.num) = 1
)
SELECT divisions, map_from_entries(list({'k': layer, 'v': [parent]} ORDER BY layer)) AS parents
FROM one GROUP BY ALL;

-- Many towns are only points in Overture, so containment alone misses them. Most
-- records name their own town: find the nearest locality of that name, or else the
-- nearest suburb or district, because some addresses name that instead. Looked up once per town name and 0.05 degree tile, not once per address.
CREATE OR REPLACE VIEW named_town AS
SELECT 'address' AS feature_type, id, city, country, geometry FROM geo_address
UNION ALL SELECT 'place', id, city, country, geometry FROM geo_place
UNION ALL SELECT 'postcode', id, city, country, geometry FROM geo_postcode;

CREATE OR REPLACE TABLE town AS
WITH asked AS (
    SELECT DISTINCT lower(city) AS city, country, tile(ST_X(geometry)) AS x, tile(ST_Y(geometry)) AS y
    FROM named_town WHERE city IS NOT NULL
)
SELECT a.*, d.parent
FROM asked a JOIN division_parent d
  ON lower(d.parent.name) = a.city AND d.country IS NOT DISTINCT FROM a.country 
 AND d.layer IN ('locality', 'localadmin', 'borough', 'neighbourhood')
WHERE ST_Distance(ST_Centroid(tile_box(x, y)), d.label_point) < 0.3
QUALIFY row_number() OVER (PARTITION BY a.city, a.country, x, y
                           ORDER BY d.layer <> 'locality',
                                    ST_Distance(ST_Centroid(tile_box(x, y)), d.label_point), d.id) = 1;

CREATE OR REPLACE TABLE record_key AS
SELECT feature_type, id, divisions, NULL::VARCHAR AS town_id FROM geo_member WHERE feature_type NOT IN ('address', 'place', 'postcode')
UNION ALL
SELECT feature_type, a.id, m.divisions, t.parent.id
FROM named_town a
LEFT JOIN geo_member m USING (feature_type, id)
LEFT JOIN town t ON t.city = lower(a.city) AND t.country IS NOT DISTINCT FROM a.country
                AND t.x = tile(ST_X(a.geometry)) AND t.y = tile(ST_Y(a.geometry))
WHERE m.id IS NOT NULL OR t.parent IS NOT NULL;

-- One finished parent record per distinct combination. Pelias displays the first
-- entry of a layer, so a containing locality still wins over the named town.
CREATE OR REPLACE TABLE parents AS
SELECT k.divisions, k.town_id,
       CASE WHEN k.town_id IS NULL OR lower(t.parent.name) = lower(c.parents[t.layer][1].name) THEN c.parents
            ELSE map_concat(coalesce(c.parents, MAP {}), MAP {
                t.layer: list_concat(coalesce(c.parents[t.layer], []), [t.parent])})
       END AS parents
FROM (SELECT DISTINCT divisions, town_id FROM record_key) k
LEFT JOIN contained c ON c.divisions = k.divisions
LEFT JOIN division_parent t ON t.parent.id = k.town_id;

-- The town a street counts as part of: one record per street name in each.
CREATE OR REPLACE MACRO street_town(parents) AS
    coalesce(parents['locality'], parents['localadmin'], parents['county'])[1].id;

CREATE OR REPLACE MACRO aliases(names) AS list_distinct(list_concat(
    [names['name']], string_split(names['alt_name'], ';'), string_split(names['short_name'], ';'),
    string_split(names['official_name'], ';')));

-- Pelias filters by any of a record's categories. Keeps the order, drops repeats and the
-- placeholders for no category ("yes" is a building without a class).
CREATE OR REPLACE MACRO categories(l) AS
    list_filter(l, lambda c, i: list_position(l, c) = i AND c NOT IN ('unknown', 'yes'));

-- A street's postcode: the one its addresses in that town use, if they all use the same.
CREATE OR REPLACE TABLE street_postcode AS
WITH used AS (
    SELECT k.divisions, a.street, upper(trim(a.postcode)) AS postcode
    FROM geo_address a JOIN record_key k ON k.feature_type = 'address' AND k.id = a.id
    WHERE a.street IS NOT NULL AND trim(a.postcode) <> ''
    GROUP BY ALL
)
SELECT street_town(c.parents) AS town, street_key(street) AS key, min(postcode) AS postcode
FROM used JOIN contained c USING (divisions)
GROUP BY ALL HAVING town IS NOT NULL AND min(postcode) = max(postcode);

-- German railway stations, as people type them. Overture has "Dortmund Hbf" or just "Bamberg",
-- people type "Dortmund Hauptbahnhof" and "Bahnhof Bamberg". Pelias's parser takes both for a
-- street, because of the "-hof", and then prefers whatever has those words as its street: a road
-- called "Hauptbahnhof" in another town. So a station gets the other forms as names, and the
-- station word as its street. Its town or its name then decides between stations.
-- popularity settles the rest: a town's own station before others, and halts last.
-- Of "Bahnhof Berlin Südkreuz" Pelias looks for "Bahnhof" in the name and for the rest only among
-- the areas that a record lies in, so all of Berlin's stations would tie. A station's own name is
-- therefore a second entry of its town. Pelias displays only the first.
CREATE OR REPLACE TABLE station AS
WITH named AS (
    SELECT f.id, f.class, c.parents['locality'][1].name AS town,
           regexp_replace(regexp_replace(f.names['name'], '\bHbf\b\.?', 'Hauptbahnhof', 'g'),
                          '\b(Bhf|Bf)\b\.?', 'Bahnhof', 'g') AS name,
           c.parents['country'][1].abbr IN ('DE', 'AT', 'LI') AS is_german,
           trim(regexp_replace(f.names['name'], '(?i)\b((haupt)?bahnhof|hbf|bhf|bf)\b\.?', '', 'g')) AS own_name,
           p.parents, f.source,
           list_filter(['locality', 'borough', 'county'], lambda l: p.parents[l] IS NOT NULL)[1] AS area
    FROM geo_feature f
    JOIN record_key k ON k.feature_type = f.feature_type AND k.id = f.id
    JOIN contained c USING (divisions)
    JOIN parents p ON p.divisions = k.divisions AND p.town_id IS NOT DISTINCT FROM k.town_id
    WHERE f.class IN ('railway_station', 'railway_halt')
),
typed AS (
    SELECT id, class, town, CASE WHEN own_name <> '' AND area IS NOT NULL
               AND NOT list_contains(list_transform(parents[area], lambda a: a.name), own_name)
               THEN map_concat(parents, MAP {area: list_append(parents[area],
                   {'id': id, 'name': own_name, 'source': source, 'abbr': NULL})}) END AS parents, CASE
               WHEN regexp_full_match(name, '(?i)(haupt)?bahnhof( \(.*\))?') THEN concat_ws(' ', town, name)
               WHEN regexp_matches(name, '(?i)bahnhof') THEN name
               ELSE 'Bahnhof ' || name END AS name
    FROM named WHERE is_german OR regexp_matches(name, '(?i)bahnhof')
)
SELECT id, concat_ws(';', name, CASE WHEN name LIKE '%Hauptbahnhof%' THEN replace(name, 'Hauptbahnhof', 'Hbf') END) AS alt_name,
       regexp_extract(name, '(?i)\p{L}*bahnhof') AS street,
       CASE WHEN class = 'railway_halt' THEN 500
            WHEN trim(regexp_replace(name, '(?i)(haupt)?bahnhof', '')) = town THEN 2000
            ELSE 1000 END::BIGINT AS popularity,
       to_json(parents) AS parent_json
FROM typed;

CREATE OR REPLACE VIEW pelias_rows AS
WITH division AS (
    SELECT d.source, l.layer, d.id, 'division' AS feature_type, names,
           NULL AS housenumber, NULL AS street, tp.postcode, NULL::VARCHAR[] AS categories,
           greatest(population, 1) AS popularity, label_point AS point, NULL::VARCHAR AS part
    FROM geo_division d JOIN division_layer l USING (id) LEFT JOIN geo_town_postcode tp USING (id)
),
street AS (
    -- Pelias wants one record per street, not one per segment.
    SELECT s.source, 'street' AS layer, s.id, 'segment' AS feature_type, names,
           NULL, names['name'], sp.postcode, NULL, NULL::BIGINT, ST_LineInterpolatePoint(geometry, 0.5), NULL
    FROM geo_street s
    LEFT JOIN record_key k ON k.feature_type = 'segment' AND k.id = s.id
    LEFT JOIN contained c USING (divisions)
    LEFT JOIN street_postcode sp ON sp.town = street_town(c.parents) AND sp.key = street_key(names['name'])
    WHERE is_named
    QUALIFY row_number() OVER (
        PARTITION BY names['name'], street_town(c.parents)
        ORDER BY ST_Length(geometry) DESC, s.id) = 1
),
road AS (
    -- Road numbers work the same way: one "A2" per town that it passes through. The segment
    -- may already be in use for its street name, so the number becomes part of the id.
    SELECT s.source, 'street', s.id, 'segment', MAP {'name': ref, 'alt_name': replace(ref, ' ', '')},
           NULL, ref, NULL, NULL, NULL::BIGINT, ST_LineInterpolatePoint(geometry, 0.5), replace(ref, ' ', '')
    FROM (SELECT *, unnest(refs) AS ref FROM geo_street) s
    LEFT JOIN record_key k ON k.feature_type = 'segment' AND k.id = s.id
    LEFT JOIN contained c USING (divisions)
    QUALIFY row_number() OVER (
        PARTITION BY replace(ref, ' ', ''), street_town(c.parents)
        ORDER BY ref LIKE '% %' DESC, ST_Length(geometry) DESC, s.id) = 1
),
feature AS (
    -- A river is also a waterway, a bell tower a tower.
    SELECT source, 'venue', id, feature_type,
           CASE WHEN st.id IS NULL THEN names ELSE map_concat(names, MAP {
               'alt_name': concat_ws(';', names['alt_name'], st.alt_name)}) END,
           NULL, st.street, NULL, categories([kind, class]), coalesce(st.popularity, 1000), label_point, NULL
    FROM geo_feature LEFT JOIN station st USING (id)
),
address AS (
    -- Pelias needs a street. Where there is none, the town or village takes its place.
    SELECT source, 'address', id, 'address', MAP {'name': number || ' ' || coalesce(street, city)},
           number, coalesce(street, city), postcode, NULL, NULL::BIGINT, geometry, NULL
    FROM geo_address
),
venue AS (
    -- Every level of the taxonomy, so that categories=restaurant also finds pizza restaurants.
    -- The broad category stays too, for callers that filter by it.
    SELECT source, 'venue', id, 'place', names, NULL, NULL, postcode,
           categories(list_append(kinds, category)),
           greatest((confidence * 1000)::BIGINT, 1), geometry, NULL
    FROM geo_place
),
postcode AS (
    SELECT source, 'postalcode', id, 'postcode', MAP {'name': postcode, 'alt_name': key || ';' || spaced}, NULL, NULL, postcode, NULL,
           NULL::BIGINT, geometry, NULL
    -- Found with or without the space that some countries put in the middle.
    FROM (SELECT *, CASE WHEN country IN ('gb', 'ca') THEN regexp_replace(key, '(...)$', ' \1')
                         WHEN country IN ('nl', 'cz', 'sk', 'se', 'gr')
                         THEN regexp_replace(key, '(..)$', ' \1') ELSE key END AS spaced
          FROM geo_postcode)
)
FROM division UNION ALL FROM street UNION ALL FROM address UNION ALL FROM venue
UNION ALL FROM postcode
UNION ALL FROM road UNION ALL FROM feature;

-- Addresses sometimes use a town name that no division has ("Gamprin-Bendern" for
-- "Gamprin"). If nearly all of them lie in one locality, it is another name for it.
CREATE OR REPLACE TABLE town_alias AS
WITH unknown AS (
    SELECT a.city, a.country, c.parents['locality'][1].id AS division_id, count(*) AS n
    FROM geo_address a
    LEFT JOIN record_key k ON k.feature_type = 'address' AND k.id = a.id
    LEFT JOIN contained c USING (divisions)
    WHERE a.city IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM geo_division d
        WHERE d.country IS NOT DISTINCT FROM a.country AND lower(d.names['name']) = lower(a.city))
    GROUP BY ALL
),
best AS (
    SELECT *, sum(n) OVER (PARTITION BY city, country) AS total FROM unknown
)
SELECT division_id, list(city ORDER BY city) AS names
FROM best WHERE division_id IS NOT NULL AND n >= 0.9 * total GROUP BY ALL;

-- Divisions as Who's On First properties. Placeholder's build input is one of these per line.
-- preferred_names, made by the loader, gives the name in each language Pelias is built for.
-- A division with others of its own kind inside gets none: Pelias expects a place to have no
-- parent of its own kind, and would give the village Altenburg in Alsfeld the translated name of
-- its parent, "Alsfeld".
CREATE OR REPLACE TABLE same_layer_parent AS
SELECT DISTINCT p.parents[l.layer][1].id AS id
FROM division_layer l JOIN record_key k ON k.feature_type = 'division' AND k.id = l.id
JOIN contained p USING (divisions) WHERE p.parents[l.layer] IS NOT NULL;

CREATE OR REPLACE VIEW wof_division AS
SELECT d.id, layer, s.is_area, s.geometry, coalesce(p.parents, MAP {}) AS parents, json_merge_patch(to_json({
    'wof:id': int_id('division/' || d.id), 'wof:name': d.names['name'], 'wof:placetype': l.layer,
    'wof:country': upper(country), 'iso:country': upper(country),
    'ne:iso_a2': CASE WHEN l.layer = 'country' THEN upper(country) END,
    'wof:country_alpha3': CASE WHEN l.layer = 'country' THEN upper(country) END,
    'mz:population': population, 'mz:is_current': 1,
    'geom:latitude': ST_Y(label_point), 'geom:longitude': ST_X(label_point),
    'geom:area': ST_Area(s.geometry),
    'geom:bbox': concat_ws(',', ST_XMin(s.geometry), ST_YMin(s.geometry), ST_XMax(s.geometry), ST_YMax(s.geometry)),
    'name:und_x_variant': list_distinct(list_concat(
        string_split(array_to_string(map_values(d.names), ';'), ';'), coalesce(ta.names, []))),
    'wof:hierarchy': [map_from_entries(list_transform(map_entries(coalesce(p.parents, MAP {})),
        lambda e: {'k': e.key || '_id', 'v': e.value[1].id::BIGINT}))]
}), CASE WHEN int_id('division/' || d.id)::VARCHAR IN (FROM same_layer_parent) THEN '{}'
         ELSE preferred_names(d.names) END) AS properties
FROM geo_division d JOIN division_layer l USING (id) JOIN division_shape s USING (id)
LEFT JOIN record_key k ON k.feature_type = 'division' AND k.id = d.id
LEFT JOIN contained p USING (divisions)
LEFT JOIN town_alias ta ON ta.division_id = int_id('division/' || d.id)::VARCHAR;

-- Pelias's point-in-polygon service reads whole Who's On First records. Unlike Placeholder it
-- expects a division to be part of its own hierarchy.
CREATE OR REPLACE VIEW wof_area AS
SELECT int_id('division/' || id) AS id, layer, properties->>'wof:name' AS name,
       (properties->>'geom:latitude')::DOUBLE AS lat, (properties->>'geom:longitude')::DOUBLE AS lon,
       to_json({
           'type': 'Feature', 'id': int_id('division/' || id),
           'properties': json_merge_patch(properties, to_json({'wof:hierarchy': [map_concat(
               map_from_entries(list_transform(map_entries(parents),
                   lambda e: {'k': e.key || '_id', 'v': e.value[1].id::BIGINT})),
               MAP {layer || '_id': int_id('division/' || id)::BIGINT})]})),
           'geometry': ST_AsGeoJSON(geometry)::JSON
       })::VARCHAR AS body
FROM wof_division WHERE is_area;
