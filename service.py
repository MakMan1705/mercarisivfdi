"""Логика приложения: поиск, карточка лота, продавцы, архивные находки, рекомендации, импорт."""
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import base64
import functools
import json

import analysis
import archive
import config
import glossary
import knowledge
import market
import mercari
import platforms
import rates
import shipping
import translate
from cache import TTLCache

_cache = TTLCache(800)
_clients = {}
_clients_lock = threading.Lock()
_sold_pool_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mercari-sold")
_sold_pool_pending = set()
_sold_pool_lock = threading.Lock()
ID_RE = re.compile(r"m\d{9,14}|mdemo\d+")
SORTS = ("relevance", "new", "oldest", "cheap", "expensive", "popular")


def get_client(cfg):
    mode = cfg["mode"]
    with _clients_lock:
        if mode not in _clients:
            _clients[mode] = mercari.LiveClient() if mode == "live" else mercari.DemoClient()
        return _clients[mode]


def clean_filters(f):
    f = f if isinstance(f, dict) else {}

    def num(v):
        try:
            n = int(float(v))
            return n if 0 < n < 100_000_000 else None
        except (TypeError, ValueError):
            return None

    def pick(key, allowed):
        v = str(f.get(key) or "")
        return v if v in allowed else ""

    conds = [c for c in (f.get("conditions") or []) if isinstance(c, int) and 1 <= c <= 6]
    group_ids = {g for g, _ in knowledge.GROUPS}
    return {
        "status": "sold" if f.get("status") == "sold" else "on_sale",
        "sort": f.get("sort") if f.get("sort") in SORTS else "new",
        "price_min": num(f.get("price_min")), "price_max": num(f.get("price_max")),
        "conditions": conds, "shipping": "free" if f.get("shipping") == "free" else "any",
        "exclude": str(f.get("exclude") or "")[:100],
        "brand": pick("brand", knowledge.BRANDS), "designer": pick("designer", knowledge.DESIGNERS),
        "designer_brand": pick("designer_brand", knowledge.BRANDS), "loose": bool(f.get("loose")),
        "cat": pick("cat", knowledge.CATS), "group": pick("group", group_ids), "size": pick("size", knowledge.SIZES),
        "color": pick("color", {c for c, _, _ in knowledge.COLORS}), "dept": pick("dept", ("m", "w")),
        "collection": pick("collection", knowledge.COLLECTION_BY_ID),
        "show": pick("show", knowledge.SHOW_KEYS),
    }


def _load_sold_pool(client, key, query):
    try:
        items, _ = client.search(query, status="sold", sort="new", page_size=60)
        _cache.set(key, analysis.prepare_pool(items), 6 * 3600)
    except mercari.MercariError:
        # Не кэшируем временные сетевые ошибки: следующий поиск сможет повторить попытку.
        pass
    finally:
        with _sold_pool_lock:
            _sold_pool_pending.discard(key)


def sold_pool(client, mode, query, wait=True):
    """Кэш проданных лотов. Для выдачи запускает холодную загрузку в фоне."""
    key = ("sold", mode, query)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    if not wait:
        with _sold_pool_lock:
            if key not in _sold_pool_pending:
                _sold_pool_pending.add(key)
                _sold_pool_executor.submit(_load_sold_pool, client, key, query)
        return []
    _load_sold_pool(client, key, query)
    return _cache.get(key) or []


_analyze = functools.lru_cache(maxsize=8192)(knowledge.analyze)


def decorate(item, pool, cfg, rate):
    a = _analyze(item["name"])
    ship = shipping.estimate(a["weight_g"], cfg)
    ev = analysis.evaluate(item, pool, cfg, rate, ship=ship)
    tag = archive.detect(item["name"])
    ev["archive"] = tag
    ev["fake_risk"] = bool(tag and tag["fake_risk"] and (ev["discount_pct"] or 0) >= 45)
    ev["kb"] = knowledge.public_tag(a)
    ev["ship"] = {k: ship[k] for k in ("rub", "low", "high", "kg", "weight_g")}
    if cfg["translate_provider"] == "glossary":
        ev["name_tr"] = glossary.translate(item["name"], cfg["translate_target"] == "ru")
    return ev


