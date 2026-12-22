-- Which divisions contain each record? Tool-neutral, like profile.sql.
-- Nominatim works this out itself, so only geocoders that expect a ready-made
-- hierarchy (Pelias) need it.
--
-- Millions of records share few distinct answers, so the result is split in two:
--   geo_member(feature_type, id, divisions)  one row per record
--   geo_division_set(divisions, num)         one row per distinct set, unnested

-- Position in the Overture hierarchy, largest first.
CREATE OR REPLACE MACRO subtype_rank(s) AS list_position(
    ['country', 'dependency', 'macroregion', 'region', 'macrocounty', 'county', 'localadmin',
     'locality', 'borough', 'macrohood', 'neighborhood', 'microhood'], s);

-- The shape each division covers, and its kind. Two Overture habits need correcting here:
-- - Some towns are only a point, and their area is another division with the same wikidata
--   id: most German cities are a locality point and a county ("Köln"), Berlin and Hamburg a
--   region. Such a town covers that area too, or nothing would be found inside it.
-- - City districts are typed as towns too (Köln's "Innenstadt"). A town whose point lies in a
--   city's area is taken as a borough of it, so the city stays the town. Only cities: a
--   German Verbandsgemeinde is typed as a town as well, and its villages are real towns.
CREATE OR REPLACE TABLE division_shape AS
WITH borrowed AS (
    SELECT t.id, a.geometry, a.subtype AS area_subtype
    FROM geo_division t JOIN geo_division a
      ON a.wikidata = t.wikidata AND a.country IS NOT DISTINCT FROM t.country
    WHERE t.subtype = 'locality' AND NOT t.is_area AND a.is_area AND a.subtype <> 'locality'
      AND ST_Intersects(a.geometry, t.label_point)
    QUALIFY row_number() OVER (PARTITION BY t.id ORDER BY ST_Area(a.geometry), a.id) = 1
),
shape AS (
    SELECT d.id, d.subtype, d.class, d.is_area OR b.id IS NOT NULL AS is_area,
           coalesce(b.geometry, d.geometry) AS geometry, d.label_point, b.area_subtype
    FROM geo_division d LEFT JOIN borrowed b USING (id)
),
town AS (
    SELECT *, ST_Area(geometry) AS area FROM shape WHERE subtype = 'locality' AND is_area
),
part AS (
    SELECT DISTINCT s.id
    FROM town s JOIN town city
      ON city.id <> s.id AND city.area > s.area AND ST_Intersects(city.geometry, s.label_point)
    WHERE city.class = 'city' OR city.area_subtype IN ('county', 'region')
)
SELECT s.id, CASE WHEN p.id IS NOT NULL THEN 'borough' ELSE s.subtype END AS subtype, s.is_area, s.geometry
FROM shape s LEFT JOIN part p USING (id);

-- Numbered largest kind first, and within a kind smallest area first: where two towns contain
-- a record, the village is its town, not the Verbandsgemeinde around it.
CREATE OR REPLACE TABLE division_num AS
SELECT row_number() OVER (ORDER BY subtype_rank(subtype), ST_Area(geometry), id)::INT AS num, id, is_area
FROM division_shape;

-- Cut areas into 0.05 degree tiles so each point is only tested against the
-- small pieces in its own tile, and not at all where a piece fills the tile.
CREATE OR REPLACE MACRO tile(v) AS floor(v * 20)::INT;
CREATE OR REPLACE MACRO tile_box(x, y) AS
    ST_MakeEnvelope(x / 20.0, y / 20.0, (x + 1) / 20.0, (y + 1) / 20.0);

CREATE OR REPLACE TABLE area_tile AS
WITH area AS (
    SELECT n.num, d.geometry AS g FROM division_shape d JOIN division_num n USING (id) WHERE d.is_area
),
strip AS (  -- cut into columns first; large polygons get cheap quickly
    SELECT num, x, ST_Intersection(g, ST_MakeEnvelope(x / 20.0, ST_YMin(g) - 1, (x + 1) / 20.0, ST_YMax(g) + 1)) AS g
    FROM (SELECT num, g, unnest(range(tile(ST_XMin(g)), tile(ST_XMax(g)) + 1)) AS x FROM area)
),
piece AS (
    SELECT num, x, y, ST_Intersection(g, tile_box(x, y)) AS g
    FROM (SELECT num, x, g, unnest(range(tile(ST_YMin(g)), tile(ST_YMax(g)) + 1)) AS y
          FROM strip WHERE NOT ST_IsEmpty(g))
)
SELECT num, x, y, ST_Area(g) > 0.0025 * 0.999999 AS is_full, g
FROM piece WHERE ST_Area(g) > 0;

CREATE OR REPLACE VIEW geo_point AS
SELECT 'address' AS feature_type, id, geometry AS p FROM geo_address
UNION ALL SELECT 'place', id, geometry FROM geo_place
UNION ALL SELECT 'postcode', id, geometry FROM geo_postcode
UNION ALL SELECT 'segment', id, ST_LineInterpolatePoint(geometry, 0.5) FROM geo_street WHERE is_named OR refs <> []
UNION ALL SELECT feature_type, id, label_point FROM geo_feature
UNION ALL SELECT 'division', id, label_point FROM geo_division WHERE ancestors IS NULL;

CREATE OR REPLACE TABLE geo_member AS
WITH hit AS (
    SELECT p.feature_type, p.id, t.num
    FROM geo_point p JOIN area_tile t ON t.x = tile(ST_X(p.p)) AND t.y = tile(ST_Y(p.p))
    WHERE t.is_full OR ST_Intersects(t.g, p.p)
)
-- Found by location, a division's parents must be of a larger kind than itself.
SELECT h.feature_type, h.id, list(h.num ORDER BY h.num) AS divisions
FROM hit h
LEFT JOIN division_shape self ON h.feature_type = 'division' AND self.id = h.id
LEFT JOIN division_num n ON h.feature_type = 'division' AND n.num = h.num
LEFT JOIN division_shape parent ON parent.id = n.id
WHERE self.id IS NULL OR subtype_rank(parent.subtype) < subtype_rank(self.subtype)
GROUP BY ALL
UNION ALL
-- Most divisions name their own ancestors, so nothing needs to be worked out.
SELECT 'division', d.id, list(n.num ORDER BY n.num)
FROM (SELECT id, unnest(ancestors) AS parent_id FROM geo_division) d
JOIN division_num n ON n.id = d.parent_id
GROUP BY ALL;

CREATE OR REPLACE TABLE geo_division_set AS
SELECT divisions, unnest(divisions) AS num FROM (SELECT DISTINCT divisions FROM geo_member);
