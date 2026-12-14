# Reproducible before/after demo. Numbers go under runs/ and optimization_log.md — never invent them.
#
# Nothing here requires Docker or make. Equivalent without make:
#   python reproduce.py --backend sqlite
#   python reproduce.py --backend postgres --database-url postgresql://user:pass@host:5432/db
#
# Postgres can come from anywhere: a local install (Homebrew, apt, Postgres.app), a server you
# already have, a managed database, or a container (Docker or Podman). Point PG_URL at it.

PYTHON ?= python3
N ?= 30
WARMUP ?= 5
PG_URL ?= postgresql://dbro:dbro@127.0.0.1:5432/dbro
SQLITE_URL ?= sqlite:///$(CURDIR)/demo.db
# Container runtime for `make up`: docker (default) or podman. Not needed if PG_URL points elsewhere.
CONTAINER ?= docker

.PHONY: help install up down reproduce-sqlite reproduce-postgres reproduce-postgres-url reproduce clean

help:
	@echo "reproduce-sqlite         SQLite only, no server, no container"
	@echo "reproduce-postgres-url   Postgres you already run: make reproduce-postgres-url PG_URL=postgresql://..."
	@echo "reproduce-postgres       Starts Postgres 16 with $(CONTAINER) compose, then runs"
	@echo "reproduce                reproduce-postgres + reproduce-sqlite"
	@echo "Env: N=$(N) WARMUP=$(WARMUP) CONTAINER=$(CONTAINER)"

install:
	$(PYTHON) -m pip install -e '$(CURDIR)/../..[dev]'

up:
	$(CONTAINER) compose up -d
	@echo "Waiting for Postgres..."
	@for i in 1 2 3 4 5 6 7 8 9 10; do \
	  $(CONTAINER) compose exec -T postgres pg_isready -U dbro -d dbro && break; \
	  sleep 2; \
	done

down:
	$(CONTAINER) compose down

reproduce-sqlite: install
	$(PYTHON) reproduce.py --backend sqlite --n $(N) --warmup $(WARMUP) --database-url $(SQLITE_URL)

# Any reachable Postgres: no container involved.
reproduce-postgres-url: install
	$(PYTHON) reproduce.py --backend postgres --n $(N) --warmup $(WARMUP) --database-url $(PG_URL)

reproduce-postgres: up reproduce-postgres-url

reproduce: reproduce-postgres reproduce-sqlite
	@echo "Done. See optimization_log.md and runs/"

clean:
	rm -f demo.db
	rm -rf runs/*/run-*.json
