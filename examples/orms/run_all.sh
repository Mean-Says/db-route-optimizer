#!/usr/bin/env bash
# Same screen in five ORMs, same Postgres, same seed. Writes results/<orm>.json (one JSON line per run).
#   PG_URL=postgresql://dbro:dbro@127.0.0.1:5432/dbro ./run_all.sh
# Needs: Python with '.[dev]' + django, Node 18+, Docker (for Ruby; no local Ruby needed).
set -euo pipefail
cd "$(dirname "$0")"
PG_URL="${PG_URL:-postgresql://dbro:dbro@127.0.0.1:5432/dbro}"
PY="${PYTHON:-python3}"
mkdir -p results

"$PY" ../demo_fastapi/seed.py --database-url "${PG_URL/postgresql:/postgresql+psycopg:}" --quiet

echo "sqlalchemy"
"$PY" sqlalchemy_dashboard.py --database-url "${PG_URL/postgresql:/postgresql+psycopg:}" | tee -a results/sqlalchemy.jsonl
echo "django"
"$PY" django/dashboard.py --database-url "$PG_URL" | tee -a results/django.jsonl
echo "prisma"
(cd ../../js && npm install --silent && npm run --silent build)
(cd prisma && npm install --silent && npx prisma generate >/dev/null && DATABASE_URL="$PG_URL" npx tsx dashboard.ts) | tee -a results/prisma.jsonl
echo "typeorm"
(cd typeorm && npm install --silent && DATABASE_URL="$PG_URL" npx tsx dashboard.ts) | tee -a results/typeorm.jsonl
echo "activerecord (docker)"
REPO="$(cd ../.. && pwd)"
docker run --rm -v "$REPO":/repo -w /repo/examples/orms/rails \
  -e DATABASE_URL="${PG_URL/127.0.0.1/host.docker.internal}" -e BUNDLE_PATH=/repo/examples/orms/rails/vendor/bundle \
  ruby:3.4 sh -c "bundle install --quiet && bundle exec ruby dashboard.rb" | tee -a results/activerecord.jsonl
