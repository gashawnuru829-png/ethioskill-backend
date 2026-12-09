import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    psycopg2 = None
    RealDictCursor = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQLITE_PATH = os.path.join(BASE_DIR, "ethioskill.db")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL and psycopg2 is not None)


def _pg_conn():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)


def _sqlite_conn():
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    if USE_POSTGRES:
        conn = _pg_conn()
        try:
            cur = conn.cursor()
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    phone TEXT UNIQUE NOT NULL,
                    role TEXT DEFAULT 'Freelancer',
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS profiles (
                    id SERIAL PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS videos (
                    id SERIAL PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS hire_requests (
                    id SERIAL PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            cur = conn.cursor()
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    phone TEXT UNIQUE NOT NULL,
                    role TEXT DEFAULT 'Freelancer',
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id)
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS videos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS hire_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            conn.close()


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def create_user(full_name, phone, role, password_hash):
    now = _now_iso()
    if USE_POSTGRES:
        conn = _pg_conn()
        try:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO users (full_name, phone, role, password_hash, created_at)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (full_name, phone, role, password_hash, now),
            )
            row = cur.fetchone()
            conn.commit()
            return row["id"]
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO users (full_name, phone, role, password_hash, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (full_name, phone, role, password_hash, now),
            )
            conn.commit()
            return cur.lastrowid
        finally:
            conn.close()


def get_user_by_phone(phone):
    if USE_POSTGRES:
        conn = _pg_conn()
        try:
            cur = conn.cursor()
            cur.execute("SELECT * FROM users WHERE phone = %s", (phone,))
            row = cur.fetchone()
            return dict(row) if row else None
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            row = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def create_session(user_id):
    token = secrets.token_hex(24)
    now = _now_iso()
    if USE_POSTGRES:
        conn = _pg_conn()
        try:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO sessions (token, user_id, created_at) VALUES (%s, %s, %s)",
                (token, user_id, now),
            )
            conn.commit()
            return token
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            conn.execute(
                "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
                (token, user_id, now),
            )
            conn.commit()
            return token
        finally:
            conn.close()


def get_user_by_token(token):
    if not token:
        return None
    if USE_POSTGRES:
        conn = _pg_conn()
        try:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT u.id, u.full_name, u.phone, u.role
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = %s
                """,
                (token,),
            )
            row = cur.fetchone()
            return dict(row) if row else None
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            row = conn.execute(
                """
                SELECT u.id, u.full_name, u.phone, u.role
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def _read_table(table_name):
    if USE_POSTGRES:
        conn = _pg_conn()
        try:
            cur = conn.cursor()
            cur.execute(f"SELECT id, payload_json, created_at FROM {table_name} ORDER BY id DESC")
            rows = cur.fetchall()
            items = []
            for r in rows:
                try:
                    data = json.loads(r["payload_json"])
                    if isinstance(data, dict):
                        data.setdefault("_db_id", r["id"])
                        data.setdefault("_created_at", r["created_at"])
                    items.append(data)
                except Exception:
                    continue
            return items
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            rows = conn.execute(f"SELECT id, payload_json, created_at FROM {table_name} ORDER BY id DESC").fetchall()
            items = []
            for r in rows:
                try:
                    data = json.loads(r["payload_json"])
                    if isinstance(data, dict):
                        data.setdefault("_db_id", r["id"])
                        data.setdefault("_created_at", r["created_at"])
                    items.append(data)
                except Exception:
                    continue
            return items
        finally:
            conn.close()


def _replace_table(table_name, items):
    now = _now_iso()
    if USE_POSTGRES:
        conn = _pg_conn()
        try:
            cur = conn.cursor()
            cur.execute(f"DELETE FROM {table_name}")
            for item in items:
                cur.execute(
                    f"INSERT INTO {table_name} (payload_json, created_at) VALUES (%s, %s)",
                    (json.dumps(item, ensure_ascii=False), now),
                )
            conn.commit()
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            conn.execute(f"DELETE FROM {table_name}")
            for item in items:
                conn.execute(
                    f"INSERT INTO {table_name} (payload_json, created_at) VALUES (?, ?)",
                    (json.dumps(item, ensure_ascii=False), now),
                )
            conn.commit()
        finally:
            conn.close()


def _append_item(table_name, item):
    now = _now_iso()
    if USE_POSTGRES:
        conn = _pg_conn()
        try:
            cur = conn.cursor()
            cur.execute(
                f"INSERT INTO {table_name} (payload_json, created_at) VALUES (%s, %s)",
                (json.dumps(item, ensure_ascii=False), now),
            )
            conn.commit()
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            conn.execute(
                f"INSERT INTO {table_name} (payload_json, created_at) VALUES (?, ?)",
                (json.dumps(item, ensure_ascii=False), now),
            )
            conn.commit()
        finally:
            conn.close()


def _video_exists(video_url):
    if not video_url:
        return False
    existing = _read_table("videos")
    for item in existing:
        if isinstance(item, dict):
            url = item.get("video") or item.get("videoUrl") or item.get("url")
            if url == video_url:
                return True
    return False


def load_state():
    return {
        "engine": "postgres" if USE_POSTGRES else "sqlite",
        "profiles": _read_table("profiles"),
        "videos": _read_table("videos"),
        "hire_requests": _read_table("hire_requests"),
    }


def save_state(payload):
    if "hire_request" in payload and payload["hire_request"]:
        _append_item("hire_requests", payload["hire_request"])
    elif "hire_requests" in payload and isinstance(payload["hire_requests"], list):
        _replace_table("hire_requests", payload["hire_requests"])

    if "profile" in payload and payload["profile"]:
        _append_item("profiles", payload["profile"])

    if "video" in payload and payload["video"]:
        vid_obj = payload["video"]
        vid_url = vid_obj.get("video") or vid_obj.get("videoUrl") if isinstance(vid_obj, dict) else None
        if not _video_exists(vid_url):
            _append_item("videos", vid_obj)

    if "videos" in payload and isinstance(payload["videos"], list):
        for v in payload["videos"]:
            if isinstance(v, dict):
                vid_url = v.get("video") or v.get("videoUrl") or v.get("url")
                if vid_url and not _video_exists(vid_url):
                    _append_item("videos", v)