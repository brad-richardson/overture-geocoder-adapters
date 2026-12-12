import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import generate_types


def test_types_match_the_installed_overture_models():
    # After upgrading overture-schema, run tools/generate_types.py and review the diff.
    assert generate_types.OUT.read_text() == generate_types.generate()


def test_a_column_that_overture_removes_is_an_error():
    models = {e.name: e for e in generate_types.entry_points(group="overture.models")}
    with pytest.raises(TypeError, match="no_such_column"):
        generate_types.describe(models["segment"].load(), ["class", "no_such_column"])
