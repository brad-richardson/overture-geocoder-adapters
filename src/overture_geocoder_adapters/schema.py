"""Column types for the columns we read.

They come from overture_types.json, which tools/generate_types.py writes from
Overture's own models. Edit columns.py, not this file, to read more columns.
"""

import json
from importlib.resources import files

from .columns import COLUMNS

_OVERTURE = json.loads(files(__package__).joinpath("overture_types.json").read_text())["types"]

TYPES = {
    name: {
        "required": {c: _OVERTURE[name]["columns"][c] for c in required},
        "optional": {c: _OVERTURE[name]["columns"][c] for c in optional},
        "geometry": set(_OVERTURE[name]["geometry"]),
    }
    for name, (required, optional) in COLUMNS.items()
}
