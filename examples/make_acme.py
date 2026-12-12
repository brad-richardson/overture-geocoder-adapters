"""Write a made-up customer dataset in the Overture schema, with the customer's own ids.

It deliberately has few columns: everything optional is left out.
"""

import duckdb

duckdb.sql("""
INSTALL spatial; LOAD spatial;
COPY (SELECT * FROM (VALUES
    ('acme-store-0001', {'primary': 'Acme Testladen Schaan'}, 'hardware_home_and_garden_store', ST_Point(9.5090, 47.1655)),
    ('acme-depot-0002', {'primary': 'Acme Logistikdepot'},    'warehouse',                      ST_Point(9.5045, 47.1702))
) t(id, names, basic_category, geometry)) TO 'data/acme_place.parquet';
COPY (SELECT * FROM (VALUES
    ('acme-addr-1', '1', 'Acme Campusweg', 'LI', ST_Point(9.5046, 47.1703)),
    ('acme-addr-2', '2', 'Acme Campusweg', 'LI', ST_Point(9.5049, 47.1706))
) t(id, number, street, country, geometry)) TO 'data/acme_address.parquet';
COPY (SELECT 'acme-road-1' AS id, {'primary': 'Acme Campusweg'} AS names, 'service' AS class,
    ST_GeomFromText('LINESTRING(9.5043 47.1701, 9.5052 47.1708)') AS geometry) TO 'data/acme_segment.parquet';
""")
