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

-- Address names as people write them. Many sources write every street in capitals ("VIA
-- GIUSEPPE GARIBALDI", most of Italy, Spain, Brazil, Mexico, Australia), a few in lower case
-- ("route d'amanzé"), and the US National Address Database often capitalises only the name
-- ("HANCOCK ELM Street"). Such words get ordinary capitals. Kept as they are: Roman numerals,
-- single letters ("Rua A") and, in a name otherwise in ordinary case, capitalised words of two
-- or three letters, which are mostly abbreviations ("SW", "US", "ZAE").
CREATE OR REPLACE MACRO small_words(cc) AS CASE
    WHEN cc IN ('es', 'mx', 'co', 'cl', 'uy', 'ar', 'pe', 've', 'ec', 'bo', 'py', 'cr', 'pa', 'gt',
                'hn', 'sv', 'ni', 'do', 'cu', 'pr')
        -- with Catalan's for Spain: "Carrer de l'Església"
        THEN ['de', 'del', 'la', 'las', 'los', 'el', 'al', 'y', 'e', 'dels', 'les', 'd', 'l']
    WHEN cc IN ('br', 'pt', 'ao', 'mz', 'cv') THEN ['da', 'das', 'de', 'do', 'dos', 'e']
    WHEN cc IN ('it', 'sm', 'va') THEN ['di', 'del', 'dei', 'degli', 'della', 'delle', 'dello', 'dell', 'd',
                                       'da', 'dal', 'dalla', 'e', 'ed', 'al', 'alla', 'sul', 'sulla']
    WHEN cc IN ('fr', 'mc', 'nc', 'pf', 're', 'gp', 'mq', 'gf', 'yt', 'pm', 'wf', 'bl', 'mf')
        THEN ['de', 'du', 'des', 'la', 'le', 'les', 'd', 'l', 'et', 'à', 'au', 'aux', 'sur', 'sous']
    WHEN cc IN ('us', 'ca', 'au', 'nz', 'gb', 'ie', 'sg', 'hk', 'za') THEN ['of', 'the', 'and']
    ELSE [] END;

-- Street types the US National Address Database abbreviates in capitals ("Barrett AVE").
CREATE OR REPLACE MACRO street_type_abbreviations() AS [
    'ALY', 'AVE', 'BLVD', 'BND', 'BYP', 'CIR', 'CT', 'CV', 'CYN', 'DR', 'EXPY', 'FWY', 'GRV', 'HTS',
    'HWY', 'LN', 'LNDG', 'LOOP', 'MNR', 'PASS', 'PATH', 'PIKE', 'PKWY', 'PL', 'PLZ', 'PT', 'RD',
    'RDG', 'ROW', 'RUN', 'SQ', 'ST', 'TER', 'TPKE', 'TRL', 'VW', 'WAY', 'XING'];

-- t: the name split into words and what lies between them. every_word: the whole name is in
-- capitals or in lower case, so every word is changed, not only words in capitals.
CREATE OR REPLACE MACRO tidy_words(t, small, en, every_word) AS array_to_string(list_transform(t,
    lambda w, i: CASE
        WHEN NOT regexp_matches(w, '^\p{L}') THEN w
        -- Otherwise only words in capitals change: those in a run of capitalised words with
        -- one of four letters or more ("HANCOCK ELM Street"), small words and street types.
        WHEN NOT every_word AND NOT (regexp_full_match(w, '\p{Lu}+') AND (
             regexp_matches(regexp_extract(array_to_string(t[:i - 1], ''), '(?:\p{Lu}+[ ''’-])*$') || w
                            || regexp_extract(array_to_string(t[i + 1:], ''), '^(?:[ ''’-]\p{Lu}+)*'), '\p{Lu}{4}')
             OR (length(w) > 1 AND list_contains(small, lower(w)))
             OR (en AND list_contains(street_type_abbreviations(), w)))) THEN w
        WHEN length(w) > 1 AND regexp_full_match(w, 'X{0,3}(IX|IV|V?I{0,3})') THEN w
        WHEN i > 1 AND list_contains(small, lower(w)) AND regexp_matches(array_to_string(t[i + 1:], ''), '\p{L}')
            THEN lower(w)
        WHEN i > 1 AND lower(w) = 's' AND t[i - 1] IN ('''', '’') THEN 's'  -- "AARON'S"
        WHEN length(w) = 1 THEN upper(w)
        WHEN i > 1 AND regexp_matches(t[i - 1], '[0-9]$') THEN lower(w)  -- "1ST"
        WHEN en AND list_contains(['NE', 'NW', 'SE', 'SW', 'US'], upper(w)) THEN upper(w)
        -- Route numbers: "SR 50", "FM 1960"
        WHEN en AND length(w) = 2 AND regexp_matches(coalesce(t[i + 1], ''), '^ [0-9]') THEN upper(w)
        WHEN en AND regexp_full_match(w, '(?i)mc\p{L}{2,}') THEN 'Mc' || upper(w[3]) || lower(w[4:])
        ELSE upper(w[1]) || lower(w[2:]) END), '');

-- Names that stand for "no name": "CALLE NINGUNO" (Mexico), "RUA SEM DENOMINACAO 3" (Brazil),
-- "DISEMINADOS" (Spain: scattered houses), "UYCALDS_SN_003" (Uruguay, SN: sin nombre).
CREATE OR REPLACE MACRO is_placeholder_name(s) AS regexp_full_match(s, '[A-Z0-9]+_SN_[0-9]+')
    OR regexp_full_match(s, '(?i)(\p{L}+ |sin referencia )?(ninguno|sin nombre|sin referencia'
                            || '|sem denomina[cç][aã]o|sem nome|diseminados?)( [0-9]+)?');

-- An underscore stands for a space ("Route_du_villard", "CALLE REAL_") or, in the US, for an
-- apostrophe ("O_Brien", "AARON_S Lane").
CREATE OR REPLACE MACRO tidy_spaces(s) AS trim(regexp_replace(replace(
    regexp_replace(regexp_replace(s, '\b([OD])_(\p{L})', '\1''\2', 'g'), '(\p{L})_([Ss])\b', '\1''\2', 'g'),
    '_', ' '), '\s+', ' ', 'g'));

CREATE OR REPLACE MACRO tidy_name(s, cc) AS CASE
    WHEN s IS NULL OR is_placeholder_name(trim(s)) OR tidy_spaces(s) = '' THEN NULL
    ELSE tidy_words(regexp_extract_all(tidy_spaces(s), '\p{L}+|[^\p{L}]+'), small_words(cc),
                    cc IN ('us', 'ca', 'au', 'nz', 'gb', 'ie', 'sg', 'hk', 'za'),
                    (regexp_matches(s, '\p{Lu}\p{Lu}') AND NOT regexp_matches(s, '\p{Ll}'))
                    OR (regexp_matches(s, '\p{Ll}') AND NOT regexp_matches(s, '\p{Lu}'))) END;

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
raw AS (
    SELECT id, source, trim(number) AS number, street, unit, postcode,
           coalesce(postal_city, address_levels[-1].value) AS city,
           lower(country) AS country, geometry
    FROM in_address
    WHERE trim(number) <> ''
),
-- Each name once: there are far fewer names than addresses.
tidy AS (
    SELECT name, country, tidy_name(name, country) AS tidy
    FROM (SELECT street AS name, country FROM raw UNION SELECT city, country FROM raw)
    WHERE name IS NOT NULL
),
address AS (
    SELECT r.id, r.source, r.number, s.tidy AS street, r.unit, r.postcode, c.tidy AS city,
           r.country, r.geometry
    FROM raw r
    LEFT JOIN tidy s ON s.name = r.street AND s.country IS NOT DISTINCT FROM r.country
    LEFT JOIN tidy c ON c.name = r.city AND c.country IS NOT DISTINCT FROM r.country
    WHERE s.tidy IS NOT NULL OR c.tidy IS NOT NULL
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

-- A town's postcode, which Overture's divisions lack: the one its addresses use, when
-- nearly all of them use it. A city with several postcodes gets none, as in OSM, because
-- Nominatim passes a town's postcode down to streets that have none of their own.
-- Addresses name their town, so each counts for the nearest division of that name, a
-- locality before a larger kind (France's localadmin is the arrondissement). Worked out
-- once per town name and 0.05 degree cell, not once per address.
CREATE OR REPLACE TABLE geo_town_postcode AS
WITH used AS (
    SELECT lower(city) AS city, country, floor(ST_X(geometry) * 20)::INT AS x,
           floor(ST_Y(geometry) * 20)::INT AS y, upper(trim(postcode)) AS postcode, count(*) AS n
    FROM geo_address WHERE city IS NOT NULL AND trim(postcode) <> ''
    GROUP BY ALL
),
town AS (
    SELECT c.*, d.id
    FROM (SELECT DISTINCT city, country, x, y, ST_Point((x + 0.5) / 20, (y + 0.5) / 20) AS mid FROM used) c
    JOIN geo_division d ON lower(d.names['name']) = c.city AND d.country IS NOT DISTINCT FROM c.country
     AND d.subtype IN ('locality', 'localadmin', 'borough') AND ST_Distance(c.mid, d.label_point) < 0.3
    QUALIFY row_number() OVER (PARTITION BY c.city, c.country, c.x, c.y
                               ORDER BY d.subtype <> 'locality', ST_Distance(c.mid, d.label_point), d.id) = 1
),
counted AS (
    SELECT t.id, u.postcode, sum(u.n) AS n, sum(sum(u.n)) OVER (PARTITION BY t.id) AS total
    FROM used u JOIN town t USING (city, country, x, y) GROUP BY t.id, u.postcode
)
SELECT id, postcode FROM counted WHERE n >= 0.8 * total
QUALIFY row_number() OVER (PARTITION BY id ORDER BY n DESC, postcode) = 1;
