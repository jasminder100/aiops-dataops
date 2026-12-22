#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

for f in backend/.env airflow/.env; do
  [ -f "$f" ] || { echo "Missing $f - copy ${f}.example and fill in the values."; exit 1; }
done
for k in OPENAI_API_KEY ADMIN_API_KEY EVENT_SHARED_SECRET; do
  grep -q "^$k=." backend/.env || echo "Warning: $k is empty in backend/.env"
done

echo "Starting Airflow..."
(cd airflow && docker compose up -d)
echo "Starting Postgres and the AIOps backend..."
(cd backend && docker compose up -d --build)

echo
echo "Airflow:    http://localhost:8080"
echo "Dashboard:  http://localhost:8010/dashboard"
echo "API docs:   http://localhost:8010/docs"
echo "Airflow can take a minute or two to finish starting."
