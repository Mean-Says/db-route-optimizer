# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `references/ai-backend-mistakes.md`: 100 backend/database mistakes AI assistants ship, in 10
  groups, each with Detect / Fix / Prove, plus cited evidence (Pearce et al. 2022, Perry et al.
  2023, Spracklen et al. 2025, CodeRabbit 2025). No invented frequency ranking.
- `dbro-scan` (`db_route_optimizer/scan.py`, `scripts/scan.py`): stdlib-only static sweep of
  Python code for 13 catalog rules (Q01, Q03, Q08, S01, S03, C03, C05, D01, D02, E01, M02, M03,
  A01), text/JSON output, `--fail-on`, `--select/--ignore`, inline `# dbro: ignore[ID]`.
- SKILL.md: "Use whatever the environment has" (no Docker, no make, no Python tooling) and a
  Step 0 sweep for the catalog.
- Demo runs without Docker or make: `python reproduce.py --database-url ...` for any Postgres,
  `make reproduce-postgres-url`, and `CONTAINER=podman`.
- Demo scenario `dashboard_3x_nplus1`: one screen with three lazy relationships (author,
  comments, tags), 221 -> 3 queries with `joinedload` + `selectinload` x2. Seed adds comments
  and tags; `tests/test_demo_dashboard.py` pins the query shape for N=10 and N=100.
- First Postgres 16 measurements of the demo (two runs per backend) in `optimization_log.md`.
- README: results table up top, real CLI output, "Lock it in CI", limits and "when not to use",
  comparison with APMs/Bullet/nplusone, badges.
- Installable package `db-route-optimizer` (`pyproject.toml`) with extras
  `[sqlalchemy]`, `[postgres]`, `[dev]`.
- CLI entry points: `dbro-bench`, `dbro-querycount`, `dbro-explain`.
- English output by default; `--lang pt-BR` on all CLIs (`i18n.py`).
- `querycount`: duplicate (SQL+params) reporting; raise/fail mode for budgets and duplicates;
  friendly non-zero exit when SQLAlchemy is missing.
- `explain_query`: dialect from URL; `--plain` default on non-local hosts; refuse ANALYZE on
  non-SELECT; password redaction; `--json`; read-only + `statement_timeout` (Postgres) /
  `PRAGMA query_only` (SQLite); `--suggest-index` with `--verify` on local/demo only.
- pytest suite + ruff + GitHub Actions (Python 3.10–3.13 + Postgres 16 job).
- `examples/demo_fastapi/`: FastAPI + SQLAlchemy 2.x demo with N+1, missing-index, and batch-insert
  scenarios; `make reproduce` / `make reproduce-sqlite`.
- CONTRIBUTING, CODE_OF_CONDUCT (Contributor Covenant 2.1), SECURITY.

### Removed
- Internal material: `docs/radar/`, `docs/article/`, `examples/radar_private/`, `scripts/radar/`,
  `.env.radar.example`.

### Changed
- Removed non-reproducible `92.3% | 13.07x` claim from README; numbers must come from
  `make reproduce` logs.

### Fixed
- Mixed PT/EN CLI strings unified behind i18n.

## [0.1.0] — TBD

Release notes will be finalized when Rafael merges `feat/phase0-python-mvp` and tags `v0.1.0`.
