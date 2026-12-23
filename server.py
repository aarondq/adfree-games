#!/usr/bin/env python3
"""Judy's Games: static files, local usage tracking, and a private stats page.

Stdlib only. SQLite lives in DATA_DIR so app updates do not wipe saved data.
"""
from __future__ import annotations

import csv
import hmac
import io
import json
import os
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", str(ROOT / "data"))).expanduser()
DB_PATH = DATA_DIR / "usage.sqlite"
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8080"))
STATS_PASSCODE = os.environ.get("STATS_PASSCODE", "").strip()
COOKIE_NAME = "judy_stats"
SESSION_TTL = 60 * 60 * 12

GAMES = ("hub", "mahjong", "tilematch", "solitaire", "balloons")
EVENT_TYPES = (
    "page_open",
    "session_start",
    "heartbeat",
    "session_end",
    "game_start",
    "game_win",
    "game_lose",
)

STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}

GAME_PAGES = {
    "index.html",
    "mahjong.html",
    "tilematch.html",
    "solitaire.html",
    "balloons.html",
}
PUBLIC_FILES = {
    "index.html",
    "mahjong.html",
    "tilematch.html",
    "solitaire.html",
    "balloons.html",
    "fun.js",
    "track.js",
    "sw.js",
    "stats.html",
}

_db_lock = threading.Lock()
_auth_lock = threading.Lock()
_auth_tokens: dict[str, float] = {}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with _db_lock:
        conn = connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                  id TEXT PRIMARY KEY,
                  type TEXT NOT NULL,
                  game TEXT,
                  session_id TEXT,
                  ts TEXT NOT NULL,
                  received_at TEXT NOT NULL,
                  score INTEGER,
                  duration_ms INTEGER,
                  meta TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
                CREATE INDEX IF NOT EXISTS idx_events_game ON events(game);
                CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);
                CREATE INDEX IF NOT EXISTS idx_events_type ON events(type);

                CREATE TABLE IF NOT EXISTS sessions (
                  id TEXT PRIMARY KEY,
                  game TEXT,
                  started_at TEXT,
                  ended_at TEXT,
                  last_seen_at TEXT,
                  duration_ms INTEGER NOT NULL DEFAULT 0,
                  opens INTEGER NOT NULL DEFAULT 0,
                  starts INTEGER NOT NULL DEFAULT 0,
                  wins INTEGER NOT NULL DEFAULT 0,
                  losses INTEGER NOT NULL DEFAULT 0,
                  last_score INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at);
                CREATE INDEX IF NOT EXISTS idx_sessions_game ON sessions(game);
                """
            )
            conn.commit()
        finally:
            conn.close()


def clean_text(value, limit=80):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:limit]


def clean_int(value):
    if value is None or value == "":
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number < 0:
        return 0
    if number > 10**9:
        return 10**9
    return number


def normalize_event(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        return None
    event_id = clean_text(raw.get("id"), 80)
    event_type = clean_text(raw.get("type"), 40)
    if not event_id or event_type not in EVENT_TYPES:
        return None
    game = clean_text(raw.get("game"), 40) or "hub"
    if game not in GAMES:
        game = "hub"
    ts = clean_text(raw.get("ts"), 40) or utc_now()
    meta = raw.get("meta")
    if meta is not None and not isinstance(meta, (dict, list)):
        meta = {"value": str(meta)[:200]}
    meta_text = json.dumps(meta, separators=(",", ":"))[:1000] if meta is not None else None
    return {
        "id": event_id,
        "type": event_type,
        "game": game,
        "session_id": clean_text(raw.get("sessionId"), 80),
        "ts": ts,
        "score": clean_int(raw.get("score")),
        "duration_ms": clean_int(raw.get("durationMs")),
        "meta": meta_text,
    }


def apply_event(conn: sqlite3.Connection, event: dict) -> bool:
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO events
          (id, type, game, session_id, ts, received_at, score, duration_ms, meta)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event["id"],
            event["type"],
            event["game"],
            event["session_id"],
            event["ts"],
            utc_now(),
            event["score"],
            event["duration_ms"],
            event["meta"],
        ),
    )
    if cur.rowcount == 0:
        return False
    session_id = event["session_id"]
    if not session_id:
        return True
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    started = event["ts"]
    duration = event["duration_ms"] or 0
    if row is None:
        conn.execute(
            """
            INSERT INTO sessions
              (id, game, started_at, ended_at, last_seen_at, duration_ms, opens, starts, wins, losses, last_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                event["game"],
                started,
                event["ts"] if event["type"] == "session_end" else None,
                event["ts"],
                duration,
                1 if event["type"] == "page_open" else 0,
                1 if event["type"] == "game_start" else 0,
                1 if event["type"] == "game_win" else 0,
                1 if event["type"] == "game_lose" else 0,
                event["score"],
            ),
        )
        return True
    opens = row["opens"] + (1 if event["type"] == "page_open" else 0)
    starts = row["starts"] + (1 if event["type"] == "game_start" else 0)
    wins = row["wins"] + (1 if event["type"] == "game_win" else 0)
    losses = row["losses"] + (1 if event["type"] == "game_lose" else 0)
    new_duration = max(row["duration_ms"] or 0, duration)
    ended = event["ts"] if event["type"] == "session_end" else row["ended_at"]
    score = event["score"] if event["score"] is not None else row["last_score"]
    game = event["game"] if event["game"] != "hub" else row["game"]
    conn.execute(
        """
        UPDATE sessions
           SET game = ?, ended_at = ?, last_seen_at = ?, duration_ms = ?,
               opens = ?, starts = ?, wins = ?, losses = ?, last_score = ?
         WHERE id = ?
        """,
        (game, ended, event["ts"], new_duration, opens, starts, wins, losses, score, session_id),
    )
    return True


