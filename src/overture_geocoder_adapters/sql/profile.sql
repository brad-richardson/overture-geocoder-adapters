-- Geocoding profile: tool-neutral records derived from Overture-schema inputs.
-- Nothing in this file knows about Nominatim, so other geocoders can reuse it.
-- Inputs: in_<type> tables, one per Overture feature type (see loader.py).

-- Overture names -> {"name": ..., "name:de": ..., "alt_name": "a;b"}
-- Names that cover only part of a segment ("between") are skipped for now.
CREATE OR REPLACE MACRO name_entries(n) AS list_concat(
    [{'k': 'name', 'v': n."primary"}],
    coalesce(list_transform(map_entries(n.common), lambda e: {'k': 'name:' || e.key, 'v': e.value}), []),
    coalesce(list_transform(
        list_filter(n.rules, lambda r: r."between" IS NULL AND r.value IS NOT NULL),
        lambda r: {
            'k': CASE r.variant WHEN 'official' THEN 'official_name' WHEN 'short' THEN 'short_name'
                                WHEN 'alternate' THEN 'alt_name' ELSE 'name' END
                 || coalesce(':' || r.language, CASE WHEN r.variant = 'common' THEN ':und' ELSE '' END),
            'v': r.value}), [])
);

CREATE OR REPLACE MACRO entries_to_map(es) AS map_from_entries(list_transform(
    list_distinct(list_transform(es, lambda e: e.k)),
    lambda key: {'k': key, 'v': array_to_string(list_sort(list_distinct(list_transform(
        list_filter(es, lambda e: e.k = key), lambda e: e.v))), ';')}));

CREATE OR REPLACE MACRO name_map(n) AS entries_to_map(name_entries(n));

-- One row per division. Land areas are preferred; the point is used only when
-- a division has no area. ancestors: ids from the publisher's own hierarchy, null if
-- there is none. Divisions with several (disputed areas) use the first one.
CREATE OR REPLACE TABLE geo_division AS
WITH area AS (
    SELECT * FROM in_division_area
    QUALIFY row_number() OVER (
        PARTITION BY division_id ORDER BY (class IS DISTINCT FROM 'maritime') DESC, id) = 1
)
SELECT coalesce(d.id, a.division_id) AS id,
       coalesce(a.source, d.source) AS source,
       coalesce(d.subtype, a.subtype) AS subtype,
       d.class AS class,
       name_map(coalesce(d.names, a.names)) AS names,
       lower(coalesce(d.country, a.country)) AS country,
       d.wikidata, d.population,
       list_filter(list_transform(d.hierarchies[1], lambda h: h.division_id),
                   lambda parent: parent <> d.id) AS ancestors,
       a.id IS NOT NULL AS is_area,
       coalesce(a.geometry, d.geometry) AS geometry,
       coalesce(d.geometry, ST_PointOnSurface(a.geometry)) AS label_point
FROM in_division d FULL OUTER JOIN area a ON a.division_id = d.id
WHERE coalesce(d.names."primary", a.names."primary") IS NOT NULL;

-- refs: road numbers, from the routes a segment belongs to, as signed and without spaces
-- ("A 40", "A40"). US routes keep their letters in the network: US:I + 80 = "I 80". Bare
-- numbers are skipped, because in a search "16" is nearly always a house number.
CREATE OR REPLACE MACRO road_refs(routes) AS coalesce(list_sort(list_distinct(flatten(list_transform(
    list_filter(list_transform(list_filter(routes, lambda r: r."between" IS NULL),
        lambda r: CASE WHEN regexp_full_match(r.network, 'US:[A-Z]+') AND regexp_full_match(r.ref, '[0-9]+[A-Z]?')
                       THEN split_part(r.network, ':', 2) || ' ' || r.ref ELSE trim(r.ref) END),
        lambda ref: regexp_matches(ref, '[0-9]') AND regexp_matches(ref, '\p{L}')),
    lambda ref: [ref, replace(ref, ' ', '')])))), []);

CREATE OR REPLACE TABLE geo_street AS
SELECT id, source, class, name_map(names) AS names, names."primary" IS NOT NULL AS is_named,
       road_refs(routes) AS refs, geometry
