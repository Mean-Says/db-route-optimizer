#!/usr/bin/env python3
"""Fail if an ORM demo stops showing the N+1 shape, the fix, or the same JSON as the others.

    python check_results.py results/*.jsonl
"""
import json
import sys

# lazy count at limit=100 and fixed count, per ORM (see examples/orms/README.md for why they differ)
EXPECTED = {
    "sqlalchemy": (221, 3),
    "django": (301, 3),
    "prisma": (401, 4),
    "typeorm": (301, 2),
    "activerecord": (301, 5),
}


def main(paths: list[str]) -> int:
    hashes, errors = set(), []
    for path in paths:
        for line in open(path):
            if not line.strip().startswith("{"):
                continue
            r = json.loads(line)
            orm = r["orm"].split()[0]
            lazy, fixed = EXPECTED[orm]
            got = (r["lazy"]["queries_100"], r["fixed"]["queries_100"])
            if got != (lazy, fixed):
                errors.append(f"{orm}: expected {lazy} -> {fixed} queries, got {got[0]} -> {got[1]}")
            if r["fixed"]["queries_10"] != r["fixed"]["queries_100"]:
                errors.append(f"{orm}: the fix should not grow with the list")
            if not r["same_json"]:
                errors.append(f"{orm}: before and after return different JSON")
            hashes.add(r["fixed"]["hash"])
            print(f"{orm:<13} {got[0]:>4} -> {got[1]} queries  json {r['fixed']['hash'][:12]}")
    if len(hashes) > 1:
        errors.append(f"ORMs disagree on the JSON: {sorted(hashes)}")
    for e in errors:
        print("FAIL", e, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