def meta(cfg, body=None):
    rts, source = rates.get_rates(cfg)
    return {"rates": rts, "rate_source": source, "mode": cfg["mode"], "defaults": config.DEFAULTS,
            "presets": archive.public_presets(), "conditions": {str(k): v for k, v in mercari.CONDITIONS.items()},
            "forced_mode": os.environ.get("FORCE_MODE", ""), "kb": knowledge.public_kb(), "shipping": shipping.public_info()}


def _enc(obj):
    return base64.urlsafe_b64encode(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()).decode()


def _dec(token):
    try:
        obj = json.loads(base64.urlsafe_b64decode(str(token or "").encode() + b"==").decode())
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def build_queries(q, f):
    """Запросы к Mercari: бренд, дизайнер и категория превращаются в ключевые слова (ID категорий Mercari не проверены)."""
    cat_q = knowledge.CAT_Q.get(f["cat"], "")
    if not cat_q and f["group"]:
        cat_q = ""
    if f["collection"]:
        base = knowledge.collection_queries(knowledge.COLLECTION_BY_ID[f["collection"]])
    elif f["designer"]:
        base = knowledge.designer_queries(f["designer"], f["designer_brand"] or f["brand"])
    elif f["brand"]:
        base = knowledge.brand_queries(f["brand"])
    else:
        base = []
    if f["show"]:                       # конкретный показ: добавляем сезон в запрос (04AW), чтобы выдача была по нему
        yy, se = f["show"][2:][-2:], f["show"][:2]
        base = [f"{b} {yy}{se}" for b in (base[:3] or [""])] + base[:2]
    qs = []
    if base:
        for b in base:
            if cat_q:
                qs.append(f"{b} {cat_q}")
        for b in base:
            qs.append(f"{b} {q}".strip() if q else b)
    else:
        qs.append(f"{q} {cat_q}".strip() if q and cat_q else (q or cat_q))
    return list(dict.fromkeys(qs))[:8] or [""]


def passes_kb(a, f):
    """Фильтры по определённым из названия признакам: бренд, дизайнер, категория, размер, цвет, отдел."""
    if f["brand"] and f["brand"] not in a["brands"]:
        return False
    if f["designer"] and not knowledge.passes_designer(a, f["designer"], f["designer_brand"] or f["brand"], loose=f["loose"]):
        return False
    if f["collection"] and not knowledge.passes_collection(a, knowledge.COLLECTION_BY_ID[f["collection"]], loose=f["loose"]):
        return False
    if f["show"] and not any(x["season"] == f["show"] and (not f["designer"] or x["designer_id"] == f["designer"]) for x in a["shows"]):
        return False
    if f["cat"] and a["cat"] != f["cat"]:
        return False
    if f["group"] and (not a["cat"] or knowledge.CATS[a["cat"]]["group"] != f["group"]):
        return False
    if f["size"] and a["size"] != f["size"]:
        return False
    if f["color"] and a["color"] != f["color"]:
        return False
    if f["dept"] == "w" and a["dept"] != "w":
        return False
    if f["dept"] == "m" and a["dept"] == "w":
        return False
    return True


KB_FILTERS = ("brand", "designer", "collection", "cat", "group", "size", "color", "dept", "show")
SORT_KEY = {"new": ("created_ts", True), "oldest": ("created_ts", False), "cheap": ("price_jpy", False),
            "expensive": ("price_jpy", True), "popular": ("likes", True)}


def search_page(cfg, q, f, token="", seller_id="", want=24, budget_s=14, exclude_id="", rank_name=""):
    """Одна «страница» бесконечной выдачи. Курсор хранит позицию в каждом запросе, поэтому подгрузка не кончается,
    пока Mercari отдаёт лоты. Если фильтры по бренду/дизайнеру отсеивают много лотов, берутся следующие страницы."""
    client = get_client(cfg)
    cur = _dec(token)
    queries = build_queries(q, f)
    pos = cur["p"] if cur and isinstance(cur.get("p"), dict) else {x: "" for x in queries}
    use_kb = any(f[k] for k in KB_FILTERS)
    out, seen, started, errors, calls = [], set(), time.time(), [], 0
    srv = dict(f)
    while len(out) < want and time.time() - started < budget_s:
        pending = [x for x in queries if pos.get(x) is not None][:3]
        if not pending or calls >= 12:
            break
        for x in pending:
            calls += 1
            try:
                items, nxt = client.search(x, status=f["status"], sort=f["sort"], page_token=pos.get(x, ""),
                                           page_size=60, filters=srv, seller_id=seller_id)
            except mercari.MercariError as e:
                errors.append(str(e))
                pos[x] = None
                continue
            pos[x] = nxt or None
            for it in items:
                if it["id"] in seen or it["id"] == exclude_id:
                    continue
                seen.add(it["id"])
                if use_kb and not passes_kb(_analyze(it["name"]), f):
                    continue
                out.append(it)
    if errors and not out and all(pos.get(x) is None for x in queries):
        raise mercari.MercariError(errors[0])
    if rank_name:
        t = analysis.tokens(rank_name)
        out.sort(key=lambda i: -analysis.jaccard(t, analysis.tokens(i["name"])))
    elif f["sort"] in SORT_KEY:
        key, rev = SORT_KEY[f["sort"]]
        out.sort(key=lambda i: i.get(key) or 0, reverse=rev)
    nxt = _enc({"p": pos}) if any(v is not None for v in pos.values()) else ""
    return out, nxt, errors


