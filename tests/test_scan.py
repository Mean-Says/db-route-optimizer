import textwrap

import pytest
from db_route_optimizer.scan import RULES, main, scan_source


def rules(src: str) -> list[str]:
    return [f.rule for f in scan_source(textwrap.dedent(src))]


@pytest.mark.parametrize(
    "src, expected",
    [
        # Q01: N+1 shapes
        ("for u in users:\n    session.execute(select(Post).where(Post.user_id == u.id))\n", "Q01"),
        ("posts = [db.scalars(q(u)).all() for u in users]\n", "Q01"),
        ("for u in users:\n    Post.objects.filter(user=u)\n", "Q01"),
        ("for u in users:\n    session.query(Post).filter_by(user_id=u.id).all()\n", "Q01"),
        ("for u in users:\n    u['n'] = db.analyses.count_documents({'user_id': u['_id']})\n", "Q01"),
        ("for u in users:\n    db.orders.find_one({'user_id': u['_id']})\n", "Q01"),
        # Q03
        ('cur.execute("SELECT * FROM users")\n', "Q03"),
        # Q08
        ("for r in rows:\n    db.add(r)\n    db.commit()\n", "Q08"),
        # S01
        ('db.execute(text(f"SELECT * FROM users WHERE id = {uid}"))\n', "S01"),
        ('cur.execute("DELETE FROM t WHERE id = %s" % uid)\n', "S01"),
        ('cur.execute("UPDATE t SET a = {}".format(a))\n', "S01"),
        # S03
        ('API_KEY = "sk-live-1234567890abcdef"\n', "S03"),
        ('DB_PASSWORD = "supersecretpassword"\n', "S03"),
        ('SECRET_KEY = "django-insecure-8f2k1m9x"\n', "S03"),
        ('WEBHOOK_SECRET = "b3002c3e321d4b7880360d397db2ccfd"\n', "S03"),
        ('DATABASE_PASSWORD = "postgres://app:hunter22@db/app"\n', "S03"),
        # C03
        ("async def h():\n    time.sleep(1)\n", "C03"),
        ("async def h():\n    requests.get('http://x', timeout=2)\n", "C03"),
        ("async def h(db):\n    db.execute(q)\n", "C03"),
        # C05
        ("requests.get('http://x')\n", "C05"),
        ("httpx.post('http://x', json={})\n", "C05"),
        # D01
        ("price = Column(Float)\n", "D01"),
        ("total_amount: Mapped[float] = mapped_column(Float, nullable=False)\n", "D01"),
        # D02
        ("now = datetime.utcnow()\n", "D02"),
        ("now = datetime.now()\n", "D02"),
        # E01
        ("try:\n    f()\nexcept Exception:\n    pass\n", "E01"),
        ("try:\n    f()\nexcept:\n    pass\n", "E01"),
        # M02 / M03
        ("op.add_column('t', sa.Column('c', sa.Integer(), nullable=False))\n", "M02"),
        ("op.create_index('ix', 't', ['c'])\n", "M03"),
        # A01
        ("users = session.query(User).all()\n", "A01"),
    ],
)
def test_rule_fires(src, expected):
    assert expected in rules(src)


