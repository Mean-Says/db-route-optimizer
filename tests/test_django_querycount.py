"""The Django counter against a real in-memory SQLite database."""
import pytest

django = pytest.importorskip("django")

from django.conf import settings  # noqa: E402

if not settings.configured:
    settings.configure(
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
        INSTALLED_APPS=[],
        DEFAULT_AUTO_FIELD="django.db.models.AutoField",
    )
    django.setup()

from db_route_optimizer.django_querycount import (  # noqa: E402
    DuplicateQueriesError,
    QueryBudgetExceeded,
    count_queries,
)
from django.db import connection, models  # noqa: E402


class Author(models.Model):
    name = models.CharField(max_length=20)

    class Meta:
        app_label = "dbro_test"


class Book(models.Model):
    author = models.ForeignKey(Author, on_delete=models.CASCADE)

    class Meta:
        app_label = "dbro_test"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as editor:
        editor.create_model(Author)
        editor.create_model(Book)
    authors = Author.objects.bulk_create(Author(name=f"a{i}") for i in range(10))
    Book.objects.bulk_create(Book(author=a) for a in authors)


def test_counts_n_plus_one_and_the_fix():
    with count_queries() as lazy:
        [b.author.name for b in Book.objects.all()]
    with count_queries() as fixed:
        [b.author.name for b in Book.objects.select_related("author")]
    assert lazy.total == 11
    assert fixed.total == 1


def test_assert_max_names_the_repeated_statement():
    with count_queries() as qc:
        [b.author.name for b in Book.objects.all()]
    with pytest.raises(QueryBudgetExceeded, match=r"got 11\. likely N\+1: \['10x SELECT"):
        qc.assert_max(2)


def test_budget_and_duplicates_raise_on_exit():
    with pytest.raises(QueryBudgetExceeded):
        with count_queries(max_queries=2):
            [b.author.name for b in Book.objects.all()]
    with pytest.raises(DuplicateQueriesError):
        with count_queries(raise_on_duplicate=True):
            Author.objects.get(pk=1)
            Author.objects.get(pk=1)


def test_stops_counting_after_the_block():
    with count_queries() as qc:
        Author.objects.count()
    Author.objects.count()
    assert qc.total == 1
