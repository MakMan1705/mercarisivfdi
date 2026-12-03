"""Офлайн-словарь для перевода японских названий лотов: бренды, состояние, категории."""
import re
import unicodedata

# Японское написание бренда -> латиница (так бренды ищут на Avito, Vestiaire, Taobao)
BRANDS = {
    "ディオールオム": "Dior Homme", "ディオール オム": "Dior Homme", "ディオール": "Dior",
    "エディ・スリマン": "Hedi Slimane", "エディスリマン": "Hedi Slimane",
    "ヘルムートラング": "Helmut Lang", "ヘルムート・ラング": "Helmut Lang", "ヘルムート ラング": "Helmut Lang",
    "ナンバーナイン": "Number (N)ine", "ナンバー ナイン": "Number (N)ine",
    "ラフシモンズ": "Raf Simons", "ラフ・シモンズ": "Raf Simons", "ラフ シモンズ": "Raf Simons",
    "コムデギャルソン": "Comme des Garcons", "コム デ ギャルソン": "Comme des Garcons",
    "オムプリュス": "Homme Plus", "ヨウジヤマモト": "Yohji Yamamoto", "ジュンヤワタナベ": "Junya Watanabe",
    "アンダーカバー": "Undercover", "メゾンマルジェラ": "Maison Margiela", "マルジェラ": "Maison Margiela",
    "グッチ": "Gucci", "トム・フォード": "Tom Ford", "トムフォード": "Tom Ford",
    "プラダ": "Prada", "サンローラン": "Saint Laurent", "バレンシアガ": "Balenciaga",
    "ルイヴィトン": "Louis Vuitton", "ルイ・ヴィトン": "Louis Vuitton", "シャネル": "Chanel",
    "エルメス": "Hermes", "ジャンポールゴルチエ": "Jean Paul Gaultier", "ゴルチエ": "Gaultier",
    "ヒステリックグラマー": "Hysteric Glamour", "ナイキ": "Nike", "アディダス": "Adidas",
    "ユニクロ": "Uniqlo", "シュプリーム": "Supreme", "ステューシー": "Stussy",
    "ボッテガヴェネタ": "Bottega Veneta",
}

# Термины -> русский
TERMS = {
    "エディ期": "эра Эди Слимана", "エディ時代": "эра Эди Слимана",
    "超美品": "в идеальном состоянии", "美品": "отличное состояние", "新品同様": "как новое",
    "新品": "новое", "未使用に近い": "почти не использовалось", "未使用": "не использовалось",
    "中古": "б/у", "ジャンク": "неисправно/на запчасти", "訳あり": "есть дефект", "難あり": "есть недостатки",
    "傷や汚れなし": "без повреждений и пятен", "傷あり": "есть царапины", "汚れあり": "есть пятна",
    "状態良好": "хорошее состояние", "送料無料": "бесплатная доставка", "即購入OK": "можно покупать сразу",
    "即購入": "покупка сразу", "正規品": "оригинал", "本物": "подлинник", "国内正規": "официальная поставка",
    "付属品": "комплектация", "箱付き": "с коробкой", "完品": "полный комплект", "限定": "лимитированный",
    "初期": "ранний период", "希少": "редкий", "激レア": "супер-редкий", "名作": "знаковая вещь",
    "アーカイブ": "архив", "ヴィンテージ": "винтаж", "ビンテージ": "винтаж", "古着": "секонд-хенд",
    "現行": "актуальная коллекция", "イタリア製": "сделано в Италии", "日本製": "сделано в Японии",
    "オーストリア製": "сделано в Австрии", "サイズ": "размер", "春夏": "весна-лето", "秋冬": "осень-зима",
    "ライダース": "байкерская", "レザー": "кожаная", "ジャケット": "куртка", "ブルゾン": "блузон",
    "コート": "пальто", "デニム": "деним", "ジーンズ": "джинсы", "パンツ": "брюки", "スキニー": "скинни",
    "シャツ": "рубашка", "Tシャツ": "футболка", "ニット": "трикотаж", "セーター": "свитер",
    "ネクタイ": "галстук", "ベルト": "ремень", "バッグ": "сумка", "財布": "кошелёк", "ブーツ": "ботинки",
    "スニーカー": "кроссовки", "シューズ": "обувь", "時計": "часы", "ボンテージ": "бондаж",
    "ミリタリー": "милитари", "ボンバー": "бомбер", "ドクロ": "череп", "髑髏": "череп", "ウール": "шерсть",
    "シルク": "шёлк", "ボストンバッグ": "сумка-бостон", "モノグラム": "монограмма",
    "まとめ売り": "лот из нескольких вещей", "説明書": "инструкция", "状態": "состояние", "です": "", "ます": "",
}


def _compile(d):
    keys = sorted(d, key=len, reverse=True)
    return re.compile("|".join(re.escape(k) for k in keys))


_BRAND_RE = _compile(BRANDS)
_TERM_RE = _compile(TERMS)


def normalize(text):
    return unicodedata.normalize("NFKC", text or "")


def translate(text, to_ru=True):
    """Грубый перевод по словарю: бренды латиницей, термины по-русски, остальное без изменений."""
    t = _BRAND_RE.sub(lambda m: BRANDS[m.group(0)], normalize(text))
    for latin in set(BRANDS.values()):  # «DIOR HOMME ディオールオム» -> один бренд, а не два подряд
        t = re.sub(r"(?i)(%s)(\s+\1)+(?![\w])" % re.escape(latin), r"\1", t)
    if to_ru:
        # пробелы вокруг терминов, чтобы соседние слова не склеивались («шерсть пальто»)
        t = _TERM_RE.sub(lambda m: " " + TERMS[m.group(0)] + " ", t)
    return re.sub(r"[ \t]+", " ", t).strip()


def latin_query(name, limit=6):
    """Латинская часть названия (бренды переведены на латиницу): для поиска на Avito/Vestiaire/Taobao."""
    t = _BRAND_RE.sub(lambda m: " " + BRANDS[m.group(0)] + " ", normalize(name))
    words, seen = [], set()
    for w in re.findall(r"[A-Za-z0-9'()&.\-]+", t):
        key = w.lower().strip(".-")
        if len(key) < 2 or key in seen or key in {"size", "new", "used"}:
            continue
        seen.add(key)
        words.append(w)
    return " ".join(words[:limit])


# --- бренды в названии (для рекомендаций) ---
BRAND_JP = {}
for _jp, _lat in BRANDS.items():
    BRAND_JP.setdefault(_lat, _jp.replace(" ", ""))
_CANON = sorted(set(BRANDS.values()), key=len, reverse=True)


def brands_in(text):
    """Канонические (латинские) названия брендов, найденные в тексте; «Dior» внутри «Dior Homme» не дублируется."""
    t = _BRAND_RE.sub(lambda m: " " + BRANDS[m.group(0)] + " ", normalize(text)).lower()
    found = []
    for b in _CANON:
        bl = b.lower()
        if bl in t and not any(bl in f.lower() for f in found):
            found.append(b)
    return found
