-- Which divisions contain each record? Tool-neutral, like profile.sql.
-- Nominatim works this out itself, so only geocoders that expect a ready-made
-- hierarchy (Pelias) need it.
CREATE OR REPLACE TABLE geo_point AS
SELECT 'address' AS feature_type, id, geometry FROM geo_address
UNION ALL SELECT 'place', id, geometry FROM geo_place
UNION ALL SELECT 'segment', id, ST_LineInterpolatePoint(geometry, 0.5) FROM geo_street WHERE is_named
UNION ALL SELECT 'division', id, label_point FROM geo_division;

-- Position in the Overture hierarchy, largest first.
CREATE OR REPLACE MACRO subtype_rank(s) AS list_position(
    ['country', 'dependency', 'macroregion', 'region', 'macrocounty', 'county', 'localadmin',
     'locality', 'borough', 'macrohood', 'neighborhood', 'microhood'], s);

CREATE OR REPLACE TABLE geo_contains AS
SELECT p.feature_type, p.id, d.id AS division_id, d.subtype, d.source AS division_source,
       d.country, d.names['name'] AS division_name
FROM geo_point p JOIN geo_division d ON ST_Intersects(d.geometry, p.geometry)
LEFT JOIN geo_division self ON p.feature_type = 'division' AND self.id = p.id
WHERE d.is_area AND (self.id IS NULL OR subtype_rank(d.subtype) < subtype_rank(self.subtype));
