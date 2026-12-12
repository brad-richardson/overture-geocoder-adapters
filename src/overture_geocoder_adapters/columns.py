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
    "segment": (["class", "names"], ["subtype"]),
    "address": (
        ["number", "street"],
        ["unit", "postcode", "postal_city", "country", "address_levels"],
    ),
    "place": (
        ["names"],
        ["basic_category", "confidence", "operating_status", "websites", "phones", "addresses"],
    ),
}
