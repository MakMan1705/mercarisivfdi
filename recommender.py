"""Рекомендации. Устроены по приёмам маркетплейсов (Mercari, Vinted и исследования по C2C-площадкам):

* сигналы: избранное, просмотры, переход на Mercari, поисковые запросы, «не интересно», выбранные интересы;
* признаки лота, а не его ID (в C2C каждый лот уникален и живёт дни): бренд, архивная линия, категория, эпоха,
  ценовая полоса, продавец, ключевые слова; сигналы затухают со временем (полураспад 21 день);
* кандидаты из нескольких источников (бренды профиля, запросы, названия избранного, архивные линии);
* ранжирование: близость к интересам + выгода относительно рынка + свежесть (долго висящие лоты не поднимаются)
  + попадание в привычную цену; затем разнообразие (не больше 3 лотов одного продавца) и «исследование»;
* объяснение «почему показано», «полки» как на маркетплейсах и холодный старт через выбор интересов.
"""
import math
import statistics
import time
from collections import defaultdict

import accounts
import analysis
import archive
import glossary
import mercari
import rates
import service
from cache import TTLCache

DAY = 86400
HALF_LIFE_DAYS = 21.0
EVENT_WEIGHT = {"favorite": 3.0, "open": 2.0, "view": 1.0, "search": 1.5, "interest": 4.0, "hide": -3.0}
KIND_WEIGHT = {"brand": 1.0, "line": 1.0, "cat": 0.8, "era": 0.6, "seller": 0.7, "band": 0.4, "word": 0.25}
COLD_THRESHOLD = 1.5
BUDGET_SECONDS = 25
_cand_cache = TTLCache(300)

CATEGORIES = [  # порядок важен: «Tシャツ» раньше «シャツ»
    ("tee", ["tシャツ", "t-shirt", "tee "], "футболки", "Tシャツ"),
    ("jacket", ["ジャケット", "ブルゾン", "ライダース", "jacket", "blouson", "rider", "パーカー", "parka"], "куртки", "ジャケット"),
    ("coat", ["コート", "coat"], "пальто", "コート"),
    ("pants", ["パンツ", "デニム", "ジーンズ", "pants", "denim", "jeans", "trousers"], "брюки и джинсы", "パンツ"),
    ("shirt", ["シャツ", "shirt"], "рубашки", "シャツ"),
    ("knit", ["ニット", "セーター", "knit", "sweater"], "трикотаж", "ニット"),
    ("shoes", ["ブーツ", "スニーカー", "シューズ", "boots", "sneaker", "shoes"], "обувь", "ブーツ"),
    ("bag", ["バッグ", "bag", "ボストン"], "сумки", "バッグ"),
    ("accessory", ["ネクタイ", "ベルト", "財布", "tie", "belt", "wallet"], "аксессуары", "ネクタイ"),
    ("music", ["レコード", "アナログ", "vinyl", "lp "], "пластинки", "レコード"),
]
CAT_LABEL = {c[0]: c[2] for c in CATEGORIES}
CAT_JP = {c[0]: c[3] for c in CATEGORIES}
STOP_WORDS = {"size", "new", "used", "from", "with", "japan", "mens", "men", "women", "made", "the", "and"}


# ------------------------------------------------------------------ признаки
def _norm(text):
    return glossary.normalize(text).lower()


def _band(price_jpy):
    return "band:%d" % max(0, min(12, int(math.log2(max(price_jpy, 300) / 300.0))))


def text_features(text):
    """Признаки по тексту (названия или поискового запроса): бренд, линия, категория, эпоха, слова."""
    feats, t = [], _norm(text)
    brands = glossary.brands_in(text)
    for b in brands:
        feats.append(("brand:" + b, "brand"))
    tag = archive.detect(text)
    if tag:
        feats.append(("line:" + tag["preset"], "line"))
    for slug, words, _, _ in CATEGORIES:
        if any(w in t for w in words):
            feats.append(("cat:" + slug, "cat"))
            break
    decades = {("1990s" if y < 2000 else "2000s") for y in archive.years_in(t) if 1990 <= y <= 2009}
    for d in sorted(decades):
        feats.append(("era:" + d, "era"))
    brand_words = {w.lower() for b in brands for w in b.split()}
    for w in {w for w in __import__("re").findall(r"[a-z]{4,}", t)} - STOP_WORDS - brand_words:
        feats.append(("word:" + w, "word"))
    return feats


def item_features(item):
    feats = text_features(item.get("name", ""))
    if item.get("price_jpy"):
        feats.append((_band(item["price_jpy"]), "band"))
    if item.get("seller_id"):
        feats.append(("seller:" + str(item["seller_id"]), "seller"))
    return feats


