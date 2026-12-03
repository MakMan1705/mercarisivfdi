"""Клиенты Mercari Japan: LiveClient (реальный) и DemoClient (выдуманные данные для проверки интерфейса).

LiveClient работает через неофициальные эндпоинты сайта jp.mercari.com и подписывает запросы
DPoP-токеном (ES256), как это делает сам сайт. Эндпоинты не документированы и могут измениться;
запросы идут не чаще раза в секунду. Соблюдайте условия сервиса Mercari.
"""
import base64
import hashlib
import json
import random
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid

API_SEARCH = "https://api.mercari.jp/v2/entities:search"
API_ITEM = "https://api.mercari.jp/items/get"
API_PROFILE = "https://api.mercari.jp/users/get_profile"
ITEM_URL = "https://jp.mercari.com/item/{}"
USER_URL = "https://jp.mercari.com/user/profile/{}"
THUMB_URL = "https://static.mercdn.net/thumb/item/webp/{}_1.jpg"

CONDITIONS = {
    1: "Новый, не использовался", 2: "Почти не использовался", 3: "Без заметных повреждений",
    4: "Небольшие повреждения", 5: "Есть повреждения и пятна", 6: "Плохое состояние",
}
SORTS = {
    "relevance": ("SORT_SCORE", "ORDER_DESC"),
    "new": ("SORT_CREATED_TIME", "ORDER_DESC"),
    "oldest": ("SORT_CREATED_TIME", "ORDER_ASC"),
    "cheap": ("SORT_PRICE", "ORDER_ASC"),
    "expensive": ("SORT_PRICE", "ORDER_DESC"),
    "popular": ("SORT_NUM_LIKES", "ORDER_DESC"),
}


class MercariError(RuntimeError):
    pass


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


# --- ECDSA P-256 на чистом Python: никаких внешних библиотек не нужно ---
_P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
_N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
_A = _P - 3
_G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
      0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)


def _add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    if p[0] == q[0]:
        if (p[1] + q[1]) % _P == 0:
            return None
        m = (3 * p[0] * p[0] + _A) * pow(2 * p[1], -1, _P) % _P
    else:
        m = (q[1] - p[1]) * pow(q[0] - p[0], -1, _P) % _P
    x = (m * m - p[0] - q[0]) % _P
    return x, (m * (p[0] - x) - p[1]) % _P


def _mul(k, point):
    result = None
    while k:
        if k & 1:
            result = _add(result, point)
        point = _add(point, point)
        k >>= 1
    return result


def _sign_p256(d, message: bytes) -> bytes:
    import secrets
    z = int.from_bytes(hashlib.sha256(message).digest(), "big")
    while True:
        k = secrets.randbelow(_N - 1) + 1
        r = _mul(k, _G)[0] % _N
        s = pow(k, -1, _N) * (z + r * d) % _N
        if r and s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")


class DPoPSigner:
    """Одноразовый ключ P-256; подписывает DPoP JWT для каждого запроса (ES256)."""

    def __init__(self):
        import secrets
        self._d = secrets.randbelow(_N - 1) + 1
        x, y = _mul(self._d, _G)
        self.jwk = {"crv": "P-256", "kty": "EC", "x": _b64(x.to_bytes(32, "big")), "y": _b64(y.to_bytes(32, "big"))}
        self.uuid = str(uuid.uuid4())

    def token(self, url: str, method: str) -> str:
        header = {"typ": "dpop+jwt", "alg": "ES256", "jwk": self.jwk}
        payload = {"iat": int(time.time()), "jti": str(uuid.uuid4()),
                   "htu": url.split("?")[0], "htm": method, "uuid": self.uuid}
        signing_input = (_b64(json.dumps(header, separators=(",", ":")).encode()) + "."
                         + _b64(json.dumps(payload, separators=(",", ":")).encode()))
        return signing_input + "." + _b64(_sign_p256(self._d, signing_input.encode()))


def parse_item(raw):
    """Элемент выдачи поиска -> наш формат."""
    thumbs = raw.get("thumbnails") or []
    status = str(raw.get("status", "")).upper()
    return {
        "id": raw["id"],
        "name": raw.get("name", ""),
        "price_jpy": int(raw.get("price") or 0),
        "created_ts": int(raw.get("created") or 0),
        "updated_ts": int(raw.get("updated") or 0),
        "status": "sold" if "SOLD" in status or "TRADING" in status else "on_sale",
        "thumb": thumbs[0] if thumbs else THUMB_URL.format(raw["id"]),
        "url": ITEM_URL.format(raw["id"]),
        "seller_id": str(raw.get("sellerId") or ""),
    }


def _name(obj):
    return obj.get("name", "") if isinstance(obj, dict) else ""