def ingest(events: list) -> dict:
    accepted = 0
    ignored = 0
    with _db_lock:
        conn = connect()
        try:
            for raw in events[:100]:
                event = normalize_event(raw)
                if event is None:
                    ignored += 1
                    continue
                if apply_event(conn, event):
                    accepted += 1
                else:
                    ignored += 1
            conn.commit()
        finally:
            conn.close()
    return {"accepted": accepted, "ignored": ignored}


def day_key(ts: str) -> str:
    return (ts or "")[:10]


def stats_payload() -> dict:
    with _db_lock:
        conn = connect()
        try:
            sessions = [dict(row) for row in conn.execute(
                "SELECT * FROM sessions ORDER BY started_at DESC"
            )]
            events = [dict(row) for row in conn.execute(
                "SELECT type, game, ts, score, duration_ms, session_id FROM events ORDER BY ts DESC"
            )]
        finally:
            conn.close()

    by_game = {
        game: {
            "game": game,
            "opens": 0,
            "starts": 0,
            "wins": 0,
            "losses": 0,
            "sessions": 0,
            "playMs": 0,
            "bestScore": None,
        }
        for game in GAMES
        if game != "hub"
    }
    play_by_day: dict[str, int] = {}
    total_play = 0
    for session in sessions:
        game = session["game"] if session["game"] in by_game else None
        duration = session["duration_ms"] or 0
        total_play += duration
        day = day_key(session["started_at"] or session["last_seen_at"] or "")
        if day:
            play_by_day[day] = play_by_day.get(day, 0) + duration
        if not game:
            continue
        item = by_game[game]
        item["sessions"] += 1
        item["playMs"] += duration
        item["opens"] += session["opens"] or 0
        item["starts"] += session["starts"] or 0
        item["wins"] += session["wins"] or 0
        item["losses"] += session["losses"] or 0
        score = session["last_score"]
        if score is not None and (item["bestScore"] is None or score > item["bestScore"]):
            item["bestScore"] = score

    # Opens on the hub are stored on hub sessions; count page_open events too
    # so a game's popularity includes visits even before a deal starts.
    for event in events:
        if event["type"] == "page_open" and event["game"] in by_game:
            # session opens already counted; keep event totals separately below
            pass

    today = datetime.now(timezone.utc).date()
    days = []
    for offset in range(13, -1, -1):
        day = (today - timedelta(days=offset)).isoformat()
        days.append({"day": day, "playMs": play_by_day.get(day, 0)})

    week_start = today - timedelta(days=today.weekday())
    week_play = 0
    for day, ms in play_by_day.items():
        try:
            parsed = datetime.strptime(day, "%Y-%m-%d").date()
        except ValueError:
            continue
        if parsed >= week_start:
            week_play += ms

    games = sorted(by_game.values(), key=lambda item: (-item["playMs"], -item["opens"], item["game"]))
    recent = []
    for session in sessions[:40]:
        recent.append(
            {
                "id": session["id"],
                "game": session["game"],
                "startedAt": session["started_at"],
                "endedAt": session["ended_at"],
                "lastSeenAt": session["last_seen_at"],
                "durationMs": session["duration_ms"],
                "starts": session["starts"],
                "wins": session["wins"],
                "losses": session["losses"],
                "score": session["last_score"],
            }
        )
    return {
        "generatedAt": utc_now(),
        "totals": {
            "sessions": len(sessions),
            "playMs": total_play,
            "weekPlayMs": week_play,
            "events": len(events),
        },
        "games": games,
        "days": days,
        "playSessions": [
            {"startedAt": session["started_at"], "durationMs": session["duration_ms"] or 0}
            for session in sessions
        ],
        "recentSessions": recent,
    }


