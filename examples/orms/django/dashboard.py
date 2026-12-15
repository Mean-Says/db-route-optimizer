#!/usr/bin/env python3
"""The demo dashboard in Django: same tables, same screen, same JSON as the SQLAlchemy demo.

    python dashboard.py --database-url postgresql://dbro:dbro@127.0.0.1:5432/dbro
    python dashboard.py --database-url sqlite:///../../demo_fastapi/demo.db

Seed first with examples/demo_fastapi/seed.py. Prints one JSON line with the counts,
the timings and the payload hash, so results can be compared across ORMs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))


def configure(url: str) -> None:
    import django
    from django.conf import settings

    u = urlparse(url)
    if u.scheme.startswith("sqlite"):
        db = {"ENGINE": "django.db.backends.sqlite3", "NAME": url.split("///", 1)[1]}
    else:
        db = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": u.path.lstrip("/"),
            "USER": u.username,
            "PASSWORD": u.password,
            "HOST": u.hostname,
            "PORT": u.port or 5432,
        }
    settings.configure(
        DATABASES={"default": db},
        INSTALLED_APPS=["dashboard_app"],
        DEFAULT_AUTO_FIELD="django.db.models.AutoField",
    )
    sys.path.insert(0, str(Path(__file__).parent))
    django.setup()


def payload(posts) -> list[dict]:
    return [
        {
            "id": p.id,
            "title": p.title,
            "author": p.author.name,
            "comments": len(p.comments.all()),
            "tags": sorted(t.name for t in p.tags.all()),
        }
        for p in posts
    ]


def digest(obj) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--warmup", type=int, default=5)
    args = ap.parse_args(argv)
    configure(args.database_url)

    import django
    from dashboard_app.models import Post
    from db_route_optimizer.django_querycount import count_queries

    def lazy(limit):
        return payload(Post.objects.order_by("id")[:limit])

    def fixed(limit):
        qs = Post.objects.select_related("author").prefetch_related("comments", "tags")
        return payload(qs.order_by("id")[:limit])

    out = {"orm": f"django {django.__version__}", "backend": urlparse(args.database_url).scheme}
    for name, fn in (("lazy", lazy), ("fixed", fixed)):
        counts = {}
        for limit in (10, 100):
            with count_queries() as qc:
                body = fn(limit)
            counts[limit] = qc.total
        samples = []
        for i in range(args.warmup + args.n):
            t0 = time.perf_counter()
            fn(100)
            if i >= args.warmup:
                samples.append((time.perf_counter() - t0) * 1000)
        samples.sort()
        out[name] = {
            "queries_10": counts[10],
            "queries_100": counts[100],
            "median_ms": round(statistics.median(samples), 2),
            "p95_ms": round(samples[int(0.95 * (len(samples) - 1))], 2),
            "hash": digest(body),
        }
    out["same_json"] = out["lazy"]["hash"] == out["fixed"]["hash"]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
