import json
import os
from flask import Flask, jsonify, request
from flask_cors import CORS
import requests

app = Flask(__name__)
CORS(app)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "ethioskill_data.json")

# የራስህን Gemini API key በ environment variable GEMINI_API_KEY አስቀምጥ
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "YOUR_GEMINI_API_KEY_HERE")


def default_state():
    return {
        "profiles": [],
        "videos": [],
        "hire_requests": []
    }


def load_data():
    if not os.path.exists(DATA_FILE):
        data = default_state()
        save_data(data)
        return data

    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            loaded = json.load(f)
            if isinstance(loaded, dict):
                loaded.setdefault("profiles", [])
                loaded.setdefault("videos", [])
                loaded.setdefault("hire_requests", [])
                return loaded
    except Exception:
        pass

    data = default_state()
    save_data(data)
    return data


def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


@app.route("/")
def home():
    return jsonify({
        "status": "ok",
        "message": "EthioSkill backend is running!",
        "endpoints": ["GET /api/state", "POST /api/state", "POST /api/gemini-chat"]
    })


@app.route("/api/state", methods=["GET", "POST"])
def handle_state():
    data = load_data()

    if request.method == "GET":
        return jsonify(data), 200

    payload = request.get_json(silent=True) or {}

    if "hire_request" in payload and payload["hire_request"]:
        data.setdefault("hire_requests", []).append(payload["hire_request"])

    if "hire_requests" in payload and isinstance(payload["hire_requests"], list):
        data["hire_requests"] = payload["hire_requests"]

    if "profile" in payload and payload["profile"]:
        data.setdefault("profiles", []).append(payload["profile"])

    if "profiles" in payload and isinstance(payload["profiles"], list):
        data["profiles"] = payload["profiles"]

    if "video" in payload and payload["video"]:
        data.setdefault("videos", []).append(payload["video"])

    if "videos" in payload and isinstance(payload["videos"], list):
        data["videos"] = payload["videos"]

    save_data(data)
    return jsonify({"status": "saved", "data": data}), 200


@app.route("/api/gemini-chat", methods=["POST"])
def gemini_chat():
    body = request.get_json(silent=True) or {}
    prompt = body.get("prompt") or body.get("message") or ""

    if not prompt.strip():
        return jsonify({"error": "Prompt is required"}), 400

    if not GEMINI_API_KEY or GEMINI_API_KEY == "YOUR_GEMINI_API_KEY_HERE":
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