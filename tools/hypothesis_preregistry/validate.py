#!/usr/bin/env python3
"""Validate a local preregistration registry and print its claim-state gate."""

import json
from pathlib import Path
import sys

if __package__:
    from .registry import RegistryError, load_registry
else:
    from registry import RegistryError, load_registry


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {Path(argv[0]).name} REGISTRY.json", file=sys.stderr)
        return 2
    try:
        report = load_registry(Path(argv[1]))
    except RegistryError as exc:
        print(f"invalid registry: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