# ------------------------------------------------------------------ профиль
class Profile:
    def __init__(self):
        self.w = defaultdict(float)
        self.prices = []
        self.hidden, self.liked = set(), set()
        self.recent_view = {}       # id -> ts последнего просмотра
        self.searches = []          # свежие запросы, новые первыми
        self.anchors = []           # последние избранные/просмотренные лоты (для «Похоже на…»)
        self.preset_interest = []   # выбранные линии

    def add(self, feats, weight):
        for key, kind in feats:
            self.w[key] += weight * KIND_WEIGHT[kind]

    @property
    def total(self):
        return sum(v for v in self.w.values() if v > 0)

    def top(self, prefix, n=3):
        return [k.split(":", 1)[1] for k, v in sorted(self.w.items(), key=lambda kv: -kv[1]) if k.startswith(prefix) and v > 0.3][:n]


def decay(ts, now):
    return 0.5 ** (max(0.0, now - ts) / DAY / HALF_LIFE_DAYS)


def build_profile(favorites, events, now=None):
    now = now or time.time()
    p = Profile()
    for f in favorites:
        ts = (f.get("saved") or 0) / 1000.0 if (f.get("saved") or 0) > 1e11 else (f.get("saved") or now)
        p.add(item_features(f), EVENT_WEIGHT["favorite"] * decay(ts, now))
        p.liked.add(f["id"])
        if f.get("price_jpy"):
            p.prices.append(f["price_jpy"])
        p.anchors.append((ts, f))
    seen_views = defaultdict(int)
    for e in sorted(events, key=lambda e: e["ts"]):             # старые первыми
        t, item, w = e["type"], e.get("item"), decay(e["ts"], now)
        if t == "search":
            p.add([f for f in text_features(e["query"]) if f[1] != "word"] or text_features(e["query"]), EVENT_WEIGHT["search"] * w)
            p.searches = [q for q in p.searches if q != e["query"]] + [e["query"]]
        elif t == "interest":
            if e.get("query"):
                p.add(text_features(e["query"]), EVENT_WEIGHT["interest"] * w)
            if e.get("preset") in archive.BY_ID:
                p.w["line:" + e["preset"]] += EVENT_WEIGHT["interest"] * w * KIND_WEIGHT["line"]
                if e["preset"] not in p.preset_interest:
                    p.preset_interest.append(e["preset"])
        elif item:
            if t == "hide":
                p.hidden.add(item["id"])
                p.add(item_features(item), EVENT_WEIGHT["hide"] * w)
            else:
                if t == "view":
                    seen_views[item["id"]] += 1
                    p.recent_view[item["id"]] = e["ts"]
                    if seen_views[item["id"]] > 2:               # повторные просмотры одного лота не накручиваем
                        continue
                p.add(item_features(item), EVENT_WEIGHT[t] * w)
                if item.get("price_jpy"):
                    p.prices.append(item["price_jpy"])
                if t in ("view", "open"):
                    p.anchors.append((e["ts"], item))
    p.searches.reverse()
    p.anchors.sort(key=lambda a: -a[0])
    return p


# ------------------------------------------------------------------ оценка кандидата
def affinity(profile, feats):
    pos = neg = 0.0
    for key, _ in feats:
        v = profile.w.get(key, 0.0)
        if v > 0:
            pos += v
        else:
            neg -= v
    return (1 - math.exp(-pos / 4.0)) - 0.8 * (1 - math.exp(-neg / 3.0))


def price_fit(profile, price_jpy):
    if not profile.prices or not price_jpy:
        return 0.5
    med = statistics.median(profile.prices)
    return 1 - min(1.0, abs(math.log(price_jpy / med)) / 1.5)


def freshness(age_days):
    return 0.5 if age_days is None else math.exp(-age_days / 10.0)


def score_item(profile, ev, now):
    feats = item_features(ev)
    aff = affinity(profile, feats)
    value = max(0.0, min(1.0, (ev["discount_pct"] or 0) / 60.0)) if ev["market_jpy"] and ev["confidence"] != "низкая" else 0.0
    s = 0.55 * aff + 0.20 * value + 0.15 * freshness(ev["age_days"]) + 0.10 * price_fit(profile, ev["price_jpy"])
    if ev["id"] in profile.recent_view and now - profile.recent_view[ev["id"]] < 3 * DAY:
        s -= 0.25                                                 # уже смотрели: не показываем первым
    return s, aff, feats


