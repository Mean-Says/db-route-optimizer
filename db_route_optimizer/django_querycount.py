"""Query counting for Django, with the same API as the SQLAlchemy counter.

    from db_route_optimizer.django_querycount import count_queries

    with count_queries() as qc:            # default connection; or count_queries("replica")
        client.get("/dashboard/")
    qc.assert_max(5)                       # fails with the repeated-statement fingerprint

Mechanism: `connection.execute_wrapper`, the hook Django itself documents for this. It sees
every statement the connection sends, works with DEBUG=False, and does not need
CaptureQueriesContext (which forces debug cursors and only works per connection).
"""
from __future__ import annotations

import contextlib

from db_route_optimizer.querycount import (
    DuplicateQueriesError,
    QueryBudgetExceeded,
    QueryCounter,
    _origin,
    assert_no_growth,
)

__all__ = [
    "count_queries",
    "assert_no_growth",
    "QueryCounter",
    "QueryBudgetExceeded",
    "DuplicateQueriesError",
]


@contextlib.contextmanager
def count_queries(
    using: str | None = None,
    *,
    max_queries: int | None = None,
    raise_on_duplicate: bool = False,
    trace: bool = False,
):
    """Count the SQL statements a Django connection sends while inside the block.

    `using` is a database alias (default: "default"). Pass a tuple/list to count several.
    `trace=True` records the line of your code behind each statement (see QueryCounter.repeated).
    """
    from django.db import DEFAULT_DB_ALIAS, connections

    aliases = using if isinstance(using, (list, tuple)) else [using or DEFAULT_DB_ALIAS]
    counter = QueryCounter()

    def _wrapper(execute, sql, params, many, context):
        counter._record(sql, params, _origin() if trace else None)
        return execute(sql, params, many, context)

    with contextlib.ExitStack() as stack:
        for alias in aliases:
            stack.enter_context(connections[alias].execute_wrapper(_wrapper))
        yield counter

    if max_queries is not None and counter.total > max_queries:
        counter.assert_max(max_queries)
    if raise_on_duplicate:
        counter.assert_no_duplicates()