def search(cfg, body):
    q = str(body.get("q") or "").strip()[:100]
    f = clean_filters(body.get("filters"))
    client = get_client(cfg)
    items, nxt, errors = search_page(cfg, q, f, str(body.get("token") or "")[:3000])
    rate = rates.get_rates(cfg)[0]["JPY"]
    pool, note = [], ""
    pq = q or (build_queries(q, f)[0] if any(f[k] for k in KB_FILTERS) else "")
    if pq and f["status"] == "on_sale":
        # Не блокируем первую отрисовку выдачи дополнительным запросом за проданными лотами.
        # При следующем запросе/обновлении аналитика уже возьмётся из шестичасового кэша.
        pool = sold_pool(client, cfg["mode"], pq, wait=False)
    if errors and items:
        note = note or ("Часть запросов не загрузилась: " + errors[0])
    return {"items": [decorate(i, pool, cfg, rate) for i in items], "next": nxt, "note": note}


def page_info(cfg, body):
    """Страница бренда / дизайнера / подборки: описание, периоды, источники."""
    kind, pid = str(body.get("kind") or ""), str(body.get("id") or "")
    if kind == "brand" and pid in knowledge.BRANDS:
        b = knowledge.BRANDS[pid]
        eras = [{"designer": d["name"], "ru": d["ru"], "id": d["id"], "from": e["from"], "to": e["to"], "role": e["role"], "conf": e["conf"],
                 "sources": e["sources"]}
                for d in knowledge.DESIGNERS.values() for e in d["eras"] if pid in e["brands"]]
        eras.sort(key=lambda e: e["from"])
        return {"kind": kind, "id": pid, "title": b["name"], "eras": eras, "filters": {"brand": pid}}
    if kind == "designer" and pid in knowledge.DESIGNERS:
        d = knowledge.DESIGNERS[pid]
        eras = [{"brand_id": e["brands"][0], "brand": knowledge.BRANDS[e["brands"][0]]["name"], "from": e["from"], "to": e["to"], "role": e["role"],
                 "conf": e["conf"], "sources": e["sources"], "founder": e["founder"],
                 "shows": knowledge.shows_of(pid, e["brands"][0])} for e in d["eras"]]
        return {"kind": kind, "id": pid, "title": d["name"], "ru": d["ru"], "eras": eras, "filters": {"designer": pid}}
    if kind == "collection" and pid in knowledge.COLLECTION_BY_ID:
        c = knowledge.COLLECTION_BY_ID[pid]
        return {"kind": kind, "id": pid, "title": c["title"], "about": c["about"], "label": c["label"], "filters": {"collection": pid}}
    raise ValueError("страница не найдена")


TABS = (("similar", "Похожие товары"), ("seller", "Другие лоты продавца"), ("brand", "Этот бренд"), ("designer", "Этот дизайнер"),
        ("cat", "Эта категория"))


