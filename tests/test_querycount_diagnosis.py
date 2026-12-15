"""Diagnosis helpers: where a repeated statement comes from and what kind it is."""
import pytest

sa = pytest.importorskip("sqlalchemy")
from db_route_optimizer.querycount import (  # noqa: E402
    QueryBudgetExceeded,
    assert_no_growth,
    count_queries,
)
from sqlalchemy import ForeignKey, String, create_engine, select  # noqa: E402
from sqlalchemy.orm import (  # noqa: E402
    DeclarativeBase,
    Mapped,
    Session,
    deferred,
    load_only,
    mapped_column,
    relationship,
    selectinload,
)


class Base(DeclarativeBase):
    pass


class Author(Base):
    __tablename__ = "authors"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(20))
    bio: Mapped[str] = deferred(mapped_column(String(200)))
    books: Mapped[list["Book"]] = relationship(back_populates="author")

    @property
    def summary(self) -> str:  # reads a column the list query may not load
        return f"{self.name}: {self.bio[:3]}"


class Book(Base):
    __tablename__ = "books"
    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("authors.id"))
    author: Mapped[Author] = relationship(back_populates="books")


@pytest.fixture
def engine():
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    with Session(eng) as s:
        authors = [Author(id=i, name=f"a{i}", bio="bio text") for i in range(1, 61)]
        s.add_all(authors)
        s.add_all(Book(id=i, author_id=i) for i in range(1, 61))
        s.commit()
    return eng


def _summaries(engine, n: int, fixed: bool = False):
    with Session(engine) as s:
        cols = (Author.id, Author.name, Author.bio) if fixed else (Author.id, Author.name)
        q = select(Author).options(load_only(*cols)).order_by(Author.id).limit(n)
        return [a.summary for a in s.scalars(q)]


def test_names_a_deferred_column_and_the_line_that_read_it(engine):
    with count_queries(engine, trace=True) as qc:
        _summaries(engine, 10)
    [hint] = qc.repeated(top=1)
    assert hint.startswith("10x SELECT authors.bio")
    assert "deferred column authors.bio" in hint
    assert "test_querycount_diagnosis.py" in hint and "in summary" in hint


def test_names_a_relationship_loaded_per_row(engine):
    with count_queries(engine) as qc:
        with Session(engine) as s:
            [len(a.books) for a in s.scalars(select(Author).limit(10))]
    with pytest.raises(QueryBudgetExceeded, match=r"10x SELECT .*relationship loaded per row"):
        qc.assert_max(3)


def test_no_origin_without_trace(engine):
    with count_queries(engine) as qc:
        _summaries(engine, 5)
    assert "<-" not in qc.repeated(top=1)[0]


def test_assert_no_growth_fails_on_n_plus_1_and_passes_on_the_fix(engine):
    def lazy(n):
        with count_queries(engine) as qc:
            _summaries(engine, n)
        return qc.total

    def eager(n):
        with count_queries(engine) as qc:
            _summaries(engine, n, fixed=True)
        return qc.total

    with pytest.raises(QueryBudgetExceeded, match="6 at n=5, 51 at n=50"):
        assert_no_growth(lazy)
    assert assert_no_growth(eager) == {5: 1, 50: 1}


def test_assert_no_growth_with_relationships(engine):
    def books(n, fix):
        with count_queries(engine) as qc, Session(engine) as s:
            q = select(Author).limit(n)
            if fix:
                q = q.options(selectinload(Author.books))
            [len(a.books) for a in s.scalars(q)]
        return qc.total

    with pytest.raises(QueryBudgetExceeded):
        assert_no_growth(lambda n: books(n, False))
    assert assert_no_growth(lambda n: books(n, True)) == {5: 2, 50: 2}
