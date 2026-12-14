# 100 backend and database mistakes AI assistants ship

A catalog of the mistakes that show up again and again when an AI assistant writes backend and
database code. Humans make them too; assistants make them **confidently and at volume**, because
code that is semantically right but blind to the database passes review and tests with small N.

How to use it:
- **Before review:** run `dbro-scan` (Python) to flag lines for the rules marked `scan`.
- **When something is slow or wrong:** find the row, run the **Detect** step, apply the **Fix**,
  then do the **Prove** step and log it (`dbro-bench --compare ... --log`).
- **Other stacks:** the Detect column names the stack-native tool where `dbro-*` is Python-only
  (Django `assertNumQueries`, Rails `Bullet`, Prisma query events, `EXPLAIN` in any database).

**About "most frequent".** No public study ranks these 100 by frequency, and this file does not
invent one. The list comes from the evidence below plus the failure patterns in this repo's
references. Where a study measured a category, it's cited.

## Evidence

- Pearce et al., *Asleep at the Keyboard? Assessing the Security of GitHub Copilot's Code
  Contributions*, IEEE S&P 2022 ([arXiv:2108.09293](https://arxiv.org/abs/2108.09293)): of 1,689
  generated programs, "approximately 40% to be vulnerable". Supports **S**.
- Perry et al., *Do Users Write More Insecure Code with AI Assistants?*, ACM CCS 2023
  ([arXiv:2211.03622](https://arxiv.org/abs/2211.03622)): participants with an assistant wrote
  significantly less secure code and were more likely to believe it was secure. Supports **S** and **A10**.
- Spracklen et al., *We Have a Package for You!*, USENIX Security 2025
  ([arXiv:2406.10279](https://arxiv.org/abs/2406.10279)): hallucinated packages in at least 5.2% of
  commercial-model samples and 21.7% for open-source models. Supports **A02**.
- CodeRabbit, *State of AI vs Human Code Generation* (Dec 2025,
  [blog](https://www.coderabbit.ai/blog/state-of-ai-vs-human-code-generation-report)): AI-authored
  PRs had ~1.7x more issues, and "Excessive I/O operations were ~8× more common". A vendor study
  with authorship inferred from signals. Supports **Q**, **R**, **E**.

Legend: `scan` = `dbro-scan` flags it (rule ID = row ID). `count` = `dbro-querycount`.
`explain` = `dbro-explain`. `bench` = `dbro-bench`.

---

## Q · Queries and ORM

Why AI: it writes the loop that reads naturally (`for user in users: user.posts`) and the ORM
hides the round trips. Tests use 5 rows, so nothing looks slow.

| ID | Mistake | Detect | Fix | Prove |
|---|---|---|---|---|
| Q01 | N+1: a query per item inside a loop, explicit or via lazy relationship | `scan` (explicit calls), `count` (lazy loads); Django `assertNumQueries`, Rails Bullet | Eager load (`selectinload`/`joinedload`, `prefetch_related`, `includes`) or one `IN` query | Queries per request before/after with `count`, then `bench` median/p95 |
| Q02 | Eager loading everything "just in case" | `count` shows few queries but huge rows; `explain` row estimates | Load only what the screen uses; split heavy collections | Response size + `bench`; rows returned |
| Q03 | `SELECT *` / loading whole rows for one field | `scan`; read the SELECT in the query log | Select needed columns (`load_only`, `values()`, `select(User.id)`) | Bytes transferred + `bench` |
| Q04 | Count + fetch in two trips, or `len(query.all())` to count | Query log shows the same filter twice | `COUNT(*)` alone, or window `COUNT(*) OVER()` with the page | `count` before/after |
| Q05 | Unbounded reads: no `LIMIT`/pagination on a growing table | Read endpoints; row count of the response | Paginate (keyset preferred), cap page size | p95 with production-size data |
| Q06 | Deep `OFFSET` pagination | `explain` shows rows scanned growing with page number | Keyset/seek pagination on an indexed column | `bench` page 1 vs page 1,000 |
| Q07 | `joinedload` on a collection multiplying rows (cartesian blow-up) | `explain` rows vs result rows; duplicate parents | `selectinload` for collections, `joinedload` for many-to-one | Rows returned + `bench` |
| Q08 | Row-by-row writes, commit per row | `scan`; query log with N INSERT + N COMMIT | One transaction, bulk insert (`add_all`, `executemany`, `COPY`, `bulk_create`) | `bench`; the demo shows ~9-13x |
| Q09 | ORM in a hot loop for pure arithmetic or aggregation the DB can do | Profiler: time in ORM hydration | `GROUP BY`/`SUM` in SQL, or core/raw select | `bench` |
| Q10 | Huge `IN (...)` lists built in the app | Query log size; Postgres plan with long lists | Temp table / `= ANY(array)` / join on a subquery | `bench` + `explain` |

## X · Indexes and schema

Why AI: it writes the model and the query separately and rarely adds the index that query
needs. Or it adds indexes everywhere without measuring.

| ID | Mistake | Detect | Fix | Prove |
|---|---|---|---|---|
| X01 | Missing index on the filter/order columns of a hot query | `explain`: Seq Scan, sort; `pg_stat_statements` top time | Index matching `WHERE` + `ORDER BY` order, via a migration | `explain` before/after + `bench` on production-size data |
| X02 | Foreign key without an index (Postgres doesn't add one) | Catalog query for FKs without index | Index the FK column | Join/delete timing; `explain` |
| X03 | Index nobody uses (write cost, no read gain) | `pg_stat_user_indexes.idx_scan = 0` over time | Drop it (in a migration) | Insert/update `bench` |
| X04 | Composite index in the wrong column order | `explain` doesn't use it or still sorts | Equality columns first, then range/order | `explain` + `bench` |
| X05 | Function or cast on an indexed column (`lower(email) =`, `date(created_at) =`) | `explain` ignores the index | Expression index, or rewrite as a range | `explain` |
| X06 | `LIKE '%term%'` on a B-tree for search | `explain` Seq Scan | Trigram/full-text index, or a search engine | `bench` |
| X07 | Wrong column types (dates as text, money as float, ids as strings) | Schema review | Native types (`timestamptz`, `numeric`, integer/uuid) | Correctness tests + query plans |
| X08 | No `UNIQUE` constraint where the code assumes uniqueness | Duplicate rows in data; concurrency test | Unique constraint/index + handle the conflict | Concurrency test inserting twice |
| X09 | Nullable everywhere, no `CHECK`/`NOT NULL` | Schema review; NULLs in "required" fields | Constraints in the schema, not only in code | Insert invalid row, expect failure |
| X10 | Index decision based on a tiny dataset | Table size in the test DB | Measure with production-size data before keeping or dropping | Demo: SQLite 5k rows showed noise |

## T · Transactions and concurrency

Why AI: generated code handles the happy path for one user. Concurrency bugs don't show up
in a single-request test.

| ID | Mistake | Detect | Fix | Prove |
|---|---|---|---|---|
| T01 | Multi-step write without a transaction | Read the code path; kill mid-way in a test | Wrap in one transaction | Failure-injection test leaves no partial state |
| T02 | Read-modify-write race (`balance = balance - x` in app code) | Concurrent test with two workers | Atomic `UPDATE ... SET x = x - :v`, `SELECT ... FOR UPDATE`, or optimistic version column | Parallel test, invariant holds |
| T03 | Long transaction holding locks while doing HTTP/IO | `pg_stat_activity` idle in transaction; lock waits | Do IO outside the transaction; keep it short | Lock wait time before/after |
| T04 | Wrong isolation assumption (expects serializable, gets read committed) | Concurrency test reproduces anomaly | Explicit isolation level or locking | Repeated concurrent test |
| T05 | Deadlocks from inconsistent lock order | DB logs deadlock errors | Lock rows in a consistent order; smaller transactions | Stress test with zero deadlocks |
| T06 | Retrying a non-idempotent write after a timeout (double charge) | Retry logic around writes | Idempotency key + unique constraint; check before resend | Test: same request twice, one effect |
| T07 | Check-then-insert (`if not exists: insert`) without a constraint | Concurrent test creates duplicates | Unique constraint + `ON CONFLICT` / upsert | Parallel insert test |
| T08 | Nested/implicit transactions misunderstood (ORM autocommit, savepoints) | Logs show unexpected commits | Explicit transaction boundaries per unit of work | Test rollback behavior |
| T09 | Background job and request both updating the same rows without coordination | Lost updates in production data | Row locks, versioning, or single writer | Concurrent job + request test |
| T10 | Counters/sequences computed in app (`max(id)+1`) | Code search | DB sequences/identity, or atomic increment | Parallel test |

## M · Migrations

Why AI: it edits the model and writes the migration the tutorial shows, unaware the table
already has 50 million rows and live traffic.

| ID | Mistake | Detect | Fix | Prove |
|---|---|---|---|---|
| M01 | Destructive migration (drop/rename column) while old code still runs | Migration review vs deploy order | Expand/contract: add, backfill, switch, drop later | Deploy rehearsal on a copy |
| M02 | Add `NOT NULL` column without a default on a table with rows | `scan` (Alembic) | Add nullable or with `server_default`, backfill, then set `NOT NULL` | Run on a copy with data |
| M03 | Create index without `CONCURRENTLY` on a big Postgres table | `scan` (Alembic) | `CREATE INDEX CONCURRENTLY` (outside a transaction) | Lock monitoring during migration on a copy |
| M04 | Data backfill inside the schema migration, in one huge transaction | Migration review | Separate, batched backfill job | Duration + lock time on a copy |
| M05 | Editing a migration that already ran somewhere | `git log` on migration files | New migration instead | CI applies migrations from scratch and from prod snapshot |
| M06 | Model changed with no migration (drift) | `alembic check` / `makemigrations --check` | Generate and review the migration | CI drift check passes |
| M07 | Irreversible or wrong `downgrade` | Run downgrade in CI | Real downgrade or explicitly mark irreversible | CI upgrade→downgrade→upgrade |
| M08 | Ad-hoc DDL in production (outside migrations) | Schema diff prod vs migrations | Everything through the migration tool | Schema diff is empty |
| M09 | Changing enum/types that rewrite the table | Migration review; table size | Lookup table or a staged type change | Timing on a copy |
| M10 | Migration that assumes empty/clean data (fails on real rows) | Run against a production snapshot | Handle existing data explicitly | CI against an anonymized snapshot |

## C · Connections, resources and async

Why AI: it mixes sync libraries into async code and forgets timeouts, because the example
it learned from ran on one machine with no load.

| ID | Mistake | Detect | Fix | Prove |
|---|---|---|---|---|
| C01 | New engine/connection per request (no pool) | Connection count in DB; code search for `create_engine` in handlers | One engine/pool per process | Connections + `bench` |
| C02 | Session/connection leaks (not closed on error) | Pool exhaustion under load; `pg_stat_activity` | Context managers / dependency with `finally` | Load test, stable connection count |
| C03 | Blocking call inside `async def` (sync DB driver, `requests`, `time.sleep`) | `scan` | Async driver/client, `await`, or run in a thread pool | Concurrent `bench`: p95 under parallel requests |
| C04 | No statement timeout on the DB | DB settings | `statement_timeout` / query timeout per connection | A slow query gets cancelled in a test |
| C05 | HTTP/API call without timeout | `scan` | Explicit connect/read timeouts | Fault-injection test with a hanging server |
| C06 | Pool too small/large for the worker count (or serverless opening hundreds) | DB `max_connections` hits; pool wait time | Size pool = workers x concurrency; use a pooler (PgBouncer) | Load test without "too many connections" |
| C07 | Loading a whole file/table into memory | Memory profile | Stream/iterate in chunks | Peak memory before/after |
| C08 | Doing CPU-heavy work in the request thread | Profiler; p95 under load | Background job/queue | p95 under load |
| C09 | Cursors/result sets not consumed or closed | Driver warnings; open cursors | Fetch fully or close explicitly | Resource count in test |
| C10 | Global mutable state shared across requests/workers | Code review; flaky behavior under concurrency | Per-request state; external store | Concurrent test |

## R · Routes and API performance

Why AI: it implements each step sequentially and returns everything it has. Nothing in a
unit test punishes that.

| ID | Mistake | Detect | Fix | Prove |
|---|---|---|---|---|
| R01 | Sequential I/O that could be concurrent | Trace timeline: calls one after another | `asyncio.gather`/parallel calls with limits | `bench` median/p95 |
| R02 | No caching for read-heavy, rarely changing data | Same query/response repeated in logs | Cache with explicit TTL and invalidation | `bench` + hit ratio |
| R03 | Cache with no invalidation (stale data bugs) | Update then read returns old data | Invalidate on write or version keys | Test: write then read |
| R04 | Over-fetching payloads (fields the client never uses) | Response size; client usage | Trim fields, paginate, compress | Response bytes + `bench` |
| R05 | Expensive serialization (ORM objects to JSON field by field) | Profiler: time in serializer | Select only needed columns; faster serializer | `bench` |
| R06 | Chatty endpoints forcing the client into N+1 HTTP calls | Client network log | Aggregate endpoint or batch API | Requests per screen + total latency |
| R07 | Work the client didn't ask for (eager side effects, unused joins) | Read the handler; profiler | Remove or defer | `bench` |
| R08 | Middleware/dependency doing DB/IO on every request | Profiler on a trivial route | Scope it to routes that need it; cache | `bench` on a trivial route |
| R09 | No rate limiting on expensive endpoints | Load test; abuse logs | Rate limit per user/IP; queue heavy work | Load test stays healthy |
| R10 | Synchronous email/webhook/report inside the request | p95 spikes; trace | Queue it (background job) | p95 before/after |

## S · Security

Why AI: studies above found a large share of generated code vulnerable, and people using
assistants trusting it more. The usual suspects:

| ID | Mistake | Detect | Fix | Prove |
|---|---|---|---|---|
| S01 | SQL injection via string formatting | `scan`; Bandit B608; Semgrep | Bound parameters only | Test with `' OR 1=1 --` input |
| S02 | Missing authorization check (IDOR: `/orders/{id}` returns anyone's order) | Test with another user's id | Scope every query by owner/tenant | Test: user B gets 403/404 on A's resource |
| S03 | Hardcoded secrets/credentials | `scan`; gitleaks/trufflehog | Environment/secret manager; rotate leaked ones | Secret scanner clean in CI |
| S04 | Mass assignment (binding request body straight to the model) | Code review; send extra fields | Explicit input schema (allow-list) | Test: extra field `is_admin` ignored |
| S05 | No input validation / trusting client types | Fuzz/invalid inputs | Validate at the edge (Pydantic, serializers) | Invalid input -> 4xx, not 500 |
| S06 | Stack traces/SQL errors leaked to the client | Trigger an error in staging | Generic error to client, details to logs | Error response has no internals |
| S07 | PII/secrets in logs | Log search | Redact; structured logging with allow-list | Log scan clean |
| S08 | `CORS *` with credentials, permissive defaults | Config review | Explicit origins | Preflight test |
| S09 | Unsafe deserialization / `eval` / pickle of untrusted data | Bandit (B301, B307); search for `eval`, `pickle.loads`, `yaml.load` | Safe formats (JSON) + schema | Test with malicious payload |
| S10 | Same DB user with superuser rights for the app | DB role review | Least-privilege role per service | Attempt DDL as app user fails |

## D · Data correctness

Why AI: it produces plausible code for the common case. Edge cases in time, money and NULLs
are where it fails quietly.

| ID | Mistake | Detect | Fix | Prove |
|---|---|---|---|---|
| D01 | Float for money | `scan` | `numeric`/`Decimal` or integer cents | Test: 0.1 + 0.2 sums exactly |
| D02 | Naive datetimes / mixed timezones | `scan` | Timezone-aware everywhere; store UTC (`timestamptz`) | Test across DST/timezones |
| D03 | Off-by-one date ranges (`<= end_date` with timestamps) | Boundary tests | Half-open ranges `[start, next_day)` | Boundary test |
| D04 | `NULL` semantics (`= NULL`, `NOT IN` with NULLs) | Query review; tests with NULL rows | `IS NULL`, `NOT EXISTS` | Test with NULL data |
| D05 | No `ORDER BY` but code relies on order | Flaky tests; result order changes | Explicit, deterministic `ORDER BY` (tie-breaker on id) | Repeated runs, same order |
| D06 | Pagination without a stable sort (duplicates/missing rows across pages) | Page through while inserting | Keyset on (sort column, id) | Paging test with concurrent inserts |
| D07 | Case/collation/accents assumptions in comparisons | Test with `É`, `é`, `E` | Collation-aware compare or normalized column | Test with real names |
| D08 | Duplicate processing of the same event/message | Replay test | Idempotency key + dedupe table | Replay test, one effect |
| D09 | Silent truncation/overflow (varchar limits, int32 ids) | Schema vs real values | Right sizes/types; validate input length | Insert max values test |
| D10 | Rounding at the wrong step (rounding each line, not the total) | Reconcile totals | Round once, at the defined step | Reconciliation test |

## E · Errors and resilience

Why AI: it makes the error disappear, not the problem. `except: pass` and blind retries keep
the demo green.

| ID | Mistake | Detect | Fix | Prove |
|---|---|---|---|---|
| E01 | Swallowed exceptions (`except: pass`) | `scan` | Log with context, handle, or re-raise | Test the failure path surfaces |
| E02 | Retry without backoff/jitter (thundering herd) | Code review; load during outage | Exponential backoff + jitter + cap | Fault-injection test |
| E03 | Retry of non-idempotent operations | Retry wrappers around writes | Idempotency keys (see T06) | Duplicate-request test |
| E04 | Catch-all returning 200 with an error body | API tests on failure | Proper status codes | Contract test |
| E05 | Partial failure leaves inconsistent state (no rollback/compensation) | Failure injection mid-flow | Transaction or saga with compensation | Test leaves no partial state |
| E06 | No dead-letter/visibility for failed jobs | Jobs vanish silently | DLQ + alert | Failed job appears in DLQ |
| E07 | Logs without context (no request id, no entity id) | Try to debug one incident from logs | Structured logs with correlation id | Trace one request end to end |
| E08 | Health check that always says OK (doesn't touch DB/deps) | Kill the DB, check health | Readiness checks real dependencies | Health fails when DB is down |
| E09 | Silent fallbacks that hide outages (return empty list on error) | Code review | Fail loudly or mark degraded | Test: dependency down -> visible error |
| E10 | No alert on job that stopped running (silent failure) | Last-run timestamps | Heartbeat + alert on staleness | Stop the job, alert fires |

## A · AI-specific habits

Why AI: these come from how assistants generate code, not from the domain.

| ID | Mistake | Detect | Fix | Prove |
|---|---|---|---|---|
| A01 | Deprecated/legacy APIs (SQLAlchemy 1.x `session.query`, old framework idioms) | `scan` (SQLAlchemy); deprecation warnings as errors in tests | Current API per the installed version | Tests pass with warnings-as-errors |
| A02 | Hallucinated package, function or config flag | Install fails, or worse: a typosquatted package installs | Verify every new dependency on the registry; pin and lock | Lockfile diff reviewed; import test |
| A03 | Tests that assert the mock, not the behavior | Read the test: would it fail if the code were wrong? | Test against a real DB (SQLite/Postgres) for data code | Mutation: break the code, test fails |
| A04 | Tests edited to pass instead of fixing the code | `git diff` on tests in the same change | Review test changes separately | Old test fails on the old bug |
| A05 | Ignoring project conventions (naming, layers, error handling) | Review against the project's rules | Give the assistant the conventions; review checklist | Lint/arch tests |
| A06 | Duplicating existing helpers instead of reusing them | Search for similar functions | Reuse/extract | Less code; same tests |
| A07 | Over-engineered abstractions for a single use | Review: one implementation behind an interface | Inline until a second case exists | Less code, same behavior |
| A08 | Hidden behavior changes in a "refactor" | Diff of outputs before/after | Behavior-preserving refactors with snapshot tests | Response hash equal (as in the demo) |
| A09 | Plausible but wrong SQL (joins that duplicate, wrong grouping) | Compare counts/totals against a known answer | Test queries against fixtures with known results | Fixture test |
| A10 | Claiming "faster/safer/fixed" without measuring | Look for numbers in the PR | Measure -> change -> measure -> record (this skill) | A log entry with before/after |

---

**Contributing a row:** add the mistake, how to detect it in at least one stack, the fix, and how
to prove the fix. If you add a `dbro-scan` rule, use the row ID as the rule ID and add positive
and negative tests in `tests/test_scan.py`.
