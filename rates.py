"""Курсы валют к рублю по данным ЦБ РФ (иена, юань, евро, доллар)."""
import json
import threading
import time
import urllib.request

CBR_URL = "https://www.cbr-xml-daily.ru/daily_json.json"
FALLBACK = {"JPY": 0.52, "CNY": 11.0, "EUR": 95.0, "USD": 85.0}  # только если нет связи с ЦБ

_state = {"ts": 0.0, "rates": None, "source": ""}
_lock = threading.Lock()


def parse_cbr(payload):
    """Курс одной единицы валюты в рублях (в ответе ЦБ цена указана за Nominal единиц)."""
    v = payload["Valute"]
    return {c: float(v[c]["Value"]) / float(v[c]["Nominal"]) for c in FALLBACK if c in v}


def _fetch():
    req = urllib.request.Request(CBR_URL, headers={"User-Agent": "mercari-web/1.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return parse_cbr(json.loads(r.read().decode("utf-8")))


def get_rates(cfg, ttl=6 * 3600):
    """Возвращает ({'JPY':..,'CNY':..,'EUR':..,'USD':..,'RUB':1.0}, описание источника)."""
    with _lock:
        now = time.time()
        if not (_state["rates"] and now - _state["ts"] < ttl):
            try:
                _state.update(rates=_fetch(), ts=now, source="ЦБ РФ")
            except Exception:
                if _state["rates"]:
                    _state.update(ts=now - ttl + 300, source="ЦБ РФ (устаревшие данные, нет связи)")
                else:
                    _state.update(rates=dict(FALLBACK), ts=now - ttl + 300,
                                  source="запасные курсы (нет связи с ЦБ)")
        rates, source = dict(_state["rates"]), _state["source"]
    rates["RUB"] = 1.0
    manual = float(cfg.get("jpy_rub_manual") or 0)
    if manual > 0:
        rates["JPY"] = manual
        source += ", иена: вручную"
    return rates, source
