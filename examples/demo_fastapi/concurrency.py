#!/usr/bin/env python3
"""The dashboard under concurrent load: N+1 vs eager, with a real connection pool.

    python concurrency.py --database-url postgresql+psycopg://dbro:dbro@127.0.0.1:5432/dbro

What it does, per (variant, concurrency) pair:
- a pool of --pool-size connections (no overflow), like a typical app server;
- `concurrency` threads, each running the dashboard query (limit 100) back to back,
  until --requests requests have finished;
- reports throughput, p50/p95 latency and how long requests waited for a connection.

Pass --latency-ms with a toxiproxy in front of Postgres to add network delay per round trip
(see examples/demo_fastapi/README.md). Numbers go to runs/concurrency/ as JSON.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from app.models import Post  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session, joinedload, selectinload  # noqa: E402


def payload(posts) -> list[dict]:
    return [
        {
            "id": p.id,
            "title": p.title,
            "author": p.author.name,
            "comments": len(p.comments),
            "tags": sorted(t.name for t in p.tags),
        }
        for p in posts
    ]


def query(variant: str):
    q = select(Post).order_by(Post.id).limit(100)
    if variant == "eager":
        q = q.options(joinedload(Post.author), selectinload(Post.comments), selectinload(Post.tags))
    return q


def one_request(engine, variant: str) -> tuple[float, float]:
    """Return (latency_ms, pool_wait_ms) for one dashboard request."""
    t0 = time.perf_counter()
    with engine.connect() as conn:
        t1 = time.perf_counter()
        with Session(bind=conn) as s:
            payload(s.scalars(query(variant)).all())
    t2 = time.perf_counter()
    return (t2 - t0) * 1000, (t1 - t0) * 1000


def run(engine, variant: str, concurrency: int, requests: int) -> dict:
    lock = threading.Lock()
    remaining = [requests]
    lat: list[float] = []
    wait: list[float] = []

    def worker():
        while True:
            with lock:
                if remaining[0] == 0:
                    return
                remaining[0] -= 1
            latency, waited = one_request(engine, variant)
            with lock:
                lat.append(latency)
                wait.append(waited)

    t0 = time.perf_counter()
    with ThreadPoolExecutor(concurrency) as ex:
        for f in [ex.submit(worker) for _ in range(concurrency)]:
            f.result()
    elapsed = time.perf_counter() - t0
    lat.sort()
    return {
        "variant": variant,
        "concurrency": concurrency,
        "requests": requests,
        "throughput_rps": round(requests / elapsed, 1),
        "p50_ms": round(statistics.median(lat), 2),
        "p95_ms": round(lat[int(0.95 * (len(lat) - 1))], 2),
        "pool_wait_p95_ms": round(sorted(wait)[int(0.95 * (len(wait) - 1))], 2),
    }


def measure_rtt(engine, n: int = 200) -> float:
    """Median time of one lazy-load-shaped query: what each extra N+1 query costs here."""
    from sqlalchemy import text

    stmt = text("SELECT id, post_id, body FROM comments WHERE post_id = :p")
    samples = []
    with engine.connect() as conn:
        for i in range(n):
            t0 = time.perf_counter()
            conn.execute(stmt, {"p": i % 100 + 1}).all()
            samples.append((time.perf_counter() - t0) * 1000)
    return round(statistics.median(samples), 3)


def set_latency(api: str, ms: int) -> None:
    """Replace the toxiproxy latency toxic on proxy 'pg' (0 removes it)."""
    url = f"{api}/proxies/pg/toxics"
    try:
        urllib.request.urlopen(urllib.request.Request(f"{url}/latency", method="DELETE"))
    except Exception:
        pass
    if ms:
        body = json.dumps(
            {"name": "latency", "type": "latency", "stream": "downstream", "attributes": {"latency": ms}}
        ).encode()
        req = urllib.request.Request(url, data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        urllib.request.urlopen(req)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--pool-size", type=int, default=10)
    ap.add_argument("--concurrency", default="1,8,32")
    ap.add_argument("--requests", type=int, default=200)
    ap.add_argument("--latency-ms", type=int, default=0, help="needs --toxiproxy-api")
    ap.add_argument("--toxiproxy-api", default=None, help="e.g. http://127.0.0.1:8474")
    args = ap.parse_args(argv)

    if args.toxiproxy_api:
        set_latency(args.toxiproxy_api, args.latency_ms)
    engine = create_engine(args.database_url, pool_size=args.pool_size, max_overflow=0)
    for variant in ("nplus1", "eager"):  # warm the pool and the plans
        for _ in range(5):
            one_request(engine, variant)

    rtt = measure_rtt(engine)
    print(f"one query round trip (median): {rtt} ms", flush=True)
    rows = []
    for c in [int(x) for x in args.concurrency.split(",")]:
        for variant in ("nplus1", "eager"):
            r = run(engine, variant, c, args.requests)
            rows.append(r)
            print(
                f"latency+{args.latency_ms}ms c={c:<3} {variant:<7} "
                f"{r['throughput_rps']:>7} req/s  p50 {r['p50_ms']:>8} ms  "
                f"p95 {r['p95_ms']:>8} ms  pool wait p95 {r['pool_wait_p95_ms']:>8} ms",
                flush=True,
            )

    out = ROOT / "runs" / "concurrency"
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report = json.dumps(
        {
            "timestamp": stamp,
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "pool_size": args.pool_size,
            "latency_ms_added": args.latency_ms,
            "query_rtt_median_ms": rtt,
            "results": rows,
        },
        indent=2,
    )
    (out / f"run-{stamp}-lat{args.latency_ms}.json").write_text(report)
    (out / f"latest-lat{args.latency_ms}.json").write_text(report)
    if args.toxiproxy_api:
        set_latency(args.toxiproxy_api, 0)


if __name__ == "__main__":
    main()