def similar(cfg, body):
    """Вкладки «похожие товары» как на Mercari: похожие по названию, другие лоты продавца, бренд, дизайнер, категория."""
    tab = str(body.get("tab") or "similar")
    name = str(body.get("name") or "")[:300]
    iid = str(body.get("id") or "")[:40]
    sid = str(body.get("seller_id") or "")[:40]
    if not name:
        raise ValueError("не указано название лота")
    a = _analyze(name)
    f = clean_filters({"sort": "new"})
    q, seller_id, rank = "", "", ""
    if tab == "seller":
        if not sid:
            raise ValueError("продавец неизвестен")
        seller_id = sid
    elif tab == "brand":
        if not a["brand"]:
            raise ValueError("бренд не определён")
        f["brand"] = a["brand"]
        rank = name
    elif tab == "designer":
        if not a["designers"]:
            raise ValueError("дизайнер не определён")
        d = a["designers"][0]
        f["designer"], f["designer_brand"] = d["id"], d["brand_id"]
        rank = name
    elif tab == "cat":
        if not a["cat"]:
            raise ValueError("категория не определена")
        f["cat"] = a["cat"]
        if a["brand"]:
            f["brand"] = a["brand"]
        rank = name
    else:
        q = analysis.query_from_title(name, 3)
        rank = name
    items, nxt, _ = search_page(cfg, q, f, str(body.get("token") or "")[:3000], seller_id=seller_id, want=18, budget_s=10,
                                exclude_id=iid, rank_name=rank)
    rate = rates.get_rates(cfg)[0]["JPY"]
    return {"items": [decorate(i, [], cfg, rate) for i in items], "next": nxt, "tab": tab}


def _clean_hint(h):
    h = h if isinstance(h, dict) else {}

    def to_int(v):
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0

    return {"name": str(h.get("name") or "")[:300], "price_jpy": to_int(h.get("price_jpy")),
            "thumb": str(h.get("thumb") or "")[:800], "status": "sold" if h.get("status") == "sold" else "on_sale",
            "created_ts": to_int(h.get("created_ts"))}


def item(cfg, body):
    iid = str(body.get("id") or "")[:40]
    if not iid:
        raise ValueError("не указан id лота")
    hint = _clean_hint(body.get("hint"))
    client = get_client(cfg)
    error = ""
    try:
        d = client.item_detail(iid)
    except mercari.MercariError as e:
        if not hint["name"]:
            raise
        error = str(e)
        d = {"id": iid, "name": hint["name"], "price_jpy": hint["price_jpy"], "description": "",
             "photos": [hint["thumb"]] if hint["thumb"] else [], "thumb": hint["thumb"], "status": hint["status"],
             "condition": "", "likes": 0, "comments": 0, "shipping_payer": "", "category": "", "brand": "",
             "created_ts": hint["created_ts"], "url": mercari.ITEM_URL.format(iid), "seller": {}}
    rts, _ = rates.get_rates(cfg)
    rate = rts["JPY"]
    query = analysis.query_from_title(d["name"])
    pool, candidates = [], []
    if query:
        try:
            pool = sold_pool(client, cfg["mode"], query)
        except mercari.MercariError:
            pass
        try:
            candidates, _ = client.search(query, "on_sale", "new", page_size=60)
        except mercari.MercariError:
            pass
    base = {k: d[k] for k in ("id", "name", "price_jpy", "created_ts", "status", "thumb", "url")}
    ev = decorate(base, pool, cfg, rate)
    similar = [decorate(c, pool, cfg, rate) for c in analysis.rank_similar(d["name"], candidates, iid)]
    seller = dict(d.get("seller") or {})
    texts, tr_error = translate.translate_many(
        [d["name"], d.get("description", ""), seller.get("intro", ""), d.get("condition", ""),
         d.get("category", ""), d.get("shipping_payer", "")], cfg)
    ev["name_tr"] = texts[0] if cfg["translate_provider"] != "off" else ""
    seller["intro_tr"] = texts[2]
    tag = ev["archive"]
    a = _analyze(d["name"])
    return {
        "item": ev,
        "kb_full": {"designers": a["designers"], "shows": a.get("shows", []), "weight_note": a["weight_note"], "years": a["years"]},
        "ship": shipping.estimate(a["weight_g"], cfg),
        "detail": {k: d.get(k, "") for k in ("description", "photos", "condition", "likes", "comments",
                                              "shipping_payer", "category", "brand")} | {
            "seller": seller, "description_tr": texts[1], "condition_tr": texts[3], "category_tr": texts[4],
            "shipping_tr": texts[5]},
        "similar": similar,
        "platforms": platforms.build(d["name"], archive.BY_ID[tag["preset"]]["latin"] if tag else None),
        "rates": rts, "fee_pct": cfg["resale_fee_pct"], "multiplier": cfg["resale_multiplier"],
        "partial": bool(error), "error": error, "tr_error": tr_error or "",
    }


