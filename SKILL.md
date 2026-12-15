---
name: db-route-optimizer
description: >-
  Identifies and fixes performance bottlenecks in database queries and API routes/endpoints,
  proves N+1 with deterministic query counting, and quantifies every fix by benchmarking
  before vs after (% improvement + Nx speedup) into an optimization log. The method and
  references cover any relational DB (and MongoDB), ORM and web framework (SQLAlchemy, Django, Prisma,
  TypeORM, ActiveRecord; FastAPI, Express, Rails), with bundled query counters for each of those
  ORMs. Use when the
  user wants to optimize or speed up a slow query or endpoint, fix N+1 queries, add missing
  indexes, reduce latency, profile a route, count queries, or benchmark before/after
  performance, or wants AI-generated backend/database code reviewed for the common mistakes
  (N+1, missing indexes, SQL injection, races, unsafe migrations, missing timeouts). Triggers:
  "optimize this query/route", "it's slow", "N+1", "review this backend code",
  "missing index", "count the queries", "before and after", "how many times faster".
---

# DB & Route Optimizer

Optimize database queries and API endpoints across any stack, and **always quantify the result** —
prove N+1 by counting queries, then record before/after latency, % improvement, and speedup.

## Core rule: measure -> change -> measure -> record

Never claim an optimization without a number. The flow is non-negotiable:

1. **Identify & prove** the hotspot — count queries / read the plan, don't guess.
2. **Baseline** — benchmark the current code. Save the numbers.
3. **Optimize** — apply ONE change from the references (isolate the variable).
4. **Re-benchmark** — same conditions, candidate code.
5. **Compare & record** — % faster + Nx speedup into the optimization log.
6. **Verify correctness** — output is identical and tests pass. A faster-but-wrong query is a regression.

Safety: benchmark read-only endpoints; never run write operations against production from a
workstation. Add indexes/schema changes only through the project's migration tool, never ad-hoc on prod.
If the project has its own rules (how to run, how to verify, what not to touch), follow those first.

## Use whatever the environment has

Never block on tooling. Pick the strongest option available and say which one you used:

- **Database:** an existing local/dev database or a sanitized copy > a container (Docker or Podman)
  > SQLite with the same schema. Any SQLAlchemy URL works for counting and EXPLAIN. If there is no
  database at all, do the static sweep and say that measurements are still pending.
- **Counting queries:** shipped counters with one API and one failure message: SQLAlchemy
  (`dbro-querycount`, `scripts/querycount.py`), Django (`db_route_optimizer.django_querycount`),
  Prisma/TypeORM/Knex (`js/`, npm `dbro-querycount`), ActiveRecord (`ruby/dbro_querycount.rb`).
  Otherwise the stack's own hook from `references/query-counting.md` (Sequelize logging, pymongo
  command listeners), or the DB log (`log_statement`,
  `pg_stat_statements`).
- **Timing:** `dbro-bench` (stdlib only) > `hey`/`wrk`/`ab` > `time curl ...` repeated with the
  median. Same n, warmup and target on both sides.
- **No Python at all:** the method still applies. Use the per-stack snippets in the references and
  record the numbers in the same log format.

What never changes: no number without a measurement, one change per comparison, and the same
output before and after.

## Step 0 — Sweep for the 100 common mistakes

Before or alongside the hotspot hunt, especially on AI-written code:

```bash
dbro-scan <paths>          # Python: flags Q01 N+1 calls in loops, Q08 commit in loop, S01 SQL
                           # injection, C03 blocking in async, C05 no timeout, D01 float money,
                           # D02 naive datetime, E01 swallowed exceptions, M02/M03 risky migrations…
dbro-scan --list-rules
```