@pytest.mark.parametrize(
    "src",
    [
        # batched, outside a loop
        "posts = db.scalars(select(Post).where(Post.user_id.in_(ids))).all()\n",
        # dict.get in a loop is not a query
        "for k in keys:\n    cfg.get(k)\n",
        # bound parameters
        'db.execute(text("SELECT id FROM users WHERE id = :id"), {"id": uid})\n',
        # timeout present
        "requests.get('http://x', timeout=5)\n",
        # awaited async DB call
        "async def h(db):\n    await db.execute(q)\n",
        # tz-aware
        "now = datetime.now(timezone.utc)\n",
        # handled exception
        "try:\n    f()\nexcept ValueError:\n    pass\n",
        "try:\n    f()\nexcept Exception as e:\n    log.warning('x', exc_info=e)\n",
        # money as Numeric
        "price = Column(Numeric(10, 2))\n",
        # NOT NULL with default, concurrent index
        "op.add_column('t', sa.Column('c', sa.Integer(), nullable=False, server_default='0'))\n",
        "op.create_index('ix', 't', ['c'], postgresql_concurrently=True)\n",
        # placeholder secret
        'PASSWORD = "changeme"\n',
        # commit once, after the loop
        "for r in rows:\n    db.add(r)\ndb.commit()\n",
        # plotting: ax.text() with arithmetic coordinates is not SQL
        "for b in bars:\n    ax.text(b.get_x() + b.get_width() / 2, n, label)\n",
        "ax.text(x, y, f'{pct:.1f}%')\n",
        # keyset/batch loop: one query per batch, not per row
        (
            "while True:\n"
            "    ids = cur.execute('SELECT id FROM t WHERE id > %s ORDER BY id LIMIT %s', (last, n)).fetchall()\n"
            "    if not ids:\n        break\n"
            "    cur.execute('UPDATE t SET done = true WHERE id = ANY(%s)', ([i[0] for i in ids],))\n"
            "    conn.commit()\n"
            "    last = ids[-1][0]\n"
        ),
        # names and settings that only mention "token"/"secret"
        "CENSOR_TOKEN = '********'\n",
        # S03 false positives seen in saleor, sentry, superset, zulip and wagtail
        'PASSWORD_RESET_LINK_SENT = "password_reset_link_sent"\n',
        'API_AUTH_TOKEN_EVENTS = "api.auth-token.events"\n',
        'LAUNCHPAD_RPC_SHARED_SECRET_SETTING = "LAUNCHPAD_RPC_SHARED_SECRET"\n',
        'client_secret_setting = "SUPABASE_FOR_SEER_CLIENT_SECRET"\n',
        'SECRET_MULTILINE = "SecretMultiline"\n',
        'INVALID_TOKEN = "Invalid or expired token."\n',
        'CLIENT_SECRET_JWT = "urn:sentry:params:oauth:grant-type:jwt-bearer"\n',
        'AWS_WORKLOAD_TOKEN_AUDIENCE = "sts.amazonaws.com"\n',
        'SET_STAFF_PASSWORD_DEFAULT_TEMPLATE = "set_password.html"\n',
        'SECRET_KEY = "{{ secret_key }}"\n',
        'USER_UPLOADS_ACCESS_TOKEN_SALT = "user_uploads_"\n',
        'SMTP_PASSWORD = "superset"  # noqa: S105\n',
        'ELECTION_PASSWORD_VOTER_LOGIN = "election@password-voter-login"\n',
        # Q03/S01/C05 the author already reviewed, docstrings and prose that mention SQL
        'def f():\n    """Rewrites SELECT * FROM t into a subquery."""\n',
        'hint = "Add a LIMIT clause (e.g., SELECT * FROM table LIMIT 100)"\n',
        'q = f"SELECT * FROM {t} LIMIT 0"  # noqa: S608\n',
        'cur.execute(f"DESCRIBE {name}")  # noqa: S608\n',
        'r = requests.get(url)  # noqa: S113\n',
        # C03: a lambda returning the coroutine to a caller that awaits it (discord/access)
        'async def f(db):\n    await withdraw(db, lambda p: Reject(p).execute())\n',
        # Q01 false positives seen in sentry, superset, saleor and wagtail
        'for query in queries:\n    if query.get("aggregates"):\n        pass\n',
        'objects = M.objects.in_bulk(ids)\nfor i in ids:\n    obj = objects.get(i)\n',
        'for m in models:\n    qs = qs.exclude(Exists(m.objects.filter(value_id=OuterRef("pk"))))\n',
        "SECRET_HEADER: str = 'X-App-Proxy-Secret'\n",
        "ACCESS_TOKEN_MODEL = 'api.OAuthAccessToken'\n",
        "TOKEN_COOKIE_NAME = 'app.oidc_id_token'\n",
        "secrets_dir = '/run/secrets'\n",
        "token_endpoint_auth_method = 'client_secret_post'\n",
        "MODULE_TOKEN = '{module}'\n",
        # one aggregate instead of a count per row
        "counts = list(db.analyses.aggregate([{'$match': {'user_id': {'$in': ids}}}]))\n",
    ],
)
def test_clean_code_has_no_findings(src):
    assert rules(src) == []


def test_inline_ignore():
    assert rules("requests.get('http://x')  # dbro: ignore[C05]\n") == []


def test_no_duplicate_on_chained_calls():
    found = rules("for u in users:\n    session.query(Post).filter_by(user_id=u.id).all()\n")
    assert found.count("Q01") == 1


def test_every_rule_is_in_the_catalog():
    from pathlib import Path

    catalog = (Path(__file__).resolve().parents[1] / "references" / "ai-backend-mistakes.md").read_text()
    for rid in RULES:
        assert f"| {rid} |" in catalog, rid


def test_cli_exit_codes(tmp_path, capsys):
    bad = tmp_path / "bad.py"
    bad.write_text('db.execute(text(f"SELECT 1 WHERE id = {x}"))\n')
    assert main([str(tmp_path)]) == 1
    assert main([str(tmp_path), "--fail-on", "never"]) == 0
    assert main([str(tmp_path), "--ignore", "S01"]) == 0
    out = capsys.readouterr().out
    assert "S01" in out


def test_walk_skips_hidden_dirs(tmp_path):
    from db_route_optimizer.scan import iter_python_files

    (tmp_path / ".semgrep").mkdir()
    (tmp_path / ".semgrep" / "rule_fixture.py").write_text("requests.get('https://x')\n")
    (tmp_path / "app.py").write_text("x = 1\n")
    assert [p.name for p in iter_python_files([str(tmp_path)])] == ["app.py"]
