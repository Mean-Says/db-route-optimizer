# Same screen, five ORMs

The demo dashboard (100 posts, each with its author, comment count and tags) written in SQLAlchemy,
Django, Prisma, TypeORM and ActiveRecord. Same Postgres, same seed, same JSON. Each ORM is
compared only with itself: before and after one change.

```bash
cd examples/demo_fastapi && make up          # Postgres 16 in a container (or bring your own)
cd ../orms && ./run_all.sh                   # writes results/<orm>.jsonl
python check_results.py results/*.jsonl      # counts and JSON must match the table below
```

## Results

Postgres 16 in Docker, macOS on Apple Silicon, n=30 after 5 warmups, two runs each.
Queries are what the counter saw at `limit=10` and `limit=100`.

| ORM | Before (N+1) | After | Change | Median before → after (run 1) |
|---|---|---|---|---|
| SQLAlchemy 2.0 | 23 / **221** | **3** | `joinedload` + 2× `selectinload` | 50.0 → 4.4 ms |
| Django 6.1 | 31 / **301** | **3** | `select_related` + `prefetch_related` | 72.2 → 5.4 ms |
| Prisma 7.10 | 41 / **401** | **4** | `include` + `_count` in the same `findMany` | 59.8 → 1.2 ms |
| TypeORM 1.1 | 31 / **301** | **2** | `relations` on the `find` | 48.0 → 2.3 ms |
| ActiveRecord 8.1 | 31 / **301** | **5** | `includes(:author, :comments, :tags)` | 111.4 → 7.3 ms\* |

All ten runs returned the same JSON (sha256 `6bea1be7bc5a…`), before and after, in every ORM.
Raw lines are in [`results/`](results/).

\* ActiveRecord runs inside a `ruby:3.4` container, so every query also crosses the Docker VM
network. Compare its before and after, not its milliseconds with the other rows.

## What differs, and why

- **SQLAlchemy 221, the others 301.** The 100 posts have 20 authors. SQLAlchemy's identity map
  returns an author it already loaded without asking the database again. Django, TypeORM and
  ActiveRecord ask once per post. Same bug, different count, depending on how repeated the data is.
- **Prisma 401.** Prisma has no lazy loading, so its N+1 is the loop you write by hand: a
  `findUnique`, a `count` and a `findMany` with `include` per post. That last one is 2 queries.
- **Prisma fires them in parallel? 302.** `Promise.all` over the same loop gets 302 queries and
  ~14 ms instead of ~60 ms, because Prisma batches `findUnique` calls made in the same tick and the
  pool runs the rest side by side. Faster, still N+1: it holds more connections at once.
- **TypeORM 2.** With `take` and joined relations, TypeORM first selects the page of ids, then
  joins everything in one query. That join returns 6 rows per post (3 comments × 2 tags), so on
  big collections the fix itself gets heavy.
- **ActiveRecord 5.** `has_and_belongs_to_many` preloads the join table and the tags separately.

## Counters

| Stack | Counter | Hook |
|---|---|---|
| SQLAlchemy | `db_route_optimizer.querycount.count_queries(engine)` | `before_cursor_execute` |
| Django | `db_route_optimizer.django_querycount.count_queries()` | `connection.execute_wrapper` |
| Prisma | `trackPrisma(prisma)` from [`js/`](../../js) | `$on("query")` |
| TypeORM | `trackTypeorm(dataSource)` from [`js/`](../../js) | `logger.logQuery` |
| Knex / Objection | `trackKnex(knex)` from [`js/`](../../js) | `knex.on("query")` |
| ActiveRecord | `DbroQuerycount.count { }` from [`ruby/`](../../ruby) | `sql.active_record` |

All of them fail with the same message, so the test tells you where to look:

```text
expected <= 5 queries, got 301. likely N+1: ['100x SELECT ...', '100x SELECT ...']
```

Requirements: Django 5.2+ for this example's composite key (the counter itself works on 4.2),
Node 18+, Prisma 7 with a driver adapter, TypeORM 1.x, Rails/ActiveRecord 7+.