Then read the relevant sections of `references/ai-backend-mistakes.md` (Q queries, X indexes,
T transactions, M migrations, C connections/async, R routes, S security, D data correctness,
E errors, A AI habits). Every row has **Detect / Fix / Prove**. The scan only points at lines;
lazy-loaded N+1 is invisible to it, so count queries too. Report findings by ID (e.g. "Q01 in
`orders.py:42`"), fix the ones that matter, and prove each fix like any other change.

## Step 1 — Identify & prove

Pick the technique that fits — see `references/db-optimization.md` ("Find the hotspot"):
- **Count queries** (the rigorous N+1 test): run the suspect path through a query counter.
  `1 + N` over a list = N+1. Counters for SQLAlchemy, Django, Prisma, TypeORM, Knex and
  ActiveRecord; `examples/orms/` shows the same screen measured in each (how the counts differ).
- **Read the plan**: `scripts/explain_query.py "<SQL>"` (Postgres/MySQL/SQLite). `Seq Scan`/full
  scan under a filter on a big table = missing index.
- **Grep** for the shape: a query inside a `for`/`map`/`.each`, ORM relation access in a loop,
  reads with no limit, blocking calls in async handlers.
- **Grep and dbro-scan miss what fires from properties, serializers and templates** (a
  `num_voters` property, a `datasource_name` computed field, `{{ obj.author.name }}`). For list
  endpoints, count at two sizes (5 and 50 items) and trace the repeated statement
  (`count_queries(..., trace=True)`); see `references/hunting-n-plus-1.md`.

Top suspects, in order: N+1 queries · queries inside a loop · missing index · unbounded reads ·
blocking calls on the event loop · FTS without the right index.

## Step 2 — Baseline benchmark

```bash
python scripts/bench.py --url "https://<host>/<read-only-endpoint>" --n 50 --warmup 5 \
  --label baseline --out /tmp/perf/base.json
# rate-limited host? add --sleep 0.3   |  self-signed/local TLS? --insecure
```
For a query (not HTTP), wrap a read-only script: `--cmd "python run_query.py"`. To benchmark a
query path directly, count queries with `querycount.py` and/or time it with `explain_query.py`.

## Step 3 — Optimize (one change)

- DB problems -> `references/db-optimization.md` (N+1, indexes, count+fetch, over-fetch, loops,
  pagination, FTS, bulk writes, transactions) — examples in SQLAlchemy/Django/Prisma/ActiveRecord.
- Endpoint problems -> `references/route-optimization.md` (blocking loop, concurrency, serialization,
  caching, payload, middleware).

Change one thing at a time so the measured delta is attributable.

## Step 4 — Re-benchmark

```bash
python scripts/bench.py --url "https://<host>/<same-endpoint>" --n 50 --warmup 5 \
  --label candidate --out /tmp/perf/cand.json
```
Identical `--n`, `--warmup`, target, and conditions as the baseline.

## Step 5 — Compare & record

```bash
python scripts/bench.py --compare /tmp/perf/base.json /tmp/perf/cand.json \
  --name "GET /users" --log docs/perf/optimization_log.md
```
Prints `% faster | Nx` from the measured JSONs and appends a row to the log (Target | Metric |
Before | After | Improvement | Speedup). **Never invent numbers** — cite only values from a log
produced by `make reproduce` (or this compare step). Report median by default; also mention p95
(`--metric p95_ms`) since event-loop/caching fixes mostly improve the tail. For N+1 fixes, also
record the query-count drop — it's the cleanest before/after when wall-time isn't measurable.

## Step 6 — Verify correctness

- Response is semantically identical before/after (diff a sample payload).
- Test suite green. Keep a `assert_max(k)` query-count test (see `query-counting.md`) so a future
  change that reintroduces N+1 fails CI.
- Commit only after tests pass; follow the project's commit/deploy conventions.

## Scripts
- `scripts/bench.py` — latency benchmark + before/after comparison (stdlib only). `--url`/`--cmd`,
  `--compare`, logs % improvement and Nx speedup to a markdown table. `--sleep` (rate limits),
  `--insecure` (TLS), `--metric`.
- `scripts/querycount.py` — deterministic query counter + N+1 guard (SQLAlchemy; self-test runnable).
- `db_route_optimizer/django_querycount.py`, `js/`, `ruby/dbro_querycount.rb` — the same counter for
  Django, Prisma/TypeORM/Knex and ActiveRecord.
- `examples/orms/` — one screen in five ORMs, before/after counts and timings, identical JSON.
- `references/hunting-n-plus-1.md` — finding N+1 in a codebase you did not write: seed two
  sizes, count every endpoint, trace the repeated statement (`count_queries(..., trace=True)`),
  the four causes (relationship per row, deferred column, count per row, per-row recomputation),
  proving the response is unchanged, and contributing the fix upstream.
- `examples/demo_fastapi/concurrency.py` — N+1 vs eager under concurrent load with a real pool.
- `scripts/explain_query.py` — `EXPLAIN [ANALYZE]` for a query, dialect-aware (PG/MySQL/SQLite).
- `scripts/scan.py` (`dbro-scan`) — static sweep of Python code for catalog rules (stdlib `ast`,
  no dependencies). `--format json`, `--fail-on`, `--select/--ignore`, `# dbro: ignore[ID]`.

## References
- `references/db-optimization.md` — DB antipatterns & fixes, multi-ORM.
- `references/route-optimization.md` — endpoint/route-level optimizations, multi-framework.
- `references/query-counting.md` — deterministic N+1 detection per stack + CI regression guard.
- `references/ai-backend-mistakes.md` — 100 backend/database mistakes AI assistants ship, each
  with Detect / Fix / Prove, cited evidence, and the `dbro-scan` rule where one exists.
