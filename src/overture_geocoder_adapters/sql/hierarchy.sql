-- Which divisions contain each record? Tool-neutral, like profile.sql.
-- Nominatim works this out itself, so only geocoders that expect a ready-made
-- hierarchy (Pelias) need it.
--
-- Millions of records share few distinct answers, so the result is split in two:
--   geo_member(feature_type, id, divisions)  one row per record
--   geo_division_set(divisions, num)         one row per distinct set, unnested

-- subtype_rank and division_shape come from division_shape.sql.

-- Numbered largest kind first, and within a kind smallest area first. Where two towns contain a
-- record, the first is its town. That is the larger one, as when French communes merge and the
-- former ones stay in the data, except in the countries of smallest_town (see loader.py), where
-- towns belong to associations that are typed as towns too.
CREATE OR REPLACE TABLE division_num AS
SELECT row_number() OVER (
           ORDER BY subtype_rank(s.subtype),
                    CASE WHEN s.subtype = 'locality' AND t.country IS NULL THEN -ST_Area(s.geometry)
                         ELSE ST_Area(s.geometry) END, s.id)::INT AS num, s.id, s.is_area
FROM division_shape s JOIN geo_division d USING (id) LEFT JOIN smallest_town t ON t.country = d.country;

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
-- Most divisions name their own ancestors, so nothing needs to be worked out. Except that a
-- German city, being a point, names the district it lies in ("Münster-Mitte" for Münster): a
-- smaller kind is never a parent.
SELECT 'division', d.id, list(n.num ORDER BY n.num)
FROM (SELECT id, unnest(ancestors) AS parent_id FROM geo_division) d
JOIN division_num n ON n.id = d.parent_id
JOIN division_shape self ON self.id = d.id
JOIN division_shape parent ON parent.id = d.parent_id
WHERE subtype_rank(parent.subtype) <= subtype_rank(self.subtype)
GROUP BY ALL;

CREATE OR REPLACE TABLE geo_division_set AS
SELECT divisions, unnest(divisions) AS num FROM (SELECT DISTINCT divisions FROM geo_member);