LABELS = {"brand": "бренд, который вам интересен: %s", "line": "архивная линия, которая вам интересна: %s",
          "cat": "вы часто смотрите: %s", "era": "эпоха, как в вашем избранном: %s", "seller": "продавец из вашего избранного/просмотров"}


def explain(profile, feats, ev):
    out, used = [], set()
    for key, kind in sorted(feats, key=lambda f: -profile.w.get(f[0], 0)):
        if kind in used or kind in ("band", "word") or profile.w.get(key, 0) < 0.8:
            continue
        name = key.split(":", 1)[1]
        name = {"line": archive.BY_ID[name]["name"] if name in archive.BY_ID else name, "cat": CAT_LABEL.get(name, name),
                "era": {"1990s": "1990-е", "2000s": "2000-е"}.get(name, name)}.get(kind, name)
        out.append(LABELS[kind] % name if "%s" in LABELS[kind] else LABELS[kind])
        used.add(kind)
        if len(out) == 2:
            break
    if (ev["discount_pct"] or 0) >= 20 and ev["confidence"] != "низкая":
        out.append("дешевле рынка на %d%%" % ev["discount_pct"])
    if ev["age_days"] is not None and ev["age_days"] <= 2:
        out.append("новый лот")
    return ", ".join(out) or "по вашим интересам"


def diversify(scored, n, per_seller=3):
    """Жадный отбор с штрафом за повторы продавца и пары «бренд + категория»."""
    chosen, seller_n, bc_n = [], defaultdict(int), defaultdict(int)
    pool = list(scored)
    while pool and len(chosen) < n:
        best, best_s = None, -9
        for c in pool[:80]:
            sid = c["ev"].get("seller_id") or c["ev"]["id"]
            if seller_n[sid] >= per_seller:
                continue
            bc = tuple(k for k, kd in c["feats"] if kd in ("brand", "cat"))
            s = c["score"] - 0.12 * seller_n[sid] - 0.06 * bc_n[bc]
            if s > best_s:
                best, best_s = c, s
        if best is None:
            break
        pool.remove(best)
        sid = best["ev"].get("seller_id") or best["ev"]["id"]
        seller_n[sid] += 1
        bc_n[tuple(k for k, kd in best["feats"] if kd in ("brand", "cat"))] += 1
        chosen.append(best)
    return chosen


# ------------------------------------------------------------------ кандидаты
def candidate_queries(profile, cold):
    qs = []

    def add(q):
        q = (q or "").strip()
        if q and q.lower() not in [x.lower() for x in qs]:
            qs.append(q)

    if cold:
        presets = profile.preset_interest or [p["id"] for p in archive.PRESETS[:4]]
        for pid in presets[:4]:
            add(archive.BY_ID[pid]["queries"][0])
        return qs[:4]
    cats = profile.top("cat:", 1)
    for b in profile.top("brand:", 2):
        jp = glossary.BRAND_JP.get(b, b)
        add(jp)
        if cats:
            add(jp + " " + CAT_JP[cats[0]])
    for pid in profile.top("line:", 1):
        add(archive.BY_ID[pid]["queries"][0])
    for q in profile.searches[:2]:
        add(q)
    for _, f in profile.anchors[:2]:
        add(analysis.query_from_title(f["name"]))
    return qs[:6]


def fetch_candidates(client, mode, queries, started):
    """Лоты по запросам (кэш 15 минут) и пул проданных для расчёта рынка (только для первых запросов)."""
    cands, partial, errors = {}, False, []
    for i, q in enumerate(queries):
        if cands and time.time() - started > BUDGET_SECONDS:
            partial = True
            break
        key = (mode, q)
        items = _cand_cache.get(key)
        try:
            if items is None:
                items, _ = client.search(q, "on_sale", "new", page_size=40)
                _cand_cache.set(key, items, 15 * 60)
            pool = service.sold_pool(client, mode, q) if i < 4 else []
        except mercari.MercariError as e:
            errors.append(str(e))
            continue
        for it in items:
            cands.setdefault(it["id"], (it, pool))
    return cands, partial, errors


# ------------------------------------------------------------------ главная функция
def interests(profile, n=6):
    out = []
    for kind, prefix, label in (("brand", "brand:", lambda x: x), ("line", "line:", lambda x: archive.BY_ID[x]["name"]),
                                ("cat", "cat:", lambda x: CAT_LABEL.get(x, x)), ("era", "era:", lambda x: {"1990s": "1990-е", "2000s": "2000-е"}.get(x, x))):
        for k in profile.top(prefix, 2):
            out.append({"kind": kind, "label": label(k), "w": round(profile.w[prefix + k], 2)})
    out.sort(key=lambda i: -i["w"])
    return [{"kind": i["kind"], "label": i["label"]} for i in out[:n]]


