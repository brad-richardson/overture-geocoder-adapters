"""The subset of the Overture schema that geocoding needs.

Only `required` columns must exist in a source. Everything in `optional` is
null-filled when absent, so a partial or hand-made dataset still loads.
"""

NAMES = (
    'STRUCT("primary" VARCHAR, common MAP(VARCHAR, VARCHAR), '
    'rules STRUCT(variant VARCHAR, "language" VARCHAR, "value" VARCHAR, "between" DOUBLE[])[])'
)

TYPES = {
    "division": {
        "required": {"subtype": "VARCHAR", "names": NAMES},
        "optional": {
            "class": "VARCHAR",
            "country": "VARCHAR",
            "wikidata": "VARCHAR",
            "population": "BIGINT",
        },
        "geometry": {"POINT"},
    },
    "division_area": {
        "required": {"division_id": "VARCHAR", "subtype": "VARCHAR", "names": NAMES},
        "optional": {"class": "VARCHAR", "country": "VARCHAR"},
        "geometry": {"POLYGON", "MULTIPOLYGON"},
    },
    "segment": {
        "required": {"class": "VARCHAR", "names": NAMES},
        "optional": {"subtype": "VARCHAR"},
        "geometry": {"LINESTRING"},
    },
    "address": {
        "required": {"number": "VARCHAR", "street": "VARCHAR"},
        "optional": {
            "unit": "VARCHAR",
            "postcode": "VARCHAR",
            "postal_city": "VARCHAR",
            "country": "VARCHAR",
            "address_levels": 'STRUCT("value" VARCHAR)[]',
        },
        "geometry": {"POINT"},
    },
    "place": {
        "required": {"names": NAMES},
        "optional": {
            "basic_category": "VARCHAR",
            "confidence": "DOUBLE",
            "operating_status": "VARCHAR",
            "websites": "VARCHAR[]",
            "phones": "VARCHAR[]",
            "addresses": "STRUCT(freeform VARCHAR, locality VARCHAR, postcode VARCHAR, "
            "region VARCHAR, country VARCHAR)[]",
        },
        "geometry": {"POINT"},
    },
}
