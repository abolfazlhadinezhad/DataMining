"""Download and verify the four official NHANES source files."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data.nhanes_loader import PROJECT_ROOT, SOURCE_COLUMNS, NhanesDataError, download_source


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Explicitly replace existing sources after validating new downloads.")
    parser.add_argument("--register-existing", action="store_true", help="Register untracked manual CDC downloads without rewriting them.")
    parser.add_argument("--timeout", type=float, default=60, help="HTTP timeout in seconds (default: 60).")
    args = parser.parse_args()
    if args.timeout <= 0 or (args.force and args.register_existing):
        parser.error("Use a positive timeout; --force and --register-existing are mutually exclusive.")
    failures = []
    for source in SOURCE_COLUMNS:
        try:
            entry = download_source(source, PROJECT_ROOT / "data", force=args.force, timeout=args.timeout, register_existing=args.register_existing)
            print(f"{source}: {entry['action']}; {entry['records']} records; SHA-256 {entry['sha256']}")
        except NhanesDataError as exc:
            failures.append(source)
            print(f"ERROR: {exc}", file=sys.stderr)
    if failures:
        print("Acquisition incomplete: " + ", ".join(failures), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