def export_rows() -> list[dict]:
    with _db_lock:
        conn = connect()
        try:
            rows = conn.execute(
                """
                SELECT id, type, game, session_id, ts, received_at, score, duration_ms, meta
                  FROM events
                 ORDER BY ts ASC, id ASC
                """
            ).fetchall()
        finally:
            conn.close()
    return [dict(row) for row in rows]


def issue_token() -> str:
    token = secrets.token_urlsafe(24)
    with _auth_lock:
        now = time.time()
        expired = [key for key, exp in _auth_tokens.items() if exp < now]
        for key in expired:
            _auth_tokens.pop(key, None)
        _auth_tokens[token] = now + SESSION_TTL
    return token


def token_ok(token: str | None) -> bool:
    if not STATS_PASSCODE:
        return True
    if not token:
        return False
    with _auth_lock:
        exp = _auth_tokens.get(token)
        if not exp or exp < time.time():
            _auth_tokens.pop(token, None)
            return False
        return True


class Handler(BaseHTTPRequestHandler):
    server_version = "JudyGames/1.0"

    def log_message(self, fmt, *args):
        # Keep the journal small; skip routine static hits.
        if self.path.startswith("/api/") or self.path.startswith("/stats"):
            super().log_message(fmt, *args)

    def cookie_token(self) -> str | None:
        raw = self.headers.get("Cookie", "")
        cookie = SimpleCookie()
        try:
            cookie.load(raw)
        except Exception:
            return None
        morsel = cookie.get(COOKIE_NAME)
        return morsel.value if morsel else None

    def authorized(self) -> bool:
        return token_ok(self.cookie_token())

    def send_bytes(self, status: int, body: bytes, content_type: str, headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store" if content_type.startswith("application/json") or self.path.startswith("/stats") or self.path.startswith("/api/") else "no-cache")
        if headers:
            for key, value in headers.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, status: int, payload: dict, headers: dict | None = None):
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_bytes(status, body, "application/json; charset=utf-8", headers)

    def read_json(self):
        length = clean_int(self.headers.get("Content-Length")) or 0
        if length <= 0 or length > 200_000:
            return None
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None

    def require_stats(self) -> bool:
        if self.authorized():
            return True
        self.send_json(401, {"error": "passcode required"})
        return False

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/healthz":
            self.send_json(200, {"ok": True})
            return
        if path in ("/stats", "/stats/", "/admin", "/admin/"):
            self.serve_stats_page(parsed.query)
            return
        if path == "/api/stats":
            if not self.require_stats():
                return
            self.send_json(200, stats_payload())
            return
        if path == "/api/export":
            if not self.require_stats():
                return
            self.serve_export(parse_qs(parsed.query))
            return
        self.serve_static(path)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/events":
            payload = self.read_json()
            events = []
            if isinstance(payload, dict) and isinstance(payload.get("events"), list):
                events = payload["events"]
            elif isinstance(payload, list):
                events = payload
            elif isinstance(payload, dict) and payload.get("type"):
                events = [payload]
            else:
                self.send_json(400, {"error": "expected events"})
                return
            self.send_json(200, ingest(events))
            return
        if path == "/stats/login":
            self.handle_login()
            return
        if path == "/stats/logout":
            self.send_bytes(
                303,
                b"",
                "text/plain; charset=utf-8",
                {"Location": "/stats", "Set-Cookie": f"{COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"},
            )
            return
        self.send_json(404, {"error": "not found"})

    def handle_login(self):
        length = clean_int(self.headers.get("Content-Length")) or 0
        raw = self.rfile.read(length) if 0 < length <= 4000 else b""
        supplied = ""
        ctype = self.headers.get("Content-Type", "")
        if "application/json" in ctype:
            try:
                supplied = str(json.loads(raw.decode("utf-8")).get("passcode", ""))
            except Exception:
                supplied = ""
        else:
            supplied = parse_qs(raw.decode("utf-8", "replace")).get("passcode", [""])[0]
        if not STATS_PASSCODE or not hmac.compare_digest(supplied, STATS_PASSCODE):
            self.send_bytes(303, b"", "text/plain; charset=utf-8", {"Location": "/stats?bad=1"})
            return
        token = issue_token()
        self.send_bytes(
            303,
            b"",
            "text/plain; charset=utf-8",
            {
                "Location": "/stats",
                "Set-Cookie": f"{COOKIE_NAME}={token}; Path=/; Max-Age={SESSION_TTL}; HttpOnly; SameSite=Lax",
            },
        )

    def serve_stats_page(self, query=""):
        if STATS_PASSCODE and not self.authorized():
            bad = "bad=1" in (query or "")
            self.send_bytes(200, login_page(bad).encode("utf-8"), "text/html; charset=utf-8")
            return
        page = (ROOT / "stats.html").read_bytes()
        self.send_bytes(200, page, "text/html; charset=utf-8")

    def serve_export(self, query):
        fmt = (query.get("format") or ["json"])[0].lower()
        rows = export_rows()
        if fmt == "csv":
            buf = io.StringIO()
            writer = csv.DictWriter(
                buf,
                fieldnames=["id", "type", "game", "session_id", "ts", "received_at", "score", "duration_ms", "meta"],
            )
            writer.writeheader()
            writer.writerows(rows)
            body = buf.getvalue().encode("utf-8")
            self.send_bytes(
                200,
                body,
                "text/csv; charset=utf-8",
                {"Content-Disposition": "attachment; filename=judy-games-usage.csv"},
            )
            return
        body = json.dumps({"exportedAt": utc_now(), "events": rows}, indent=2).encode("utf-8")
        self.send_bytes(
            200,
            body,
            "application/json; charset=utf-8",
            {"Content-Disposition": "attachment; filename=judy-games-usage.json"},
        )

    def serve_static(self, path: str):
        if path in ("", "/"):
            path = "/index.html"
        rel = path.lstrip("/")
        if ".." in rel or rel.startswith(".") or rel.startswith("data/") or rel.startswith("deploy/"):
            self.send_json(404, {"error": "not found"})
            return
        candidate = (ROOT / rel).resolve()
        try:
            candidate.relative_to(ROOT)
        except ValueError:
            self.send_json(404, {"error": "not found"})
            return
        allowed = rel in PUBLIC_FILES
        if not allowed or not candidate.is_file():
            self.send_json(404, {"error": "not found"})
            return
        suffix = candidate.suffix.lower()
        content_type = STATIC_TYPES.get(suffix, "application/octet-stream")
        data = candidate.read_bytes()
        if rel in GAME_PAGES:
            data = with_tracking(data)
        cache = "no-cache"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", cache)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


