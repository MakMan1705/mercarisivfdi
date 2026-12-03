"""Автоматический сбор цен объявлений на других площадках (Avito, Vestiaire Collective, Grailed).

Это best-effort: у этих сайтов нет открытого API, а защита от роботов может отвечать отказом (403, капча).
В таком случае возвращается понятная ошибка, а цену можно вписать вручную. Taobao автоматически недоступен
(вход в аккаунт + капча). Это цены ПРЕДЛОЖЕНИЯ в объявлениях, а не цены завершённых продаж.
"""
import html as htmllib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import analysis
from cache import TTLCache

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
CURRENCY = {"avito": "RUB", "vestiaire": "EUR", "taobao": "CNY", "grailed": "USD", "vinted": "EUR"}
SEASON_RE = re.compile(r"^\d{2}(ss|aw|fw)$|^(ss|aw|fw)\d{2,4}$", re.I)
_cache = TTLCache(500)


class PlatformError(RuntimeError):
    pass


def _request(url, data=None, headers=None, timeout=10):
    h = {"User-Agent": UA, "Accept-Language": "ru,en;q=0.8", "Accept": "*/*"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        code = e.code
        e.close()
        if code in (401, 403, 429):
            raise PlatformError(f"HTTP {code}: сайт блокирует автоматические запросы")
        raise PlatformError(f"HTTP {code}")
    except Exception as e:
        raise PlatformError(f"нет связи: {e}")


# ---------------------------------------------------------------- Avito
_AV_TITLE = re.compile(r'itemprop="name"[^>]*>([^<]+)<')
_AV_PRICE_A = re.compile(r'itemprop="price"[^>]*content="([\d.]+)"')
_AV_PRICE_B = re.compile(r'content="([\d.]+)"[^>]*itemprop="price"')


def parse_avito(page):
    low = page.lower()
    if "captcha" in low or "доступ ограничен" in low or "firewall" in low:
        raise PlatformError("Avito показал защиту от роботов (капча)")
    out = []
    for block in page.split('data-marker="item"')[1:]:
        t = _AV_TITLE.search(block)
        p = _AV_PRICE_A.search(block) or _AV_PRICE_B.search(block)
        if t and p:
            out.append((htmllib.unescape(t.group(1)).strip(), float(p.group(1))))
    return out


def fetch_avito(query):
    return parse_avito(_request("https://www.avito.ru/all?" + urllib.parse.urlencode({"q": query})))


# ---------------------------------------------------------------- Vestiaire Collective
def parse_vestiaire(data):
    items = data.get("items") or (data.get("data") or {}).get("items") or []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        brand = it.get("brand")
        brand = brand.get("name") if isinstance(brand, dict) else brand
        title = " ".join(str(x) for x in (brand, it.get("name")) if x)
        price = it.get("price")
        if isinstance(price, dict):
            value = price.get("cents")
            value = value / 100.0 if isinstance(value, (int, float)) else price.get("amount")
        else:
            value = price
        try:
            value = float(value)
        except (TypeError, ValueError):
            continue
        if title and value > 0:
            out.append((title, value))
    return out


def fetch_vestiaire(query):
    body = json.dumps({
        "pagination": {"offset": 0, "limit": 48},
        "fields": ["name", "brand", "price", "link", "sold"],
        "q": query, "sortBy": "relevance",
        "locale": {"country": "RU", "currency": "EUR", "language": "en", "sizeType": "EU"},
    }).encode()
    raw = _request("https://search.vestiairecollective.com/v1/product/search", data=body,
                   headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        return parse_vestiaire(json.loads(raw))
    except ValueError:
        raise PlatformError("неожиданный ответ сайта")


# ---------------------------------------------------------------- Grailed
# Поиск Grailed работает через Algolia, но у сайта нет открытого API, а ключ доступа я проверить не смог, поэтому
# в код он не вшит. Если вы знаете рабочие параметры, задайте переменные окружения GRAILED_ALGOLIA_APP, GRAILED_ALGOLIA_KEY,
# GRAILED_ALGOLIA_INDEX: тогда цены соберутся автоматически. Без них Grailed работает через готовую ссылку поиска и ручной ввод цены.
def _grailed_conf():
    return (os.environ.get("GRAILED_ALGOLIA_APP", ""), os.environ.get("GRAILED_ALGOLIA_KEY", ""),
            os.environ.get("GRAILED_ALGOLIA_INDEX", "Listing_production"))


def parse_grailed(data):
    out = []
    for h in (data.get("hits") or []):
        if not isinstance(h, dict):
            continue
        designers = h.get("designer_names") or h.get("designers") or ""
        if isinstance(designers, list):
            designers = " ".join(str(d.get("name", d)) if isinstance(d, dict) else str(d) for d in designers)
        title = " ".join(str(x) for x in (designers, h.get("title")) if x)
        try:
            price = float(h.get("price"))
        except (TypeError, ValueError):
            continue
        if title and price > 0:
            out.append((title, price))
    return out


def fetch_grailed(query):
    app, key, index = _grailed_conf()
    if not (app and key):
        raise PlatformError("у Grailed нет открытого API: цену впишите вручную (или задайте GRAILED_ALGOLIA_APP/KEY на сервере)")
    body = json.dumps({"query": query, "hitsPerPage": 60, "page": 0}).encode()
    raw = _request(f"https://{app.lower()}-dsn.algolia.net/1/indexes/{index}/query", data=body,
                   headers={"Content-Type": "application/json", "X-Algolia-Application-Id": app, "X-Algolia-API-Key": key,
                            "Accept": "application/json"})
    try:
        return parse_grailed(json.loads(raw))
    except ValueError:
        raise PlatformError("неожиданный ответ Grailed")


# ---------------------------------------------------------------- Vinted
# У Vinted нет открытого API: сайт отдаёт каталог JSON-ом только с сессионной cookie, которую выдаёт главная страница, и может
# закрывать доступ защитой от роботов. Домен задаётся VINTED_DOMAIN (только площадки в евро: vinted.fr, .de, .es, .it, .nl, .lt, .at, .be).
def parse_vinted(data):
    out = []
    for it in (data.get("items") or []):
        if not isinstance(it, dict):
            continue
        title = " ".join(str(x) for x in (it.get("brand_title"), it.get("title")) if x)
        price = it.get("price")
        if isinstance(price, dict):
            price = price.get("amount")
        try:
            value = float(price)
        except (TypeError, ValueError):
            continue
        if title and value > 0:
            out.append((title, value))
    return out


def fetch_vinted(query):
    import http.cookiejar
    domain = os.environ.get("VINTED_DOMAIN", "www.vinted.fr")
    if not re.fullmatch(r"www\.vinted\.(fr|de|es|it|nl|lt|at|be)", domain):
        raise PlatformError("VINTED_DOMAIN должен быть сайтом Vinted в евро (например, www.vinted.fr)")
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    headers = {"User-Agent": UA, "Accept-Language": "en,fr;q=0.8"}

    def get(url, extra=None):
        req = urllib.request.Request(url, headers=dict(headers, **(extra or {})))
        try:
            with opener.open(req, timeout=10) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            code = e.code
            e.close()
            if code in (401, 403, 429):
                raise PlatformError(f"HTTP {code}: Vinted блокирует автоматические запросы")
            raise PlatformError(f"HTTP {code}")
        except Exception as e:
            raise PlatformError(f"нет связи: {e}")

    get(f"https://{domain}/", {"Accept": "text/html"})
    url = f"https://{domain}/api/v2/catalog/items?" + urllib.parse.urlencode({"search_text": query, "per_page": 48, "order": "relevance"})
    raw = get(url, {"Accept": "application/json, text/plain, */*"})
    try:
        return parse_vinted(json.loads(raw))
    except ValueError:
        raise PlatformError("неожиданный ответ сайта (возможно, нужна проверка «я не робот»)")


def fetch_taobao(query):
    raise PlatformError("Taobao требует вход в аккаунт и защищён капчей: автоматически цену не получить, впишите её вручную")


FETCHERS = {"avito": fetch_avito, "vestiaire": fetch_vestiaire, "vinted": fetch_vinted, "grailed": fetch_grailed, "taobao": fetch_taobao}


# ---------------------------------------------------------------- фильтрация и статистика
def required_words(query):
    """Слова запроса, которые обязаны встретиться в названии объявления (сезоны вроде 04AW не требуем)."""
    return [w.lower() for w in re.findall(r"[A-Za-z]{3,}[A-Za-z0-9]*", query) if not SEASON_RE.match(w)]


def summarize(listings, query, min_count=3):
    """Оставляет объявления, где есть все слова запроса, и считает медиану цен."""
    words = required_words(query)
    if not words:
        raise PlatformError("в названии лота нет латиницы (бренда), по которой можно искать")
    prices = [p for title, p in listings if all(w in title.lower() for w in words)]
    if len(prices) < min_count:
        raise PlatformError(f"найдено мало подходящих объявлений ({len(prices)} из {len(listings)}), нужно минимум {min_count}")
    return {"median": analysis.trimmed_median(prices), "count": len(prices), "min": min(prices), "max": max(prices)}


def collect(pid, query):
    """Цена по площадке: {'id','ok','cur','median','count','min','max','error'}; результаты кэшируются на 6 часов."""
    base = {"id": pid, "cur": CURRENCY.get(pid, ""), "ok": False, "error": ""}
    key = (pid, query)
    hit = _cache.get(key)
    if hit is not None:
        return dict(base, **hit)
    fetcher = FETCHERS.get(pid)
    try:
        if not fetcher:
            raise PlatformError("площадка не поддерживается")
        res = dict(summarize(fetcher(query), query), ok=True)
        ttl = 6 * 3600
    except PlatformError as e:
        res, ttl = {"ok": False, "error": str(e)}, 600
    _cache.set(key, res, ttl)
    return dict(base, **res)


def collect_many(requests):
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(lambda r: collect(r["id"], r["query"]), requests))
