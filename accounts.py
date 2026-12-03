"""Аккаунты приложения (это НЕ аккаунт Mercari): регистрация, вход, сессии, избранное/настройки на сервере
и журнал событий для рекомендаций. Хранилище: SQLite в config.data_dir().

Пароли хранятся только в виде scrypt-хэша с индивидуальной солью; токены сессий — как SHA-256 от случайного токена.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing

import config

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
ID_RE = re.compile(r"^[A-Za-z0-9_]{3,40}$")
EVENT_TYPES = ("view", "open", "hide", "search", "interest")
SESSION_DAYS = 30
MAX_FAVORITES = 2000
MAX_EVENTS = 4000
MAX_FAILS, FAIL_WINDOW = 5, 600

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE COLLATE NOCASE NOT NULL,
  salt BLOB NOT NULL, pw BLOB NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS state (user_id INTEGER PRIMARY KEY, data TEXT NOT NULL, updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, ts INTEGER NOT NULL,
  type TEXT NOT NULL, item_id TEXT, payload TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id, ts);
"""
_fails = {}
_fails_lock = threading.Lock()


class AuthError(ValueError):
    pass


def _connect():
    path = os.path.join(config.data_dir(), "app.db")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)


def _th(token):
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ аккаунты
def registration_open():
    if os.environ.get("ALLOW_REGISTRATION", "1") != "0":
        return True
    with closing(_connect()) as con:
        return con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def register(username, password):
    username, password = str(username or "").strip(), str(password or "")
    if not USERNAME_RE.match(username):
        raise AuthError("Имя: 3–32 символа, только латиница, цифры и _ . -")
    if not 8 <= len(password) <= 200:
        raise AuthError("Пароль: минимум 8 символов")
    if not registration_open():
        raise AuthError("Регистрация закрыта администратором")
    salt = secrets.token_bytes(16)
    try:
        with closing(_connect()) as con, con:
            cur = con.execute("INSERT INTO users (username, salt, pw, created) VALUES (?,?,?,?)",
                              (username, salt, _scrypt(password, salt), int(time.time())))
            return {"id": cur.lastrowid, "username": username}
    except sqlite3.IntegrityError:
        raise AuthError("Это имя уже занято")


def login(username, password):
    key = str(username or "").strip().lower()
    now = time.time()
    with _fails_lock:
        recent = [t for t in _fails.get(key, []) if now - t < FAIL_WINDOW]
        _fails[key] = recent
        if len(recent) >= MAX_FAILS:
            raise AuthError("Слишком много неудачных попыток. Подождите 10 минут.")
    with closing(_connect()) as con:
        row = con.execute("SELECT * FROM users WHERE username = ?", (key,)).fetchone()
    salt = row["salt"] if row else b"\0" * 16          # одинаковое время ответа для существующего и нет
    digest = _scrypt(str(password or ""), salt)
    if not row or not hmac.compare_digest(digest, row["pw"]):
        with _fails_lock:
            _fails.setdefault(key, []).append(now)
        raise AuthError("Неверное имя или пароль")
    with _fails_lock:
        _fails.pop(key, None)
    return {"id": row["id"], "username": row["username"]}


def change_password(user_id, old, new):
    new = str(new or "")
    if not 8 <= len(new) <= 200:
        raise AuthError("Новый пароль: минимум 8 символов")
    with closing(_connect()) as con, con:
        row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row or not hmac.compare_digest(_scrypt(str(old or ""), row["salt"]), row["pw"]):
            raise AuthError("Текущий пароль неверен")
        salt = secrets.token_bytes(16)
        con.execute("UPDATE users SET salt=?, pw=? WHERE id=?", (salt, _scrypt(new, salt), user_id))
        con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))   # выйти на всех устройствах


def delete_user(user_id, password):
    with closing(_connect()) as con, con:
        row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row or not hmac.compare_digest(_scrypt(str(password or ""), row["salt"]), row["pw"]):
            raise AuthError("Пароль неверен")
        for t in ("sessions", "state", "events"):
            con.execute(f"DELETE FROM {t} WHERE user_id = ?", (user_id,))
        con.execute("DELETE FROM users WHERE id = ?", (user_id,))


# ------------------------------------------------------------------ сессии
def create_session(user_id):
    token = secrets.token_urlsafe(32)
    with closing(_connect()) as con, con:
        con.execute("DELETE FROM sessions WHERE expires < ?", (int(time.time()),))
        con.execute("INSERT INTO sessions VALUES (?,?,?)", (_th(token), user_id, int(time.time()) + SESSION_DAYS * 86400))
    return token


def user_for_token(token):
    if not token:
        return None
    with closing(_connect()) as con:
        row = con.execute("SELECT u.id, u.username FROM sessions s JOIN users u ON u.id = s.user_id "
                          "WHERE s.token_hash = ? AND s.expires > ?", (_th(token), int(time.time()))).fetchone()
    return {"id": row["id"], "username": row["username"]} if row else None


