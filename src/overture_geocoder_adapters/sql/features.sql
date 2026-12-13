-- Rivers, parks, stations and other named features of Overture's base theme, one record each.
-- Tool-neutral, like profile.sql.

-- What to load, and how far apart two pieces with the same name can be and still be one
-- feature, in degrees. Left out on purpose: street furniture, and businesses and public
-- services (schools, hospitals, hotels), which are in the places theme.
CREATE OR REPLACE TABLE feature_kind AS
SELECT feature_type, unnest(classes) AS class, coalesce(kind, unnest(classes)) AS kind, reach
FROM (VALUES
    -- A river can change class along the way, and is often cut where it passes under a road.
    ('water', 'waterway', 0.02, ['river', 'stream', 'canal', 'ditch', 'drain', 'tidal_channel']),
    ('water', NULL, 0.005, ['bay', 'basin', 'cape', 'dock', 'fishpond', 'geyser', 'hot_spring', 'lagoon',
        'lake', 'moat', 'ocean', 'oxbow', 'pond', 'reservoir', 'salt_pond', 'sea', 'shoal', 'spring',
        'strait', 'water', 'waterfall']),
    ('land', NULL, 0.005, ['archipelago', 'beach', 'cave_entrance', 'cliff', 'desert', 'dune', 'forest',
        'glacier', 'heath', 'hill', 'island', 'islet', 'meteor_crater', 'mountain_range', 'peak',
        'peninsula', 'plateau', 'reef', 'ridge', 'saddle', 'sand', 'valley', 'volcano', 'wetland', 'wood']),
    ('land_use', NULL, 0.005, ['aboriginal_land', 'airfield', 'allotments', 'barracks', 'base', 'cemetery',
        'commercial', 'environmental', 'garden', 'grave_yard', 'industrial', 'marina', 'military',
        'national_park', 'natural_monument', 'nature_reserve', 'naval_base', 'park', 'pedestrian', 'plaza',
        'protected', 'protected_landscape_seascape', 'recreation_ground', 'residential',
        'species_management_area', 'state_park', 'strict_nature_reserve', 'training_area',
        'village_green', 'wilderness_area']),
    ('infrastructure', 'airport', 0.02, ['airport', 'airstrip', 'heliport', 'international_airport',
        'military_airport', 'municipal_airport', 'private_airport', 'regional_airport', 'seaplane_airport']),
    -- Usually one stop per side of the road.
    ('infrastructure', NULL, 0.005, ['aerialway_station', 'bus_station', 'bus_stop', 'dam', 'ferry_terminal',
        'motorway_junction', 'railway_halt', 'railway_station', 'subway_station', 'viewpoint'])
) AS k(feature_type, kind, reach, classes);

CREATE OR REPLACE TABLE feature_piece AS
SELECT row_number() OVER (ORDER BY feature_type, id) AS num, f.*, k.kind, k.reach,
       lower(f.names."primary") AS name_key, ST_Dimension(geometry) AS dimension,
       CASE ST_Dimension(geometry) WHEN 2 THEN ST_Area(geometry) WHEN 1 THEN ST_Length(geometry) ELSE 0 END AS size
FROM (
    SELECT 'water' AS feature_type, * FROM in_water
    UNION ALL BY NAME SELECT 'land' AS feature_type, * FROM in_land
    UNION ALL BY NAME SELECT 'land_use' AS feature_type, * FROM in_land_use
    UNION ALL BY NAME SELECT 'infrastructure' AS feature_type, * FROM in_infrastructure
) f
JOIN feature_kind k USING (feature_type, class)
WHERE f.names."primary" IS NOT NULL;

-- Chains of nearby pieces with the same name are one feature: spread the lowest number
-- along each chain until nothing changes.
CREATE OR REPLACE TABLE feature_link AS
SELECT a.num AS a, b.num AS b
FROM feature_piece a JOIN feature_piece b
  ON a.feature_type = b.feature_type AND a.kind = b.kind AND a.name_key = b.name_key AND a.num <> b.num
WHERE ST_DWithin(a.geometry, b.geometry, a.reach);

CREATE OR REPLACE TABLE feature_group AS
WITH RECURSIVE g(num, first) USING KEY (num) AS (
    SELECT num, num FROM feature_piece
    UNION
    SELECT l.b, min(g.first) FROM g JOIN feature_link l ON l.a = g.num
    JOIN recurring.g AS seen ON seen.num = l.b
    WHERE g.first < seen.first GROUP BY l.b
)
SELECT num, first FROM g;

-- The largest piece gives the feature its id, class and names. A river's course is worth
-- more than its banks, and otherwise an outline is worth more than a line or a point.
CREATE OR REPLACE TABLE geo_feature AS
WITH ranked AS (
    SELECT p.*, g.first, CASE WHEN kind = 'waterway' AND dimension = 1 THEN 3 ELSE dimension END AS worth
    FROM feature_piece p JOIN feature_group g USING (num)
),
used AS (
    SELECT *, row_number() OVER (PARTITION BY first ORDER BY worth DESC, size DESC, id) AS pos,
           worth = max(worth) OVER (PARTITION BY first) AS is_best
    FROM ranked
),
shape AS (
    SELECT first, list(id ORDER BY pos) AS pieces,
           CASE WHEN count(*) FILTER (is_best) = 1 OR max(dimension) FILTER (is_best) = 0 THEN NULL
                WHEN max(worth) = 2 THEN ST_Union_Agg(geometry) FILTER (is_best)
                ELSE ST_LineMerge(ST_Collect(list(geometry) FILTER (is_best))) END AS merged
    FROM used GROUP BY first
)
SELECT u.id, u.source, u.feature_type, u.kind, u.class, name_map(u.names) AS names, u.wikidata, s.pieces,
       coalesce(s.merged, u.geometry) AS geometry,
       CASE WHEN ST_GeometryType(u.geometry)::VARCHAR = 'LINESTRING' THEN ST_LineInterpolatePoint(u.geometry, 0.5)
            ELSE ST_PointOnSurface(u.geometry) END AS label_point
FROM used u JOIN shape s USING (first) WHERE u.pos = 1;
