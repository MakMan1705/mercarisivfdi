"""Автоматический расчёт доставки Япония → Россия: вес вещи × средняя цена за кг у нескольких перевозчиков.

Честно о данных. Японская почта (EMS и все посылки) в Россию не принимает с 2022 года, поэтому реальные маршруты идут
через частных посредников (Владивосток, Корея, Китай, Казахстан). Открытых тарифов у них мало: ниже только те ставки,
которые удалось найти на их сайтах (источник и дата указаны). Это ставки «от»; реальная цена зависит от посредника,
поэтому её можно переопределить в Настройках (ship_rub_per_kg) или подставить ставку своего посредника.
Вес вещи тоже оценка по типу (knowledge.weight_of), а не взвешивание.
"""
import math

# kind: parcel — тариф на посылки (входит в среднее); freight — грузовой, нижняя граница (в среднее не входит)
CARRIERS = [
    {"id": "setservis_eco", "name": "Setservis, авиа эконом", "rub_per_kg": 594, "kind": "parcel", "days": "3–10",
     "source": "https://setservis.ru/dostavka-gruzov-iz-yaponii", "date": "2026-12", "note": "цена «от», до 1 кг"},
    {"id": "setservis_exp", "name": "Setservis, авиа экспресс", "rub_per_kg": 1254, "kind": "parcel", "days": "2–7",
     "source": "https://setservis.ru/dostavka-gruzov-iz-yaponii", "date": "2026-12", "note": "цена «от», до 1 кг"},
    {"id": "vladivostok", "name": "Посредник из Владивостока", "rub_per_kg": 1100, "kind": "parcel", "days": "",
     "source": "https://www.farpost.ru/vladivostok/service/shipping/zakupka-i-dostavka-tovarov-iz-japonii-v-rf-vo-vladivostoke-120244823.html",
     "date": "2024-08", "note": "$11/кг, объявление 2024 г. (устарело); вес округляется до 0,5 кг"},
    {"id": "unilogist", "name": "Unilogist (карго)", "rub_per_kg": 400, "kind": "freight", "days": "5–12",
     "source": "https://unilogist.com/napravleniya/aziya/yaponiya/", "date": "", "note": "от $5/кг, коммерческие грузы; только нижняя граница"},
]
HANDLING_RUB = 500      # приёмка и перевозка по РФ (по данным посредника из Владивостока: 500 ₽ за посылку)
MIN_KG = 0.5
STEP_KG = 0.5


def parcel_rates():
    return [c["rub_per_kg"] for c in CARRIERS if c["kind"] == "parcel"]


def avg_rate():
    r = parcel_rates()
    return sum(r) / len(r)


def billed_kg(weight_g):
    kg = max(MIN_KG, math.ceil(max(weight_g, 1) / 1000.0 / STEP_KG - 1e-9) * STEP_KG)
    return kg


def estimate(weight_g, cfg=None):
    """Доставка до России за одну вещь, ₽: {rub, low, high, kg, per_kg, handling, auto, by_carrier}."""
    cfg = cfg or {}
    kg = billed_kg(weight_g)
    manual = float(cfg.get("ship_rub_per_kg") or 0)
    handling = float(cfg.get("ship_handling_rub", HANDLING_RUB))
    per_kg = manual if manual > 0 else avg_rate()
    parcel = [c for c in CARRIERS if c["kind"] == "parcel"]
    lo = min(c["rub_per_kg"] for c in parcel)
    hi = max(c["rub_per_kg"] for c in parcel)
    if manual > 0:
        lo = hi = manual
    return {
        "rub": round(kg * per_kg + handling), "low": round(kg * lo + handling), "high": round(kg * hi + handling),
        "kg": kg, "weight_g": int(weight_g), "per_kg": round(per_kg), "handling": round(handling), "auto": manual <= 0,
        "by_carrier": [{"name": c["name"], "rub": round(kg * c["rub_per_kg"] + handling), "per_kg": c["rub_per_kg"],
                        "kind": c["kind"], "days": c["days"]} for c in CARRIERS] if manual <= 0 else [],
    }


def public_info():
    return {"carriers": CARRIERS, "avg_rub_per_kg": round(avg_rate()), "handling_rub": HANDLING_RUB, "min_kg": MIN_KG, "step_kg": STEP_KG,
            "notes": ["Японская почта не отправляет посылки в Россию с 2022 года: расчёт идёт по ставкам частных посредников.",
                      "Ставки «от» взяты с сайтов перевозчиков; реальная цена зависит от посредника, укажите свою в Настройках.",
                      "Вес вещи оценивается по типу (кожаная куртка ≈ 1,8 кг, футболка ≈ 0,2 кг) и округляется вверх до 0,5 кг.",
                      "Пошлина и НДС на онлайн-покупки в расчёт не входят."]}