def parse_seller(s):
    s = s if isinstance(s, dict) else {}
    ratings = s.get("ratings") if isinstance(s.get("ratings"), dict) else {}
    return {
        "id": str(s.get("id") or ""), "name": s.get("name", ""),
        "photo": s.get("photo_url") or s.get("photo_thumbnail_url") or "",
        "good": ratings.get("good"), "normal": ratings.get("normal"), "bad": ratings.get("bad"),
        "num_items": s.get("num_sell_items"), "score": s.get("star_rating_score"),
        "followers": s.get("follower_count"), "intro": s.get("introduction", ""),
        "url": USER_URL.format(s.get("id")) if s.get("id") else "",
    }


def parse_detail(raw):
    """Ответ /items/get -> наш формат (поля разбираются осторожно: формат ответа может меняться)."""
    d = raw.get("data", raw) if isinstance(raw, dict) else {}
    if not d.get("id"):
        raise MercariError("Mercari не вернул данные лота")
    photos = [p for p in (d.get("photos") or []) if isinstance(p, str)]
    thumbs = [p for p in (d.get("thumbnails") or []) if isinstance(p, str)]
    status = str(d.get("status", "")).lower()
    return {
        "id": d["id"], "name": d.get("name", ""), "price_jpy": int(d.get("price") or 0),
        "description": d.get("description", ""), "photos": photos or thumbs,
        "thumb": (thumbs or photos or [THUMB_URL.format(d["id"])])[0],
        "status": "sold" if status in ("sold_out", "trading") else "on_sale",
        "condition": _name(d.get("item_condition")), "likes": int(d.get("num_likes") or 0),
        "comments": int(d.get("num_comments") or 0), "shipping_payer": _name(d.get("shipping_payer")),
        "category": _name(d.get("item_category")), "brand": _name(d.get("item_brand") or d.get("brand")),
        "created_ts": int(d.get("created") or 0), "url": ITEM_URL.format(d["id"]),
        "seller": parse_seller(d.get("seller")),
    }


class LiveClient:
    def __init__(self, pause=1.0):
        self.signer = DPoPSigner()
        self.pause = pause
        self._last = 0.0
        self._lock = threading.Lock()  # общий лимит: один запрос к Mercari за раз

    def _call(self, url, method="GET", body=None):
        with self._lock:
            wait = self.pause - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                req = urllib.request.Request(
                    url, method=method, data=None if body is None else json.dumps(body).encode(),
                    headers={
                        "Content-Type": "application/json",
                        "DPoP": self.signer.token(url, method),
                        "X-Platform": "web", "Accept": "*/*", "Accept-Language": "ja",
                        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
                    })
                with urllib.request.urlopen(req, timeout=20) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                raise MercariError(f"Mercari ответил HTTP {e.code}") from e
            except MercariError:
                raise
            except Exception as e:
                raise MercariError(f"Нет связи с Mercari: {e}") from e
            finally:
                self._last = time.time()

    def search(self, keyword, status="on_sale", sort="new", page_token="", page_size=60, filters=None, seller_id=""):
        f = filters or {}
        sort_key, order = SORTS.get(sort, SORTS["new"])
        condition = {
            "keyword": keyword, "excludeKeyword": f.get("exclude", ""),
            "sort": sort_key, "order": order,
            "status": ["STATUS_SOLD_OUT" if status == "sold" else "STATUS_ON_SALE"],
            "sizeId": [], "categoryId": [], "brandId": [], "sellerId": [seller_id] if seller_id else [],
            "priceMin": int(f.get("price_min") or 0), "priceMax": int(f.get("price_max") or 0),
            "itemConditionId": list(f.get("conditions") or []),
            "shippingPayerId": [1] if f.get("shipping") == "free" else [],
            "shippingFromArea": [], "shippingMethod": [], "colorId": [], "hasCoupon": False,
            "attributes": [], "itemTypes": [], "skuIds": [],
        }
        body = {
            "userId": "", "pageSize": page_size, "pageToken": page_token, "searchSessionId": uuid.uuid4().hex,
            "indexRouting": "INDEX_ROUTING_UNSPECIFIED", "thumbnailTypes": [], "searchCondition": condition,
            "defaultDatasets": ["DATASET_TYPE_MERCARI", "DATASET_TYPE_BEYOND"],
            "serviceFrom": "suruga", "withItemBrand": True,
        }
        data = self._call(API_SEARCH, "POST", body)
        items = [parse_item(i) for i in data.get("items", []) if i.get("id")]
        return items, (data.get("meta") or {}).get("nextPageToken", "")

    def item_detail(self, item_id):
        q = urllib.parse.urlencode({"id": item_id, "include_item_attributes": "true", "include_donation": "true"})
        return parse_detail(self._call(API_ITEM + "?" + q))

    def seller_profile(self, seller_id):
        q = urllib.parse.urlencode({"user_id": seller_id, "_user_format": "profile"})
        data = self._call(API_PROFILE + "?" + q)
        s = data.get("data", data)
        s.setdefault("id", seller_id)
        return parse_seller(s)


