-- Addresses from an OpenStreetMap file (.osm.pbf), in Overture's address columns.
-- {path} and {country} are filled in by the loader. Nodes keep their point; buildings and
-- other ways and relations get the average of their nodes, which lies on or near them.
-- "88;90" and "88,90" are two addresses, as in Nominatim's own import. A shop and its
-- building often both carry the address: one number and street is kept per cell of about
-- 100 m, preferring the building. A village address with addr:place instead of addr:street
-- uses the place as its street, as Overture does for villages without street names.
WITH addressed AS (
    SELECT kind, id, tags, refs, ref_types, ref_roles, lat, lon
    FROM ST_ReadOSM({path})
    WHERE tags['addr:housenumber'] IS NOT NULL
),
-- The ways whose nodes place each way or relation: itself, or a relation's outer ways.
outline AS (
    SELECT 'w' || id AS owner, unnest(refs) AS node FROM addressed WHERE kind = 'way'
    UNION ALL
    SELECT m.owner, unnest(w.refs)
    FROM (SELECT 'r' || id AS owner, unnest(refs) AS way, unnest(ref_types) AS type,
                 unnest(ref_roles) AS role
          FROM addressed WHERE kind = 'relation') m
    JOIN ST_ReadOSM({path}) w ON w.kind = 'way' AND w.id = m.way
    WHERE m.type = 'way' AND m.role IN ('outer', '')
),
placed AS (
    -- Averaged as whole numbers, in OSM's own precision. Adding up decimals gives another last digit
    -- in another order, and the order of rows differs from build to build.
    SELECT o.owner, avg(round(n.lon * 1e7)::BIGINT) / 1e7 AS x,
           avg(round(n.lat * 1e7)::BIGINT) / 1e7 AS y
    FROM outline o JOIN ST_ReadOSM({path}) n ON n.kind = 'node' AND n.id = o.node
    GROUP BY o.owner
),
located AS (
    SELECT 'n' || id AS osm_id, tags, lon AS x, lat AS y FROM addressed WHERE kind = 'node'
    UNION ALL
    SELECT p.owner, a.tags, p.x, p.y
    FROM addressed a JOIN placed p ON p.owner = left(a.kind::VARCHAR, 1) || a.id
    WHERE a.kind <> 'node'
),
numbered AS (
    SELECT *, list_filter(list_transform(string_split_regex(tags['addr:housenumber'], '[;,]'),
                                         lambda n: trim(n)), lambda n: n <> '') AS numbers
    FROM located
)
SELECT osm_id || CASE WHEN len(numbers) > 1 THEN '#' || n.i ELSE '' END AS id,
       n.number,
       nullif(trim(coalesce(tags['addr:street'], tags['addr:place'])), '') AS street,
       nullif(trim(tags['addr:unit']), '') AS unit,
       nullif(trim(tags['addr:postcode']), '') AS postcode,
       nullif(trim(tags['addr:city']), '') AS postal_city,
       upper(coalesce(tags['addr:country'], {country})) AS country,
       NULL::STRUCT("value" VARCHAR)[] AS address_levels,
       ST_Point(x, y) AS geometry
FROM numbered,
     unnest(list_transform(numbers, lambda x, i: {'number': x, 'i': i})) AS u(n)
QUALIFY row_number() OVER (
    PARTITION BY lower(n.number), lower(street), floor(x / 0.001), floor(y / 0.001)
    ORDER BY osm_id[1] = 'n', osm_id, n.i) = 1
