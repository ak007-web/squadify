"""Isolated local backend and temporary SQLite database for static/try.html."""
import io
import os
import sqlite3
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("TRY_DATABASE", ROOT / "try_auction.db"))
MAX_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_IMAGE_BYTES + 64 * 1024

SAMPLE_IMAGE = b'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 600">
<defs><linearGradient id="b" x2="1" y2="1"><stop stop-color="#c5c4ff"/><stop offset="1" stop-color="#d4f0e2"/></linearGradient></defs>
<rect width="480" height="600" fill="url(#b)"/><circle cx="240" cy="205" r="91" fill="#f2c6a6"/>
<path d="M148 205c0-78 44-131 99-131 62 0 99 49 99 126-29-13-62-38-81-66-21 34-67 63-117 71z" fill="#29344d"/>
<path d="M101 580c8-126 54-197 139-197s131 71 139 197" fill="#5b50d8"/>
<path d="M179 273c17 13 35 19 61 19s44-6 61-19" fill="none" stroke="#b66e5a" stroke-width="8" stroke-linecap="round"/></svg>'''


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def initialize():
    conn = connect()
    try:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS try_players (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          age INTEGER NOT NULL CHECK (age BETWEEN 10 AND 99),
          role TEXT NOT NULL CHECK (role IN ('Setter','Attacker','All Rounder','Defender')),
          image_data BLOB NOT NULL,
          image_mime TEXT NOT NULL,
          base_price INTEGER NOT NULL DEFAULT 500 CHECK (base_price > 0),
          is_live INTEGER NOT NULL DEFAULT 0 CHECK (is_live IN (0,1)),
          is_sample INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS try_players_live_idx ON try_players(is_live);
        """)
        if conn.execute("SELECT 1 FROM try_players LIMIT 1").fetchone() is None:
            conn.execute(
                """INSERT INTO try_players
                   (name, age, role, image_data, image_mime, base_price, is_sample)
                   VALUES (?, ?, ?, ?, ?, ?, 1)""",
                ("Aanya Sharma", 22, "Attacker", SAMPLE_IMAGE, "image/svg+xml", 500))
        conn.commit()
    finally:
        conn.close()


def player_json(row):
    return {
        "id": row["id"], "name": row["name"], "age": row["age"], "role": row["role"],
        "base_price": row["base_price"], "is_live": bool(row["is_live"]),
        "is_sample": bool(row["is_sample"]), "updated_at": row["updated_at"],
        "image_url": f"/api/players/{row['id']}/image"
    }


@app.after_request
def allow_try_page_origin(response):
    # The same try page can be opened from the existing Flask app's static URL.
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/")
def home():
    return send_from_directory(ROOT / "static", "try.html")


@app.get("/api/health")
def health():
    return jsonify(ok=True, database=str(DB_PATH.name))


@app.get("/api/players")
def list_players():
    conn = connect()
    try:
        rows = conn.execute("SELECT * FROM try_players ORDER BY is_sample DESC, id DESC").fetchall()
        return jsonify(players=[player_json(row) for row in rows])
    finally:
        conn.close()


@app.post("/api/players")
def register_player():
    name = (request.form.get("name") or "").strip()
    raw_age = (request.form.get("age") or "").strip()
    role = (request.form.get("role") or "").strip()
    image = request.files.get("image")
    if not 2 <= len(name) <= 60:
        return jsonify(error="Enter a player name between 2 and 60 characters."), 400
    if not raw_age.isdigit() or not 10 <= int(raw_age) <= 99:
        return jsonify(error="Age must be between 10 and 99."), 400
    if role not in {"Setter", "Attacker", "All Rounder", "Defender"}:
        return jsonify(error="Choose a valid playing role."), 400
    if image is None or not image.filename:
        return jsonify(error="Choose a player image."), 400
    if image.mimetype not in ALLOWED_IMAGE_TYPES:
        return jsonify(error="Use a JPEG, PNG, GIF, or WebP image."), 400
    image_data = image.read(MAX_IMAGE_BYTES + 1)
    if not image_data or len(image_data) > MAX_IMAGE_BYTES:
        return jsonify(error="Choose an image smaller than 5 MB."), 400

    conn = connect()
    try:
        cursor = conn.execute(
            """INSERT INTO try_players (name, age, role, image_data, image_mime, base_price)
               VALUES (?, ?, ?, ?, ?, 500)""",
            (name, int(raw_age), role, image_data, image.mimetype))
        conn.commit()
        row = conn.execute("SELECT * FROM try_players WHERE id=?", (cursor.lastrowid,)).fetchone()
        return jsonify(player=player_json(row)), 201
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.get("/api/players/<int:player_id>/image")
def player_image(player_id):
    conn = connect()
    try:
        row = conn.execute("SELECT image_data, image_mime FROM try_players WHERE id=?", (player_id,)).fetchone()
        if row is None:
            return jsonify(error="Player not found."), 404
        response = send_file(io.BytesIO(row["image_data"]), mimetype=row["image_mime"],
                             download_name=f"player-{player_id}", max_age=0)
        response.headers["Cache-Control"] = "no-store"
        return response
    finally:
        conn.close()


@app.get("/api/auction")
def current_auction_player():
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM try_players WHERE is_live=1 ORDER BY updated_at DESC LIMIT 1").fetchone()
        return jsonify(player=player_json(row) if row else None)
    finally:
        conn.close()


@app.post("/api/players/<int:player_id>/auction")
def put_player_on_auction(player_id):
    raw_price = (request.form.get("base_price") or "").strip()
    if not raw_price.isdigit() or int(raw_price) < 1:
        return jsonify(error="Enter a base price greater than zero."), 400
    conn = connect()
    try:
        if not conn.execute("SELECT 1 FROM try_players WHERE id=?", (player_id,)).fetchone():
            return jsonify(error="Player not found."), 404
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE try_players SET is_live=0 WHERE is_live=1")
        conn.execute("""UPDATE try_players SET base_price=?, is_live=1,
                       updated_at=CURRENT_TIMESTAMP WHERE id=?""", (int(raw_price), player_id))
        conn.commit()
        row = conn.execute("SELECT * FROM try_players WHERE id=?", (player_id,)).fetchone()
        return jsonify(player=player_json(row))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.errorhandler(413)
def image_too_large(_error):
    return jsonify(error="Choose an image smaller than 5 MB."), 413


initialize()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("TRY_PORT", "5001")), threaded=True)