def _rail(rid, title, subtitle, entries, reason=None):
    items = []
    for c in entries:
        ev = dict(c["ev"])
        ev["reason"] = c.get("reason") or reason or ""
        ev["score"] = round(c["score"], 3)
        items.append(ev)
    return {"id": rid, "title": title, "subtitle": subtitle, "items": items}


def recommend(cfg, user_id, now=None):
    now = now or time.time()
    started = time.time()
    state = accounts.get_state(user_id)
    events = accounts.get_events(user_id)
    profile = build_profile(state["favorites"], events, now)
    for e in events:
        if e["type"] == "hide" and e.get("item"):
            profile.hidden.add(e["item"]["id"])
    cold = profile.total < COLD_THRESHOLD
    client = service.get_client(cfg)
    rate = rates.get_rates(cfg)[0]["JPY"]
    queries = candidate_queries(profile, cold)
    cands, partial, errors = fetch_candidates(client, cfg["mode"], queries, started)

    scored = []
    for iid, (it, pool) in cands.items():
        if iid in profile.hidden or iid in profile.liked:
            continue
        ev = service.decorate(it, pool, cfg, rate)
        s, aff, feats = score_item(profile, ev, now)
        scored.append({"ev": ev, "score": s, "aff": aff, "feats": feats})
    scored.sort(key=lambda c: -c["score"])

    main = diversify(scored, 24)
    for c in main:
        c["reason"] = ("популярная архивная линия, " if cold else "") + explain(profile, c["feats"], c["ev"])
    # исследование: каждый 5-й слот — выгодный лот вне привычных интересов
    chosen = {c["ev"]["id"] for c in main}
    explore = [c for c in scored if c["ev"]["id"] not in chosen and c["aff"] < 0.2 and (c["ev"]["discount_pct"] or 0) >= 30 and c["ev"]["confidence"] != "низкая"]
    explore = iter(explore)
    for slot in (4, 9, 14, 19):
        if slot >= len(main):
            break
        counts = defaultdict(int)
        for i, m in enumerate(main):
            if i != slot:
                counts[m["ev"].get("seller_id") or m["ev"]["id"]] += 1
        for c in explore:   # берём первого кандидата, не нарушающего лимит «не больше 3 лотов одного продавца»
            if counts[c["ev"].get("seller_id") or c["ev"]["id"]] < 3:
                c["reason"] = "для разнообразия: выгодная цена (−%d%% к рынку)" % c["ev"]["discount_pct"]
                main[slot] = c
                break
    used = {c["ev"]["id"] for c in main}
    rails = [_rail("main", "Подобрано для вас" if not cold else "Популярное в архивных линиях",
                   "по вашему избранному, просмотрам и поискам" if not cold else "выберите интересы ниже, и подборка станет вашей", main)]

    def rest(pred, key, n=12):
        pick = [c for c in sorted(scored, key=key) if c["ev"]["id"] not in used and pred(c)][:n]
        for c in pick:
            used.add(c["ev"]["id"])
            c.setdefault("reason", explain(profile, c["feats"], c["ev"]))
        return pick

    if not cold and profile.anchors:
        anchor = profile.anchors[0][1]
        t = analysis.tokens(anchor["name"])
        sim = rest(lambda c: analysis.jaccard(t, analysis.tokens(c["ev"]["name"])) >= 0.2, lambda c: -analysis.jaccard(t, analysis.tokens(c["ev"]["name"])), 8)
        if sim:
            short = analysis.query_from_title(anchor["name"], 3) or anchor["name"][:30]
            rails.append(_rail("similar", "Похоже на «%s»" % short, "вы смотрели или добавили в избранное недавно", sim))
    fresh = rest(lambda c: c["ev"]["age_days"] is not None and c["ev"]["age_days"] <= 3 and (cold or c["aff"] > 0.25), lambda c: c["ev"]["age_days"] or 0)
    if fresh:
        rails.append(_rail("fresh", "Свежие лоты по вашим интересам", "выставлены за последние 3 дня", fresh))
    cheap = rest(lambda c: (c["ev"]["discount_pct"] or 0) >= 25 and c["ev"]["confidence"] != "низкая" and (c["ev"]["profit_rub"] or 0) > 0,
                 lambda c: -(c["ev"]["profit_rub"] or 0))
    if cheap:
        rails.append(_rail("cheap", "Дешевле рынка", "цена заметно ниже медианы проданных лотов", cheap))
    viewed, seen_ids = [], set()
    for e in events:
        it = e.get("item")
        if e["type"] == "view" and it and it["id"] not in seen_ids and it["id"] not in profile.hidden:
            seen_ids.add(it["id"])
            viewed.append({"ev": dict(it, price_rub=round(it["price_jpy"] * rate), market_rub=None, market_jpy=None, confidence="нет данных",
                                      comps=0, discount_pct=None, profit_rub=None, roi_pct=None, age_days=None, archive=None, fake_risk=False),
                           "score": 0.0})
        if len(viewed) >= 10:
            break
    if viewed:
        rails.append(_rail("viewed", "Вы недавно смотрели", "", viewed))
    return {"rails": rails, "interests": interests(profile), "cold": cold, "partial": partial,
            "note": errors[0] if errors and not cands else "",
            "presets": [{"id": p["id"], "name": p["name"]} for p in archive.PRESETS], "chosen_presets": profile.preset_interest}


