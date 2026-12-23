#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def wait_up(url, tries=40):
    for _ in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.1)
    raise SystemExit("server did not start")


def post(url, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode())


def get(url):
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.status, resp.read(), resp.headers.get_content_type()


def main():
    data = tempfile.mkdtemp(prefix="judy-games-")
    port = "18080"
    env = os.environ.copy()
    env.update({"DATA_DIR": data, "PORT": port, "HOST": "127.0.0.1", "STATS_PASSCODE": "test-pass"})
    proc = subprocess.Popen([sys.executable, str(ROOT / "server.py")], cwd=ROOT, env=env)
    base = f"http://127.0.0.1:{port}"
    try:
        wait_up(base + "/healthz")
        status, body, _ = get(base + "/index.html")
        assert status == 200 and b"track.js" in body
        assert b"track.js" not in (ROOT / "index.html").read_bytes()
        status, body, _ = get(base + "/solitaire.html")
        assert b"track.js" in body and b"Next Game" not in body
        assert b"track.js" not in (ROOT / "solitaire.html").read_bytes()
        assert b"judy-games-v4" in (ROOT / "sw.js").read_bytes()

        events = {
            "events": [
                {"id": "e1", "type": "page_open", "game": "solitaire", "sessionId": "s1", "ts": "2026-12-22T18:00:00Z", "durationMs": 0},
                {"id": "e2", "type": "session_start", "game": "solitaire", "sessionId": "s1", "ts": "2026-12-22T18:00:00Z", "durationMs": 0},
                {"id": "e3", "type": "game_start", "game": "solitaire", "sessionId": "s1", "ts": "2026-12-22T18:00:01Z", "score": 0, "durationMs": 1000},
                {"id": "e4", "type": "game_win", "game": "solitaire", "sessionId": "s1", "ts": "2026-12-22T18:04:00Z", "score": 720, "durationMs": 240000},
                {"id": "e5", "type": "session_end", "game": "solitaire", "sessionId": "s1", "ts": "2026-12-22T18:05:00Z", "score": 720, "durationMs": 300000},
                {"id": "e3", "type": "game_start", "game": "solitaire", "sessionId": "s1", "ts": "2026-12-22T18:00:01Z"},
            ]
        }
        result = post(base + "/api/events", events)
        assert result["accepted"] == 5, result
        assert result["ignored"] == 1, result

        try:
            get(base + "/api/stats")
            raise SystemExit("stats should require the passcode")
        except urllib.error.HTTPError as err:
            assert err.code == 401

        login = urllib.request.Request(
            base + "/stats/login",
            data=b"passcode=test-pass",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        opener.open(login, timeout=5)
        with opener.open(base + "/api/stats", timeout=5) as resp:
            stats = json.loads(resp.read().decode())
        solitaire = next(g for g in stats["games"] if g["game"] == "solitaire")
        assert solitaire["opens"] == 1, solitaire
        assert solitaire["starts"] == 1, solitaire
        assert solitaire["wins"] == 1, solitaire
        assert solitaire["playMs"] == 300000, solitaire
        assert solitaire["bestScore"] == 720, solitaire
        assert stats["totals"]["sessions"] == 1

        with opener.open(base + "/api/export?format=csv", timeout=5) as resp:
            csv_text = resp.read().decode()
        assert "game_win" in csv_text and "solitaire" in csv_text
        with opener.open(base + "/api/export?format=json", timeout=5) as resp:
            exported = json.loads(resp.read().decode())
        assert len(exported["events"]) == 5

        # A restart must keep the database.
        proc.terminate()
        proc.wait(timeout=5)
        proc = subprocess.Popen([sys.executable, str(ROOT / "server.py")], cwd=ROOT, env=env)
        wait_up(base + "/healthz")
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        opener.open(login, timeout=5)
        with opener.open(base + "/api/stats", timeout=5) as resp:
            stats = json.loads(resp.read().decode())
        assert stats["totals"]["events"] == 5
        print("tracking tests passed")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
