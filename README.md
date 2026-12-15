<p align="center">
  <img src="docs/assets/hero.png" width="860" alt="221 to 3 database queries for one screen, same JSON. Real output of make reproduce on Postgres 16: dashboard_3x_nplus1 median 71.49 ms before, 10.88 ms after, 6.57x, eq True. Below, dbro-querycount: guard caught it, expected at most 5 queries, got 51, likely N+1: 50x SELECT ... WHERE posts.user_id = ?">
</p>

<h3 align="center">Your AI says the endpoint is faster now. This makes it prove it.</h3>

<p align="center">
A Claude Code skill, a small Python CLI and query counters for six ORMs. They find N+1 queries, slow routes and the
100 backend mistakes AI assistants ship most, fix them one at a time, and write the
before/after number to a log anyone can rerun.
</p>

<p align="center">
  <a href="https://github.com/Mean-Says/db-route-optimizer/actions/workflows/ci.yml"><img src="https://github.com/Mean-Says/db-route-optimizer/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.10%E2%80%933.13-blue" alt="Python 3.10 to 3.13">
  <img src="https://img.shields.io/badge/postgres%2016%20%C2%B7%20sqlite-tested%20in%20CI-336791" alt="Postgres 16 and SQLite tested in CI">
  <img src="https://img.shields.io/badge/scan%20%2B%20bench-stdlib%20only-informational" alt="dbro-scan and dbro-bench use only the standard library">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT"></a>
</p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="#what-a-session-looks-like">What it does</a> ·
  <a href="#the-numbers">Numbers</a> ·
  <a href="#five-orms-one-screen">5 ORMs</a> ·
  <a href="#under-load">Under load</a> ·
  <a href="#tried-on-real-code">Real code</a> ·
  <a href="#the-100-mistakes">100 mistakes</a> ·
  <a href="#lock-it-in-ci">CI guard</a> ·
  <a href="#limits">Limits</a>
</p>

## Install

**Claude Code**, as a plugin:

```
/plugin marketplace add Mean-Says/db-route-optimizer
/plugin install db-route-optimizer@db-route-optimizer
```

Then ask: *"is `GET /dashboard` doing N+1? prove it and fix it"*.

<details>
<summary><b>Other ways:</b> plain skill folder, other agents, the CLI only</summary>

```bash
# As a plain skill folder (Claude Code reads ~/.claude/skills)
git clone https://github.com/Mean-Says/db-route-optimizer.git ~/.claude/skills/db-route-optimizer

# Any agent that reads SKILL.md (Codex, Cursor, Gemini CLI...): clone it where that agent loads skills.

# The CLI only, from a checkout (not on PyPI yet)
pipx install '.[sqlalchemy]'     # or: uv tool install '.[sqlalchemy]'
pipx install '.[postgres]'       # adds psycopg
```

`dbro-scan` and `dbro-bench` use only the standard library. The scripts in `scripts/` run without installing.
</details>

## Why

An assistant writes the endpoint, the tests pass, and the screen takes two seconds. You ask it to
optimize. It changes three things and says it *should* be faster now.

"Should" is the problem. Nobody counted the queries before, so nobody knows which of the three
changes mattered, or whether one made it worse. This skill takes that word away from the agent.
It can't say "faster" without a number it measured, and it measures the same way every time:

```
1. Count      run the path through a query counter, read the plan. No guessing.
2. Baseline   benchmark the current code, save the JSON
3. Change     ONE thing, so the delta has a cause
4. Measure    same n, same warmup, same data
5. Record     % and Nx into optimization_log.md
6. Verify     identical output, tests green, a query-count guard so it can't come back
```

If it can't measure (no database, no data), it says so instead of claiming a speedup.

## What a session looks like

> **You:** the users page is slow, is it N+1?

The agent counts before it touches anything. `dbro-querycount` on the demo's users → posts loop (real output):

```text
N+1:     51 queries  {'SELECT': 51}
batched: 2 queries  {'SELECT': 2}
guard caught it -> expected <= 5 queries, got 51. likely N+1: ['50x SELECT posts.id, posts.user_id FROM posts WHERE posts.user_id = ?']
```