def delete_session(token):
    if token:
        with closing(_connect()) as con, con:
            con.execute("DELETE FROM sessions WHERE token_hash = ?", (_th(token),))


# ------------------------------------------------------------------ состояние (избранное, настройки, цены)
def _int(v, default=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _img(u, limit=3000):
    return u if isinstance(u, str) and len(u) <= limit and (u.startswith("https://") or u.startswith("data:image/svg+xml")) else ""


def clean_item(o):
    """Снимок лота (для избранного и событий): только известные поля, проверенные значения."""
    if not isinstance(o, dict) or not isinstance(o.get("id"), str) or not ID_RE.match(o["id"]) or not isinstance(o.get("name"), str):
        return None
    url = o.get("url")
    return {"id": o["id"], "name": o["name"][:300], "price_jpy": max(0, _int(o.get("price_jpy"))),
            "thumb": _img(o.get("thumb")), "created_ts": max(0, _int(o.get("created_ts"))),
            "status": "sold" if o.get("status") == "sold" else "on_sale",
            "url": url if isinstance(url, str) and url.startswith("https://") and len(url) < 300 else "https://jp.mercari.com/item/" + o["id"],
            "seller_id": str(o.get("seller_id") or "")[:40]}


def get_state(user_id):
    with closing(_connect()) as con:
        row = con.execute("SELECT data FROM state WHERE user_id = ?", (user_id,)).fetchone()
    data = json.loads(row["data"]) if row else {}
    return {"favorites": data.get("favorites", []), "settings": data.get("settings", {}), "prices": data.get("prices", {}),
            "empty": not row}


def save_state(user_id, favorites, settings, prices):
    favs = []
    for f in (favorites if isinstance(favorites, list) else [])[:MAX_FAVORITES]:
        c = clean_item(f)
        if c:
            c["saved"] = max(0, _int(f.get("saved")))
            favs.append(c)
    prices = prices if isinstance(prices, dict) else {}
    clean_prices = {str(k)[:80]: float(v) for k, v in list(prices.items())[:5000]
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1e9}
    cfg = config.sanitize(settings if isinstance(settings, dict) else {})
    blob = json.dumps({"favorites": favs, "settings": cfg, "prices": clean_prices}, ensure_ascii=False)
    if len(blob) > 3_000_000:
        raise ValueError("Слишком много данных")
    with closing(_connect()) as con, con:
        con.execute("INSERT INTO state VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data, updated=excluded.updated",
                    (user_id, blob, int(time.time())))
    return {"ok": True, "favorites": len(favs)}


# ------------------------------------------------------------------ события для рекомендаций
def add_events(user_id, events):
    rows = []
    for e in (events if isinstance(events, list) else [])[:50]:
        if not isinstance(e, dict) or e.get("type") not in EVENT_TYPES:
            continue
        payload, item_id = {}, None
        item = clean_item(e.get("item")) if e.get("item") else None
        if item:
            payload["item"], item_id = item, item["id"]
        q = str(e.get("query") or "").strip()[:100]
        if q:
            payload["query"] = q
        preset = e.get("preset")
        if isinstance(preset, str) and re.match(r"^[a-z_]{2,30}$", preset):
            payload["preset"] = preset
        if e["type"] in ("view", "open", "hide") and not item:
            continue
        if e["type"] == "search" and not q:
            continue
        if e["type"] == "interest" and not (q or payload.get("preset")):
            continue
        rows.append((user_id, int(time.time()), e["type"], item_id, json.dumps(payload, ensure_ascii=False)))
    if rows:
        with closing(_connect()) as con, con:
            con.executemany("INSERT INTO events (user_id, ts, type, item_id, payload) VALUES (?,?,?,?,?)", rows)
            con.execute("DELETE FROM events WHERE user_id=? AND id NOT IN (SELECT id FROM events WHERE user_id=? ORDER BY id DESC LIMIT ?)",
                        (user_id, user_id, MAX_EVENTS))
    return len(rows)


def get_events(user_id, days=120, limit=MAX_EVENTS):
    since = int(time.time()) - days * 86400
    with closing(_connect()) as con:
        rows = con.execute("SELECT ts, type, item_id, payload FROM events WHERE user_id=? AND ts>=? ORDER BY id DESC LIMIT ?",
                           (user_id, since, limit)).fetchall()
    return [{"ts": r["ts"], "type": r["type"], "item_id": r["item_id"], **json.loads(r["payload"])} for r in rows]


def clear_events(user_id):
    with closing(_connect()) as con, con:
        return con.execute("DELETE FROM events WHERE user_id = ?", (user_id,)).rowcount
