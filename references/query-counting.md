# Deterministic query counting (N+1 detection)

Don't guess N+1 from grep — count the queries a code path emits. `1 + N` over a list = N+1.
This is what makes detection rigorous (the approach behind nplusone, pytest-capquery,
Django's `assertNumQueries`). Then lock it with an assertion so regressions fail CI.

Shipped counters, all with the same `assert_max` message: SQLAlchemy and Django (Python package),
Prisma/TypeORM/Knex (`js/`), ActiveRecord (`ruby/`). The same screen measured in all five ORMs is in
`examples/orms/`. Per-stack below.

## Table of contents
- [Python — SQLAlchemy](#python--sqlalchemy)
- [Python — Django](#python--django)
- [Node — Prisma](#node--prisma)
- [Node — TypeORM / Knex / Sequelize](#node--typeorm--knex--sequelize)
- [Ruby — ActiveRecord](#ruby--activerecord)
- [MongoDB — pymongo / Motor / Mongoose](#mongodb--pymongo--motor--mongoose)
- [Raw drivers / any language](#raw-drivers--any-language)
- [Production (APM)](#production-apm)
- [How to use the count](#how-to-use-the-count)

## Python — SQLAlchemy
Use `scripts/querycount.py`:
```python
from querycount import count_queries
with count_queries(engine) as qc:      # engine, async engine, or session.bind
    await handler(...)
qc.assert_max(5)                        # raises with the duplicated-statement fingerprint
```
Library: `nplusone` (runtime warnings). Mechanism: `before_cursor_execute` event.

### Diagnosis helpers (SQLAlchemy and Django)
```python
with count_queries(engine, trace=True) as qc:   # records the line of your code per statement
    handler()
print(qc.repeated())
# ['100x SELECT tags.id ... [relationship loaded per row: eager load it ...] <- app/main.py:68 in payload']

from db_route_optimizer.querycount import assert_no_growth
assert_no_growth(lambda n: count_for(n), sizes=(5, 50))   # fails when the count follows n
```
`repeated()` also flags a **deferred column** (`SELECT t.col FROM t WHERE t.id = ?`): a property
reads a column the list query left out. The method for a codebase you did not write is in
`hunting-n-plus-1.md`.

## Python — Django
Shipped: `db_route_optimizer/django_querycount.py`, same API as the SQLAlchemy counter.
```python
from db_route_optimizer.django_querycount import count_queries
with count_queries() as qc:             # default alias; count_queries("replica") or a list
    client.get("/dashboard/")
qc.assert_max(5)
```
Mechanism: `connection.execute_wrapper` (works with DEBUG=False). Built in alternatives:
`self.assertNumQueries(5)` in a TestCase, or `CaptureQueriesContext(connection)`.
Library: `nplusone`, `django-debug-toolbar` (dev), `django-zen-queries`.
Typical fix: `select_related` for FK/one-to-one, `prefetch_related` for collections and M2M.
Django has no identity map: a repeated FK costs a query per row, not per distinct object.

## Node — Prisma
Shipped: `js/` (npm package `dbro-querycount`).
```ts
import { trackPrisma } from "dbro-querycount";
const prisma = new PrismaClient({ adapter, log: [{ emit: "event", level: "query" }] });
const tracker = trackPrisma(prisma);
const qc = await tracker.count(() => loadDashboard());
qc.assertMax(5);
```
Prisma has no lazy loading: its N+1 is a `findUnique`/`count`/`findMany` per item in a loop.
Fix with `include` / `select` / `_count` on the list query. `Promise.all` over the loop is faster
(Prisma batches same-tick `findUnique`), but still N queries and N pool connections.

## Node — TypeORM / Knex / Sequelize
- **TypeORM**: `trackTypeorm(dataSource)` wraps `dataSource.logger.logQuery`. N+1 comes from
  lazy relations (`await post.author`) or a `findOne` per item; fix with `relations` on `find`
  or `leftJoinAndSelect`. With `take` + joined collections TypeORM runs 2 queries and the join
  multiplies rows (comments × tags per post).
- **Knex / Objection**: `trackKnex(knex)` listens to `knex.on("query")`.
- **Sequelize**: no shipped helper; `logging: (sql) => tracker.record(sql)` with
  `createTracker()` from the same package.

## Ruby — ActiveRecord
Shipped: `ruby/dbro_querycount.rb` (copy it into `test/support/`).
```ruby
qc = DbroQuerycount.count { get "/dashboard" }
qc.assert_max(5)
# or: DbroQuerycount.count(max: 5) { ... }
```
Leaves out SCHEMA, TRANSACTION and query-cache hits. Fix with `includes` / `preload` /
`eager_load`. Gem: `bullet` (flags N+1 and unused eager loads in dev/test).

## MongoDB — pymongo / Motor / Mongoose
Not relational, same N+1: a `count_documents` / `find_one` per item of a list. pymongo has a
command monitor, so counting is exact:
```python
from pymongo import MongoClient, monitoring

class Count(monitoring.CommandListener):
    n = 0
    def started(self, e):
        if e.command_name in ("find", "aggregate", "count", "getMore"): Count.n += 1
    def succeeded(self, e): pass
    def failed(self, e): pass

client = MongoClient(uri, event_listeners=[Count()])
Count.n = 0; list_users(page=1, limit=100); assert Count.n <= 5
```
Typical fix: one `aggregate([{"$match": {"user_id": {"$in": ids}}}, {"$group": {"_id": "$user_id",
"n": {"$sum": 1}}}])` instead of a count per row, plus an index on the `$match` field (without
it, each per-row count is a collection scan, so the N+1 hurts far more). Mongoose: count
`mongoose.set("debug", fn)` calls. Motor uses the same listeners as pymongo.

## Raw drivers / any language
No ORM? Wrap the execute function (monkeypatch / decorator / proxy) and increment a counter,
or enable the DB's statement log for the request and count lines. The principle is universal:
**intercept the one place queries leave your process, count, assert.**

## Production (APM)
Datadog APM, Sentry Performance, New Relic, and Postgres `pg_stat_statements` surface N+1 from
real traffic (a span with N near-identical child DB spans). Use these when you can't reproduce
the hot path in a test.

## How to use the count
1. **Detect**: run the suspected handler inside the counter. `1 + N` (N = list size) = N+1.
2. **Fix**: batch into one query (`IN (...)`) or eager-load the relation (see db-optimization.md).
3. **Verify**: same handler, count again — should be constant (2–3), not `1 + N`.
4. **Guard**: keep an `assert_max(k)` test so a future change that reintroduces N+1 fails CI.
