"""The demo's "one screen, three N+1" scenario keeps its shape.

Before: 1 + (distinct authors) + N comments + N tags queries. After: 3, whatever N is.
If someone changes the models or the loaders, this fails instead of the blog post lying.
"""
import importlib
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("fastapi")

DEMO = Path(__file__).resolve().parents[1] / "examples" / "demo_fastapi"


@pytest.fixture
def demo(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'demo.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.syspath_prepend(str(DEMO))
    for mod in [m for m in sys.modules if m == "seed" or m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    seed = importlib.import_module("seed")
    seed.main(["--seed", "42", "--database-url", url, "--quiet"])
    main = importlib.import_module("app.main")
    yield main, url
    main.engine.dispose()
    os.environ.pop("DATABASE_URL", None)


def _count(main, eager: bool, limit: int) -> int:
    from db_route_optimizer.querycount import count_queries
    from sqlalchemy.orm import joinedload, selectinload

    Post = main.Post
    db = main.get_session(main.engine)
    try:
        with count_queries(main.engine) as qc:
            stmt = main._dashboard_query(limit)
            if eager:
                stmt = stmt.options(
                    joinedload(Post.author),
                    selectinload(Post.comments),
                    selectinload(Post.tags),
                )
            main._dashboard_payload(db.scalars(stmt).unique().all())
        return qc.total
    finally:
        db.close()


@pytest.mark.parametrize("limit", [10, 100])
def test_lazy_dashboard_is_n_plus_one_three_times(demo, limit):
    main, _ = demo
    # 5 posts per user, so `limit` posts have limit/5 distinct authors (identity map).
    expected = 1 + limit // 5 + limit + limit
    assert _count(main, eager=False, limit=limit) == expected


@pytest.mark.parametrize("limit", [10, 100])
def test_eager_dashboard_is_constant(demo, limit):
    main, _ = demo
    assert _count(main, eager=True, limit=limit) == 3


def test_both_endpoints_return_the_same_payload(demo):
    from fastapi.testclient import TestClient

    main, _ = demo
    client = TestClient(main.app)
    before = client.get("/dashboard/nplus1?limit=50").json()
    after = client.get("/dashboard/eager?limit=50").json()
    assert before["hash"] == after["hash"]
    assert len(after["posts"]) == 50
