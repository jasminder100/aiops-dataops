#!/usr/bin/env bash
cd "$(dirname "$0")"
(cd backend && docker compose down)
(cd airflow && docker compose down)
echo "Stopped. Your incident data is kept in the Postgres volume."
