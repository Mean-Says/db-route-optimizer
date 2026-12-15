# Hunting N+1 in a codebase you did not write

The method that found N+1 in public projects where the static scan found nothing: seed the
data at two sizes, count every read endpoint, trace the repeated statement to a line, fix
one cause, and prove the response did not change. Static reading misses most of these,
because the query fires from a property, a serializer or a template, not from a visible loop.

## Table of contents
- [1. Get their test harness running](#1-get-their-test-harness-running)
- [2. Seed two sizes and count every endpoint](#2-seed-two-sizes-and-count-every-endpoint)
- [3. Trace the repeated statement to a line](#3-trace-the-repeated-statement-to-a-line)
- [4. The four causes and their fixes](#4-the-four-causes-and-their-fixes)
- [5. Prove nothing changed](#5-prove-nothing-changed)
- [6. Before sending it upstream](#6-before-sending-it-upstream)

## 1. Get their test harness running
Use the project's own runner and settings (`tox -e ...`, `manage.py test --settings=...`,
`pytest` with their conftest). Their fixtures already know how to build a valid user, login
and object graph; reuse them instead of inventing data. Write the probe as a throwaway test
file next to theirs and never commit it to their repo.

## 2. Seed two sizes and count every endpoint
- Seed N related items with **distinct** parents (distinct users, owners, tags). If every
  row points to the same author, an identity map hides the N+1 (SQLAlchemy's 221 vs 301).
- Enumerate read routes from the router instead of guessing: the OpenAPI document
  (`app.openapi()["paths"]`), Django URLconf, Rails routes. Request each list with a page
  size that holds all items, after one warm-up request (caches, permission lookups).
- Count at n=5 and n=50. A count that follows n is N+1 whatever its size; a constant
  count is fine even if it is 15. `assert_no_growth(count_at, sizes=(5, 50))` does this.

## 3. Trace the repeated statement to a line
`count_queries(engine, trace=True)` (also Django) records the innermost frame of your code
for each statement; `qc.repeated()` prints `100x SELECT ... [kind] <- app/views.py:67 in fn`.
Without the helper: attach a `before_cursor_execute` listener that groups statements by
normalized SQL and stores `traceback.extract_stack()` filtered to the project's files.

## 4. The four causes and their fixes
| Shape of the repeated statement | Cause | Fix |
|---|---|---|
| `SELECT t.col FROM t WHERE t.id = ?` (one column) | **Deferred column**: the list uses `load_only`/selected columns and a property reads a column left out | add the column to the list's selected columns (`list_select_columns`, `load_only`, `.only()`) |
| `SELECT ... FROM child WHERE ? = child.parent_id` | **Relationship per row** | `selectinload`/`joinedload`, `select_related`/`prefetch_related`, `include`, `relations`, `includes` |
| `SELECT COUNT(*) FROM child WHERE child.parent_id = ?` | **Count per row** (a `num_x` property) | annotate the count on the list query (`Count(..., distinct=True)`, `_count`), keep the property as fallback |
| same lookup with the same value every row (`WHERE user.username = ?`) | **Per-row recomputation** of something constant for the request | compute once per request (`flask.g`, a local variable, a request-scoped cache) |

Fix one cause per change and count again: each fix must move the count, or it is not the cause.

## 5. Prove nothing changed
- Same response: dump the JSON/HTML before and after on deterministic data (fixed ids,
  `uuid5` instead of `uuid4`) and diff it. Strip only tokens that change per session
  (CSRF), and say so.
- Their whole suite, before and after, in the same environment. Compare the failure sets,
  not just the totals: failures that exist without your patch are environment, not you.
  Bring up the services their CI uses (Postgres, Redis) instead of skipping tests.
- A regression test in their style that fails without the fix and passes with it
  (Django `CaptureQueriesContext`/`assertNumQueries`, a statement-count helper).

## 6. Before sending it upstream
- Search open PRs and issues for the same fix (`gh search prs --repo owner/repo "<symbol>"`).
  If someone is on it, complement their PR instead of competing with it.
- Read CONTRIBUTING, AGENTS.md/CLAUDE.md and any AI-assisted PR policy. Some projects close
  AI-written PRs without a human summary, a local test run and an adversarial review.
- Run their formatters and type checkers at the pinned versions.
- Write the PR with the before/after counts, the sizes used, how the response was compared
  and which suite ran. Say the investigation used AI tools when the project asks.
- Performance only. Do not file speculative security findings from this method.