# ---------------------------------------------------------------- демо-данные ----------------------------------

DEMO_CATALOG = [
    ("DIOR HOMME ディオールオム エディ期 04AW レザーライダースジャケット", 220000),
    ("Dior Homme ディオールオム エディ・スリマン 05SS スキニー デニム 28", 55000),
    ("ディオールオム 2003 エディ期 ネクタイ シルク", 18000),
    ("Dior Homme Hedi Slimane 06AW ウールコート 46", 140000),
    ("ディオールオム 現行 ロゴ Tシャツ", 12000),
    ("Helmut Lang ヘルムートラング アーカイブ 1999 ボンテージパンツ", 65000),
    ("ヘルムートラング 初期 イタリア製 レザージャケット", 90000),
    ("NUMBER (N)INE ナンバーナイン 05AW ドクロ ニット", 60000),
    ("ナンバーナイン 2004SS ミリタリー ジャケット", 75000),
    ("RAF SIMONS ラフシモンズ 02AW ボンバー ジャケット", 120000),
    ("UNDERCOVER アンダーカバー 03SS スカブ Tシャツ", 30000),
    ("COMME des GARCONS HOMME PLUS コムデギャルソン オムプリュス 03AW ジャケット", 80000),
    ("Yohji Yamamoto ヨウジヤマモト 90s ヴィンテージ コート", 70000),
    ("GUCCI グッチ トムフォード期 2002 レザーベルト", 35000),
    ("グッチ トム・フォード 2003SS シルクシャツ", 40000),
    ("ユニクロ ジャケット", 3000),
    ("ナイキ エアマックス 95 スニーカー 27cm", 14000),
    ("ヒステリックグラマー 00s ヴィンテージ Tシャツ", 12000),
    ("Maison Margiela マルジェラ 初期 タビ ブーツ 40", 85000),
    ("ルイヴィトン モノグラム ボストンバッグ", 90000),
    ("SAINT LAURENT PARIS サンローランパリ エディスリマン 13AW レザーライダース 46", 180000),
    ("Maison Martin Margiela マルタンマルジェラ 白タグ 1999 アーティザナル ジャケット", 90000),
    ("CELINE セリーヌ フィービー期 旧ロゴ ラゲージ バッグ", 150000),
    ("BALENCIAGA バレンシアガ ニコラ期 2006 ライダース ジャケット", 110000),
    ("ANN DEMEULEMEESTER アンドゥムルメステール 2005 レザー ブーツ 42", 60000),
    ("Dior ディオール ラフシモンズ期 2013SS ジャケット", 130000),
    ("Vivienne Westwood ヴィヴィアンウエストウッド 90s ヴィンテージ オーブ ネックレス", 22000),
    ("ALEXANDER McQUEEN アレキサンダーマックイーン リー期 2008 スカル スカーフ", 28000),
]
DECOS = ["美品", "送料無料", "即購入OK", "正規品 本物", "サイズ48", "状態良好", "ジャンク", "訳あり 傷あり", "超美品 箱付き", "希少"]
SELLERS = ["archive_hunter", "tokyo_vintage_88", "mode_closet", "kou_sell", "yuki_shop", "ginza_resale", "hedi_lover", "osaka_used"]


def svg_image(title, idx=0, size=600):
    """Заглушка-картинка (SVG data URI) для демо-режима."""
    h = int(hashlib.md5(title.encode()).hexdigest(), 16)
    hue = (h + idx * 37) % 360
    letters = "".join(c for c in title if c.isascii() and c.isalpha())[:2].upper() or "?"
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' width='{size}' height='{size}' viewBox='0 0 100 100'>"
           f"<rect width='100' height='100' fill='hsl({hue},22%,22%)'/>"
           f"<rect x='{8 + idx * 4}' y='{8 + idx * 4}' width='{84 - idx * 8}' height='{84 - idx * 8}' fill='none' stroke='hsl({hue},40%,45%)' stroke-width='1'/>"
           f"<text x='50' y='58' font-size='26' font-family='sans-serif' text-anchor='middle' fill='hsl({hue},50%,75%)'>{letters}</text>"
           f"<text x='50' y='90' font-size='6' font-family='sans-serif' text-anchor='middle' fill='hsl({hue},30%,60%)'>DEMO · фото {idx + 1}</text></svg>")
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg)