It makes one change (`selectinload`), runs the same benchmark again and appends a row to the log
(real row from [`optimization_log.md`](examples/demo_fastapi/optimization_log.md)):

```text
| Backend  | Scenario            | Metric    | Before (ms) | After (ms) | Improvement | Speedup | Equality | Queries |
| postgres | nplus1_selectinload | median_ms | 16.20       | 5.18       | 68.02%      | 3.13x   | True     | 51→2    |
```

Then it adds a test that fails if the count goes back above 5. `Equality: True` means the response
hash before and after is the same. Without that, it doesn't call the fix done.

## The numbers

A FastAPI + SQLAlchemy 2.x demo with four classic problems. One change per scenario, the response
checked by hash, two full runs per database. Every number is in
[`optimization_log.md`](examples/demo_fastapi/optimization_log.md).

| Scenario | The one change | Queries | Postgres 16 | SQLite |
|---|---|---:|---|---|
| One screen, **three N+1** (author, comments, tags) | lazy → `joinedload` + `selectinload` ×2 | **221 → 3** | **6.6–9.3×** | 2.7–4.1× |
| Classic N+1 (users → posts) | lazy → `selectinload` | **51 → 2** | 2.5–3.1× | 2.1–2.3× |
| Row-by-row insert (200 rows) | one transaction, bulk | n/a | 9.3–12.4× | 12.4–12.8× |
| Missing index on filter + order | index on `(category, name)` | n/a | 1.3–1.4× | **0.9–1.4×, noise** |

The last row stays in on purpose. With 5,000 rows on SQLite the index did nothing, and one run was
slower. An index is not a free win, and a tool that only shows wins is hiding something.

<details>
<summary>Milliseconds, environment, and why 221 and not 301</summary>

| Scenario | Postgres 16, median (run 1 · run 2) | SQLite, median (run 1 · run 2) |
|---|---|---|
| dashboard | 77.9 → 8.3 ms · 71.5 → 10.9 ms | 21.2 → 5.2 ms · 25.2 → 9.3 ms |
| nplus1 | 16.2 → 5.2 ms · 21.8 → 8.8 ms | 7.4 → 3.3 ms · 7.7 → 3.8 ms |
| batch insert | 196.9 → 21.2 ms · 152.9 → 12.4 ms | 131.6 → 10.3 ms · 99.1 → 8.0 ms |
| index | 4.7 → 3.6 ms · 4.5 → 3.1 ms | 2.9 → 3.1 ms · 4.0 → 3.0 ms |

macOS 26 on Apple Silicon, Python 3.14, Postgres 16 in Docker, `n=30`, `warmup=5`, `--seed 42`,
commit `9cbd042`. The full environment is in `runs/<backend>/latest.json`.

**Counts are deterministic, milliseconds are not.** Trust the counts and the direction.

**Why 221.** The dashboard lists 100 posts: 1 query for the list, 100 for comments, 100 for tags.
Authors cost only 20, because 100 posts share 20 authors and the ORM's identity map returns an author
it already loaded. Collections get no such help.
</details>

Reproduce every number. No Docker required:

```bash
cd examples/demo_fastapi
python reproduce.py --backend sqlite                                   # just Python
python reproduce.py --backend postgres --database-url postgresql://... # any Postgres you have
make reproduce                                                         # or a container (CONTAINER=podman works)
```

## Five ORMs, one screen

The same dashboard in SQLAlchemy, Django, Prisma, TypeORM and ActiveRecord, on the same Postgres
and seed. Every run, before and after, in every ORM, returned the same JSON (sha256 `6bea1be7…`).

| ORM | Queries before → after | The one change |
|---|---:|---|
| SQLAlchemy 2.0 | **221 → 3** | `joinedload` + `selectinload` ×2 |
| Django 6.1 | **301 → 3** | `select_related` + `prefetch_related` |
| Prisma 7.10 | **401 → 4** | `include` + `_count` in the same `findMany` |
| TypeORM 1.1 | **301 → 2** | `relations` on the `find` |
| ActiveRecord 8.1 | **301 → 5** | `includes(:author, :comments, :tags)` |

