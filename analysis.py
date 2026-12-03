"""Оценка рыночной цены, расчёт прибыли, поиск похожих, рекомендации."""
import re
import statistics
import time
import unicodedata
from collections import Counter

DAY = 86400
JUNK_RE = re.compile(r"ジャンク|訳あり|難あり|故障|部品取り|現状品|junk|for parts|破損|動作不良", re.I)
NOISE_RE = re.compile(r"^(美品|超美品|送料無料|即購入|即購入ok|即決|新品|未使用|used|中古|正規品|本物|国内正規|値下げ|最終値下げ|大幅値下げ|"
                      r"格安|限定|レア|希少|激レア|早い者勝ち|ほぼ新品|状態良好|訳あり|ジャンク)$", re.I)


def tokens(name):
    """Слова + биграммы для японского текста (в нём нет пробелов)."""
    s = unicodedata.normalize("NFKC", name or "").lower()
    out = set(re.findall(r"[a-z0-9]{2,}", s))
    for seg in re.findall(r"[぀-ヿ一-鿿]+", s):
        out.update([seg] if len(seg) == 1 else (seg[i:i + 2] for i in range(len(seg) - 1)))
    return out


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def is_junk(name):
    return bool(JUNK_RE.search(name or ""))


def query_from_title(name, n=2):
    """Короткий поисковый запрос из названия лота (для поиска проданных и похожих)."""
    s = re.sub(r"[【】\[\]()（）「」『』★☆◆◇■□●○/／|｜,、。!！]+", " ", unicodedata.normalize("NFKC", name or ""))
    words = [w for w in s.split() if len(w) >= 2 and not NOISE_RE.match(w) and not re.fullmatch(r"[\d.\-]+(cm|mm)?", w)]
    return " ".join(words[:n])


def prepare_pool(items):
    """Кэширует токены и признак «дефект» у проданных лотов."""
    out = []
    for s in items:
        s = dict(s)
        s["_tok"] = tokens(s["name"])
        s["_junk"] = is_junk(s["name"])
        out.append(s)
    return out


def trimmed_median(values):
    """Медиана без выбросов (правило 1.5*IQR), если данных достаточно."""
    vals = sorted(values)
    if not vals:
        return None
    if len(vals) >= 5:
        q = statistics.quantiles(vals, n=4)
        iqr = q[2] - q[0]
        kept = [v for v in vals if q[0] - 1.5 * iqr <= v <= q[2] + 1.5 * iqr]
        vals = kept or vals
    return statistics.median(vals)


def estimate_market(name, pool, min_sim=0.45):
    """Рыночная цена (иены) по проданным лотам с очень похожим названием и тем же состоянием.

    Нужно минимум 3 сравнимых проданных лота; иначе возвращается «нет данных», а не цена по всему бренду
    (медиана по разным товарам одного бренда вводит в заблуждение).
    Возвращает (цена | None, число сравнений, уверенность).
    """
    t, junk = tokens(name), is_junk(name)
    pool = [s for s in pool if s.get("_junk", is_junk(s["name"])) == junk]
    similar = [s["price_jpy"] for s in pool if jaccard(t, s.get("_tok") or tokens(s["name"])) >= min_sim]
    if len(similar) >= 3:
        return trimmed_median(similar), len(similar), "высокая" if len(similar) >= 8 else "средняя"
    return None, 0, "нет данных"


FREE_SHIP_RE = re.compile(r"送料無料|送料込み?|送料込|送料出品者負担|free shipping", re.I)


def domestic_jpy(item, cfg):
    """Доставка по Японии до склада посредника: 0 если продавец оплачивает (по названию лота), иначе из настроек."""
    if item.get("shipping_free") or FREE_SHIP_RE.search(item.get("name", "")):
        return 0
    return cfg["domestic_ship_jpy"]


def cost_breakdown(price_jpy, cfg, rate, ship_rub, dom_jpy):
    """Себестоимость в рублях по статьям: лот, доставка по Японии, комиссия посредника, доставка в РФ."""
    base = price_jpy + dom_jpy
    proxy = base * cfg["proxy_fee_pct"] / 100.0 + cfg["proxy_fee_jpy"]
    parts = {"item": price_jpy * rate, "domestic": dom_jpy * rate, "proxy": proxy * rate, "shipping": float(ship_rub)}
    parts = {k: round(v) for k, v in parts.items()}
    parts["total"] = round((base + proxy) * rate + ship_rub)
    return parts


def total_cost_rub(price_jpy, cfg, rate, ship_rub=0, dom_jpy=None):
    return cost_breakdown(price_jpy, cfg, rate, ship_rub, cfg["domestic_ship_jpy"] if dom_jpy is None else dom_jpy)["total"]


def evaluate(item, pool, cfg, rate, now=None, ship=None):
    """Добавляет к лоту рубли, рыночную цену, скидку, прибыль и ROI. ship: {"rub": ...} из shipping.estimate."""
    now = now or time.time()
    market_jpy, comps, conf = estimate_market(item["name"], pool)
    out = dict(item)
    out["price_rub"] = round(item["price_jpy"] * rate)
    out["age_days"] = max(0, int((now - item["created_ts"]) / DAY)) if item.get("created_ts") else None
    ship_rub = (ship or {}).get("rub", 0)
    cb = cost_breakdown(item["price_jpy"], cfg, rate, ship_rub, domestic_jpy(item, cfg))
    cost = cb["total"]
    out.update(cost_rub=cost, cost=cb, market_jpy=None, market_rub=None, confidence=conf, comps=comps,
               discount_pct=None, profit_rub=None, roi_pct=None)
    if market_jpy:
        revenue = market_jpy * rate * cfg["resale_multiplier"] * (1 - cfg["resale_fee_pct"] / 100.0)
        out.update(market_jpy=round(market_jpy), market_rub=round(market_jpy * rate),
                   discount_pct=round((1 - item["price_jpy"] / market_jpy) * 100),
                   profit_rub=round(revenue - cost), roi_pct=round((revenue - cost) / cost * 100) if cost else None)
    return out


def rank_similar(name, candidates, self_id=None, limit=12, min_sim=0.15):
    """Похожие лоты: по пересечению слов в названиях (как «похожие товары» на Mercari)."""
    t = tokens(name)
    scored = []
    for c in candidates:
        if c["id"] == self_id:
            continue
        sim = jaccard(t, tokens(c["name"]))
        if sim >= min_sim:
            scored.append((sim, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in scored[:limit]]


def score_recommendation(liked_profile, item_name, discount_pct):
    """0..1: 60% похожесть на избранное + 40% скидка к рынку (если избранного нет, только скидка)."""
    disc = max(0, min(60, discount_pct or 0)) / 60.0
    if not liked_profile:
        return disc, 0.0
    t = tokens(item_name)
    sim = min(1.0, sum(liked_profile[w] for w in t & set(liked_profile)) / (sum(liked_profile.values()) or 1) * 4)
    return 0.6 * sim + 0.4 * disc, sim


def liked_profile(liked):
    prof = Counter()
    for l in liked:
        prof.update(tokens(l.get("name", "")))
    return prof