class DemoClient:
    """Детерминированные выдуманные лоты. НЕ реальные данные."""

    def __init__(self):
        self._items, self._sold = self._build()
        self._by_id = {i["id"]: i for i in self._items + self._sold}

    @staticmethod
    def _build():
        now = int(time.time())
        items, sold = [], []
        for ci, (title, base) in enumerate(DEMO_CATALOG):
            rnd = random.Random(ci * 7919)
            for v in range(6):
                deco = rnd.choice(DECOS)
                junk = "ジャンク" in deco or "訳あり" in deco
                factor = rnd.uniform(0.3, 0.55) if v == 0 and not junk else rnd.uniform(0.55, 1.35)
                days = rnd.uniform(0, 300) if v < 2 else rnd.uniform(0, 14)
                name = f"{title} {deco}"
                created = now - int(days * 86400)
                items.append({
                    "id": f"mdemo{ci:02d}{v:02d}", "name": name,
                    "price_jpy": max(500, int(round(base * factor * (0.5 if junk else 1) / 100) * 100)),
                    "created_ts": created, "updated_ts": created, "status": "on_sale",
                    "thumb": svg_image(name), "url": ITEM_URL.format(f"mdemo{ci:02d}{v:02d}"),
                    "seller_id": str((ci * 3 + v) % 8 + 1), "condition_id": rnd.randint(2, 5), "likes": rnd.randint(0, 60),
                })
            for v in range(8):
                deco = rnd.choice(DECOS)
                junk = "ジャンク" in deco or "訳あり" in deco
                name = f"{title} {deco}"
                created = now - int(rnd.uniform(1, 90) * 86400)
                sold.append({
                    "id": f"mdemo{ci:02d}s{v:02d}", "name": name,
                    "price_jpy": max(500, int(round(base * rnd.uniform(0.85, 1.2) * (0.5 if junk else 1) / 100) * 100)),
                    "created_ts": created, "updated_ts": created, "status": "sold",
                    "thumb": svg_image(name), "url": ITEM_URL.format(f"mdemo{ci:02d}s{v:02d}"),
                    "seller_id": str((ci + v) % 8 + 1), "condition_id": 3, "likes": rnd.randint(0, 60),
                })
        return items, sold

    def search(self, keyword, status="on_sale", sort="new", page_token="", page_size=60, filters=None, seller_id=""):
        f = filters or {}
        pool = self._sold if status == "sold" else self._items
        words = [w for w in unicodedata.normalize("NFKC", keyword or "").lower().split() if w]
        excl = [w for w in unicodedata.normalize("NFKC", f.get("exclude", "")).lower().split() if w]

        def ok(i):
            name = unicodedata.normalize("NFKC", i["name"]).lower()
            return ((not seller_id or i["seller_id"] == seller_id)
                    and (not words or any(w in name for w in words))
                    and not any(w in name for w in excl)
                    and (not f.get("price_min") or i["price_jpy"] >= int(f["price_min"]))
                    and (not f.get("price_max") or i["price_jpy"] <= int(f["price_max"]))
                    and (not f.get("conditions") or i["condition_id"] in f["conditions"]))

        res = [i for i in pool if ok(i)]
        key, rev = {"new": ("created_ts", True), "oldest": ("created_ts", False), "cheap": ("price_jpy", False),
                    "expensive": ("price_jpy", True), "popular": ("likes", True)}.get(sort, (None, False))
        if key:
            res.sort(key=lambda i: i[key], reverse=rev)
        off = int(page_token) if str(page_token).isdigit() else 0
        nxt = str(off + page_size) if off + page_size < len(res) else ""
        return [dict(i) for i in res[off:off + page_size]], nxt

    def item_detail(self, item_id):
        i = self._by_id.get(item_id)
        if not i:
            raise MercariError("В демо-режиме доступны только демо-лоты")
        d = {k: i[k] for k in ("id", "name", "price_jpy", "created_ts", "status", "url", "thumb")}
        d.update(
            description=f"{i['name']}\n\n状態: 美品です。正規品。送料無料。サイズ48。傷や汚れなし。即購入OK。\n付属品: 箱付き。",
            photos=[svg_image(i["name"], n) for n in range(4)],
            condition=CONDITIONS[i["condition_id"]], likes=i["likes"], comments=i["likes"] // 8,
            shipping_payer="送料込み(出品者負担)", category="メンズ", brand="", seller=self.seller_profile(i["seller_id"]),
        )
        return d

    def seller_profile(self, seller_id):
        n = int(seller_id) if str(seller_id).isdigit() else 1
        return {"id": str(n), "name": SELLERS[(n - 1) % len(SELLERS)], "photo": svg_image(SELLERS[(n - 1) % len(SELLERS)], 1, 120),
                "good": 200 + n * 90, "normal": 3 + n, "bad": n % 3, "num_items": 40 + n * 17, "score": 4.6 + (n % 4) / 10,
                "followers": 100 * n, "intro": "正規品のみ出品しています。即購入OK。送料無料。ご質問はコメントください。",
                "url": USER_URL.format(n)}
