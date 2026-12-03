"""Архивные линии: вещи дизайнеров и эпох, которые коллекционируют (например, Dior Homme by Hedi Slimane, 2001-2007).

Определяем по названию лота: бренд + доказательство эпохи (имя дизайнера, сезон вроде 04AW, год,
слова archive/vintage/00s). Это эвристика: по названию нельзя подтвердить подлинность.
"""
import re
import unicodedata

import knowledge

HINT_RE = re.compile(r"アーカイブ|archive|vintage|ヴィンテージ|ビンテージ|(?<![a-z0-9])(?:00s|90s|y2k)(?![a-z0-9])|初期|オールド|エディ期|エディ時代|希少")
SEASON1 = re.compile(r"(?<![0-9a-z])(\d{2})\s?[-_/]?\s?(?:ss|aw|fw|春夏|秋冬)(?![a-z])")
SEASON2 = re.compile(r"(?<![a-z])(?:ss|aw|fw)\s?[-_/]?\s?'?(\d{4}|\d{2})(?![0-9])")
YEAR4 = re.compile(r"(?<!\d)((?:199|200|201)\d)(?!\d)")


def _year2(n):
    n = int(n)
    if n >= 90:
        return 1900 + n
    return 2000 + n if n <= 19 else None


def years_in(text):
    """Годы 1990-2019, найденные в названии (из сезонов 04AW / AW04 и из полных годов)."""
    found = set()
    for m in SEASON1.finditer(text):
        y = _year2(m.group(1))
        if y:
            found.add(y)
    for m in SEASON2.finditer(text):
        g = m.group(1)
        y = int(g) if len(g) == 4 else _year2(g)
        if y and 1990 <= y <= 2019:
            found.add(y)
    found.update(int(y) for y in YEAR4.findall(text))
    return sorted(found)


PRESETS = [
    {"id": "dior_hedi", "designer": "hedi_slimane", "dbrand": "dior_homme", "name": "Dior Homme by Hedi Slimane (2001–2007)", "latin": "Dior Homme Hedi Slimane",
     "years": (2001, 2007), "fake_risk": True,
     "core": re.compile(r"ディオール\s?オム|dior\s?homme"),
     "proof": re.compile(r"エディ|スリマン|hedi|slimane"),
     "queries": ["ディオールオム エディ期", "dior homme hedi slimane", "ディオールオム 04aw"]},
    {"id": "helmut_lang", "designer": "helmut_lang_d", "dbrand": "helmut_lang", "name": "Helmut Lang (1996–2004)", "latin": "Helmut Lang archive",
     "years": (1996, 2004), "fake_risk": True,
     "core": re.compile(r"ヘルムート\s?・?\s?ラング|helmut\s?lang"),
     "proof": re.compile(r"made in (?:italy|austria)|イタリア製|オーストリア製"),
     "queries": ["ヘルムートラング アーカイブ", "helmut lang archive", "ヘルムートラング 初期"]},
    {"id": "number_nine", "designer": "takahiro_miyashita", "dbrand": "number_nine", "name": "Number (N)ine (2000–2008)", "latin": "Number (N)ine",
     "years": (2000, 2008), "fake_risk": True,
     "core": re.compile(r"ナンバー\s?ナイン|number\s?\(?n\)?ine"),
     "proof": re.compile(r"宮下貴裕|miyashita"),
     "queries": ["ナンバーナイン 05aw", "number nine archive", "ナンバーナイン 初期"]},
    {"id": "raf_simons", "designer": "raf_simons_d", "dbrand": "raf_simons", "name": "Raf Simons (1998–2008)", "latin": "Raf Simons archive",
     "years": (1998, 2008), "fake_risk": True,
     "core": re.compile(r"ラフ\s?・?\s?シモンズ|raf\s?simons"),
     "proof": re.compile(r"riot riot riot|virginia creeper|consumed"),
     "queries": ["ラフシモンズ 初期", "raf simons archive", "ラフシモンズ 02aw"]},
    {"id": "undercover", "designer": "jun_takahashi", "dbrand": "undercover", "name": "Undercover (1995–2008)", "latin": "Undercover archive",
     "years": (1995, 2008), "fake_risk": False,
     "core": re.compile(r"アンダーカバー|undercover"),
     "proof": re.compile(r"scab|スカブ|but beautiful|arts & crafts"),
     "queries": ["アンダーカバー 初期", "undercover archive", "アンダーカバー 03ss"]},
    {"id": "cdg_yohji", "designer": "rei_kawakubo", "dbrand": "cdg", "name": "Comme des Garçons / Yohji Yamamoto (1990–2009)", "latin": "Comme des Garcons Yohji Yamamoto vintage",
     "years": (1990, 2009), "fake_risk": False,
     "core": re.compile(r"コム\s?デ\s?ギャルソン|comme des gar|ヨウジ\s?ヤマモト|yohji\s?yamamoto|オム\s?プリュス|homme plus"),
     "exclude": re.compile(r"junya|ジュンヤ"),
     "proof": re.compile(r"$^"),
     "queries": ["コムデギャルソン オムプリュス 03aw", "ヨウジヤマモト ヴィンテージ", "yohji yamamoto archive"]},
    {"id": "gucci_ford", "designer": "tom_ford", "dbrand": "gucci", "name": "Gucci by Tom Ford (1995–2004)", "latin": "Gucci Tom Ford",
     "years": (1995, 2004), "fake_risk": True,
     "core": re.compile(r"グッチ|gucci"),
     "proof": re.compile(r"トム\s?・?\s?フォード|tom\s?ford"),
     "queries": ["グッチ トムフォード期", "gucci tom ford 2002", "グッチ トムフォード ヴィンテージ"]},
]

