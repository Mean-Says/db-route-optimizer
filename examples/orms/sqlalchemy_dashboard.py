#!/usr/bin/env python3
"""The SQLAlchemy dashboard, printed in the same JSON shape as the other ORM demos."""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parent / "demo_fastapi"))

import sqlalchemy  # noqa: E402
from app.models import Post  # noqa: E402
from db_route_optimizer.querycount import count_queries  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session, joinedload, selectinload  # noqa: E402


def payload(posts):
    return [
        {"id": p.id, "title": p.title, "author": p.author.name, "comments": len(p.comments),
         "tags": sorted(t.name for t in p.tags)}
        for p in posts
    ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--warmup", type=int, default=5)
    args = ap.parse_args()
    engine = create_engine(args.database_url)

    def lazy(limit):
        with Session(engine) as s:
            return payload(s.scalars(select(Post).order_by(Post.id).limit(limit)).all())

    def fixed(limit):
        opts = (joinedload(Post.author), selectinload(Post.comments), selectinload(Post.tags))
        with Session(engine) as s:
            return payload(s.scalars(select(Post).order_by(Post.id).limit(limit).options(*opts)).all())

    out = {"orm": f"sqlalchemy {sqlalchemy.__version__}", "backend": engine.dialect.name}
    for name, fn in (("lazy", lazy), ("fixed", fixed)):
        counts = {}
        for limit in (10, 100):
            with count_queries(engine) as qc:
                body = fn(limit)
            counts[limit] = qc.total
        samples = []
        for i in range(args.warmup + args.n):
            t0 = time.perf_counter()
            fn(100)
            if i >= args.warmup:
                samples.append((time.perf_counter() - t0) * 1000)
        samples.sort()
        raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        out[name] = {
            "queries_10": counts[10], "queries_100": counts[100],
            "median_ms": round(statistics.median(samples), 2),
            "p95_ms": round(samples[int(0.95 * (len(samples) - 1))], 2),
            "hash": hashlib.sha256(raw).hexdigest(),
        }
    out["same_json"] = out["lazy"]["hash"] == out["fixed"]["hash"]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
