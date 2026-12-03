"""Настройки: хранятся в браузере и приходят с каждым запросом; сервер их проверяет."""
import math
import os
import sys

BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(BASE_DIR, "static")


def data_dir():
    """Где хранятся аккаунты и данные: DATA_DIR из окружения; в .exe это папка пользователя, иначе ./data."""
    env = os.environ.get("DATA_DIR")
    if env:
        return env
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.expanduser("~"), ".mercari_rf")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

DEFAULTS = {
    # demo = выдуманные лоты для проверки интерфейса; live = реальный Mercari Japan
    "mode": "demo",
    # Перевод названий и описаний: off | glossary (ограниченный офлайн-словарь) | google | mymemory | deepl | libretranslate
    "translate_provider": "google",
    "translate_target": "ru",
    "deepl_key": "",
    # Расходы на выкуп и доставку (Mercari не шлёт в РФ, нужен посредник/форвардер)
    "proxy_fee_pct": 8.0,
    "proxy_fee_jpy": 300,
    "domestic_ship_jpy": 700,
    "ship_rub_per_kg": 0,       # 0 = автоматически: средняя ставка перевозчиков (shipping.py)
    "ship_handling_rub": 500,   # приёмка и перевозка по РФ, ₽ за посылку
    "resale_fee_pct": 5.0,
    "resale_multiplier": 1.0,
    # Архивные находки
    "min_discount_pct": 30,
    "min_profit_rub": 3000,
    "archive_require_era": False,
    "archive_min_age_days": 0,
    "jpy_rub_manual": 0.0,
}

ENUMS = {
    "mode": ("demo", "live"),
    "translate_provider": ("off", "glossary", "google", "mymemory", "deepl", "libretranslate"),
    "translate_target": ("ru", "en"),
}


def sanitize(raw):
    """Приводит настройки от клиента к безопасному виду; неизвестные и кривые поля отбрасывает."""
    cfg = dict(DEFAULTS)
    raw = raw if isinstance(raw, dict) else {}
    for key, default in DEFAULTS.items():
        if key not in raw:
            continue
        value = raw[key]
        if key in ENUMS:
            cfg[key] = value if value in ENUMS[key] else default
        elif isinstance(default, bool):
            cfg[key] = bool(value)
        elif isinstance(default, str):
            cfg[key] = str(value)[:200]
        else:
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(number) or number < 0 or number > 1e8:
                continue
            cfg[key] = int(number) if isinstance(default, int) else number
    forced = os.environ.get("FORCE_MODE")
    if forced in ENUMS["mode"]:
        cfg["mode"] = forced
    return cfg