def _kb(bid):
    """Регулярка бренда из базы знаний (латиница + японская запись)."""
    return knowledge.BRANDS[bid]["re"]


def _line(pid, name, latin, years, bid, designer, queries, proof=r"$^", fake=False, cat="", note="", exclude=""):
    return {"id": pid, "name": name, "latin": latin, "years": years, "fake_risk": fake, "designer": designer, "dbrand": bid,
            "core": _kb(bid), "proof": re.compile(proof), "queries": queries, "cat": cat, "note": note,
            "exclude": re.compile(exclude) if exclude else None}


NEW_LINES = [
    _line("saint_hedi", "Saint Laurent Paris by Hedi Slimane (2012–2016)", "Saint Laurent Paris Hedi Slimane", (2012, 2016), "saint_laurent",
          "hedi_slimane", ["サンローランパリ エディ期", "saint laurent paris hedi slimane", "サンローラン 13aw"], r"エディ|スリマン|hedi|slimane", True),
    _line("saint_pilati", "Saint Laurent / YSL by Stefano Pilati (2004–2011)", "Yves Saint Laurent Stefano Pilati", (2004, 2011), "saint_laurent",
          "stefano_pilati", ["イヴサンローラン ピラーティ", "yves saint laurent pilati", "サンローラン 07aw"], r"ピラーティ|pilati|rive gauche|リヴゴーシュ", True),
    _line("margiela_martin", "Maison Martin Margiela (1989–2009)", "Maison Martin Margiela archive", (1989, 2009), "margiela",
          "martin_margiela", ["マルタンマルジェラ アーカイブ", "martin margiela archive", "マルジェラ 初期 タビ"], r"マルタン|martin margiela|artisanal|アルチザナル|アーティザナル|白タグ", True),
    _line("rick_early", "Rick Owens (1999–2012)", "Rick Owens archive", (1999, 2012), "rick_owens",
          "rick_owens_d", ["リックオウエンス アーカイブ", "rick owens archive", "リックオウエンス 初期"], r"$^", False,
          note="Годы по отметке в названии; у базы знаний по Рику Оуэнсу уверенность низкая."),
    _line("cc_poell", "Carol Christian Poell (1995–2012)", "Carol Christian Poell", (1995, 2012), "cc_poell",
          "carol_christian_poell_d", ["キャロルクリスチャンポエル", "carol christian poell", "ポエル 初期"], r"$^", False),
    _line("ann_d", "Ann Demeulemeester (1995–2013)", "Ann Demeulemeester archive", (1995, 2013), "ann_d",
          "ann_demeulemeester_d", ["アンドゥムルメステール アーカイブ", "ann demeulemeester archive", "アンドゥムルメステール 初期"], r"$^", False),
    _line("junya", "Junya Watanabe (1995–2009)", "Junya Watanabe archive", (1995, 2009), "junya",
          "junya_watanabe", ["ジュンヤワタナベ アーカイブ", "junya watanabe archive", "ジュンヤワタナベ 03aw"]),
    _line("hysteric", "Hysteric Glamour (1990–2009)", "Hysteric Glamour vintage", (1990, 2009), "hysteric",
          "nobuhiko_kitamura", ["ヒステリックグラマー ヴィンテージ", "hysteric glamour vintage", "ヒステリックグラマー 90s"]),
    _line("bape", "A Bathing Ape (1993–2011)", "A Bathing Ape vintage", (1993, 2011), "bape",
          "nigo", ["ア ベイシング エイプ 初期", "bape vintage", "エイプ nigo 初期"], r"nigo|ニゴー", True),
    _line("visvim", "visvim (2001–2012)", "visvim archive", (2001, 2012), "visvim",
          "hiroki_nakamura", ["ビズビム アーカイブ", "visvim archive", "ビズビム 初期"]),
    _line("issey_old", "Issey Miyake / Homme Plissé (1990–2007)", "Issey Miyake Homme Plisse vintage", (1990, 2007), "issey",
          "naoki_takizawa", ["イッセイミヤケ ヴィンテージ", "issey miyake vintage", "オムプリッセ 90s"], r"滝沢|takizawa|me issey|ミーイッセイ|a-poc|ア-ポック"),
    _line("celine_phoebe", "Celine by Phoebe Philo (2008–2018)", "Celine Phoebe Philo", (2008, 2018), "celine",
          "phoebe_philo", ["旧セリーヌ フィービー", "celine phoebe philo", "セリーヌ フィービー期"], r"フィービー|phoebe|philo|旧セリーヌ|旧ロゴ|old celine", True),
    _line("balenciaga_nicolas", "Balenciaga by Nicolas Ghesquière (1997–2012)", "Balenciaga Nicolas Ghesquiere", (1997, 2012), "balenciaga",
          "nicolas_ghesquiere", ["バレンシアガ ニコラ期", "balenciaga nicolas ghesquiere", "バレンシアガ ゲスキエール"], r"ニコラ|ゲスキエール|ジェスキエール|ghesqui|nicolas", True),
    _line("jil_raf", "Jil Sander by Raf Simons (2005–2012)", "Jil Sander Raf Simons", (2005, 2012), "jil_sander",
          "raf_simons_d", ["ジルサンダー ラフシモンズ期", "jil sander raf simons", "ジルサンダー 08aw"], r"ラフ|シモンズ|raf|simons"),
    _line("dior_raf", "Dior by Raf Simons (2012–2015)", "Dior Raf Simons", (2012, 2015), "dior",
          "raf_simons_d", ["ディオール ラフシモンズ", "dior raf simons", "ディオール ラフ期"], r"ラフ|シモンズ|raf|simons", True, exclude=r"dior\s?homme|ディオール\s?オム"),
    _line("vivienne_archive", "Vivienne Westwood (1990–2009)", "Vivienne Westwood vintage", (1990, 2009), "vivienne",
          "vivienne_westwood_d", ["ヴィヴィアンウエストウッド ヴィンテージ", "vivienne westwood vintage", "ヴィヴィアン 初期 オーブ"], r"man label|マンレーベル|red label|レッドレーベル", True),
    _line("mcqueen_lee", "Alexander McQueen by Lee McQueen (1996–2010)", "Alexander McQueen Lee archive", (1996, 2010), "mcqueen",
          "alexander_mcqueen_d", ["アレキサンダーマックイーン リー期", "alexander mcqueen archive", "マックイーン 初期 スカル"], r"リー期|lee mcqueen|リーマックイーン", True),
    _line("lanvin_elbaz", "Lanvin by Alber Elbaz (2001–2015)", "Lanvin Alber Elbaz", (2001, 2015), "lanvin",
          "alber_elbaz", ["ランバン アルベールエルバス", "lanvin alber elbaz", "ランバン オム 08aw"], r"エルバス|elbaz|lanvin homme|ランバンオム"),
    _line("bottega_maier", "Bottega Veneta by Tomas Maier (2001–2018)", "Bottega Veneta Tomas Maier", (2001, 2018), "bottega",
          "tomas_maier", ["ボッテガヴェネタ マイヤー期", "bottega veneta tomas maier", "ボッテガヴェネタ イントレチャート ヴィンテージ"], r"マイヤー|maier", True),
    _line("ura_hara", "Neighborhood / WTAPS (1998–2009)", "Neighborhood WTAPS vintage", (1998, 2009), "neighborhood",
          "", ["ネイバーフッド 初期", "neighborhood vintage", "ダブルタップス 初期"]),
    _line("chrome_old", "Chrome Hearts (1990–2009)", "Chrome Hearts vintage", (1990, 2009), "chrome_hearts",
          "", ["クロムハーツ ヴィンテージ", "chrome hearts vintage", "クロムハーツ 90s"], r"made in usa|usa製|ロサンゼルス", True),
]