def with_tracking(data: bytes) -> bytes:
    """Add the tracker when the home server serves a game page.

    The files on disk stay unchanged, so GitHub Pages and the current games
    keep working exactly as they do now.
    """
    text = data.decode("utf-8")
    tag = '<script src="track.js"></script>'
    if tag in text:
        return data
    needle = '<script src="fun.js"></script>'
    if needle in text:
        text = text.replace(needle, needle + tag, 1)
    else:
        text = text.replace("</body>", tag + "</body>", 1)
    return text.encode("utf-8")


def login_page(bad: bool) -> str:
    note = "<p class='bad'>That passcode did not match.</p>" if bad else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Stats sign-in</title>
<style>
body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#1f4a3a;color:#fff;font-family:Verdana,Arial,sans-serif}}
form{{background:#fdf6e3;color:#111;padding:28px;border-radius:18px;width:min(420px,92vw)}}
h1{{margin:0 0 12px;font-size:28px}}
input,button{{font-size:22px;padding:12px;width:100%;box-sizing:border-box;margin-top:10px;border-radius:10px}}
button{{background:#1f4a3a;color:#fff;border:0;font-weight:bold}}
.bad{{color:#9b1c1c;font-weight:bold}}
</style></head><body>
<form method="post" action="stats/login">
<h1>Game stats</h1>
<p>Enter the stats passcode.</p>
{note}
<input type="password" name="passcode" autocomplete="current-password" autofocus>
<button type="submit">Open stats</button>
</form></body></html>
"""


def main():
    init_db()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Judy's Games listening on http://{HOST}:{PORT}", flush=True)
    print(f"SQLite database: {DB_PATH}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
