"""``python -m fairfare.cities build <nyc|chicago|bengaluru|all>``"""
from __future__ import annotations

import argparse
import sys

from .. import quiet_research_logs
from ..bundle import validate_bundle
from . import BUILDERS, build_city


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m fairfare.cities")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build a city bundle")
    b.add_argument("city", choices=list(BUILDERS) + ["all"])
    v = sub.add_parser("validate", help="validate a built bundle")
    v.add_argument("city", choices=list(BUILDERS))
    args = ap.parse_args(argv)
    quiet_research_logs()
    if args.cmd == "build":
        for c in (list(BUILDERS) if args.city == "all" else [args.city]):
            path = build_city(c)
            print(f"built {c}: {path}")
    else:
        from .. import paths
        problems = validate_bundle(paths.bundle_dir(args.city))
        print("valid" if not problems else "\n".join(problems))
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
