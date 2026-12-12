"""Generate overture_types.json from Overture's published Pydantic models.

Usage, after upgrading the overture-schema dev dependency:

    uv run python tools/generate_types.py

The result is committed, so using the adapters does not need overture-schema.
A test fails when the file and the installed models disagree.
"""

import json
import types
from collections.abc import Mapping
from datetime import date
from enum import Enum
from importlib.metadata import entry_points, version
from pathlib import Path
from typing import Annotated, Literal, TypeAliasType, Union, get_args, get_origin

from overture.schema.system.geometric import Geometry, GeometryTypeConstraint
from pydantic import BaseModel

from overture_geocoder_adapters.columns import COLUMNS

OUT = Path(__file__).parents[1] / "src/overture_geocoder_adapters/overture_types.json"
NUMBERS = {
    "int8": "TINYINT", "int16": "SMALLINT", "int32": "INTEGER", "int64": "BIGINT",
    "uint8": "UTINYINT", "uint16": "USMALLINT", "uint32": "UINTEGER",
    "float32": "FLOAT", "float64": "DOUBLE",
}  # fmt: skip


def struct(fields: dict[str, str]) -> str:
    return "STRUCT(" + ", ".join(f'"{name}" {kind}' for name, kind in fields.items()) + ")"


def columns(model: type[BaseModel]) -> dict[str, str]:
    return {f.alias or name: duckdb_type(f.annotation) for name, f in model.model_fields.items()}


def duckdb_type(t) -> str:
    """The DuckDB type of a model annotation. Fails on anything it does not know."""
    if isinstance(t, TypeAliasType):
        return duckdb_type(t.__value__)
    if hasattr(t, "__supertype__"):  # NewType
        return NUMBERS.get(t.__name__) or duckdb_type(t.__supertype__)
    origin, args = get_origin(t), get_args(t)
    if origin is Annotated:
        return duckdb_type(args[0])
    if origin in (Union, types.UnionType):
        kinds = {duckdb_type(a) for a in args if a is not type(None)}
        if len(kinds) == 1:
            return kinds.pop()
        raise TypeError(f"union of different types: {sorted(kinds)}")
    if origin is Literal:
        return duckdb_type(type(args[0]))
    if origin is list:
        return duckdb_type(args[0]) + "[]"
    if origin in (dict, Mapping):
        return f"MAP({duckdb_type(args[0])}, {duckdb_type(args[1])})"
    if isinstance(t, type):
        if issubclass(t, Geometry):
            return "GEOMETRY"
        if issubclass(t, BaseModel):
            return struct(columns(t))
        if issubclass(t, bool):
            return "BOOLEAN"
        # Overture publishes dates, enums and URLs as text.
        if issubclass(t, (str, Enum, date)) or t.__module__.startswith("pydantic."):
            return "VARCHAR"
        if issubclass(t, int):
            return "BIGINT"
        if issubclass(t, float):
            return "DOUBLE"
    raise TypeError(f"no DuckDB type for {t!r}")


def members(model) -> list[type[BaseModel]]:
    """A segment is a union of road, rail and water models; other types are one model."""
    if isinstance(model, type):
        return [model]
    return [m for arg in get_args(model) if isinstance(arg, type) or get_args(arg)
            for m in members(arg)]  # fmt: skip


def describe(model, wanted: list[str]) -> dict:
    found, geometry = {}, set()
    for member in members(model):
        fields = {f.alias or name: f for name, f in member.model_fields.items()}
        for rule in fields["geometry"].metadata:
            if isinstance(rule, GeometryTypeConstraint):
                geometry |= {g.name.replace("_", "") for g in rule.allowed_types}
        for name in wanted:
            if name in fields:
                found.setdefault(name, set()).add(duckdb_type(fields[name].annotation))
    for name in wanted:
        if len(found.get(name, ())) != 1:
            raise TypeError(f"{name}: expected one type, found {sorted(found.get(name, ()))}")
    return {"geometry": sorted(geometry), "columns": {name: found[name].pop() for name in wanted}}


def generate() -> str:
    models = {e.name: e for e in entry_points(group="overture.models")}
    body = {
        "overture_schema": version("overture-schema"),
        "types": {
            name: describe(models[name].load(), required + optional)
            for name, (required, optional) in COLUMNS.items()
        },
    }
    return json.dumps(body, indent=2) + "\n"


if __name__ == "__main__":
    OUT.write_text(generate())
    print(f"wrote {OUT}")
