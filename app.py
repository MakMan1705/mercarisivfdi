"""Веб-сервер приложения. Локально: python3 app.py -> http://127.0.0.1:8080

Переменные окружения: HOST, PORT, APP_PASSWORD (пароль на весь сайт, обязателен при публикации в интернете),
FORCE_MODE (demo|live), DATA_DIR (где хранятся аккаунты), ALLOW_REGISTRATION=0 (закрыть регистрацию после первого
пользователя), DEEPL_KEY, LIBRETRANSLATE_URL.
"""
import base64
import hmac
import json
import os
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import accounts
import config
import mercari
import recommender
import service
import verify

COOKIE = "mw_session"
ROUTES = {  # нужен вход: (cfg, body)
    "/api/meta": service.meta,
    "/api/search": service.search,
    "/api/item": service.item,
    "/api/seller": service.seller,
    "/api/archive": service.archive_deals,
    "/api/translate": service.translate_texts,
    "/api/import": service.import_items,
    "/api/market": service.market_prices,
    "/api/similar": service.similar,
    "/api/page": service.page_info,
    "/api/cover": service.covers,
    "/api/verify": verify.run,
}
USER_ROUTES = {  # нужен вход: (cfg, body, user)
    "/api/state": lambda cfg, body, u: accounts.get_state(u["id"]),
    "/api/state/save": lambda cfg, body, u: accounts.save_state(u["id"], body.get("favorites"), body.get("settings"), body.get("prices")),
    "/api/event": lambda cfg, body, u: {"saved": accounts.add_events(u["id"], body.get("events"))},
    "/api/recs": lambda cfg, body, u: recommender.recommend(cfg, u["id"]),
    "/api/feed": lambda cfg, body, u: recommender.feed(cfg, u["id"], body),
    "/api/recs/reset": lambda cfg, body, u: {"deleted": accounts.clear_events(u["id"])},
    "/api/auth/password": lambda cfg, body, u: accounts.change_password(u["id"], body.get("old"), body.get("new")) or {"ok": True},
    "/api/auth/delete": lambda cfg, body, u: accounts.delete_user(u["id"], body.get("password")) or {"ok": True, "deleted": True},
}
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
MAX_BODY = 3_500_000


class Handler(BaseHTTPRequestHandler):
    server_version = "MercariWeb/3.0"

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    # --- пароль на весь сайт (для публикации в интернете)
    def _site_authorized(self):
        password = os.environ.get("APP_PASSWORD")
        if not password:
            return True
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            given = base64.b64decode(header[6:]).decode("utf-8").partition(":")[2]
        except Exception:
            return False
        return hmac.compare_digest(given.encode(), password.encode())

    # --- сессия пользователя
    def _token(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie", ""))
            return c[COOKIE].value if COOKIE in c else ""
        except Exception:
            return ""

    def _cookie(self, token, clear=False):
        parts = [f"{COOKIE}={'' if clear else token}", "Path=/", "HttpOnly", "SameSite=Lax",
                 "Max-Age=0" if clear else f"Max-Age={accounts.SESSION_DAYS * 86400}"]
        if self.headers.get("X-Forwarded-Proto") == "https":
            parts.append("Secure")
        return {"Set-Cookie": "; ".join(parts)}

    def _origin_ok(self):
        origin = self.headers.get("Origin")
        return not origin or urlparse(origin).netloc == self.headers.get("Host")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/healthz":
            return self._send(200, b"ok", "text/plain")
        if not self._site_authorized():
            return self._send(401, {"error": "Требуется пароль сайта"}, extra={"WWW-Authenticate": 'Basic realm="Mercari"'})
        if path in STATIC:
            name, ctype = STATIC[path]
            with open(os.path.join(config.STATIC_DIR, name), "rb") as f:
                return self._send(200, f.read(), ctype)
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._site_authorized():
            return self._send(401, {"error": "Требуется пароль сайта"}, extra={"WWW-Authenticate": 'Basic realm="Mercari"'})
        if not self._origin_ok():
            return self._send(403, {"error": "Запрос с чужого сайта отклонён"})
        path = self.path.split("?")[0]
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                return self._send(413, {"error": "слишком большой запрос"})
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("ожидался JSON-объект")
            if path.startswith("/api/auth/") and path in ("/api/auth/me", "/api/auth/register", "/api/auth/login", "/api/auth/logout"):
                return self._auth(path, body)
            user = accounts.user_for_token(self._token())
            if not user:
                return self._send(401, {"error": "Требуется вход", "auth": True})
            cfg = config.sanitize(body.get("settings"))
            if path in USER_ROUTES:
                result = USER_ROUTES[path](cfg, body, user)
                extra = self._cookie("", clear=True) if path == "/api/auth/delete" or (path == "/api/auth/password") else None
                return self._send(200, result, extra=extra)
            if path in ROUTES:
                return self._send(200, ROUTES[path](cfg, body))
            self._send(404, {"error": "not found"})
        except accounts.AuthError as e:
            self._send(400, {"error": str(e)})
        except ValueError as e:
            self._send(400, {"error": str(e)})
        except mercari.MercariError as e:
            self._send(502, {"error": str(e)})
        except Exception as e:
            self._send(500, {"error": f"Внутренняя ошибка: {e}"})

    def _auth(self, path, body):
        if path == "/api/auth/me":
            user = accounts.user_for_token(self._token())
            return self._send(200, {"user": {"username": user["username"]} if user else None,
                                    "registration": accounts.registration_open()})
        if path == "/api/auth/logout":
            accounts.delete_session(self._token())
            return self._send(200, {"ok": True}, extra=self._cookie("", clear=True))
        user = (accounts.register if path == "/api/auth/register" else accounts.login)(body.get("username"), body.get("password"))
        token = accounts.create_session(user["id"])
        return self._send(200, {"user": {"username": user["username"]}}, extra=self._cookie(token))


def make_server(host="127.0.0.1", port=8080):
    return ThreadingHTTPServer((host, port), Handler)


def check_bind(host):
    """Сайт, доступный из интернета, без пароля превратился бы в открытый прокси к Mercari и переводчикам."""
    if host not in ("127.0.0.1", "localhost", "::1") and not os.environ.get("APP_PASSWORD"):
        raise SystemExit("Для публикации в интернете (HOST=%s) задайте пароль: переменная окружения APP_PASSWORD." % host)


def main():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8080"))
    check_bind(host)
    print(f"Открой http://{host}:{port}")
    make_server(host, port).serve_forever()


if __name__ == "__main__":
    main()
