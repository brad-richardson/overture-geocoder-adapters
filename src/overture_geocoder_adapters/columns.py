"""Which Overture columns geocoding reads, as (required, optional) per feature type.

We require less than Overture does: only required columns must exist in a source.
Optional ones are null-filled when absent, so a partial or hand-made dataset still
loads. After changing this file, run tools/generate_types.py.
"""

COLUMNS = {
    "division": (
        ["subtype", "names"],
        ["class", "country", "wikidata", "population", "hierarchies"],
    ),
    "division_area": (["division_id", "subtype", "names"], ["class", "country"]),
    "segment": (["class", "names"], ["subtype", "routes"]),
    "address": (
        ["number", "street"],
        ["unit", "postcode", "postal_city", "country", "address_levels"],
    ),
    "place": (
        ["names"],
        [
            "basic_category",
            "taxonomy",
            "confidence",
            "operating_status",
            "websites",
            "phones",
            "addresses",
        ],
    ),
    "water": (["class", "names"], ["wikidata"]),
    "land": (["class", "names"], ["wikidata"]),
    "land_use": (["class", "names"], ["wikidata"]),
    "infrastructure": (["class", "names"], ["wikidata"]),
    "building": (["names"], ["class", "subtype"]),
}
