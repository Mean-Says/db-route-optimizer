# Demo: FastAPI + SQLAlchemy 2.x

Reproducible before/after measurements for four scenarios (one change each):

1. **N+1** — lazy `User.posts` → `selectinload`
2. **One screen, three N+1** — lazy author, comments and tags → `joinedload` + `selectinload` ×2 (221 → 3 queries)
3. **Missing index** — filter/order on `products(category, name)` → verified index
4. **Batch insert** — commit-per-row → single-transaction bulk insert

## Environment

Documented in each `runs/<backend>/latest.json` (`environment` block): git SHA, Python,
platform, seed cardinalities, seed duration.

Declared seed cardinalities (see `seed.py`):

| Entity | Count |
|--------|------:|
| users | 200 |
| posts | 1000 (5 per user) |
| products | 5000 |
| categories | 20 |
| comments | 3000 (3 per post) |
| tags | 10 (2 per post, 2000 links) |

Seed duration: measured on each run (`seed_seconds` in the JSON). On the cloud agent that
first produced `runs/sqlite/latest.json`, `seed_seconds ≈ 0.16–0.17` (Linux x86_64, Python 3.12).

## Run it (no Docker required)

Pick whatever you have. None of these need `make`. The Makefile targets are shortcuts.

| You have | Run |
|---|---|
| Just Python | `python reproduce.py --backend sqlite` (or `make reproduce-sqlite`) |
| A Postgres anywhere (local install, Postgres.app, a server, a managed DB) | `python reproduce.py --backend postgres --database-url postgresql://user:pass@host:5432/db` (or `make reproduce-postgres-url PG_URL=...`) |
| Docker or Podman | `make reproduce` (Docker) or `make reproduce CONTAINER=podman` |

Install first: `pip install -e '../..[dev]'` (or `make install`). Use a throwaway database: the seed
**deletes and recreates** the demo tables.

**Status:** measured on Postgres 16 and SQLite, two runs each, on macOS arm64. See
`optimization_log.md` (notes at the bottom) and `runs/<backend>/latest.json`.

## Outputs

- `runs/sqlite/latest.json`, `runs/postgres/latest.json` — full stats (median, p95, n≥30)
- `optimization_log.md` — markdown table (only measured numbers)

Protocol: warmup≥5, n≥30, one change per comparison, equality via response hash
(inserts: row count + checksum).
