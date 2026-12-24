-- The shape and kind of each division, corrected for two Overture habits. Tool-neutral, like
-- profile.sql: Pelias uses it for its hierarchy, Nominatim to tag boundaries and their towns.

-- Position in the Overture hierarchy, largest first.
CREATE OR REPLACE MACRO subtype_rank(s) AS list_position(
    ['country', 'dependency', 'macroregion', 'region', 'macrocounty', 'county', 'localadmin',
     'locality', 'borough', 'macrohood', 'neighborhood', 'microhood'], s);

-- The shape each division covers, and its kind. Two Overture habits need correcting here:
-- - Some towns are only a point, and their area is another division with the same wikidata
--   id: most German cities are a locality point and a county ("Köln"), Berlin and Hamburg a
--   region. Such a town covers that area too, or nothing would be found inside it.
--   A few German cities have another wikidata id than their area (Fürth, Würzburg). They are
--   matched by name: a German district named just like a city is that city, as the rural one
--   around it is "Landkreis Fürth". Elsewhere a county can share its town's name (Cork).
-- - City districts are typed as towns too (Köln's "Innenstadt"). A town whose point, or most of
--   whose area, lies in a city's area is taken as a borough of it, so the city stays the town.
--   The point alone is not enough: Bremen-Mitte includes a port 50 km away, and its point is
--   there. Only cities: a German Verbandsgemeinde is typed as a town as well, and its villages
--   are real towns.
-- lent marks an area that such a town point takes as its own, so that a geocoder linking a
-- boundary to its town's point can use that town's point rather than the area's own.
-- lent_to is the class of the town when only the name matched.
CREATE OR REPLACE TABLE division_shape AS
WITH same AS (
    SELECT t.id, a.id AS area_id, NULL AS lent_to
    FROM geo_division t JOIN geo_division a
      ON a.wikidata = t.wikidata AND a.country IS NOT DISTINCT FROM t.country
    UNION ALL
    SELECT t.id, a.id, t.class
    FROM geo_division t JOIN geo_division a
      ON a.names['name'] = t.names['name'] AND upper(a.country) = 'DE' AND upper(t.country) = 'DE'
    WHERE a.subtype = 'county' AND t.class IN ('city', 'town') AND a.wikidata IS DISTINCT FROM t.wikidata
),
borrowed AS (
    SELECT t.id, a.id AS area_id, a.geometry, a.subtype AS area_subtype, s.lent_to
    FROM same s JOIN geo_division t ON t.id = s.id JOIN geo_division a ON a.id = s.area_id
    WHERE t.subtype = 'locality' AND NOT t.is_area AND a.is_area AND a.subtype <> 'locality'
      AND ST_Intersects(a.geometry, t.label_point)
    QUALIFY row_number() OVER (PARTITION BY t.id
                               ORDER BY s.lent_to IS NOT NULL, ST_Area(a.geometry), a.id) = 1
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
      ON city.id <> s.id AND city.area > s.area AND ST_Intersects(city.geometry, s.geometry)
    WHERE (city.class = 'city' OR city.area_subtype IN ('county', 'region'))
      AND (ST_Intersects(city.geometry, s.label_point)
           OR ST_Area(ST_Intersection(city.geometry, s.geometry)) > 0.5 * s.area)
)
SELECT s.id, CASE WHEN p.id IS NOT NULL THEN 'borough' ELSE s.subtype END AS subtype, s.is_area, s.geometry,
       s.id IN (SELECT area_id FROM borrowed) AS lent,
       (SELECT min(b.lent_to) FROM borrowed b WHERE b.area_id = s.id) AS lent_to
FROM shape s LEFT JOIN part p USING (id);