FROM in_segment
WHERE coalesce(subtype, 'road') = 'road';

-- Spelling-insensitive street key, used only to join addresses to roads.
CREATE OR REPLACE MACRO street_key(s) AS regexp_replace(
    regexp_replace(strip_accents(lower(s)), '\bst\.\s*', 'sankt ', 'g'), '[\s\-.,''’]', '', 'g');

-- address_levels run from largest to smallest, so the last one is the most local.
-- Villages without street names are common: there street is null and the house number
-- belongs to the town itself.
-- has_road: is there a road nearby with this street name? The two themes come
-- from different sources and do not always agree on spelling or coverage.
CREATE OR REPLACE TABLE geo_address AS
WITH road AS (
    SELECT DISTINCT street_key(unnest(string_split(array_to_string(map_values(names), ';'), ';'))) AS key,
           geometry
    FROM geo_street WHERE is_named
),
address AS (
    SELECT id, source, trim(number) AS number, nullif(trim(street), '') AS street, unit, postcode,
           coalesce(postal_city, address_levels[-1].value) AS city,
           lower(country) AS country, geometry
    FROM in_address
    WHERE trim(number) <> '' AND (trim(street) <> '' OR city IS NOT NULL)
),
matched AS (
    SELECT DISTINCT a.id FROM address a JOIN road r
    ON r.key = street_key(a.street) AND ST_DWithin(a.geometry, r.geometry, 0.01)
)
SELECT a.*, m.id IS NOT NULL AS has_road,
       -- Slovakia: "298/112" is the building's number in the town, then its number in
       -- the street. Either can be used alone, and people mostly use the second.
       CASE WHEN country = 'sk' AND number LIKE '%/%' THEN string_split(number, '/') END AS number_parts
FROM address a LEFT JOIN matched m USING (id);

-- A missing confidence means the publisher did not score the record (typical
-- for private data), not that it is untrusted.
CREATE OR REPLACE TABLE geo_place AS
SELECT id, source, name_map(names) AS names,
       coalesce(basic_category, 'unknown') AS category,
       -- kind: the most specific category. kinds: it and everything above it, broadest first.
       coalesce(taxonomy."primary", basic_category, 'unknown') AS kind,
       coalesce(taxonomy.hierarchy, [coalesce(basic_category, 'unknown')]) AS kinds, confidence,
       websites[1] AS website, phones[1] AS phone,
       addresses[1].freeform AS freeform, addresses[1].postcode AS postcode,
       addresses[1].locality AS city, lower(addresses[1].country) AS country, geometry
FROM in_place
WHERE names."primary" IS NOT NULL
  AND coalesce(confidence, 1) >= getvariable('min_confidence')
  AND coalesce(operating_status, 'open') <> 'permanently_closed';

-- Overture has no postcode features, so derive them from the records that use one.
-- Addresses are the better source. Places fill in only for countries whose addresses have
-- no postcodes at all. The median keeps a few misplaced records from moving the point.
CREATE OR REPLACE TABLE geo_postcode AS
WITH used AS (
    SELECT 1 AS quality, country, postcode, city, source, geometry FROM geo_address
    UNION ALL
    SELECT 2, country, postcode, city, source, geometry FROM geo_place
),
tidy AS (
    SELECT * REPLACE (upper(trim(regexp_replace(postcode, '[^0-9A-Za-z -]', '', 'g'))) AS postcode),
           regexp_replace(upper(postcode), '[^0-9A-Z]', '', 'g') AS key
    FROM used WHERE country IS NOT NULL AND postcode SIMILAR TO '.*[0-9].*'
),
best AS (
    SELECT * FROM tidy WHERE length(key) BETWEEN 3 AND 10
    QUALIFY quality = min(quality) OVER (PARTITION BY country)
)
SELECT country || '-' || key AS id, mode(source) AS source, country, mode(postcode) AS postcode, key,
       mode(city) AS city,       count(*) AS used_by, ST_Point(median(ST_X(geometry)), median(ST_Y(geometry))) AS geometry
FROM best GROUP BY country, key;
