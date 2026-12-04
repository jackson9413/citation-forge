"""SQLite run log for citation-forge."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime

DB_PATH = os.environ.get(
    "CITATION_FORGE_DB",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "runs.db"),
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    style TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    profile TEXT NOT NULL,
    score REAL NOT NULL,
    verdict TEXT NOT NULL,
    reference_count INTEGER NOT NULL,
    finding_count INTEGER NOT NULL,
    brief TEXT NOT NULL,
    rating INTEGER,
    notes TEXT
);
"""


def connect():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    return conn


def list_runs(limit=50):
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT id, created_at, style, doc_type, profile, score, verdict,"
            " reference_count, finding_count, rating, notes"
            " FROM runs ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def save_run(payload):
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO runs (created_at, style, doc_type, profile, score, verdict,"
            " reference_count, finding_count, brief, rating, notes)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                datetime.now().isoformat(timespec="seconds"),
                payload.get("style", "apa7"),
                payload.get("doc_type", "research_paper"),
                payload.get("profile", "general"),
                float(payload.get("score", 0)),
                payload.get("verdict", "unknown"),
                int(payload.get("reference_count", 0)),
                int(payload.get("finding_count", 0)),
                payload.get("brief", ""),
                payload.get("rating"),
                payload.get("notes", ""),
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def rate_run(run_id, rating=None, notes=None):
    conn = connect()
    try:
        if rating is None and notes is None:
            return None
        if rating is not None:
            rating = max(1, min(5, int(rating)))
            conn.execute("UPDATE runs SET rating = ? WHERE id = ?", (rating, int(run_id)))
        if notes is not None:
            conn.execute("UPDATE runs SET notes = ? WHERE id = ?", (notes, int(run_id)))
        conn.commit()
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (int(run_id),)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete_run(run_id):
    conn = connect()
    try:
        conn.execute("DELETE FROM runs WHERE id = ?", (int(run_id),))
        conn.commit()
    finally:
        conn.close()
