import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from app.core.config import get_settings

settings = get_settings()


def _connect() -> sqlite3.Connection:
    Path(settings.audit_db_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(settings.audit_db_path)
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    con = _connect()
    con.execute(
        """CREATE TABLE IF NOT EXISTS query_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            question TEXT NOT NULL,
            source_used TEXT NOT NULL,
            trace_json TEXT NOT NULL
        )"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS support_tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            priority TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN'
        )"""
    )
    con.commit()
    con.close()


def write_audit(question: str, source_used: str, trace: list[str]) -> None:
    con = _connect()
    con.execute(
        "INSERT INTO query_audit(created_at, question, source_used, trace_json) VALUES (?, ?, ?, ?)",
        (datetime.now(timezone.utc).isoformat(), question, source_used, json.dumps(trace)),
    )
    con.commit()
    con.close()


def create_ticket(title: str, category: str, priority: str, description: str) -> dict:
    ticket_id = f"NIV-{uuid.uuid4().hex[:6].upper()}"
    created_at = datetime.now(timezone.utc).isoformat()
    con = _connect()
    con.execute(
        """INSERT INTO support_tickets(ticket_id, created_at, title, category, priority, description, status)
           VALUES (?, ?, ?, ?, ?, ?, 'OPEN')""",
        (ticket_id, created_at, title, category, priority, description),
    )
    con.commit()
    con.close()
    return {
        "ticket_id": ticket_id,
        "created_at": created_at,
        "title": title,
        "category": category,
        "priority": priority,
        "description": description,
        "status": "OPEN",
    }


def get_recent_audits(limit: int = 20) -> list[dict]:
    con = _connect()
    rows = con.execute(
        "SELECT id, created_at, question, source_used, trace_json FROM query_audit ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    con.close()
    return [
        {
            "id": r["id"],
            "created_at": r["created_at"],
            "question": r["question"],
            "source_used": r["source_used"],
            "trace": json.loads(r["trace_json"]),
        }
        for r in rows
    ]


def get_recent_tickets(limit: int = 20) -> list[dict]:
    con = _connect()
    rows = con.execute(
        """SELECT ticket_id, created_at, title, category, priority, description, status
           FROM support_tickets ORDER BY id DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]