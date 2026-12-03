"""Точка входа для .exe: поднимает локальный сервер и открывает приложение в браузере."""
import socket
import threading
import time
import webbrowser

import app


def free_port(start=8080):
    for port in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("Не нашёл свободный порт")


def main():
    port = free_port()
    server = app.make_server("127.0.0.1", port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}"
    print("Mercari → РФ запущен:", url)
    print("Закройте это окно, чтобы остановить приложение.")
    try:
        import webview  # необязательно: нативное окно, если установлен pywebview
        webview.create_window("Mercari → РФ", url, width=1320, height=880)
        webview.start()
    except Exception:
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
