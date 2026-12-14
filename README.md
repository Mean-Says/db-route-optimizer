# db-route-optimizer

[![ci](https://github.com/Mean-Says/db-route-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/Mean-Says/db-route-optimizer/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%E2%80%933.13-blue)
![status](https://img.shields.io/badge/status-v0.1%20beta-orange)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Find N+1 queries, slow routes and the 100 backend mistakes AI assistants ship most, fix them, and prove each fix with a before/after number.**

A [Claude Code](https://docs.claude.com/en/docs/claude-code) skill plus a small Python CLI.
Most "make it faster" advice stops at the change. This one does not accept "it feels faster":
count the queries, benchmark the baseline, change one thing, benchmark again, and write the
result to a log anyone can reproduce.

> No claim without a reproducible log. Every number on this page comes from
> [`examples/demo_fastapi/optimization_log.md`](examples/demo_fastapi/optimization_log.md)
> and the run JSON next to it.

## What it found in the demo

A FastAPI + SQLAlchemy 2.x app with four classic problems, run against **PostgreSQL 16** (Docker)
and **SQLite**. One change per scenario, same response checked by hash.
Two full runs per backend; both are in the log.

| Scenario | The one change | Queries per request | Postgres 16, median (run 1 · run 2) | SQLite, median (run 1 · run 2) |
|---|---|---:|---|---|
| One screen, **three N+1** (author, comments, tags) | lazy → `joinedload` + `selectinload` ×2 | **221 → 3** | 77.9 → 8.3 ms · 71.5 → 10.9 ms (**6.6–9.3×**) | 21.2 → 5.2 ms · 25.2 → 9.3 ms (2.7–4.1×) |
| Classic N+1 (users → posts) | lazy → `selectinload` | **51 → 2** | 16.2 → 5.2 ms · 21.8 → 8.8 ms (2.5–3.1×) | 7.4 → 3.3 ms · 7.7 → 3.8 ms (2.1–2.3×) |
| Row-by-row insert (200 rows) | one transaction, bulk | — | 196.9 → 21.2 ms · 152.9 → 12.4 ms (9.3–12.4×) | 131.6 → 10.3 ms · 99.1 → 8.0 ms (12.4–12.8×) |
| Missing index on filter + order | index on `(category, name)` | — | 4.7 → 3.6 ms · 4.5 → 3.1 ms (1.3–1.4×) | 2.9 → 3.1 ms · 4.0 → 3.0 ms (**0.9–1.4×, noise**) |

Environment: macOS 26 on Apple Silicon (arm64), Python 3.14, Postgres 16 in Docker, `n=30`,
`warmup=5`, `--seed 42`, commit `9cbd042`. Full environment block in
`runs/<backend>/latest.json`.

**How to read it:**
- **Query counts are deterministic.** The milliseconds vary between runs on the same machine.
  Trust the counts and the direction, not the exact milliseconds.
- **Why 221 and not 301.** The dashboard lists 100 posts: 1 query for the list, 100 for comments
  and 100 for tags. Authors cost only 20 queries, because 100 posts share 20 authors and the ORM's
  identity map returns an already loaded author without a new query. Collections get no such help.
- **What did not improve.** The index barely matters on SQLite with 5,000 rows: one run was
  *slower*. On Postgres it helped 1.3–1.4×. An index is not a free win; measure it with your data.

## The 100 mistakes

[`references/ai-backend-mistakes.md`](references/ai-backend-mistakes.md) catalogs 100 backend and
database mistakes that AI assistants ship again and again, in 10 groups of 10. Every row says how
to **detect** it (in any stack), how to **fix** it, and how to **prove** the fix:

| Group | Examples |
|---|---|
| Q · Queries and ORM | N+1, eager loading everything, deep OFFSET, row-by-row writes |
| X · Indexes and schema | missing/unused indexes, function on indexed column, money as float |
| T · Transactions and concurrency | read-modify-write races, retrying non-idempotent writes |
| M · Migrations | NOT NULL without default, index without CONCURRENTLY, destructive renames |
| C · Connections and async | blocking calls in `async def`, no timeouts, pool exhaustion |
| R · Routes and API | sequential I/O, cache without invalidation, chatty endpoints |
| S · Security | SQL injection, IDOR, hardcoded secrets, mass assignment |
| D · Data correctness | naive datetimes, NULL semantics, unstable pagination |
| E · Errors and resilience | swallowed exceptions, health checks that always say OK |
| A · AI habits | deprecated APIs, hallucinated packages, tests that assert the mock, "faster" without a number |

No public study ranks these by frequency, and the catalog doesn't invent a ranking. It cites the
studies that measured a category: about 40% of Copilot programs vulnerable (Pearce et al.), 5.2–21.7%
hallucinated packages (Spracklen et al.), ~8x more excessive I/O in AI-authored PRs (CodeRabbit).

`dbro-scan` flags 13 of them statically in Python (stdlib only). On this repo's demo app it finds the
row-by-row commit, the demo's deliberate "before" case:

```text
$ dbro-scan examples/demo_fastapi
examples/demo_fastapi/app/main.py:130:9  Q08  warning  commit inside a loop (row-by-row writes); one transaction, bulk insert
    db.commit()
```

It does **not** see the lazy N+1 in the same app, since that one only exists at runtime. Counting
queries catches it. Use both.

## See it

`dbro-querycount` runs a lazy loop and a batched one, then shows the guard catching the N+1
(real output):

```text
$ dbro-querycount
N+1:     51 queries  {'SELECT': 51}
batched: 2 queries  {'SELECT': 2}
guard caught it -> expected <= 5 queries, got 51. likely N+1: ['50x SELECT posts.id, posts.user_id FROM posts WHERE posts.user_id = ?']
```

The demo on Postgres (real output of `make reproduce`, second run, Postgres part):

```text
$ make reproduce
backend=postgres n=30 warmup=5 sha=9cbd042
scenario                            med_b    med_a    impr%     Nx    eq        q
nplus1_selectinload                 21.79     8.81    59.57   2.47  True    51->2
dashboard_3x_nplus1                 71.49    10.88    84.78   6.57  True   221->3
missing_index_category_name          4.50     3.14    30.22   1.43  True
batch_insert                       152.92    12.36    91.92  12.37  True
```

## Install

**As a Claude Code skill:**

```bash
git clone https://github.com/Mean-Says/db-route-optimizer.git ~/.claude/skills/db-route-optimizer
```

Then ask Claude things like *"is this endpoint doing N+1? prove it"*, *"optimize this route and
show me before/after"* or *"add an index and measure whether it helps"*.

**As a CLI**, from a checkout (not on PyPI yet):

```bash
pipx install '.[sqlalchemy]'      # or: uv tool install '.[sqlalchemy]'
pipx install '.[postgres]'        # adds psycopg for Postgres
```

Entry points: `dbro-querycount`, `dbro-bench`, `dbro-explain`, `dbro-scan`. The scripts in
`scripts/` work without installing.

## Quickstart (5 minutes)

```bash
# 1) See an N+1 and the guard that catches it
dbro-querycount

# 2) Sweep your code for the catalog rules (Python)
dbro-scan app/ --fail-on warning

# 3) Reproduce every number above. No Docker or make required:
cd examples/demo_fastapi
python reproduce.py --backend sqlite                                   # just Python
python reproduce.py --backend postgres --database-url postgresql://...  # any Postgres you have
make reproduce                                                          # or Docker (CONTAINER=podman works too)

# 4) Benchmark any command before/after and log the gain
dbro-bench --cmd "curl -s localhost:8000/your-route" --n 30 --warmup 5 --label baseline --out /tmp/base.json
#   ...apply ONE change...
dbro-bench --cmd "curl -s localhost:8000/your-route" --n 30 --warmup 5 --label candidate --out /tmp/cand.json
dbro-bench --compare /tmp/base.json /tmp/cand.json --name "eager load" --log optimization_log.md
```

All CLIs take `--lang pt-BR`.

## How it works

```
1. Identify & prove   count queries / EXPLAIN. Don't guess.
2. Baseline           benchmark the current code, save the numbers
3. Optimize           apply ONE change (isolate the variable)
4. Re-benchmark       same conditions, candidate code
5. Compare & record   % faster + Nx speedup -> optimization log
6. Verify             identical output + tests pass + query guard in CI
```

The skill (`SKILL.md`) makes Claude follow this loop. If it can't measure, it says so instead of
claiming a speedup.

## Lock it in CI

An N+1 fix is only done when it can't come back. Assert the query count of a code path, so a
future change that reintroduces the loop fails the build (from
[`examples/test_query_guard.py`](examples/test_query_guard.py)):

```python
from db_route_optimizer.querycount import count_queries

with count_queries(engine) as qc:
    load_dashboard(session)
qc.assert_max(5)   # fails with "expected <= 5 queries, got 51" and the repeated SQL
```

The demo itself is pinned the same way: [`tests/test_demo_dashboard.py`](tests/test_demo_dashboard.py)
checks the 1 + authors + 2N shape for N=10 and N=100, and the constant 3 after the fix.

## Tools

| Tool | What it does |
|---|---|
| `dbro-querycount` | SQLAlchemy query counter: totals by statement type, repeated SQL (the N+1 fingerprint), budgets that raise in tests. |
| `dbro-bench` | Latency benchmark (median, p95, n, warmup) and `--compare` that writes % and Nx to a markdown log. Stdlib only. |
| `dbro-scan` | Static sweep of Python code for 13 catalog rules (N+1 calls in loops, SQL injection, blocking in async, no timeout, float money, naive datetimes, swallowed exceptions, risky migrations…). JSON output, `--fail-on` for CI, inline `# dbro: ignore[ID]`. |
| `dbro-explain` | Dialect-aware EXPLAIN. Read-only with a timeout, password redaction, `--json`, and `--suggest-index --verify` on a **local** copy only. |

## When not to use it, and limits

- **Not an APM.** It does not watch production. Use it on a route you already suspect, or to prove a fix.
- **No `EXPLAIN ANALYZE` against production.** ANALYZE runs the query. The tool refuses non-SELECT
  statements and is meant for a local or sanitized copy.
- **Small data hides real problems and fakes wins.** 5,000 rows on SQLite showed no index gain. Measure
  with data close to production size.
- **One machine, two runs.** The demo numbers show direction, not a universal speedup. Your app,
  data and hardware decide.
- **Eager loading has a cost.** `joinedload` on a collection multiplies rows. `selectinload` sends a
  big `IN (...)`. Loading what the screen doesn't use wastes memory. Fix the loop you measured, not
  every relationship.
- **`dbro-scan` is a first pass, not proof.** It's heuristic and Python-only. It can't see lazy
  loads or data-dependent problems. Every finding still goes through count/explain/bench.
- **Tooling is Python-first.** The bundled CLIs target Python with SQLAlchemy, on PostgreSQL and
  SQLite. The method, and the references for Django, Prisma, TypeORM/Sequelize/Knex and ActiveRecord,
  apply to any stack. Counting there uses that stack's own hooks.

## Compared to

| | Detects N+1 | Proves the fix with before/after | Writes a reproducible log | Guard in tests |
|---|:-:|:-:|:-:|:-:|
| APM (Datadog, New Relic, Sentry) | in production | partly (graphs) | no | no |
| [Bullet](https://github.com/flyerhzm/bullet) (Rails) | yes | no | no | yes (`Bullet.raise`) |
| [nplusone](https://github.com/jmcdc/nplusone) (Python) | yes | no | no | yes |
| Linters / AI review | suggests | no | no | no |
| **db-route-optimizer** | yes (by counting) | **yes** | **yes** | yes |

They complement each other. Detectors *suggest*; this project *proves and records*.

## Docs

- [`references/ai-backend-mistakes.md`](references/ai-backend-mistakes.md): the 100 mistakes, each with detect/fix/prove
- [`references/query-counting.md`](references/query-counting.md): counting queries per stack, plus CI guards
- [`references/db-optimization.md`](references/db-optimization.md): DB antipatterns and fixes (N+1, indexes, batching, pagination)
- [`references/route-optimization.md`](references/route-optimization.md): endpoint-level wins (blocking calls, concurrent I/O, payload size, caching)
- [`examples/demo_fastapi/`](examples/demo_fastapi/): the reproducible demo
- [`CHANGELOG.md`](CHANGELOG.md)

## Status

v0.1 beta: no tagged release, not on PyPI yet. The Python tooling and the demo are measured end to
end. Next: a tagged release, PyPI, and counting helpers outside SQLAlchemy. Issues and PRs are welcome.

## Contributing, security, license

[CONTRIBUTING.md](CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) ·
[SECURITY.md](SECURITY.md) · MIT, see [LICENSE](LICENSE).
