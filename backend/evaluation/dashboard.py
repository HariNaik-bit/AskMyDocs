"""Publish aggregate synthetic benchmark metrics suitable for the frontend bundle."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("reports", nargs="+", type=Path)
    args = parser.parse_args()
    snapshots = []
    for path in args.reports:
        report = json.loads(path.read_text(encoding="utf-8"))
        snapshots.append({key: report[key] for key in
                          ("dataset", "date", "mode", "model", "revision", "summary")})
    args.output.write_text(json.dumps(snapshots, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