Same bug, different counts. SQLAlchemy reuses authors it already loaded (identity map), the others
ask once per post. Prisma has no lazy loading, so its N+1 is a hand-written query per row. Firing
that loop with `Promise.all` gets 302 queries in ~14 ms instead of ~60: faster, still N+1, and now
it holds more pool connections at once. Timings, the reasons for each count and how to run it:
[`examples/orms/`](examples/orms/). CI reruns the counts and the JSON check on every push.

Every ORM has a counter with the same API and the same failure message:

```python
from db_route_optimizer.django_querycount import count_queries   # SQLAlchemy: db_route_optimizer.querycount
```
```ts
import { trackPrisma, trackTypeorm, trackKnex } from "dbro-querycount";  // js/
```
```ruby
qc = DbroQuerycount.count { get "/dashboard" }; qc.assert_max(5)  # ruby/dbro_querycount.rb
```

## Under load

One request at a time hides the worst part. [`concurrency.py`](examples/demo_fastapi/concurrency.py)
runs the dashboard from N threads against a pool of 10 connections, 200 requests per cell.

| Concurrent requests | N+1 (221 queries) | Eager (3 queries) |
|---|---|---|
| 1 | 20 req/s · p95 54–57 ms | 97–112 req/s · p95 16–18 ms |
| 8 | 30 req/s · p95 298–310 ms | 257–271 req/s · p95 40–47 ms |
| 32 | 29 req/s · **p95 6.7 s**, of which 6.3 s waiting for a connection | 258–269 req/s · p95 0.67–0.70 s |

Same table with a slow network in between (toxiproxy, **3.5–3.9 ms per query, measured**, roughly a
database in another zone):

| Concurrent requests | N+1 | Eager |
|---|---|---|
| 1 | 1.1 req/s · p50 0.94–0.95 s | 25–29 req/s · p50 35–41 ms |
| 8 | 15 req/s · p95 0.54–0.55 s | 236–259 req/s · p95 43–47 ms |
| 32 | 17–22 req/s · **p95 8.6–11.0 s** | 230–260 req/s · p95 0.75–0.83 s |

What it shows: the N+1 version tops out near 30 req/s no matter how many threads you add, because
each request holds a connection for 221 round trips and the rest queue for the pool. On the slow
network one request takes almost a second. The eager version pays 3 round trips instead of 221, so at
8 or 32 concurrent requests its throughput barely moves. Two runs
on one machine, numbers in `runs/concurrency/`. Python threads share the GIL, so the ceiling is
partly CPU; a multi-process server moves it, the gap stays.

## Tried on real code

A demo proves the method. It doesn't prove the scanner is worth running on your code. So `dbro-scan`
ran on eleven public Python backends, app code only (tests, test utilities, migrations and hidden
folders excluded):