def seller(cfg, body):
    sid = str(body.get("id") or "")[:40]
    if not sid:
        raise ValueError("не указан id продавца")
    client = get_client(cfg)
    profile = client.seller_profile(sid)
    rate = rates.get_rates(cfg)[0]["JPY"]
    note, items, nxt = "", [], ""
    try:
        items, nxt = client.search("", "on_sale", "new", page_size=60, seller_id=sid)
    except mercari.MercariError as e:
        note = "Список лотов продавца не загружен: " + str(e)
    intro_tr, _ = translate.translate_many([profile.get("intro", "")], cfg)
    profile = dict(profile, intro_tr=intro_tr[0])
    return {"profile": profile, "items": [decorate(i, [], cfg, rate) for i in items], "next": nxt, "note": note}


def _archive_query_data(client, mode, q):
    key = ("aq", mode, q)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    found = {}
    for sort in ("new", "cheap"):
        items, _ = client.search(q, "on_sale", sort, page_size=60)
        found.update({i["id"]: i for i in items})
    data = (list(found.values()), sold_pool(client, mode, q))
    _cache.set(key, data, 20 * 60)
    return data


ARCHIVE_SORTS = ("profit", "discount", "roi", "new", "cheap")
ARCHIVE_BATCH_S = 20      # секунд на одну порцию (дальше подгрузка по токену)
ARCHIVE_BATCH_N = 10      # порция считается готовой, когда набрано столько находок


def _archive_num(body, key, default, lo, hi):
    try:
        return max(lo, min(hi, int(float(body.get(key)))))
    except (TypeError, ValueError):
        return default


def archive_plan(body):
    """Список пар (линия, запрос): по одному запросу с каждой линии по кругу, чтобы первая порция была разнообразной."""
    pid = str(body.get("preset") or "")
    did = str(body.get("designer") or "")
    dbrand = str(body.get("designer_brand") or "")
    presets = archive.PRESETS
    if pid:
        presets = [archive.BY_ID[pid]] if pid in archive.BY_ID else []
    elif did:
        presets = [p for p in presets if p.get("designer") == did and (not dbrand or p.get("dbrand") == dbrand)]
    cat = str(body.get("cat") or "")
    cat_q = knowledge.CAT_Q.get(cat, "") if cat in knowledge.CATS else ""
    pairs = []
    depth = max((len(p["queries"]) for p in presets), default=0)
    for i in range(depth):
        for p in presets:
            if i < len(p["queries"]):
                q = p["queries"][i]
                pairs.append((p, (q + " " + cat_q).strip() if cat_q and i == 0 else q))
    return pairs


