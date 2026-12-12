-- Pelias mapping: profile records -> rows for the stock pelias/csv-importer.
-- Input: geo_* tables, geo_contains, pelias_layer(country, subtype, layer).
-- Overture division subtypes and Pelias admin layers share most of their names.
CREATE OR REPLACE TABLE division_layer AS
SELECT d.id, coalesce(own.layer, dflt.layer) AS layer
FROM geo_division d
LEFT JOIN pelias_layer own ON own.country = d.country AND own.subtype = d.subtype
LEFT JOIN pelias_layer dflt ON dflt.country = '*' AND dflt.subtype = d.subtype;

-- Placeholder, the Pelias service that resolves town names, only takes integer
-- ids, and they must match the parent ids. So divisions use a hashed id here and
-- keep their own id in the addendum. int_id() is defined in loader.py.
CREATE OR REPLACE TABLE contained AS
WITH one AS (
    SELECT c.feature_type, c.id, l.layer, c.division_id,
           {'id': int_id('division/' || c.division_id)::VARCHAR, 'name': c.division_name,
            'source': c.division_source,
            'abbr': CASE WHEN l.layer = 'country' THEN upper(c.country) END} AS parent
    FROM geo_contains c JOIN division_layer l ON l.id = c.division_id
    QUALIFY row_number() OVER (PARTITION BY c.feature_type, c.id, l.layer ORDER BY c.division_id) = 1
)
SELECT feature_type, id, map_from_entries(list({'k': layer, 'v': [parent]})) AS parents,
       max(CASE WHEN layer IN ('locality', 'localadmin') THEN parent.id END) AS town_id
FROM one GROUP BY ALL;

-- Many towns are only points in Overture, so containment alone misses them. The
-- address record names its town: find that locality and add it as a searchable
-- parent. Pelias displays the first entry, so a containing locality still wins.
CREATE OR REPLACE TABLE address_town AS
SELECT a.id, {'id': int_id('division/' || d.id)::VARCHAR, 'name': d.names['name'],
              'source': d.source, 'abbr': NULL::VARCHAR} AS parent
FROM geo_address a
JOIN geo_division d ON lower(d.names['name']) = lower(a.city) AND d.country IS NOT DISTINCT FROM a.country
JOIN division_layer l ON l.id = d.id AND l.layer = 'locality'
WHERE ST_Distance(a.geometry, d.label_point) < 0.3
QUALIFY row_number() OVER (PARTITION BY a.id ORDER BY ST_Distance(a.geometry, d.label_point), d.id) = 1;

CREATE OR REPLACE TABLE parents AS
SELECT feature_type, id, c.town_id,
       CASE WHEN t.parent IS NULL OR t.parent.id = c.parents['locality'][1].id THEN c.parents
            ELSE map_concat(coalesce(c.parents, MAP {}), MAP {
                'locality': list_concat(coalesce(c.parents['locality'], []), [t.parent])})
       END AS parents
FROM contained c FULL OUTER JOIN (SELECT 'address' AS feature_type, * FROM address_town) t
USING (feature_type, id);

CREATE OR REPLACE MACRO aliases(names) AS list_distinct(list_concat(
    [names['name']], string_split(names['alt_name'], ';'), string_split(names['short_name'], ';'),
    string_split(names['official_name'], ';')));

CREATE OR REPLACE TABLE pelias_rows AS
WITH division AS (
    SELECT d.source, l.layer, d.id, 'division' AS feature_type, names,
           NULL AS housenumber, NULL AS street, NULL AS postcode, NULL AS category,
           greatest(population, 1) AS popularity, label_point AS point
    FROM geo_division d JOIN division_layer l USING (id)
),
street AS (
    -- Pelias wants one record per street, not one per segment.
    SELECT s.source, 'street' AS layer, s.id, 'segment' AS feature_type, names,
           NULL, names['name'], NULL, NULL, NULL::BIGINT, ST_LineInterpolatePoint(geometry, 0.5)
    FROM geo_street s LEFT JOIN parents p ON p.feature_type = 'segment' AND p.id = s.id
    WHERE is_named
    QUALIFY row_number() OVER (PARTITION BY names['name'], p.town_id
                               ORDER BY ST_Length(geometry) DESC, s.id) = 1
),
address AS (
    SELECT source, 'address', id, 'address', MAP {'name': number || ' ' || street},
           number, street, postcode, NULL, NULL::BIGINT, geometry
    FROM geo_address
),
venue AS (
    SELECT source, 'venue', id, 'place', names, NULL, NULL, postcode, category,
           greatest((confidence * 1000)::BIGINT, 1), geometry
    FROM geo_place
)
FROM division UNION ALL FROM street UNION ALL FROM address UNION ALL FROM venue;

-- Placeholder's build input: one Who's On First-style JSON object per line.
CREATE OR REPLACE VIEW placeholder_rows AS
SELECT to_json({
    'wof:id': int_id('division/' || d.id), 'wof:name': names['name'], 'wof:placetype': l.layer,
    'wof:country': upper(country), 'iso:country': upper(country),
    'ne:iso_a2': CASE WHEN l.layer = 'country' THEN upper(country) END,
    'wof:country_alpha3': CASE WHEN l.layer = 'country' THEN upper(country) END,
    'mz:population': population, 'mz:is_current': 1,
    'geom:latitude': ST_Y(label_point), 'geom:longitude': ST_X(label_point),
    'geom:area': ST_Area(geometry),
    'geom:bbox': concat_ws(',', ST_XMin(geometry), ST_YMin(geometry), ST_XMax(geometry), ST_YMax(geometry)),
    'name:und_x_variant': list_distinct(string_split(array_to_string(map_values(names), ';'), ';')),
    'wof:hierarchy': [map_from_entries(list_transform(map_entries(coalesce(p.parents, MAP {})),
        lambda e: {'k': e.key || '_id', 'v': e.value[1].id::BIGINT}))]
}) AS line
FROM geo_division d JOIN division_layer l USING (id)
LEFT JOIN parents p ON p.feature_type = 'division' AND p.id = d.id;
