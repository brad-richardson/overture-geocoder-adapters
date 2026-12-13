-- Nominatim mapping: profile records -> rows for Nominatim's `place` table.
-- Input: geo_* tables, admin_level(country, subtype, level).

CREATE OR REPLACE MACRO clean(m) AS
    map_from_entries(list_filter(map_entries(m), lambda e: e.value IS NOT NULL AND e.value <> ''));

CREATE OR REPLACE TABLE nominatim_raw AS
WITH division AS (
    SELECT CASE WHEN is_area THEN 'R' ELSE 'N' END AS osm_type, d.id, source, 'division' AS feature_type,
           CASE WHEN is_area THEN 'boundary' ELSE 'place' END AS class,
           CASE WHEN is_area THEN 'administrative'
                WHEN d.subtype = 'locality' THEN coalesce(d.class, 'village')
                WHEN d.subtype IN ('macrohood', 'borough') THEN 'suburb'
                WHEN d.subtype IN ('neighborhood', 'microhood') THEN 'neighbourhood'
                WHEN d.subtype = 'dependency' THEN 'country'
                WHEN d.subtype IN ('macroregion', 'region') THEN 'state'
                WHEN d.subtype IN ('macrocounty', 'county') THEN 'county'
                WHEN d.subtype = 'localadmin' THEN 'municipality'
                ELSE d.subtype END AS type,
           names AS name,
           CASE WHEN is_area THEN coalesce(own.level, dflt.level, 15) ELSE 15 END AS admin_level,
           clean(MAP {'country': d.country}) AS address,
           MAP {'wikidata': wikidata, 'population': population::VARCHAR} AS extra,
           geometry
    FROM geo_division d
    LEFT JOIN admin_level own ON own.country = d.country AND own.subtype = d.subtype
    LEFT JOIN admin_level dflt ON dflt.country = '*' AND dflt.subtype = d.subtype
),
street AS (
    -- Same rule Nominatim applies to its own input: minor ways need a name.
    SELECT 'W' AS osm_type, id, source, 'segment' AS feature_type, 'highway' AS class,
           CASE class WHEN 'unknown' THEN 'road' ELSE class END AS type,
           CASE WHEN is_named THEN names END AS name, 15 AS admin_level,
           NULL::MAP(VARCHAR, VARCHAR) AS address, NULL::MAP(VARCHAR, VARCHAR) AS extra, geometry
    FROM geo_street
    WHERE is_named OR class IN ('motorway', 'trunk', 'primary', 'secondary', 'tertiary',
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
    SELECT 'N' AS osm_type, id, source, 'place' AS feature_type, 'poi' AS class, category AS type,
           names AS name, 15 AS admin_level,
           clean(MAP {'postcode': postcode, 'city': city, 'country': country}) AS address,
           MAP {'website': website, 'phone': phone, 'overture:freeform': freeform,
                'overture:confidence': confidence::VARCHAR} AS extra, geometry
    FROM geo_place
)
SELECT *, feature_type || '/' || id AS key
FROM (FROM division UNION ALL FROM street UNION ALL FROM address UNION ALL FROM poi);
