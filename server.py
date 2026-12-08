import json
import os
import secrets
import sqlite3
from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash
import requests

from database import (
    create_session,
    create_user,
    get_user_by_phone,
    get_user_by_token,
    init_db,
    load_state,
    save_state,
)

app = Flask(__name__)
CORS(app)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "ethioskill.db")
AUTH_DB = os.path.join(BASE_DIR, "ethioskill_users.db")
TOKENS = {}

# የራስህን Gemini API key በ environment variable GEMINI_API_KEY አስቀምጥ
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()


def init_users_db():
    conn = sqlite3.connect(AUTH_DB)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                phone TEXT UNIQUE NOT NULL,
                role TEXT DEFAULT 'Freelancer',
                password_hash TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def init_app_db():
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                payload_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                payload_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS hire_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                payload_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def _read_table(conn, table_name):
    rows = conn.execute(f"SELECT payload_json FROM {table_name} ORDER BY id ASC").fetchall()
    items = []
    for (raw_json,) in rows:
        try:
            items.append(json.loads(raw_json))
        except Exception:
            continue
    return items


def _replace_table(conn, table_name, items):
    conn.execute(f"DELETE FROM {table_name}")
    for item in items:
        conn.execute(
            f"INSERT INTO {table_name} (payload_json) VALUES (?)",
            (json.dumps(item, ensure_ascii=False),),
        )


def _append_item(conn, table_name, item):
    conn.execute(
        f"INSERT INTO {table_name} (payload_json) VALUES (?)",
        (json.dumps(item, ensure_ascii=False),),
    )


def load_state_from_db():
    conn = sqlite3.connect(DB_PATH)
    try:
        return {
            "profiles": _read_table(conn, "profiles"),
            "videos": _read_table(conn, "videos"),
            "hire_requests": _read_table(conn, "hire_requests"),
        }
    finally:
        conn.close()


def save_state_to_db(payload):
    conn = sqlite3.connect(DB_PATH)
    try:
        if "hire_request" in payload and payload["hire_request"]:
            _append_item(conn, "hire_requests", payload["hire_request"])

        if "hire_requests" in payload and isinstance(payload["hire_requests"], list):
            _replace_table(conn, "hire_requests", payload["hire_requests"])

        if "profile" in payload and payload["profile"]:
            _append_item(conn, "profiles", payload["profile"])

        if "profiles" in payload and isinstance(payload["profiles"], list):
            _replace_table(conn, "profiles", payload["profiles"])

        if "video" in payload and payload["video"]:
            _append_item(conn, "videos", payload["video"])

        if "videos" in payload and isinstance(payload["videos"], list):
            _replace_table(conn, "videos", payload["videos"])

        conn.commit()
    finally:
        conn.close()


def get_current_user():
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header.replace("Bearer ", "", 1).strip()
        db_user = get_user_by_token(token)
        if db_user:
            return db_user
        return TOKENS.get(token)
    return None


init_users_db()
init_app_db()
init_db()


@app.route("/")
def home():
    return jsonify({
        "status": "ok",
        "message": "EthioSkill backend is running!",
        "endpoints": [
            "GET /api/state",
            "POST /api/state",
            "POST /api/gemini-chat",
            "POST /api/register",
            "POST /api/login",
            "GET /api/db-health",
            "GET /api/me"
        ]
    })


@app.route("/api/db-health", methods=["GET"])
def api_db_health():
    state = load_state()
    return jsonify({
        "status": "ok",
        "database_engine": state.get("engine", "sqlite"),
        "counts": {
            "profiles": len(state.get("profiles", [])),
            "videos": len(state.get("videos", [])),
            "hire_requests": len(state.get("hire_requests", [])),
        },
    }), 200


@app.route("/api/me", methods=["GET"])
def api_me():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    return jsonify({"user": user}), 200


@app.route("/api/state", methods=["GET", "POST"])
def handle_state():
    if request.method == "GET":
        state_data = load_state()
        return jsonify({
            "engine": state_data.get("engine", "sqlite"),
            "profiles": state_data.get("profiles", []),
            "videos": state_data.get("videos", []),
            "hire_requests": state_data.get("hire_requests", []),
        }), 200

    payload = request.get_json(silent=True) or {}
    save_state_to_db(payload)
    save_state(payload)
    updated = load_state()
    return jsonify({
        "status": "saved",
        "data": {
            "engine": updated.get("engine", "sqlite"),
            "profiles": updated.get("profiles", []),
            "videos": updated.get("videos", []),
            "hire_requests": updated.get("hire_requests", []),
        },
    }), 200


