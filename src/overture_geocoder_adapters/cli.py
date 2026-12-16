import argparse
import sys
from pathlib import Path

from .changes import diff
from .loader import TARGETS, SchemaError, build


def main() -> int:
    parser = argparse.ArgumentParser(prog="overture-geocoder-adapters")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build", help="validate sources and write load files")
    p.add_argument("config", type=Path)
    p.add_argument("--target", choices=sorted(TARGETS), default="nominatim")
    p.add_argument("--out", type=Path, default=Path("build"))
    p.add_argument("--memory", default="12GB", help="DuckDB memory limit (default 12GB)")
    p = sub.add_parser("diff", help="keep what changed between two builds, to update a geocoder")
    p.add_argument("old", type=Path, help="the build the geocoder was loaded or last updated from")
    p.add_argument("new", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--memory", default="12GB", help="DuckDB memory limit (default 12GB)")
    args = parser.parse_args()
    if args.cmd == "diff":
        try:
            result = diff(args.old, args.new, args.out, args.memory)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        for label, value in result.items():
            print(f"{label}: {value:,}" if isinstance(value, int) else f"{label}: {value}")
        return 0
    try:
        result = build(args.config, args.out, args.target, args.memory)
    except SchemaError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for source, ftype, n in result.pop("rows"):
        print(f"{source:<16}{ftype:<12}{n:>12,}")
    for label, value in result.items():
        print(f"{label}: {value:,}" if isinstance(value, int) else f"{label}: {value}")
    return 0
