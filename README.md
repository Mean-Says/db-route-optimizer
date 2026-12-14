<p align="center">
  <img src="docs/assets/hero.png" width="860" alt="221 to 3 database queries for one screen, same JSON. Real output of make reproduce on Postgres 16: dashboard_3x_nplus1 median 71.49 ms before, 10.88 ms after, 6.57x, eq True. Below, dbro-querycount: guard caught it, expected at most 5 queries, got 51, likely N+1: 50x SELECT ... WHERE posts.user_id = ?">
</p>

<h3 align="center">Your AI says the endpoint is faster now. This makes it prove it.</h3>

<p align="center">
A Claude Code skill and a small Python CLI. They find N+1 queries, slow routes and the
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

## Tried on real code

A demo proves the method. It doesn't prove the scanner is worth running on your code. So `dbro-scan`
ran on five public Python backends, app code only, tests and migrations excluded:

| Project | Commit | Files | Findings | By rule |
|---|---|---:|---:|---|
| [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template) | `a79cf1c` | 21 | 0 | none |
| [healthchecks](https://github.com/healthchecks/healthchecks) | `adabf91` | 229 | 3 | Q01 ×3 |
| [mealie](https://github.com/mealie-recipes/mealie) | `fc0d676` | 420 | 53 | Q01 21 · A01 16 · S01 6 · C05 4 · E01 4 · … |
| [netbox](https://github.com/netbox-community/netbox) | `1c24419` | 778 | 71 | Q01 64 · E01 3 · S01 2 · … |
| [pretix](https://github.com/pretix/pretix) | `2853f8c` | 544 | 128 | Q01 87 · E01 22 · C05 11 · S01 3 · … |

What reading the findings taught:

- **C05 (HTTP call without timeout): every hit was real.** A `requests.get(url)` with no timeout holds a
  worker for as long as the other side wants.
- **S01 (SQL built with formatting): real pattern, low risk here.** In the lines read, the interpolated
  values were table names and settings, not request input. A bound parameter is still the fix.
- **Q01 (query in a loop) is a review list, not a verdict.** Many hits are admin commands or loops over
  a handful of models. The ones that matter loop over a request's rows, and counting queries tells them apart.
- **The first pass was noisier, and that changed the rules.** It flagged matplotlib's `ax.text()` as SQL,
  batch `while` loops as N+1, and constants like `CENSOR_TOKEN = '****'` as secrets. Fixing those took the
  total from 282 to 255 findings. S03 went from 10 to 2, and both are real hardcoded literals. Each
  fix has a test.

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
| `dbro-querycount` | SQLAlchemy query counter: totals by statement type, the repeated SQL (the N+1 fingerprint), budgets that raise in tests. |
| `dbro-bench` | Median, p95, n and warmup for a URL or a command. `--compare` writes % and Nx to the log. Stdlib only. |
| `dbro-scan` | Static sweep for 13 catalog rules. JSON output, `--fail-on`, `--select/--ignore`, inline `# dbro: ignore[ID]`. Stdlib only. |
| `dbro-explain` | Dialect-aware EXPLAIN, read-only with a timeout and password redaction. `--suggest-index --verify` on a local copy only. |

All CLIs take `--lang pt-BR`.

## Limits

- **Not an APM.** It does not watch production. Use it on a route you suspect, or to prove a fix.
- **No `EXPLAIN ANALYZE` on production.** ANALYZE runs the query, so the tool refuses anything that isn't a SELECT.
- **Small data lies.** 5,000 rows showed no index gain. Measure with data close to production size.
- **One machine, two runs.** The demo shows the direction, not the speedup you will get.
- **Eager loading has a cost.** `joinedload` on a collection multiplies rows, and `selectinload` sends a big
  `IN (...)`. Fix the loop you measured, not every relationship.
- **`dbro-scan` is heuristic and Python-only.** It points at lines. Every finding still goes through count, explain and bench.
- **The bundled tooling is Python-first.** The method and the references cover Django, Prisma,
  TypeORM/Sequelize/Knex, ActiveRecord and MongoDB, through each stack's own hooks.

## What it installs and touches

Markdown the agent reads, and four Python CLIs. No telemetry, no background process.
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
