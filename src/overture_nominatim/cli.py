import argparse
import sys
from pathlib import Path

from .loader import SchemaError, build


def main() -> int:
    parser = argparse.ArgumentParser(prog="overture-nominatim")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build", help="validate sources and write Nominatim load files")
    p.add_argument("config", type=Path)
    p.add_argument("--out", type=Path, default=Path("build"))
    args = parser.parse_args()
    try:
        result = build(args.config, args.out)
    except SchemaError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for source, ftype, n in result["rows"]:
        print(f"{source:<16}{ftype:<12}{n:>10,}")
    print(f"id collisions resolved: {result['rehashed']}")
    return 0