PRESETS = PRESETS + NEW_LINES
BY_ID = {p["id"]: p for p in PRESETS}


def public_presets():
    return [{"id": p["id"], "name": p["name"], "queries": p["queries"], "latin": p["latin"], "designer": p.get("designer", ""),
             "dbrand": p.get("dbrand", ""), "years": list(p["years"]), "fake_risk": p["fake_risk"], "note": p.get("note", "")}
            for p in PRESETS]


def detect(name):
    """Возвращает описание архивной линии, если название похоже на архивную вещь, иначе None.

    Правила: бренд (core) + хотя бы одно из: год/сезон внутри эпохи, имя дизайнера/«проба» эпохи, слово archive/vintage.
    Если в названии есть явные годы и ВСЕ они вне эпохи линии (и проб нет), линия не подходит.
    """
    t = unicodedata.normalize("NFKC", name or "").lower()
    yrs = years_in(t)
    for p in PRESETS:
        if not p["core"].search(t) or (p.get("exclude") and p["exclude"].search(t)):
            continue
        in_range = [y for y in yrs if p["years"][0] <= y <= p["years"][1]]
        proof = bool(p["proof"].search(t))
        hint = bool(HINT_RE.search(t))
        if yrs and not in_range and not proof:
            continue
        if not (in_range or proof or hint):
            continue
        return {"preset": p["id"], "brand": p["name"], "years": in_range,
                "era_evidence": bool(in_range or proof), "fake_risk": p["fake_risk"]}
    return None
