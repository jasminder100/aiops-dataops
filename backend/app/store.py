import os

import psycopg
from psycopg.types.json import Jsonb

DB_URL = os.getenv("DATABASE_URL", "postgresql://aiops:aiops@localhost:5433/aiops")


def init():
    with psycopg.connect(DB_URL) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS incidents (
                   id SERIAL PRIMARY KEY,
                   data JSONB NOT NULL,
                   updated_at TIMESTAMPTZ DEFAULT now()
               )"""
        )


def create(incident: dict) -> int:
    with psycopg.connect(DB_URL) as conn:
        new_id = conn.execute(
            "INSERT INTO incidents (data) VALUES (%s) RETURNING id", (Jsonb(incident),)
        ).fetchone()[0]
        incident["id"] = new_id
        conn.execute("UPDATE incidents SET data = %s WHERE id = %s", (Jsonb(incident), new_id))
    return new_id


def save(incident: dict):
    with psycopg.connect(DB_URL) as conn:
        conn.execute(
            "UPDATE incidents SET data = %s, updated_at = now() WHERE id = %s",
            (Jsonb(incident), incident["id"]),
        )


def get(incident_id: int):
    with psycopg.connect(DB_URL) as conn:
        row = conn.execute("SELECT data FROM incidents WHERE id = %s", (incident_id,)).fetchone()
    return row[0] if row else None


def list_all() -> list:
    with psycopg.connect(DB_URL) as conn:
        rows = conn.execute("SELECT data FROM incidents ORDER BY id").fetchall()
    return [r[0] for r in rows]
