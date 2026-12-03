"""Автосверка периода дизайнера в бренде с открытой базой знаний (Wikipedia, MediaWiki API; ключ не нужен).

Что делает: скачивает статьи о дизайнере и о бренде, находит предложения, где упомянуты оба, берёт из них годы и сравнивает с годами
начала и конца в нашей базе. Для брендов с таблицей показов проверяет, что названия коллекций из нашей таблицы есть в вики-разметке статьи.
Чего не делает: не заходит на Vogue Runway, Fashion Model Directory и подобные базы показов (у них нет открытого API, а правила сайтов
запрещают автоматический сбор), поэтому названия показов проверяются только там, где они есть в Wikipedia.
Результат только подсказывает и ничего не меняет в базе: решение о правке остаётся за человеком.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

import knowledge
from cache import TTLCache

API = "https://en.wikipedia.org/w/api.php"
UA = "MercariRF/1.0 (personal resale tool; contact: local user)"
_cache = TTLCache(300)

WIKI_TITLE = {
    "alexander_mcqueen_d": "Alexander McQueen", "raf_simons_d": "Raf Simons", "helmut_lang_d": "Helmut Lang (fashion designer)",
    "jil_sander_d": "Jil Sander", "vivienne_westwood_d": "Vivienne Westwood", "rick_owens_d": "Rick Owens",
    "yohji_yamamoto_d": "Yohji Yamamoto", "ann_demeulemeester_d": "Ann Demeulemeester", "carol_christian_poell_d": "Carol Christian Poell",
    "kim_jones": "Kim Jones (designer)", "christopher_bailey": "Christopher Bailey (designer)", "colovos": "Michael Colovos",
    "matthew_williams": "Matthew M. Williams", "nigo": "Nigo", "demna": "Demna",
}
BRAND_TITLE = {"dior_homme": "Dior Homme", "dior": "Christian Dior SE", "saint_laurent": "Yves Saint Laurent (brand)", "helmut_lang": "Helmut Lang (brand)",
               "number_nine": "Number (N)ine", "cdg": "Comme des Garçons", "margiela": "Maison Margiela", "cc_poell": "Carol Christian Poell",
               "louis_vuitton": "Louis Vuitton", "raf_simons": "Raf Simons", "issey": "Issey Miyake", "bottega": "Bottega Veneta", "mcqueen": "Alexander McQueen",
               "ann_d": "Ann Demeulemeester", "hysteric": "Hysteric Glamour", "bape": "A Bathing Ape", "yohji": "Yohji Yamamoto", "vivienne": "Vivienne Westwood"}


class VerifyError(ValueError):
    pass


def _get(params):
    url = API + "?" + urllib.parse.urlencode(dict(params, format="json", formatversion="2"))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        code = e.code
        e.close()
        raise VerifyError(f"Wikipedia ответила HTTP {code}")
    except Exception as e:
        raise VerifyError(f"нет связи с Wikipedia: {e}")


def _resolve(title):
    """Точное название статьи: прямое, иначе первый результат поиска."""
    data = _get({"action": "query", "titles": title, "redirects": 1})
    pages = (data.get("query") or {}).get("pages") or []
    if pages and not pages[0].get("missing"):
        return pages[0]["title"]
    s = _get({"action": "query", "list": "search", "srsearch": title, "srlimit": 1})
    hits = (s.get("query") or {}).get("search") or []
    if not hits:
        raise VerifyError(f"статья «{title}» не найдена")
    return hits[0]["title"]


def _extract(title):
    data = _get({"action": "query", "prop": "extracts", "explaintext": 1, "titles": title, "redirects": 1})
    pages = (data.get("query") or {}).get("pages") or []
    return (pages[0].get("extract") or "") if pages else ""


def _wikitext(title):
    data = _get({"action": "parse", "page": title, "prop": "wikitext", "redirects": 1})
    return ((data.get("parse") or {}).get("wikitext")) or ""


def _page_url(title):
    return "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"), safe="_()")


YEAR = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")


def _aliases(designer, brand_id):
    last = re.sub(r"[^\w\s]", "", designer["name"]).split()
    d_al = {designer["name"].lower(), last[-1].lower()} if last else set()
    b = knowledge.BRANDS[brand_id]
    b_al = {b["name"].lower(), b["name"].lower().split()[0]}
    if brand_id == "dior_homme":
        b_al |= {"dior"}
    b_al.discard("")
    return d_al, {x for x in b_al if len(x) > 2}


def compare(texts, designer, brand_id, frm, to):
    """Чистая функция (её проверяют тесты): сравнивает годы из предложений с обоими именами с нашими годами."""
    d_al, b_al = _aliases(designer, brand_id)
    strong, years = [], set()
    for text in texts:
        for sent in re.split(r"(?<=[.!?])\s+|\n+", text):
            low = sent.lower()
            if any(a in low for a in d_al) and any(a in low for a in b_al):
                ys = [int(y) for y in YEAR.findall(sent)]
                if ys:
                    strong.append(sent.strip()[:260])
                    years.update(ys)
    if not strong:
        return {"status": "no_data", "years": [], "evidence": [],
                "text": "В статьях не нашлось предложений с годами, где названы и дизайнер, и бренд: сверить не удалось."}
    got_from = frm in years
    got_to = True if to is None else to in years
    # допускаем сдвиг на год: в источниках назначение и первый показ часто различаются на сезон
    near_from = got_from or (frm + 1) in years or (frm - 1) in years
    near_to = got_to or (to + 1) in years or (to - 1) in years
    if got_from and got_to:
        st, tx = "confirmed", "Начало и конец периода подтверждены текстом Wikipedia."
    elif near_from and near_to:
        st, tx = "near", "Годы совпадают с точностью до года (назначение и первый показ часто разнесены по сезонам)."
    elif got_from or got_to or near_from or near_to:
        st, tx = "partial", "Подтвердилась только одна граница периода."
    else:
        st, tx = "conflict", "Годы в Wikipedia не совпали с нашими: нужна ручная проверка."
    return {"status": st, "years": sorted(years), "evidence": strong[:4], "text": tx}


def shows_check(wikitext, brand_id, designer_id):
    tab = knowledge.SHOWS.get((designer_id, brand_id))
    if not tab:
        return None
    low = wikitext.lower()
    names = [nm for key, (nm, official) in tab["list"].items() if official]
    found = [nm for nm in names if re.sub(r"[«»]", "", nm).lower() in low]
    return {"checked": len(names), "found": len(found), "missing": [n for n in names if n not in found]}


def run(cfg, body):
    did, bid = str(body.get("designer") or ""), str(body.get("brand") or "")
    d = knowledge.DESIGNERS.get(did)
    if not d or bid not in knowledge.BRANDS:
        raise ValueError("неизвестный дизайнер или бренд")
    era = next((e for e in d["eras"] if bid in e["brands"]), None)
    if not era:
        raise ValueError("у дизайнера нет такого периода")
    key = ("verify", did, bid)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    dt = WIKI_TITLE.get(did) or d["name"]
    bt = BRAND_TITLE.get(bid) or knowledge.BRANDS[bid]["name"]
    pages, texts, notes = [], [], []
    for t in (dt, bt):
        try:
            title = _resolve(t)
            pages.append({"title": title, "url": _page_url(title)})
            texts.append(_extract(title))
        except VerifyError as e:
            notes.append(str(e))
    if not texts:
        raise VerifyError("; ".join(notes) or "нет данных")
    res = compare(texts, d, bid, era["from"], era["to"])
    res.update({"pages": pages, "notes": notes, "kb": {"from": era["from"], "to": era["to"]}})
    if (did, bid) in knowledge.SHOWS and len(pages) > 1:
        try:
            res["shows"] = shows_check(_wikitext(pages[-1]["title"]), bid, did)
        except VerifyError as e:
            notes.append(str(e))
    _cache.set(key, res, 7 * 24 * 3600)
    return res