# ------------------------------------------------------------------ бесконечная лента
FEED_PAGE = 24


def _fallback_queries():
    """Запросы «на потом»: когда запросы по интересам кончились, лента продолжается по популярным брендам и архивным линиям."""
    import knowledge
    qs = [q for p in archive.PRESETS for q in p["queries"]]
    qs += [b["q_jp"] for b in knowledge.BRANDS.values() if b["popular"]]
    return list(dict.fromkeys(qs))


def feed(cfg, user_id, body, now=None):
    """Одна порция бесконечной ленты. Курсор хранит очередь запросов и страницу Mercari по каждому из них, поэтому
    прокрутка не обрывается, пока есть лоты; уже показанные лоты (seen) и скрытые не повторяются."""
    now = now or time.time()
    started = time.time()
    state = accounts.get_state(user_id)
    events = accounts.get_events(user_id)
    profile = build_profile(state["favorites"], events, now)
    for e in events:
        if e["type"] == "hide" and e.get("item"):
            profile.hidden.add(e["item"]["id"])
    cold = profile.total < COLD_THRESHOLD
    cur = service._dec(body.get("token")) or {}
    if isinstance(cur.get("q"), list) and isinstance(cur.get("p"), dict):
        queue, pos, fb = [str(x) for x in cur["q"]][:80], cur["p"], int(cur.get("fb") or 0)
    else:
        queue, pos, fb = candidate_queries(profile, cold), {}, 0
    seen = {str(x) for x in (body.get("seen") or [])[:800]}
    client = service.get_client(cfg)
    rate = rates.get_rates(cfg)[0]["JPY"]
    fallback = _fallback_queries()
    scored, errors, calls = [], [], 0
    while len(scored) < FEED_PAGE and time.time() - started < 14 and calls < 8:
        live = [q for q in queue if pos.get(q, "") is not None][:3]
        if not live:                       # очередь кончилась: берём следующие запросы из запасного списка
            if fb >= len(fallback):
                break
            new = [q for q in fallback[fb:fb + 3] if q not in queue]
            fb += 3
            queue.extend(new)
            continue
        for q in live:
            calls += 1
            try:
                items, nxt = client.search(q, "on_sale", "new", page_token=pos.get(q, ""), page_size=40)
            except mercari.MercariError as e:
                errors.append(str(e))
                pos[q] = None
                continue
            pos[q] = nxt or None
            pool = service.sold_pool(client, cfg["mode"], q) if calls <= 3 else []
            for it in items:
                if it["id"] in seen or it["id"] in profile.hidden or it["id"] in profile.liked:
                    continue
                seen.add(it["id"])
                ev = service.decorate(it, pool, cfg, rate)
                s, aff, feats = score_item(profile, ev, now)
                scored.append({"ev": ev, "score": s, "aff": aff, "feats": feats})
    scored.sort(key=lambda c: -c["score"])
    chosen = diversify(scored, FEED_PAGE, per_seller=4)
    left = [c for c in scored if c not in chosen]
    chosen.extend(left[:max(0, FEED_PAGE - len(chosen))])
    items = []
    for c in chosen:
        ev = dict(c["ev"])
        ev["reason"] = ("популярная архивная линия, " if cold else "") + explain(profile, c["feats"], c["ev"])
        ev["score"] = round(c["score"], 3)
        items.append(ev)
    more = any(pos.get(q, "") is not None for q in queue) or fb < len(fallback)
    token = service._enc({"q": queue, "p": pos, "fb": fb}) if more else ""
    if len(token) > 12000:
        token = ""
    return {"items": items, "next": token, "cold": cold, "interests": interests(profile),
            "note": errors[0] if errors and not items else ""}
