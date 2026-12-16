-- Rivers, parks, stations and other named features of Overture's base theme, one record each.
-- Tool-neutral, like profile.sql.

-- What to load, and how far apart two pieces with the same name can be and still be one
-- feature, in degrees. Left out on purpose: street furniture, and businesses and public
-- services (schools, hospitals, hotels), which are in the places theme. Buildings of any class
-- (`*`) are loaded, but only where no place with the same name is nearby.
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
    ('infrastructure', NULL, 0.005, ['aerialway_station', 'artwork', 'bus_station', 'bus_stop', 'dam',
        'ferry_terminal', 'motorway_junction', 'pier', 'railway_halt', 'railway_station', 'subway_station',
        'viewpoint']),
    -- Railway bridges often carry the name of the line, every few hundred metres.
    ('infrastructure', 'bridge', 0.02, ['bridge', 'movable', 'viaduct']),
    ('infrastructure', 'tower', 0.005, ['bell_tower', 'communication_tower', 'defensive', 'lighting',
        'monitoring', 'observation', 'radar', 'watchtower', 'water_tower']),
    -- The parts of a hospital or a campus often share its name.
    ('building', 'building', 0.001, ['*'])
) AS k(feature_type, kind, reach, classes);

CREATE OR REPLACE TABLE feature_piece AS
SELECT row_number() OVER (ORDER BY f.feature_type, id) AS num, f.*, k.kind, k.reach,
       lower(f.names."primary") AS name_key, ST_Dimension(geometry) AS dimension,
       CASE ST_Dimension(geometry) WHEN 2 THEN ST_Area(geometry) WHEN 1 THEN ST_Length(geometry) ELSE 0 END AS size
FROM (
    SELECT 'water' AS feature_type, * FROM in_water
    UNION ALL BY NAME SELECT 'land' AS feature_type, * FROM in_land
    UNION ALL BY NAME SELECT 'land_use' AS feature_type, * FROM in_land_use
    UNION ALL BY NAME SELECT 'infrastructure' AS feature_type, * FROM in_infrastructure i
    -- Most bridges carry the name of their road (80% in the Netherlands), which is loaded already.
    WHERE class NOT IN ('bridge', 'movable', 'viaduct')
       OR NOT EXISTS (SELECT 1 FROM geo_street s
                      WHERE street_key(s.names['name']) = street_key(i.names."primary")
                        AND ST_DWithin(s.geometry, i.geometry, 0.002))
    UNION ALL BY NAME SELECT 'building' AS feature_type, * REPLACE (coalesce(class, 'yes') AS class)
    FROM in_building b
    -- Most named buildings are a business or public service that the places theme already has.
    WHERE NOT EXISTS (SELECT 1 FROM geo_place p
                      WHERE lower(p.names['name']) = lower(b.names."primary")
                        AND ST_DWithin(p.geometry, b.geometry, 0.001))
) f
JOIN feature_kind k ON k.feature_type = f.feature_type AND k.class IN (f.class, '*')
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
                ELSE ST_LineMerge(ST_Collect(list(geometry ORDER BY pos) FILTER (is_best))) END AS merged
    FROM used GROUP BY first
)
SELECT u.id, u.source, u.feature_type, u.kind, u.class, name_map(u.names) AS names, u.wikidata, s.pieces,
       coalesce(s.merged, u.geometry) AS geometry,
       CASE WHEN ST_GeometryType(u.geometry)::VARCHAR = 'LINESTRING' THEN ST_LineInterpolatePoint(u.geometry, 0.5)
            ELSE ST_PointOnSurface(u.geometry) END AS label_point
FROM used u JOIN shape s USING (first) WHERE u.pos = 1;