def archive_deals(cfg, body, budget_s=ARCHIVE_BATCH_S):
    """Архивные вещи (по линии/эпохе), выставленные заметно дешевле рынка, с ожидаемой прибылью.

    Фильтры (body): preset | designer+designer_brand, cat, year, min_discount, min_profit, max_price (в рублях),
    sort (profit|discount|roi|new|cheap), hide_fake, require_era, allow_low. Поиск идёт порциями:
    ответ содержит next — токен для следующей порции (сортировка действует внутри порции).
    """
    pairs = archive_plan(body)
    state = _dec(body.get("token")) or {}
    idx = max(0, min(len(pairs), int(state.get("i") or 0)))
    min_disc = _archive_num(body, "min_discount", cfg["min_discount_pct"], 0, 95)
    min_profit = _archive_num(body, "min_profit", cfg["min_profit_rub"], -10_000_000, 10_000_000)
    max_price = _archive_num(body, "max_price", 0, 0, 100_000_000)
    year = _archive_num(body, "year", 0, 0, 2030)
    cat = str(body.get("cat") or "")
    sort = str(body.get("sort") or "profit")
    sort = sort if sort in ARCHIVE_SORTS else "profit"
    require_era = bool(body.get("require_era")) or cfg["archive_require_era"]
    hide_fake, allow_low = bool(body.get("hide_fake")), bool(body.get("allow_low"))
    client = get_client(cfg)
    rate = rates.get_rates(cfg)[0]["JPY"]
    started, errors, checked, deals, scanned = time.time(), [], [], [], 0
    seen = set()
    while idx < len(pairs):
        if checked and (time.time() - started > budget_s or len(deals) >= ARCHIVE_BATCH_N):
            break
        p, q = pairs[idx]
        idx += 1
        try:
            items, pool = _archive_query_data(client, cfg["mode"], q)
        except mercari.MercariError as e:
            errors.append(f"{q}: {e}")
            continue
        checked.append(q)
        for it in items:
            scanned += 1
            if it["id"] in seen:
                continue
            tag = archive.detect(it["name"])
            if not tag or tag["preset"] != p["id"] or (require_era and not tag["era_evidence"]):
                continue
            if year and year not in tag["years"]:
                continue
            ev = decorate(it, pool, cfg, rate)
            if cat and (ev["kb"]["cat"] or "") != cat:
                continue
            if ev["market_jpy"] is None or (ev["confidence"] == "низкая" and not allow_low):
                continue
            if ev["age_days"] is not None and ev["age_days"] < cfg["archive_min_age_days"]:
                continue
            if ev["discount_pct"] < min_disc or ev["profit_rub"] < min_profit:
                continue
            if max_price and ev["price_rub"] > max_price:
                continue
            if hide_fake and ev["fake_risk"]:
                continue
            seen.add(it["id"])
            deals.append(ev)
    keys = {"profit": lambda d: -d["profit_rub"], "discount": lambda d: -d["discount_pct"], "roi": lambda d: -(d["roi_pct"] or 0),
            "new": lambda d: d["age_days"] if d["age_days"] is not None else 10 ** 6, "cheap": lambda d: d["price_jpy"]}
    deals.sort(key=keys[sort])
    return {"items": deals, "next": _enc({"i": idx}) if idx < len(pairs) else "", "checked": checked, "errors": errors[:5],
            "scanned": scanned, "lines": len({p["id"] for p, _ in pairs}), "progress": [idx, len(pairs)]}


def translate_texts(cfg, body):
    texts = [str(t)[:500] for t in (body.get("texts") or [])][:80]
    out, error = translate.translate_many(texts, cfg)
    return {"texts": out, "error": error or ""}


def import_items(cfg, body):
    """Импорт избранного: из вставленных ссылок/ID лотов Mercari."""
    ids = list(dict.fromkeys(ID_RE.findall(str(body.get("text") or "")[:20000])))[:40]
    if not ids:
        raise ValueError("Не нашёл ID лотов (вида m12345678901) в вставленном тексте")
    client = get_client(cfg)
    rate = rates.get_rates(cfg)[0]["JPY"]
    items, errors = [], []
    for iid in ids:
        try:
            d = client.item_detail(iid)
            base = {k: d[k] for k in ("id", "name", "price_jpy", "created_ts", "status", "thumb", "url")}
            items.append(decorate(base, [], cfg, rate))
        except mercari.MercariError as e:
            errors.append(f"{iid}: {e}")
            if len(errors) >= 3 and not items:
                break
    return {"items": items, "found": len(ids), "errors": errors[:5]}


def market_prices(cfg, body):
    """Автоматические цены объявлений на других площадках (Avito, Vestiaire; Taobao вручную)."""
    reqs = []
    for p in (body.get("platforms") or [])[:5]:
        if isinstance(p, dict) and p.get("id") in market.FETCHERS and str(p.get("query") or "").strip():
            reqs.append({"id": p["id"], "query": str(p["query"]).strip()[:100]})
    return {"results": market.collect_many(reqs)}


def covers(cfg, body):
    """Обложки подборок/дизайнеров для плиток на главной: 4 фото лотов по фильтру (кэш 30 минут)."""
    kind, pid = str(body.get("kind") or "collection"), str(body.get("id") or "")
    f = clean_filters({"sort": "new"})
    if kind == "collection" and pid in knowledge.COLLECTION_BY_ID:
        f["collection"] = pid
    elif kind == "designer" and pid in knowledge.DESIGNERS:
        f["designer"] = pid
    elif kind == "brand" and pid in knowledge.BRANDS:
        f["brand"] = pid
    else:
        raise ValueError("неизвестная подборка")
    key = ("cover", cfg["mode"], kind, pid)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    items, _, errors = search_page(cfg, "", f, "", want=4, budget_s=8)
    res = {"items": [{"id": i["id"], "thumb": i["thumb"], "name": i["name"]} for i in items if i.get("thumb")][:4], "kind": kind, "id": pid}
    if res["items"] or not errors:
        _cache.set(key, res, 30 * 60)
    return res