@app.route("/api/register", methods=["POST"])
def api_register():
    body = request.get_json(silent=True) or {}
    full_name = str(body.get("full_name", "")).strip()
    phone = str(body.get("phone", "")).strip()
    role = str(body.get("role", "Freelancer")).strip() or "Freelancer"
    password = str(body.get("password", ""))

    if not full_name or not phone or len(password) < 6:
        return jsonify({"error": "full_name, phone, and password (6+ chars) required"}), 400

    pw_hash = generate_password_hash(password)
    conn = sqlite3.connect(AUTH_DB)
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO users (full_name, phone, role, password_hash) VALUES (?, ?, ?, ?)",
            (full_name, phone, role, pw_hash),
        )
        conn.commit()
        user_id = cur.lastrowid
    except sqlite3.IntegrityError:
        return jsonify({"error": "Phone already registered"}), 409
    finally:
        conn.close()

    try:
        if not get_user_by_phone(phone):
            create_user(full_name, phone, role, pw_hash)
    except Exception as e:
        app.logger.warning(f"Database sync warning on register: {e}")

    return jsonify({"status": "registered", "user_id": user_id}), 201


@app.route("/api/login", methods=["POST"])
def api_login():
    body = request.get_json(silent=True) or {}
    phone = str(body.get("phone", "")).strip()
    password = str(body.get("password", ""))

    conn = sqlite3.connect(AUTH_DB)
    conn.row_factory = sqlite3.Row
    try:
        user = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
    finally:
        conn.close()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid phone or password"}), 401

    token = secrets.token_hex(24)
    user_data = {
        "id": user["id"],
        "full_name": user["full_name"],
        "phone": user["phone"],
        "role": user["role"],
    }
    TOKENS[token] = user_data

    try:
        db_user = get_user_by_phone(phone)
        if not db_user:
            create_user(user["full_name"], user["phone"], user["role"], user["password_hash"])
            db_user = get_user_by_phone(phone)
        if db_user:
            token = create_session(db_user["id"])
            user_data["id"] = db_user["id"]
    except Exception as e:
        app.logger.warning(f"Database session warning on login: {e}")

    return jsonify({"status": "logged_in", "token": token, "user": user_data}), 200


@app.route("/api/gemini-chat", methods=["POST"])
def gemini_chat():
    body = request.get_json(silent=True) or {}
    prompt = str(body.get("prompt") or body.get("message") or "").strip()

    if not prompt:
        return jsonify({"error": "Prompt is required"}), 400

    if not GEMINI_API_KEY:
        return jsonify({
            "reply": "እባክህ በ environment variable ውስጥ የራስህን GEMINI_API_KEY አስገባ።"
        }), 200

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
    )
    payload = {
        "contents": [
            {
                "parts": [{"text": prompt}]
            }
        ]
    }

    try:
        resp = requests.post(url, json=payload, timeout=30)
        resp.raise_for_status()
        result = resp.json()
        candidates = result.get("candidates", [])
        reply_text = ""
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            reply_text = "".join(p.get("text", "") for p in parts)

        return jsonify({"reply": reply_text or "ምላሽ አልተገኘም።"}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
```[cite: 11]

### የተጨመሩ እና የተስተካከሉ ነገሮች
* ነባሩ የ `server.py` ኮድህ ሙሉ በሙሉ ሳይጠፋ ተይዟል[cite: 11]።
* `database.py` በ `server.py` ውስጥ ተገናኝቷል (`init_db()`፣ `load_state()`፣ `save_state()`፣ `create_user()`፣ `get_user_by_phone()`፣ `create_session()`፣ `get_user_by_token()`)[cite: 11]።
* `/api/db-health` እና `/api/me` endpoints ተጨምረዋል፣ እና `get_current_user()` መጀመሪያ ከ database sessions ያጣራል[cite: 11]።

ይህንን `server.py` አስቀምጠህ ወደ GitHub push ስታደርግና Render ላይ ስትፈትሸው `/api/db-health` ምን መልስ ሰጠህ?