| Project | Commit | Files | Findings | By rule |
|---|---|---:|---:|---|
| [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template) | `a79cf1c` | 22 | 0 | none |
| [healthchecks](https://github.com/healthchecks/healthchecks) | `adabf91` | 229 | 3 | Q01 3 |
| [mealie](https://github.com/mealie-recipes/mealie) | `fc0d676` | 420 | 52 | Q01 21 · A01 16 · S01 6 · C05 4 · E01 4 · Q03 1 |
| [netbox](https://github.com/netbox-community/netbox) | `1c24419` | 777 | 72 | Q01 64 · E01 3 · S01 2 · S03 1 · C05 1 · Q03 1 |
| [pretix](https://github.com/pretix/pretix) | `2853f8c` | 545 | 125 | Q01 85 · E01 22 · C05 11 · D02 3 · S01 3 · Q08 1 |
| [paperless-ngx](https://github.com/paperless-ngx/paperless-ngx) | `14fd01c` | 174 | 32 | Q01 21 · D02 5 · E01 3 · S01 2 · C05 1 |
| [saleor](https://github.com/saleor/saleor) | `7131a97` | 1,144 | 33 | Q01 30 · S01 1 · E01 1 · S03 1 |
| [wagtail](https://github.com/wagtail/wagtail) | `87cb0ba` | 672 | 21 | Q01 19 · D02 2 |
| [zulip](https://github.com/zulip/zulip) | `b78dd34` | 812 | 48 | Q01 37 · C05 5 · D02 4 · E01 2 |
| [sentry](https://github.com/getsentry/sentry) | `23459eb` | 5,088 | 263 | Q01 154 · E01 48 · D02 39 · C05 15 · Q03 4 · S01 3 |
| [superset](https://github.com/apache/superset) | `55860f1` | 1,408 | 704 | A01 504 · Q01 89 · D02 76 · E01 12 · Q08 9 · S01 8 · … |

What reading the findings taught:

- **C05 (HTTP call without timeout): every hit was real.** A `requests.get(url)` with no timeout holds a
  worker for as long as the other side wants.
- **Q01 (query in a loop) is a review list, not a verdict.** In a random sample of 30 hits from the six
  big repos, 10 were N+1 worth fixing, 15 were a query per item on purpose (chunked batches, admin
  commands, a loop over three model types) and 5 were wrong. The wrong ones are fixed: a `.get()` on a
  dict named `query`, and a `.filter()` inside `Exists(...)`, which builds SQL and runs nothing.
- **S03 (hardcoded secret) was the noisiest rule on big codebases.** On the six new repos it flagged 95
  lines: event names like `PASSWORD_RESET = "password_reset"`, error messages, template paths, setting
  names. Now it flags 2: a dev seed password (`DUMMY_STAFF_PASSWORD = "password"`) and one miss
  (`CONSUMERS_PRIVATE_KEY = "consumers"`).
- **A line the author already reviewed stays quiet.** `# noqa: S105`, `S608` and `S113` (the same checks
  in ruff/bandit) silence S03, S01/Q03 and C05. superset uses them a lot.
- **A01 is informational.** superset still uses `session.query()`; 504 of its 704 findings are that.
- **The first pass on the first five repos** flagged matplotlib's `ax.text()` as SQL, batch `while`
  loops as N+1 and `CENSOR_TOKEN = '****'` as a secret. Every false positive above became a test.

This is not a formal precision study. These are counts plus a read of the findings, so rerun them on your own code.

## The 100 mistakes

[`references/ai-backend-mistakes.md`](references/ai-backend-mistakes.md) lists 100 backend and database
mistakes that AI assistants ship again and again, in 10 groups of 10. Each row says how to **detect** it
in any stack, how to **fix** it, and how to **prove** the fix.

| Group | Examples |
|---|---|
| Q · Queries and ORM | N+1, eager loading everything, deep OFFSET, row-by-row writes |
| X · Indexes and schema | missing or unused indexes, function on an indexed column, money as float |
| T · Transactions | read-modify-write races, retrying writes that aren't idempotent |
| M · Migrations | NOT NULL without default, index without CONCURRENTLY, destructive renames |
| C · Connections and async | blocking calls in `async def`, no timeouts, pool exhaustion |
| R · Routes and API | sequential I/O, cache without invalidation, chatty endpoints |
| S · Security | SQL injection, IDOR, hardcoded secrets, mass assignment |
| D · Data correctness | naive datetimes, NULL semantics, unstable pagination |
| E · Errors | swallowed exceptions, health checks that always say OK |
| A · AI habits | deprecated APIs, hallucinated packages, tests that assert the mock, "faster" without a number |

No public study ranks these by frequency, and the catalog doesn't make one up. It cites the studies
that measured a category:
- about 40% of Copilot programs vulnerable (Pearce et al., 2022);
- 5.2–21.7% hallucinated packages (Spracklen et al., 2025);
- roughly 8× more excessive I/O in AI-authored PRs (CodeRabbit, a vendor study).

`dbro-scan` checks 13 of them statically in Python. On the demo it finds the one deliberate row-by-row commit:

```text
$ dbro-scan examples/demo_fastapi
examples/demo_fastapi/app/main.py:130:9  Q08  warning  commit inside a loop (row-by-row writes); one transaction, bulk insert
    db.commit()
```

It does **not** see the lazy N+1 in the same app. That one only exists at runtime, and counting catches it.
Use both.

## Lock it in CI

An N+1 fix is done when it can't come back. Assert the query count of a code path, and a future change
that reintroduces the loop fails the build:

```python
from db_route_optimizer.querycount import count_queries

with count_queries(engine) as qc:
    load_dashboard(session)
qc.assert_max(5)   # fails with "expected <= 5 queries, got 51" and the repeated SQL
```

```bash
dbro-scan app/ --fail-on error    # exit 1 on SQL injection, secrets, risky migrations
```

The demo is pinned the same way in [`tests/test_demo_dashboard.py`](tests/test_demo_dashboard.py).
[`references/query-counting.md`](references/query-counting.md) covers counting in Django, Rails, Prisma,
TypeORM, Knex and MongoDB.

## Tools

| Tool | What it does |
|---|---|
| `dbro-querycount` | SQLAlchemy query counter: totals by statement type, the repeated SQL (the N+1 fingerprint), budgets that raise in tests. `trace=True` names the line of your code behind each repeat and whether it is a deferred column or a relationship per row; `assert_no_growth` fails when the count follows the data size. |
| `django_querycount` | The same counter for Django (`connection.execute_wrapper`). |
| [`js/`](js/) | npm `dbro-querycount`: the same counter for Prisma, TypeORM and Knex, TypeScript types included. |
| [`ruby/`](ruby/) | `DbroQuerycount.count { }` for ActiveRecord / Rails. |
| `dbro-bench` | Median, p95, n and warmup for a URL or a command. `--compare` writes % and Nx to the log. Stdlib only. |
| `dbro-scan` | Static sweep for 13 catalog rules. JSON output, `--fail-on`, `--select/--ignore`, inline `# dbro: ignore[ID]`. Stdlib only. |
| `dbro-explain` | Dialect-aware EXPLAIN, read-only with a timeout and password redaction. `--suggest-index --verify` on a local copy only. |

All CLIs take `--lang pt-BR`.

## Limits

- **Not an APM.** It does not watch production. Use it on a route you suspect, or to prove a fix.
- **No `EXPLAIN ANALYZE` on production.** ANALYZE runs the query, so the tool refuses anything that isn't a SELECT.
- **Small data lies.** 5,000 rows showed no index gain. Measure with data close to production size.
- **One machine, two runs.** The demo shows the direction, not the speedup you will get. The load test
  uses Python threads on one process and a simulated slow network, not a production cluster.
- **Eager loading has a cost.** `joinedload` on a collection multiplies rows, and `selectinload` sends a big
  `IN (...)`. Fix the loop you measured, not every relationship.
- **`dbro-scan` is heuristic and Python-only.** It points at lines. Every finding still goes through count, explain and bench.
- **Counters for six ORMs, scanner for Python only.** SQLAlchemy, Django, Prisma, TypeORM, Knex and
  ActiveRecord have counters. Sequelize and MongoDB go through the hooks in the references.
- **A screen, not your app.** Five ORMs were measured on one demo screen. The counts there are exact;
  your app's counts depend on your data, as the 221 vs 301 difference shows.

## What it installs and touches

Markdown the agent reads, four Python CLIs, and counter libraries you add to your own tests
(`js/`, `ruby/`, the Django module). No telemetry, no background process.
`dbro-explain` and `reproduce.py` connect only to the database URL you give them, and `dbro-bench` only
to the URL or command you pass. Indexes and schema changes go through your migration tool, never
straight to a live database. See [SECURITY.md](SECURITY.md).

## Compared to

| | Finds N+1 | Proves the fix before/after | Reproducible log | Guard in tests |
|---|:-:|:-:|:-:|:-:|
| APM (Datadog, New Relic, Sentry) | in production | partly (graphs) | no | no |
| [Bullet](https://github.com/flyerhzm/bullet) (Rails) | yes | no | no | yes |
| [nplusone](https://github.com/jmcarp/nplusone) (Python) | yes | no | no | yes |
| Linters, AI review | suggests | no | no | no |
| **db-route-optimizer** | yes, by counting | **yes** | **yes** | yes |

Detectors suggest; this proves and records. Use them together.

## More

- [`references/`](references/): the method, per stack
- [`examples/demo_fastapi/`](examples/demo_fastapi/): the demo
- [`CHANGELOG.md`](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), [SECURITY.md](SECURITY.md)
- License: MIT

Status: v0.1 beta, not on PyPI yet. Built by [Rafael Moreno](https://rafaelmoreno.info).
Issues and PRs are welcome, especially counting helpers for stacks other than SQLAlchemy.
