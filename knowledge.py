"""База знаний: бренды, дизайнеры и их периоды, категории, размеры, цвета, подборки.

Как определяется дизайнер лота (честно): по названию лота. Основания, от сильного к слабому:
  name    — в названии прямо указан дизайнер («エディ・スリマン», «Tom Ford»);
  founder — бренд целиком принадлежит одному дизайнеру (Undercover — Jun Takahashi), годы не противоречат;
  season  — год/сезон в названии (04AW) попадает в срок работы дизайнера в этом бренде;
  keyword — в названии есть название коллекции этого периода.
Сроки работы дизайнеров взяты из исследования (Wikipedia, Vogue, BoF и др.), источники и число подтверждений
лежат в kb_sources.py. Подлинность вещи это НЕ подтверждает: определяется только то, чей период указан в названии.
"""
import re
import unicodedata

from kb_sources import SOURCES


def norm(s):
    return unicodedata.normalize("NFKC", s or "").lower()


# ------------------------------------------------------------------ бренды
# (id, название, regex EN, regex JP, запрос JP, запрос EN, популярный)
_B = [
    ("dior_homme", "Dior Homme", r"dior\s?homme", r"ディオール\s?オム", "ディオールオム", "dior homme", True),
    ("dior", "Dior", r"\bdior\b|christian dior", r"ディオール|クリスチャンディオール", "ディオール", "dior", True),
    ("saint_laurent", "Saint Laurent", r"saint\s?laurent|\bysl\b|yves\s?saint", r"サンローラン|イヴサンローラン", "サンローラン", "saint laurent", True),
    ("celine", "Celine", r"celine|céline", r"セリーヌ", "セリーヌ", "celine", True),
    ("helmut_lang", "Helmut Lang", r"helmut\s?lang", r"ヘルムート\s?・?\s?ラング", "ヘルムートラング", "helmut lang", True),
    ("number_nine", "Number (N)ine", r"number\s?\(?n\)?ine", r"ナンバー\s?ナイン", "ナンバーナイン", "number nine", True),
    ("soloist", "The Soloist", r"the\s?soloist|\bsoloist\b", r"ソロイスト", "ソロイスト", "the soloist", False),
    ("undercover", "Undercover", r"undercover", r"アンダーカバー", "アンダーカバー", "undercover", True),
    ("junya", "Junya Watanabe", r"junya\s?watanabe", r"ジュンヤ\s?ワタナベ", "ジュンヤワタナベ", "junya watanabe", False),
    ("cdg", "Comme des Garçons", r"comme des gar|\bcdg\b", r"コム\s?デ\s?ギャルソン", "コムデギャルソン", "comme des garcons", True),
    ("yohji", "Yohji Yamamoto", r"yohji\s?yamamoto|\by'?s for men\b", r"ヨウジ\s?ヤマモト", "ヨウジヤマモト", "yohji yamamoto", True),
    ("raf_simons", "Raf Simons", r"raf\s?simons", r"ラフ\s?・?\s?シモンズ", "ラフシモンズ", "raf simons", True),
    ("jil_sander", "Jil Sander", r"jil\s?sander", r"ジル\s?サンダー", "ジルサンダー", "jil sander", False),
    ("gucci", "Gucci", r"gucci", r"グッチ", "グッチ", "gucci", True),
    ("margiela", "Maison Margiela", r"margiela", r"マルジェラ|マルタン\s?・?\s?マルジェラ", "マルジェラ", "margiela", True),
    ("balenciaga", "Balenciaga", r"balenciaga", r"バレンシアガ", "バレンシアガ", "balenciaga", True),
    ("rick_owens", "Rick Owens", r"rick\s?owens|drkshdw", r"リック\s?オウエンス", "リックオウエンス", "rick owens", True),
    ("ann_d", "Ann Demeulemeester", r"ann\s?demeulemeester", r"アン\s?ドゥムルメステール", "アンドゥムルメステール", "ann demeulemeester", False),
    ("cc_poell", "Carol Christian Poell", r"carol\s?christian\s?poell", r"キャロル\s?クリスチャン\s?ポエル", "キャロルクリスチャンポエル", "carol christian poell", False),
    ("hysteric", "Hysteric Glamour", r"hysteric\s?glamou?r", r"ヒステリック\s?グラマー", "ヒステリックグラマー", "hysteric glamour", True),
    ("bape", "Bape", r"\bbape\b|a bathing ape", r"ベイプ|ア\s?ベイシング\s?エイプ", "ベイプ", "bape", True),
    ("visvim", "Visvim", r"visvim", r"ビズビム", "ビズビム", "visvim", False),
    ("kapital", "Kapital", r"kapital", r"キャピタル", "キャピタル", "kapital", True),
    ("issey", "Issey Miyake", r"issey\s?miyake", r"イッセイ\s?ミヤケ", "イッセイミヤケ", "issey miyake", False),
    ("prada", "Prada", r"\bprada\b", r"プラダ", "プラダ", "prada", True),
    ("louis_vuitton", "Louis Vuitton", r"louis\s?vuitton", r"ルイ\s?ヴィトン|ルイ\s?ビトン", "ルイヴィトン", "louis vuitton", True),
    ("burberry", "Burberry", r"burberry", r"バーバリー", "バーバリー", "burberry", False),
    ("givenchy", "Givenchy", r"givenchy", r"ジバンシ[ィイー]", "ジバンシィ", "givenchy", False),
    ("balmain", "Balmain", r"balmain", r"バルマン", "バルマン", "balmain", False),
    ("chrome_hearts", "Chrome Hearts", r"chrome\s?hearts", r"クロムハーツ", "クロムハーツ", "chrome hearts", True),
    ("vivienne", "Vivienne Westwood", r"vivienne\s?westwood", r"ヴィヴィアン|ヴィヴィアンウエストウッド", "ヴィヴィアンウエストウッド", "vivienne westwood", True),
    ("supreme", "Supreme", r"\bsupreme\b", r"シュプリーム", "シュプリーム", "supreme", True),
    ("nike", "Nike", r"\bnike\b", r"ナイキ", "ナイキ", "nike", True),
    ("stone_island", "Stone Island", r"stone\s?island", r"ストーンアイランド", "ストーンアイランド", "stone island", True),
    ("moncler", "Moncler", r"moncler", r"モンクレール", "モンクレール", "moncler", True),
    ("polo", "Polo Ralph Lauren", r"polo\s?ralph|ralph\s?lauren", r"ラルフ\s?ローレン", "ラルフローレン", "polo ralph lauren", True),
    ("stussy", "Stüssy", r"st[uü]ssy", r"ステューシー", "ステューシー", "stussy", True),
    ("carhartt", "Carhartt", r"carhartt", r"カーハート", "カーハート", "carhartt", True),
    ("arcteryx", "Arc'teryx", r"arc'?teryx", r"アークテリクス", "アークテリクス", "arcteryx", True),
    ("acne", "Acne Studios", r"acne\s?studios", r"アクネ", "アクネストゥディオズ", "acne studios", True),
    ("amiri", "Amiri", r"\bamiri\b", r"アミリ", "アミリ", "amiri", True),
    ("chanel", "Chanel", r"chanel", r"シャネル", "シャネル", "chanel", True),
    ("bottega", "Bottega Veneta", r"bottega\s?veneta", r"ボッテガ\s?ヴェネタ", "ボッテガヴェネタ", "bottega veneta", True),
    ("vetements", "Vetements", r"vetements", r"ヴェトモン", "ヴェトモン", "vetements", True),
    ("erd", "Enfants Riches Déprimés", r"enfants\s?riches|\berd\b", r"アンファン\s?リッシュ", "enfants riches deprimes", "enfants riches deprimes", True),
    ("off_white", "Off-White", r"off[\s-]?white", r"オフホワイト", "オフホワイト", "off-white", False),
    ("julius", "Julius", r"\bjulius\b", r"ユリウス", "ユリウス", "julius", False),
    ("if6was9", "If Six Was Nine", r"if\s?six\s?was\s?nine", r"イフシックスワズナイン", "イフシックスワズナイン", "if six was nine", False),
    ("lgb", "Le Grande Bleu (L.G.B.)", r"le\s?grande\s?bleu|\bl\.?g\.?b\.?\b", r"ルグランブルー", "ルグランブルー", "le grande bleu", False),
    ("b5351", "5351 Pour Les Hommes", r"5351\s?pour", r"5351", "5351 pour les hommes", "5351 pour les hommes", False),
    ("mcqueen", "Alexander McQueen", r"alexander\s?mcqueen|mcqueen|\bamq\b", r"アレキサンダー\s?マックイーン|マックイーン", "アレキサンダーマックイーン", "alexander mcqueen", True),
    ("lanvin", "Lanvin", r"lanvin", r"ランバン", "ランバン", "lanvin", False),
    ("calvin_klein", "Calvin Klein 205W39NYC", r"calvin\s?klein", r"カルバン\s?クライン", "カルバンクライン", "calvin klein 205w39nyc", False),
    ("wtaps", "WTAPS", r"\bwtaps\b", r"ダブルタップス", "ダブルタップス", "wtaps", True),
    ("neighborhood", "Neighborhood", r"neighbou?rhood", r"ネイバーフッド", "ネイバーフッド", "neighborhood", True),
    ("sacai", "Sacai", r"\bsacai\b", r"サカイ", "サカイ", "sacai", False),
    ("mihara", "Mihara Yasuhiro", r"mihara\s?yasuhiro", r"ミハラヤスヒロ", "ミハラヤスヒロ", "mihara yasuhiro", False),
    ("kolor", "Kolor", r"\bkolor\b", r"カラー(?=\s*(?:ジャケット|シャツ|パンツ))", "kolor", "kolor", False),
    ("beauty_beast", "Beauty:Beast", r"beauty\s?:?\s?beast", r"ビューティー\s?ビースト", "ビューティービースト", "beauty beast", False),
]
BRANDS = {}
for _id, _n, _en, _jp, _qj, _qe, _pop in _B:
    BRANDS[_id] = {"id": _id, "name": _n, "re": re.compile(f"(?:{_en})|(?:{_jp})"), "q_jp": _qj, "q_en": _qe, "popular": _pop}
BRAND_ORDER = [b[0] for b in _B]            # более специфичные идут раньше (dior_homme раньше dior)
BRAND_SHADOW = {"dior": {"dior_homme"}}     # если нашёлся dior_homme, просто dior не считаем


def brands_in(t):
    found = [bid for bid in BRAND_ORDER if BRANDS[bid]["re"].search(t)]
    for main, shadows in BRAND_SHADOW.items():
        if main in found and any(s in found for s in shadows):
            found.remove(main)
    return found


# ------------------------------------------------------------------ дизайнеры и периоды
# era: бренд(ы), срок работы (from/to — годы работы; y — годы сезонов коллекций), edge — «пограничные» годы смены дизайнера,
# founder — бренд принадлежит самому дизайнеру, kw — названия коллекций периода, src — ключ в kb_sources.SOURCES.
def _era(brands, frm, to, y=None, edge=(), founder=False, kw=None, src="", role=""):
    return {"brands": brands if isinstance(brands, list) else [brands], "from": frm, "to": to,
            "y": y or (frm, to or 2100), "edge": list(edge), "founder": founder, "kw": re.compile(kw) if kw else None,
            "src": src, "role": role}


_D = [
    ("hedi_slimane", "Hedi Slimane", r"hedi\s?slimane|\bslimane\b|エディ\s?・?\s?スリマン|エディ期|エディ時代|エディー|スリマン",
     "Эди Слиман", [
         _era("dior_homme", 2000, 2007, (2001, 2007), [2007], False, r"solitaire|reflexion|follow me|luster|ラスター|victim of the crime|we look good together|navigate",
              "Dior Homme|Hedi Slimane", "креативный директор Dior Homme"),
         _era("saint_laurent", 2012, 2016, (2013, 2016), [2016], False, None, "Saint Laurent|Hedi Slimane", "креативный директор Saint Laurent"),
         _era("celine", 2018, 2024, (2019, 2024), [2024], False, None, "Celine|Hedi Slimane", "креативный директор Celine")]),
    ("kris_van_assche", "Kris Van Assche", r"kris\s?van\s?assche|クリス\s?・?\s?ヴァン\s?アッシュ|ヴァンアッシュ",
     "Крис Ван Ассш", [_era("dior_homme", 2007, 2018, (2008, 2018), [2007, 2008], False, None, "Dior Homme|Kris Van Assche", "артистический директор Dior Homme")]),
    ("kim_jones", "Kim Jones", r"kim\s?jones|キム\s?・?\s?ジョーンズ",
     "Ким Джонс", [_era(["dior", "dior_homme"], 2018, 2025, (2019, 2025), [2019], False, None, "Dior Homme|Kim Jones", "артистический директор Dior Men"),
                   _era("louis_vuitton", 2011, 2018, (2012, 2018), [2018], False, None, "Louis Vuitton Men's|Kim Jones", "артистический директор Louis Vuitton Men's")]),
    ("anthony_vaccarello", "Anthony Vaccarello", r"vaccarello|ヴァカレロ|ヴァッカレロ|アンソニー\s?・?\s?ヴァカレロ",
     "Энтони Ваккарелло", [_era("saint_laurent", 2016, 2026, (2017, 2026), [2017], False, None, "Saint Laurent|Anthony Vaccarello", "креативный директор Saint Laurent")]),
    ("phoebe_philo", "Phoebe Philo", r"phoebe\s?philo|フィービー\s?・?\s?ファイロ|旧セリーヌ|old\s?celine|フィービー期",
     "Фиби Фило", [_era("celine", 2008, 2018, (2009, 2018), [2018], False, None, "Celine|Phoebe Philo", "креативный директор Celine")]),
    ("helmut_lang_d", "Helmut Lang", r"$^", "Хельмут Ланг",
     [_era("helmut_lang", 1986, 2005, (1986, 2005), [2005], True, None, "Helmut Lang|Helmut Lang (founder)", "основатель и дизайнер")]),
    ("takahiro_miyashita", "Takahiro Miyashita", r"宮下\s?貴裕|宮下|miyashita|ミヤシタ",
     "Такахиро Мияшита", [_era("number_nine", 1997, 2009, (1997, 2009), [2009], True, None, "Number (N)ine|Takahiro Miyashita", "основатель и дизайнер Number (N)ine"),
                          _era("soloist", 2010, None, (2010, 2100), [], True, None, "Number (N)ine|Takahiro Miyashita The Soloist", "дизайнер The Soloist")]),
    ("jun_takahashi", "Jun Takahashi", r"jun\s?takahashi|高橋\s?盾|ジュン\s?タカハシ",
     "Дзюн Такахаси", [_era("undercover", 1994, None, (1994, 2100), [], True, r"scab|スカブ|but beautiful|arts\s?&?\s?crafts|witches\s?cell|ウィッチズ|chaos|カオス",
                            "Undercover|Jun Takahashi", "основатель и дизайнер Undercover")]),
    ("rei_kawakubo", "Rei Kawakubo", r"rei\s?kawakubo|川久保\s?玲|レイ\s?カワクボ",
     "Рэй Кавакубо", [_era("cdg", 1969, None, (1969, 2100), [], True, None, "Comme des Garcons|Rei Kawakubo (house)", "основательница Comme des Garçons")]),
    ("junya_watanabe", "Junya Watanabe", r"junya|ジュンヤ",
     "Дзюнъя Ватанабэ", [_era(["junya", "cdg"], 1992, None, (1992, 2100), [], False, None, "Comme des Garcons|Junya Watanabe", "дизайнер Junya Watanabe")]),
    ("yohji_yamamoto_d", "Yohji Yamamoto", r"$^", "Ёдзи Ямамото",
     [_era("yohji", 1972, None, (1972, 2100), [], True, None, "Yohji Yamamoto|Yohji Yamamoto", "основатель и дизайнер")]),
    ("raf_simons_d", "Raf Simons", r"raf\s?simons|ラフ\s?・?\s?シモンズ", "Раф Симонс", [
        _era("raf_simons", 1995, None, (1995, 2100), [], True, r"riot\s?riot\s?riot|virginia\s?creeper|consumed|radioactivity|ヴァージニアクリーパー", "Raf Simons|Raf Simons (own label)", "собственный бренд"),
        _era("jil_sander", 2005, 2012, (2006, 2012), [2012], False, None, "Raf Simons|Raf Simons at Jil Sander", "креативный директор Jil Sander"),
        _era("dior", 2012, 2015, (2013, 2016), [2012, 2016], False, None, "Raf Simons|Raf Simons at Christian Dior", "креативный директор Dior"),
        _era("calvin_klein", 2016, 2018, (2017, 2018), [2016, 2018], False, None, "Raf Simons|Raf Simons at Calvin Klein", "главный креативный директор Calvin Klein"),
        _era("prada", 2020, None, (2020, 2100), [], False, None, "Prada|Raf Simons (co-creative director)", "со-креативный директор Prada")]),
    ("tom_ford", "Tom Ford", r"tom\s?ford|トム\s?・?\s?フォード|トムフォード期",
     "Том Форд", [_era("gucci", 1994, 2004, (1995, 2004), [2004], False, None, "Gucci|Tom Ford", "креативный директор Gucci"),
               _era("saint_laurent", 2000, 2004, (2001, 2004), [2004], False, None, "Saint Laurent|Tom Ford", "креативный директор YSL Rive Gauche")]),
    ("alessandro_michele", "Alessandro Michele", r"alessandro\s?michele|アレッサンドロ\s?・?\s?ミケーレ|ミケーレ期",
     "Алессандро Микеле", [_era("gucci", 2015, 2022, (2015, 2022), [2015, 2022], False, None, "Gucci|Alessandro Michele", "креативный директор Gucci")]),
    ("martin_margiela", "Martin Margiela", r"martin\s?margiela|マルタン\s?・?\s?マルジェラ|メゾン\s?マルタン|maison\s?martin",
     "Мартин Марджела", [_era("margiela", 1988, 2009, (1989, 2009), [2009], True, None, "Maison Margiela|Martin Margiela", "основатель и дизайнер")]),
    ("john_galliano", "John Galliano", r"galliano|ガリアーノ",
     "Джон Гальяно", [_era("margiela", 2014, 2024, (2015, 2024), [2015], False, None, "Maison Margiela|John Galliano", "креативный директор Maison Margiela")]),
    ("nicolas_ghesquiere", "Nicolas Ghesquière", r"ghesqui[eè]re|ゲスキエール|ゲシェール|ニコラ\s?・?\s?ゲスキエール",
     "Николя Гескьер", [_era("balenciaga", 1997, 2012, (1998, 2012), [2012], False, None, "Balenciaga|Nicolas Ghesquiere", "креативный директор Balenciaga")]),
    ("demna", "Demna", r"\bdemna\b|デムナ|gvasalia",
     "Демна", [_era("balenciaga", 2015, 2025, (2016, 2025), [2016], False, None, "Balenciaga|Demna (Gvasalia)", "креативный директор Balenciaga"),
               _era("vetements", 2014, 2019, (2015, 2019), [], True, None, "", "сооснователь Vetements")]),
    ("riccardo_tisci", "Riccardo Tisci", r"tisci|ティッシ|リカルド\s?・?\s?ティッシ",
     "Рикардо Тиши", [_era("givenchy", 2005, 2017, (2006, 2017), [2017], False, None, "Givenchy|Riccardo Tisci", "креативный директор Givenchy"),
                      _era("burberry", 2018, 2022, (2019, 2022), [2018, 2019], False, None, "Burberry|Riccardo Tisci", "директор по креативу Burberry")]),
    ("virgil_abloh", "Virgil Abloh", r"virgil\s?abloh|ヴァージル\s?・?\s?アブロー|virgil",
     "Вирджил Абло", [_era("louis_vuitton", 2018, 2021, (2019, 2021), [2018], False, None, "Louis Vuitton Men's|Virgil Abloh", "артистический директор Louis Vuitton Men's"),
                      _era("off_white", 2013, 2021, (2013, 2021), [], True, None, "", "основатель Off-White")]),
    ("christopher_bailey", "Christopher Bailey", r"christopher\s?bailey|クリストファー\s?・?\s?ベイリー",
     "Кристофер Бейли", [_era("burberry", 2001, 2018, (2002, 2018), [2018], False, None, "Burberry|Christopher Bailey", "креативный директор Burberry")]),
    ("rick_owens_d", "Rick Owens", r"$^", "Рик Оуэнс",
     [_era("rick_owens", 1994, None, (1994, 2100), [], True, None, "Rick Owens|Rick Owens", "основатель и дизайнер")]),
    ("ann_demeulemeester_d", "Ann Demeulemeester", r"$^", "Анн Демельмейстер",
     [_era("ann_d", 1985, 2013, (1985, 2013), [2013], True, None, "Ann Demeulemeester|Ann Demeulemeester", "основательница и дизайнер")]),
    ("nigo", "Nigo", r"\bnigo\b|ニゴー", "Нигo",
     [_era("bape", 1993, 2011, (1993, 2011), [2011], True, None, "A Bathing Ape|Nigo", "основатель Bape")]),
    ("nobuhiko_kitamura", "Nobuhiko Kitamura", r"北村\s?信彦|kitamura", "Нобухико Китамура",
     [_era("hysteric", 1984, None, (1984, 2100), [], True, None, "Hysteric Glamour|Nobuhiko Kitamura", "основатель Hysteric Glamour")]),
    ("hiroki_nakamura", "Hiroki Nakamura", r"中村\s?ヒロキ|hiroki\s?nakamura", "Хироки Накамура",
     [_era("visvim", 2000, None, (2000, 2100), [], True, None, "Visvim|Hiroki Nakamura", "основатель Visvim")]),
    ("stefano_pilati", "Stefano Pilati", r"pilati|ピラーティ|ステファノ\s?・?\s?ピラーティ", "Стефано Пилати",
     [_era("saint_laurent", 2004, 2012, (2005, 2012), [2004, 2012], False, None, "Saint Laurent|Stefano Pilati", "креативный директор Yves Saint Laurent")]),
    ("alexander_mcqueen_d", "Lee Alexander McQueen", r"lee\s?mcqueen|リー\s?・?\s?マックイーン|アレキサンダー\s?マックイーン\s?本人", "Ли Александр Маккуин",
     [_era("mcqueen", 1992, 2010, (1992, 2010), [2010], True, None, "Alexander McQueen|Lee McQueen", "основатель и дизайнер"),
      _era("givenchy", 1996, 2001, (1997, 2001), [2001], False, None, "Givenchy|Alexander McQueen", "главный дизайнер Givenchy")]),
    ("sarah_burton", "Sarah Burton", r"sarah\s?burton|サラ\s?・?\s?バートン", "Сара Бёртон",
     [_era("mcqueen", 2010, 2023, (2010, 2023), [2010, 2023], False, None, "Alexander McQueen|Sarah Burton", "креативный директор Alexander McQueen"),
      _era("givenchy", 2024, None, (2024, 2100), [], False, None, "Givenchy|Sarah Burton", "креативный директор Givenchy")]),
    ("tomas_maier", "Tomas Maier", r"tomas\s?maier|トーマス\s?・?\s?マイヤー", "Томас Майер",
     [_era("bottega", 2001, 2018, (2002, 2018), [2018], False, None, "Bottega Veneta|Tomas Maier", "креативный директор Bottega Veneta")]),
    ("daniel_lee", "Daniel Lee", r"daniel\s?lee|ダニエル\s?・?\s?リー", "Дэниел Ли",
     [_era("bottega", 2018, 2021, (2019, 2021), [2018, 2021], False, None, "Bottega Veneta|Daniel Lee", "креативный директор Bottega Veneta"),
      _era("burberry", 2022, None, (2022, 2100), [2022], False, None, "Burberry|Daniel Lee", "главный креативный директор Burberry")]),
    ("matthieu_blazy", "Matthieu Blazy", r"blazy|マチュー\s?・?\s?ブレイジー", "Матьё Блази",
     [_era("bottega", 2021, 2024, (2022, 2024), [2021, 2024], False, None, "Bottega Veneta|Matthieu Blazy", "креативный директор Bottega Veneta")]),
    ("alber_elbaz", "Alber Elbaz", r"elbaz|アルベール\s?・?\s?エルバズ|アルベル\s?エルバス", "Альбер Эльбаз",
     [_era("lanvin", 2001, 2015, (2002, 2015), [2001, 2015], False, None, "Lanvin|Alber Elbaz", "художественный директор Lanvin")]),
    ("lucas_ossendrijver", "Lucas Ossendrijver", r"ossendrijver|オッセンドライバー", "Лукас Оссендрейвер",
     [_era("lanvin", 2006, 2018, (2006, 2018), [2018], False, None, "Lanvin|Lucas Ossendrijver", "директор мужской линии Lanvin")]),
    ("jil_sander_d", "Jil Sander", r"jil\s?sander\s?(?:herself|本人)|ジル\s?サンダー\s?本人", "Жиль Зандер",
     [_era("jil_sander", 1968, 2004, (1980, 2004), [2004], True, None, "Jil Sander|Jil Sander", "основательница и дизайнер"),
      _era("jil_sander", 2012, 2013, (2012, 2013), [2012, 2013], True, None, "Jil Sander|Jil Sander", "возвращение основательницы")]),
    ("naoki_takizawa", "Naoki Takizawa", r"takizawa|滝沢\s?直己|タキザワ", "Наоки Такидзава",
     [_era("issey", 1994, 2007, (1994, 2007), [2007], False, None, "Issey Miyake|Naoki Takizawa", "дизайнер Issey Miyake (мужская линия с 1994, женская с 1999)")]),
    ("dai_fujiwara", "Dai Fujiwara", r"fujiwara\s?dai|dai\s?fujiwara|藤原\s?大|ダイ\s?フジワラ", "Дай Фудзивара",
     [_era("issey", 2007, 2012, (2007, 2012), [2007, 2012], False, None, "Issey Miyake|Dai Fujiwara", "креативный директор Issey Miyake")]),
    ("yusuke_takahashi", "Yusuke Takahashi", r"takahashi\s?yusuke|yusuke\s?takahashi|高橋\s?悠介", "Юсукэ Такахаси",
     [_era("issey", 2012, None, (2012, 2100), [2012], False, None, "Issey Miyake|Yusuke Takahashi", "дизайнер мужской линии Issey Miyake")]),
    ("vivienne_westwood_d", "Vivienne Westwood", r"$^", "Вивьен Вествуд",
     [_era("vivienne", 1971, 2022, (1980, 2022), [2022], True, None, "Vivienne Westwood|Vivienne Westwood", "основательница и дизайнер")]),
    ("frida_giannini", "Frida Giannini", r"giannini|フリーダ\s?・?\s?ジャンニーニ|ジャンニーニ", "Фрида Джаннини",
     [_era("gucci", 2006, 2015, (2006, 2015), [2006, 2015], False, None, "Gucci|Frida Giannini", "креативный директор Gucci")]),
    ("alexander_wang", "Alexander Wang", r"alexander\s?wang|アレキサンダー\s?ワン", "Александр Ван",
     [_era("balenciaga", 2013, 2015, (2013, 2015), [2013, 2015], False, None, "Balenciaga|Alexander Wang", "креативный директор Balenciaga")]),
    ("clare_waight_keller", "Clare Waight Keller", r"waight\s?keller|クレア\s?・?\s?ワイト\s?ケラー", "Клэр Уэйт Келлер",
     [_era("givenchy", 2017, 2020, (2018, 2020), [2017, 2020], False, None, "Givenchy|Clare Waight Keller", "артистический директор Givenchy")]),
    ("matthew_williams", "Matthew M. Williams", r"matthew\s?m?\.?\s?williams|マシュー\s?・?\s?ウィリアムズ", "Мэттью Уильямс",
     [_era("givenchy", 2020, 2023, (2020, 2023), [2020, 2023], False, None, "Givenchy|Matthew M. Williams", "креативный директор Givenchy")]),
    ("pharrell_williams", "Pharrell Williams", r"pharrell|ファレル", "Фаррелл Уильямс",
     [_era("louis_vuitton", 2023, None, (2023, 2100), [2023], False, None, "Louis Vuitton Men's|Pharrell Williams", "креативный директор Louis Vuitton Men's")]),
    ("jonathan_anderson", "Jonathan Anderson", r"jonathan\s?anderson|j\.?w\.?\s?anderson|ジョナサン\s?・?\s?アンダーソン", "Джонатан Андерсон",
     [_era("dior", 2025, None, (2025, 2100), [2025], False, None, "Dior Homme|Jonathan Anderson", "креативный директор Dior")]),
    ("colovos", "Michael & Nicole Colovos", r"colovos|コロヴォス", "Майкл и Николь Коловос",
     [_era("helmut_lang", 2006, 2014, (2006, 2014), [2006, 2014], False, None, "Helmut Lang|Michael & Nicole Colovos", "креативные директора Helmut Lang")]),
    ("glenn_martens", "Glenn Martens", r"glenn\s?martens|グレン\s?・?\s?マーティンス", "Глен Мартенс",
     [_era("margiela", 2025, None, (2025, 2100), [2025], False, None, "Maison Margiela|Glenn Martens", "креативный директор Maison Margiela")]),
    ("carol_christian_poell_d", "Carol Christian Poell", r"$^", "Кэрол Кристиан Поэлл",
     [_era("cc_poell", 1995, None, (1995, 2100), [], True, None, "Carol Christian Poell|Carol Christian Poell", "основатель и дизайнер")]),
]
DESIGNERS = {}
for _id, _n, _re, _ru, _eras in _D:
    for e in _eras:
        e["conf"] = (SOURCES.get(e["src"]) or {}).get("conf", "low" if not e["src"] else "low")
        e["sources"] = (SOURCES.get(e["src"]) or {}).get("src", [])
    DESIGNERS[_id] = {"id": _id, "name": _n, "ru": _ru, "re": re.compile(_re), "eras": _eras}

YEAR_SEASON = re.compile(r"(?<![0-9a-z])(\d{2})\s?[-_/]?\s?(?:ss|aw|fw|春夏|秋冬)(?![a-z])")
YEAR_SEASON2 = re.compile(r"(?<![a-z])(?:ss|aw|fw)\s?[-_/]?\s?'?(\d{4}|\d{2})(?![0-9])")
YEAR4 = re.compile(r"(?<![\d.])((?:19[89]\d)|(?:20[0-2]\d))(?![\d.]|\s?(?:cm|mm|円))")


def years_of(t):
    """Годы из названия: сезоны 04AW / AW04 / 2004SS и просто годы 1980–2029."""
    def y2(n):
        n = int(n)
        return 1900 + n if n >= 80 else 2000 + n
    found = set()
    for m in YEAR_SEASON.finditer(t):
        found.add(y2(m.group(1)))
    for m in YEAR_SEASON2.finditer(t):
        g = m.group(1)
        found.add(int(g) if len(g) == 4 else y2(g))
    found.update(int(y) for y in YEAR4.findall(t))
    return sorted(y for y in found if 1980 <= y <= 2029)


LEVEL_RU = {"high": "высокая", "medium": "средняя", "low": "низкая"}


def designers_in(t, brands, years):
    """Дизайнеры лота: [{id, name, brand_id, brand, from, to, level, basis, sources, src_conf}]."""
    out = []
    for d in DESIGNERS.values():
        name_hit = bool(d["re"].search(t))
        best = None
        for e in d["eras"]:
            brand_hit = next((b for b in e["brands"] if b in brands), None)
            if not brand_hit and not name_hit:
                continue
            y0, y1 = e["y"]
            inside = [y for y in years if y0 <= y <= y1]
            outside_after = [y for y in years if e["to"] and y > y1 + 1]
            basis, level = [], None
            if brand_hit and name_hit:
                basis.append("имя дизайнера в названии")
                level = "high"
            elif name_hit and not brand_hit:
                if inside and not best:
                    basis.append("имя дизайнера и год в названии")
                    level = "medium"
                elif not years or inside:
                    basis.append("имя дизайнера в названии (бренд не указан)")
                    level = "medium"
                else:
                    continue
            elif brand_hit:
                if e["kw"] and e["kw"].search(t) and (not years or inside):
                    basis.append("название коллекции периода")
                    level = "medium"
                if inside:
                    edge = all(y in e["edge"] for y in inside)
                    basis.append("год/сезон %s в периоде %d–%s%s" % (", ".join(map(str, inside)), e["from"], e["to"] or "н.в.",
                                                                       " (пограничный год смены дизайнера)" if edge else ""))
                    cand = "low" if edge else "medium"
                    level = level if level == "medium" and cand == "low" else (level or cand)
                    if level == "medium" and cand == "medium":
                        level = "medium"
                elif e["founder"] and not outside_after:
                    basis.append("бренд принадлежит этому дизайнеру")
                    level = "medium" if e["conf"] in ("high", "medium") else "low"
                    if e["to"] is None or not years:
                        level = level
                if not level:
                    continue
            if e["conf"] == "low" and level == "high":
                level = "medium"
            cur = {"id": d["id"], "name": d["name"], "ru": d["ru"], "brand_id": brand_hit or e["brands"][0],
                   "brand": BRANDS[brand_hit or e["brands"][0]]["name"], "from": e["from"], "to": e["to"], "role": e["role"],
                   "level": level, "basis": basis, "sources": e["sources"], "src_conf": e["conf"], "founder": e["founder"]}
            if not best or ["low", "medium", "high"].index(level) > ["low", "medium", "high"].index(best["level"]):
                best = cur
        if best:
            out.append(best)
    out.sort(key=lambda x: ["high", "medium", "low"].index(x["level"]))
    return out


# ------------------------------------------------------------------ категории и вес
# (id, название, группа, regex, вес г: типичный, мин, макс, источник веса)
_C = [
    ("leather_jacket", "Кожаная куртка", "outer", r"レザー.{0,6}(?:ジャケット|ブルゾン|ライダース)|ライダース|革ジャン|leather\s?(?:jacket|biker|rider)|biker\s?jacket|レザー\s?ジャケット", 1800, 1360, 2300, "parcelpath"),
    ("denim_jacket", "Джинсовая куртка", "outer", r"デニム\s?ジャケット|gジャン|denim\s?jacket|trucker\s?jacket", 800, 600, 1100, "оценка"),
    ("down", "Пуховик", "outer", r"ダウン|down\s?(?:jacket|vest|coat)|puffer|パファー|nuptse|ヌプシ", 700, 270, 2000, "parcelpath"),
    ("coat", "Пальто", "outer", r"コート|trench|\bcoat\b|チェスター|ステンカラー|ダッフル|ピーコート|オーバーコート", 1500, 1000, 2270, "parcelpath"),
    ("blazer", "Пиджак / костюм", "outer", r"テーラード|ブレザー|blazer|tailored|スーツ|\bsuit\b|セットアップ|タキシード", 900, 600, 1300, "оценка"),
    ("bomber", "Бомбер / блузон", "outer", r"ボンバー|ma-?1|ブルゾン|bomber|スタジャン|varsity|フライトジャケット|ミリタリージャケット|m-?65", 900, 600, 1300, "оценка"),
    ("vest", "Жилет", "outer", r"ベスト|\bvest\b|ジレ|gilet", 500, 300, 900, "оценка"),
    ("jacket", "Куртка", "outer", r"ジャケット|jacket|parka|パーカー\s?(?:ジャケット)|マウンテン|アノラック|ナイロンジャケット|カバーオール", 900, 500, 1500, "оценка"),
    ("jeans", "Джинсы", "bottom", r"デニム(?!\s?ジャケット)|ジーンズ|jeans?|ジーパン|\bdenim\b", 650, 360, 1090, "parcelpath"),
    ("shorts", "Шорты", "bottom", r"ショーツ|ショートパンツ|ハーフパンツ|shorts?", 300, 200, 500, "оценка"),
    ("skirt", "Юбка", "bottom", r"スカート|skirt", 300, 150, 600, "оценка"),
    ("trousers", "Брюки", "bottom", r"パンツ|スラックス|trousers?|\bpants\b|チノ|カーゴ|cargo|ボンテージ|スキニー|slacks", 500, 300, 800, "оценка"),
    ("hoodie", "Худи / свитшот", "top", r"パーカー|フーディ|hoodie|スウェット|sweat(?:shirt)?|トレーナー|zip\s?up", 550, 340, 900, "printful"),
    ("knit", "Свитер / трикотаж", "top", r"ニット|セーター|knit|sweater|カーディガン|cardigan|jumper|プルオーバー", 450, 225, 910, "parcelpath"),
    ("polo", "Поло", "top", r"ポロシャツ|polo\s?shirt|\bポロ\b", 220, 150, 300, "оценка"),
    ("shirt", "Рубашка", "top", r"(?<!t)シャツ|(?<![a-z-])shirt|ブラウス|blouse", 230, 150, 350, "оценка"),
    ("tshirt", "Футболка", "top", r"tシャツ|t-?shirt|\btee\b|カットソー|ロンt|ロングスリーブ|longsleeve|tank|タンクトップ|ノースリーブ", 160, 85, 230, "shopify"),
    ("sneakers", "Кроссовки", "shoes", r"スニーカー|sneakers?|エアマックス|air\s?max|ダンク|dunk|ジョーダン|jordan|trainers?|ハイカット|ローカット", 950, 600, 1300, "giesswein"),
    ("boots", "Ботинки / сапоги", "shoes", r"ブーツ|\bboots?\b|タビ|tabi", 1400, 900, 2200, "оценка"),
    ("sandals", "Сандалии", "shoes", r"サンダル|sandals?|スリッパ", 500, 300, 800, "оценка"),
    ("shoes", "Туфли", "shoes", r"シューズ|shoes?|革靴|ローファー|loafers?|オックスフォード|ダービー|derby|ドレスシューズ", 1000, 700, 1400, "оценка"),
    ("backpack", "Рюкзак", "bag", r"リュック|バックパック|backpack|rucksack", 900, 500, 1500, "оценка"),
    ("bag", "Сумка", "bag", r"バッグ|\bbag\b|トート|tote|ボストン|ショルダー|ボディバッグ|messenger|クラッチ|ポーチ|pouch|ハンドバッグ", 800, 300, 1500, "оценка"),
    ("wallet", "Кошелёк", "acc", r"財布|ウォレット|wallet|カードケース|コインケース|キーケース", 150, 80, 300, "оценка"),
    ("belt", "Ремень", "acc", r"ベルト|\bbelt\b", 250, 100, 450, "оценка"),
    ("hat", "Головной убор", "acc", r"キャップ|ハット|帽子|\bcap\b|\bhat\b|ニット帽|ビーニー|beanie|ベレー", 120, 60, 300, "оценка"),
    ("scarf", "Шарф / платок", "acc", r"マフラー|スカーフ|scarf|ストール|muffler|バンダナ|bandana", 200, 80, 450, "оценка"),
    ("tie", "Галстук", "acc", r"ネクタイ|\btie\b|ボウタイ", 60, 40, 100, "оценка"),
    ("jewelry", "Украшения", "acc", r"ネックレス|リング|指輪|ブレスレット|ピアス|necklace|\bring\b|bracelet|pendant|ペンダント|バングル|チョーカー", 80, 20, 250, "оценка"),
    ("glasses", "Очки", "acc", r"サングラス|眼鏡|メガネ|sunglasses|glasses|アイウェア", 150, 60, 250, "оценка"),
    ("gloves", "Перчатки", "acc", r"手袋|グローブ|gloves?", 150, 80, 300, "оценка"),
]
CATS = {}
for _id, _n, _g, _re, _t, _mn, _mx, _s in _C:
    CATS[_id] = {"id": _id, "name": _n, "group": _g, "re": re.compile(_re), "w": _t, "min": _mn, "max": _mx, "src": _s}
CAT_ORDER = [c[0] for c in _C]
GROUPS = [("top", "Верх"), ("bottom", "Низ"), ("outer", "Верхняя одежда"), ("shoes", "Обувь"), ("bag", "Сумки"), ("acc", "Аксессуары")]
PACK_G = {"top": 60, "bottom": 60, "outer": 80, "shoes": 250, "bag": 100, "acc": 40, "": 60}


CAT_Q = {"leather_jacket": "レザージャケット", "denim_jacket": "デニムジャケット", "down": "ダウン", "coat": "コート", "blazer": "テーラードジャケット",
         "bomber": "ブルゾン", "vest": "ベスト", "jacket": "ジャケット", "jeans": "デニム", "shorts": "ショーツ", "skirt": "スカート",
         "trousers": "パンツ", "hoodie": "パーカー", "knit": "ニット", "polo": "ポロシャツ", "shirt": "シャツ", "tshirt": "Tシャツ",
         "sneakers": "スニーカー", "boots": "ブーツ", "sandals": "サンダル", "shoes": "シューズ", "backpack": "リュック", "bag": "バッグ",
         "wallet": "財布", "belt": "ベルト", "hat": "キャップ", "scarf": "マフラー", "tie": "ネクタイ", "jewelry": "ネックレス",
         "glasses": "サングラス", "gloves": "グローブ"}


def category_of(t):
    for cid in CAT_ORDER:
        if CATS[cid]["re"].search(t):
            return cid
    return ""


SIZES = ["XS", "S", "M", "L", "XL", "XXL", "44", "46", "48", "50", "52", "54"]
_SZ_L = re.compile(r"(?:サイズ|size|sz)\s?[:：]?\s?(xxl|2xl|xl|xs|s|m|l|[3-6]\d)(?![a-z0-9])|(?<![a-z0-9])(xxl|xl|xs|s|m|l)(?:\s|サイズ|$|　|[,/])")


def size_of(t):
    m = _SZ_L.search(t)
    if not m:
        return ""
    v = (m.group(1) or m.group(2) or "").upper()
    return {"2XL": "XXL"}.get(v, v)


COLORS = [("black", "Чёрный", r"黒|ブラック|black"), ("white", "Белый", r"白|ホワイト|white"), ("grey", "Серый", r"グレー|灰色|gr[ae]y"),
          ("navy", "Синий", r"ネイビー|紺|青|ブルー|blue|navy|インディゴ|indigo"), ("red", "Красный", r"赤|レッド|red|ボルドー|burgundy"),
          ("green", "Зелёный", r"緑|グリーン|カーキ|オリーブ|green|khaki|olive"), ("brown", "Коричневый", r"茶|ブラウン|brown|キャメル|camel"),
          ("beige", "Бежевый", r"ベージュ|beige|アイボリー|ivory|クリーム")]
COLOR_RE = [(c, re.compile(r)) for c, _, r in COLORS]


def color_of(t):
    for c, r in COLOR_RE:
        if r.search(t):
            return c
    return ""


WOMEN = re.compile(r"レディース|ウィメンズ|women|ladies|wmns|婦人|womens")
MEN = re.compile(r"メンズ|\bmens?\b|men's|紳士")


def dept_of(t):
    if WOMEN.search(t) and not MEN.search(t):
        return "w"
    return "m" if MEN.search(t) else ""


LEATHER = re.compile(r"レザー|革|leather|ラム|lamb|カウハイド")
WOOL = re.compile(r"ウール|wool|カシミヤ|cashmere|モヘア")
HEAVY_SIZE = {"XL", "XXL", "52", "54"}


def weight_of(t, cat, size=""):
    """Оценка веса лота в упаковке, г: типичный вес категории с поправками. Это оценка, а не взвешивание."""
    if not cat:
        return 600, "категория не определена: средний вес 600 г"
    c = CATS[cat]
    w, notes = c["w"], ["тип «%s» ≈ %d г" % (c["name"].lower(), c["w"])]
    if LEATHER.search(t) and c["group"] in ("outer", "bottom", "bag"):
        w *= 1.2 if cat != "leather_jacket" else 1.0
        if cat != "leather_jacket":
            notes.append("кожа ×1.2")
    if WOOL.search(t) and c["group"] in ("outer", "top"):
        w *= 1.1
        notes.append("шерсть ×1.1")
    if size in HEAVY_SIZE:
        w *= 1.1
        notes.append("большой размер ×1.1")
    pack = PACK_G.get(c["group"], 60)
    notes.append("упаковка +%d г" % pack)
    return int(round((w + pack) / 10.0) * 10), "; ".join(notes)


# ------------------------------------------------------------------ показы (коллекции по сезонам)
# Только то, что удалось сверить. Dior Homme × Hedi Slimane: таблица коллекций со страницы Wikipedia «Dior Homme» (одна страница,
# поэтому достоверность «средняя»). Неофициальные названия (так их называют коллекционеры) помечены official=False.
_DH = "https://en.wikipedia.org/wiki/Dior_Homme"
SHOWS = {
    ("hedi_slimane", "dior_homme"): {
        "src": [_DH], "conf": "medium",
        "list": {
            "AW2001": ("Solitaire", True), "SS2002": ("Red", True), "AW2002": ("Reflexion", True), "SS2003": ("Follow Me", True),
            "AW2003": ("Luster", True), "SS2004": ("Strip", True), "AW2004": ("Victim of the Crime", False), "SS2005": ("(без названия), «Beck»", False),
            "AW2005": ("Everybody Just Looks the Same / «In the Morning»", False), "SS2006": ("«The World Was a Mess, But His Hair Was Perfect»", False),
            "AW2006": ("«These Grey Days»", False), "SS2007": ("We Look Good Together", True),
        },
        # по этим названиям (если они есть в тексте лота) показ определяется даже без сезона; короткие общие слова (red, strip) не используются
        "names": {"solitaire": "AW2001", "reflexion": "AW2002", "follow me": "SS2003", "luster": "AW2003", "ラスター": "AW2003",
                  "victim of the crime": "AW2004", "we look good together": "SS2007", "these grey days": "AW2006"},
    },
}
SHOW_KEYS = {key for tab in SHOWS.values() for key in tab["list"]}

SEASON_A = re.compile(r"(?<![0-9a-z])(\d{4}|\d{2})\s?[-_/]?\s?(ss|aw|fw|春夏|秋冬)(?![a-z])")
SEASON_B = re.compile(r"(?<![a-z])(ss|aw|fw)\s?[-_/]?\s?'?(\d{4}|\d{2})(?![0-9])")


def seasons_of(t):
    """Сезоны из названия: [(2004, 'AW'), ...]. SS/春夏 → SS, AW/FW/秋冬 → AW."""
    def y(n):
        n = int(n)
        return n if n > 1900 else (1900 + n if n >= 80 else 2000 + n)
    out = []
    for m in SEASON_A.finditer(t):
        out.append((y(m.group(1)), "SS" if m.group(2) in ("ss", "春夏") else "AW"))
    for m in SEASON_B.finditer(t):
        out.append((y(m.group(2)), "SS" if m.group(1) == "ss" else "AW"))
    return sorted(set(out))


def shows_in(t, designers):
    """К какому показу относится лот: по сезону в названии и/или по названию коллекции. Только для проверенных таблиц."""
    out = []
    for d in designers:
        if d["level"] == "low":
            continue
        tab = SHOWS.get((d["id"], d["brand_id"]))
        if not tab:
            continue
        found = {}
        for yr, se in seasons_of(t):
            key = "%s%d" % (se, yr)
            if key in tab["list"]:
                found[key] = "сезон %s%02d в названии" % (se, yr % 100)
        for nm, key in tab["names"].items():
            if nm in t:
                if key in found:
                    found[key] += " и название коллекции"
                else:
                    found[key] = "название коллекции «%s» в названии" % nm
        for key, via in found.items():
            nm, official = tab["list"][key]
            out.append({"designer_id": d["id"], "brand_id": d["brand_id"], "season": key, "name": nm, "official": official,
                        "via": via, "conf": tab["conf"], "sources": tab["src"]})
    return out


# ------------------------------------------------------------------ главный разбор названия
def analyze(name):
    t = norm(name)
    brands = brands_in(t)
    years = years_of(t)
    cat = category_of(t)
    size = size_of(t)
    designers = designers_in(t, brands, years)
    shows = shows_in(t, designers)
    w, wnote = weight_of(t, cat, size)
    return {"brands": brands, "brand": brands[0] if brands else "", "years": years, "cat": cat, "size": size,
            "color": color_of(t), "dept": dept_of(t), "designers": designers, "shows": shows, "weight_g": w, "weight_note": wnote}


def public_tag(a):
    """Короткая форма для списка лотов."""
    b = BRANDS.get(a["brand"])
    return {"brand": {"id": b["id"], "name": b["name"]} if b else None,
            "designers": [{k: d[k] for k in ("id", "name", "brand", "brand_id", "from", "to", "level", "basis", "src_conf")}
                          for d in a["designers"][:2]],
            "shows": [{k: x[k] for k in ("season", "name", "official", "via", "conf", "designer_id", "brand_id")} for x in a.get("shows", [])[:2]],
            "cat": a["cat"], "cat_name": CATS[a["cat"]]["name"] if a["cat"] else "", "size": a["size"], "color": a["color"],
            "years": a["years"][:4]}


# ------------------------------------------------------------------ запросы для поиска по бренду / дизайнеру
def brand_queries(bid):
    b = BRANDS[bid]
    return [b["q_jp"], b["q_en"]] if b["q_jp"] != b["q_en"] else [b["q_jp"]]


def designer_queries(did, brand_id=""):
    d = DESIGNERS[did]
    qs = []
    jp_names = {"hedi_slimane": ["エディ期", "エディスリマン"], "kris_van_assche": ["クリスヴァンアッシュ"], "tom_ford": ["トムフォード期", "トムフォード"],
                "kim_jones": ["キムジョーンズ"], "raf_simons_d": ["初期", "アーカイブ"], "riccardo_tisci": ["ティッシ"],
                "virgil_abloh": ["ヴァージルアブロー"], "alessandro_michele": ["ミケーレ"], "john_galliano": ["ガリアーノ"],
                "phoebe_philo": ["フィービー", "旧セリーヌ"], "nicolas_ghesquiere": ["ニコラ ジェスキエール", "ゲスキエール期"], "martin_margiela": ["マルタン期", "アーカイブ"],
                "alexander_mcqueen_d": ["リー期", "アーカイブ"], "stefano_pilati": ["ステファノピラーティ"], "tomas_maier": ["トーマスマイヤー"],
                "alber_elbaz": ["アルベールエルバス"], "daniel_lee": ["ダニエルリー"], "matthieu_blazy": ["マチューブレイジー"]}.get(did, [])
    en_name = d["name"].lower()
    for e in d["eras"]:
        for b in e["brands"][:1]:
            if brand_id and b != brand_id and not (brand_id in e["brands"]):
                continue
            if b not in BRANDS:
                continue
            bq = BRANDS[b]
            for jn in jp_names[:2]:
                qs.append(f"{bq['q_jp']} {jn}")
            if not e["founder"]:
                qs.append(f"{bq['q_en']} {en_name}")
            else:
                qs.append(bq["q_jp"])
                qs.append(bq["q_en"] + " archive")
    return list(dict.fromkeys(qs))[:8]


def passes_designer(a, did, brand_id="", loose=False):
    for d in a["designers"]:
        if d["id"] == did and (not brand_id or d["brand_id"] == brand_id) and (loose or d["level"] in ("high", "medium")):
            return True
    return False


# ------------------------------------------------------------------ подборки (как «коллекции» на Grailed)
COLLECTIONS = [
    {"id": "hedi", "title": "Эра Эди Слимана", "label": "Dior Homme · Saint Laurent · Celine", "designer": "hedi_slimane",
     "about": "Вещи периодов Hedi Slimane в Dior Homme (2001–2007), Saint Laurent (2013–2016) и Celine (2019–2024). Период определяется по имени дизайнера, сезону или названию коллекции в лоте."},
    {"id": "punk", "title": "Панк-империя", "label": "Hysteric Glamour · Undercover · Beauty:Beast", "brands": ["hysteric", "undercover", "beauty_beast"],
     "about": "Японская панк-эстетика: Hysteric Glamour, Undercover, Beauty:Beast."},
    {"id": "grunge", "title": "Японский гранж", "label": "Number (N)ine · If Six Was Nine · L.G.B.", "brands": ["number_nine", "if6was9", "lgb", "julius"],
     "about": "Тёмный японский гранж 2000-х: Number (N)ine, If Six Was Nine, Le Grande Bleu, Julius."},
    {"id": "dystopia", "title": "Антиутопия", "label": "Julius · 5351 Pour Les Hommes · Yohji", "brands": ["julius", "b5351", "yohji", "rick_owens", "cc_poell"],
     "about": "Дрейп, многослойность и капюшоны: Julius, 5351, Yohji Yamamoto, Rick Owens."},
    {"id": "leather", "title": "Кожа", "label": "Куртки · брюки · сумки", "cats": ["leather_jacket"], "kw": ["レザー", "leather"],
     "about": "Кожаные куртки и вещи из кожи от архивных и дизайнерских брендов."},
    {"id": "bags", "title": "Сумки и рюкзаки", "label": "Louis Vuitton · Chanel · Prada · Gucci", "cats": ["bag", "backpack"], "brands": ["louis_vuitton", "chanel", "prada", "gucci", "bottega"],
     "about": "Сумки и рюкзаки люксовых брендов."},
]

_MORE = [
    {"id": "tomford", "title": "Эра Тома Форда", "label": "Gucci · Yves Saint Laurent", "designer": "tom_ford",
     "about": "Gucci (1994–2004) и YSL Rive Gauche (2000–2004) под руководством Тома Форда."},
    {"id": "raf", "title": "Раф Симонс", "label": "Raf Simons · Jil Sander · Dior · Calvin Klein", "designer": "raf_simons_d",
     "about": "Собственная линия Raf Simons и его периоды в Jil Sander (2005–2012), Dior (2012–2015), Calvin Klein (2016–2018), Prada."},
    {"id": "margiela_martin", "title": "Мартин Марджела", "label": "Maison Martin Margiela 1988–2009", "designer": "martin_margiela",
     "about": "Вещи Maison Martin Margiela периода самого Мартина Марджелы."},
    {"id": "phoebe", "title": "Старая Celine", "label": "Phoebe Philo 2008–2018", "designer": "phoebe_philo",
     "about": "Celine под руководством Фиби Фило, так называемая «Old Celine»."},
    {"id": "kva", "title": "Dior Homme после Слимана", "label": "Kris Van Assche 2007–2018", "designer": "kris_van_assche",
     "about": "Dior Homme в период Криса Ван Ассше."},
    {"id": "mcqueen_lee", "title": "McQueen: эра Ли", "label": "Alexander McQueen · Givenchy", "designer": "alexander_mcqueen_d",
     "about": "Вещи Ли Александра Маккуина: собственный бренд (1992–2010) и Givenchy (1996–2001)."},
    {"id": "ghesquiere", "title": "Гескьер в Balenciaga", "label": "Balenciaga 1997–2012", "designer": "nicolas_ghesquiere",
     "about": "Balenciaga периода Николя Гескьера."},
    {"id": "ura", "title": "Ура-Харадзюку", "label": "Bape · Undercover · Visvim · WTAPS · Neighborhood", "brands": ["bape", "undercover", "visvim", "wtaps", "neighborhood", "hysteric"],
     "about": "Токийская уличная мода: Bape, Undercover, Visvim, WTAPS, Neighborhood, Hysteric Glamour."},
    {"id": "avantgarde", "title": "Авангард и драпировка", "label": "CdG · Yohji · Margiela · Ann D · Rick Owens", "brands": ["cdg", "yohji", "margiela", "ann_d", "rick_owens", "cc_poell", "issey", "junya"],
     "about": "Деконструкция, асимметрия и драпировка: Comme des Garçons, Yohji Yamamoto, Margiela, Ann Demeulemeester, Rick Owens, Carol Christian Poell, Issey Miyake."},
    {"id": "tech", "title": "Экипировка и техвир", "label": "Arc'teryx · Stone Island · Moncler", "brands": ["arcteryx", "stone_island", "moncler"],
     "about": "Технологичная верхняя одежда: Arc'teryx, Stone Island, Moncler."},
    {"id": "denim", "title": "Дизайнерский деним", "label": "Джинсы и джинсовые куртки", "cats": ["jeans", "denim_jacket"],
     "brands": ["dior_homme", "saint_laurent", "helmut_lang", "number_nine", "undercover", "visvim", "kapital", "rick_owens", "balmain", "acne", "amiri"],
     "about": "Джинсы и джинсовые куртки дизайнерских и архивных брендов."},
    {"id": "footwear", "title": "Обувь с историей", "label": "Ботинки и кроссовки", "cats": ["sneakers", "boots"],
     "brands": ["rick_owens", "margiela", "balenciaga", "visvim", "yohji", "dior_homme", "saint_laurent", "ann_d"],
     "about": "Ботинки и кроссовки дизайнерских брендов."},
    {"id": "silver", "title": "Серебро и украшения", "label": "Chrome Hearts · Number (N)ine · Undercover", "cats": ["jewelry"],
     "brands": ["chrome_hearts", "number_nine", "undercover", "hysteric", "bape", "vivienne"],
     "about": "Украшения и серебро: Chrome Hearts, Number (N)ine, Undercover, Vivienne Westwood."},
    {"id": "y2k", "title": "Рубеж 2000-х", "label": "Архив 1999–2006", "years": [1999, 2006],
     "brands": ["dior_homme", "helmut_lang", "number_nine", "undercover", "hysteric", "bape", "gucci", "margiela", "yohji", "cdg", "raf_simons"],
     "about": "Лоты 1999–2006 годов от самых коллекционных брендов. Нужен год или сезон в названии (например, 03AW)."},
    {"id": "scarves", "title": "Шарфы, галстуки, ремни", "label": "Аксессуары архивных домов", "cats": ["scarf", "tie", "belt"],
     "brands": ["dior_homme", "saint_laurent", "helmut_lang", "margiela", "yohji", "cdg", "undercover", "number_nine"],
     "about": "Недорогой вход в архивные бренды: шарфы, галстуки и ремни."},
    {"id": "knit", "title": "Архивный трикотаж", "label": "Свитера и кардиганы", "cats": ["knit"],
     "brands": ["helmut_lang", "dior_homme", "margiela", "yohji", "cdg", "number_nine", "undercover", "issey"],
     "about": "Свитера, кардиганы и трикотаж архивных брендов."},
    {"id": "outer", "title": "Верхняя одежда архива", "label": "Пальто · пуховики · бомберы", "cats": ["coat", "down", "bomber", "leather_jacket"],
     "brands": ["helmut_lang", "dior_homme", "yohji", "cdg", "number_nine", "undercover", "margiela", "rick_owens", "raf_simons"],
     "about": "Пальто, пуховики, бомберы и кожаные куртки от архивных брендов."},
    {"id": "womens", "title": "Женский архив", "label": "Ann D · Margiela · Jil Sander · Celine · Issey", "dept": "w",
     "brands": ["ann_d", "margiela", "jil_sander", "celine", "lanvin", "issey", "vivienne", "balenciaga", "helmut_lang"],
     "about": "Женские вещи архивных брендов (по словам «レディース / ウィメンズ» в названии)."},
    {"id": "workwear", "title": "Рабочая одежда и деним Японии", "label": "Kapital · Visvim · Carhartt · Polo", "brands": ["kapital", "visvim", "carhartt", "polo"],
     "about": "Японские мастера дениме и воркуэра: Kapital, Visvim, Carhartt, Polo Ralph Lauren."},
]
COLLECTIONS.extend(_MORE)
COLLECTION_BY_ID = {c["id"]: c for c in COLLECTIONS}


def collection_queries(c):
    qs = []
    if c.get("designer"):
        qs += designer_queries(c["designer"])
    brands, cats = c.get("brands", []), c.get("cats", [])
    if brands and cats:
        for cat in cats[:2]:
            for b in brands[:4]:
                qs.append(f"{BRANDS[b]['q_jp']} {CAT_Q.get(cat, '')}".strip())
    elif brands:
        qs += [BRANDS[b]["q_jp"] for b in brands]
    elif cats:
        qs += [CAT_Q[x] for x in cats if x in CAT_Q]
    qs += c.get("kw", [])
    return list(dict.fromkeys(qs))[:10]


def passes_collection(a, c, loose=False):
    if c.get("dept") and a["dept"] != c["dept"]:
        return False
    if c.get("years"):
        y0, y1 = c["years"]
        if not (any(y0 <= y <= y1 for y in a["years"]) or (loose and not a["years"])):
            return False
    if c.get("designer") and passes_designer(a, c["designer"], c.get("dbrand", ""), loose=loose):
        return True
    brands, cats = c.get("brands"), c.get("cats")
    if not (brands or cats):
        return bool(c.get("designer")) and False
    return (not brands or bool(set(brands) & set(a["brands"]))) and (not cats or a["cat"] in cats)


def _shows_of(did, bid):
    tab = SHOWS.get((did, bid))
    if not tab:
        return None
    return {"conf": tab["conf"], "sources": tab["src"], "list": [{"key": key, "name": nm, "official": off} for key, (nm, off) in tab["list"].items()]}


shows_of = _shows_of


def public_kb():
    """Справочник для интерфейса: меню, фильтры, дизайнеры и их периоды."""
    designers = []
    for d in DESIGNERS.values():
        if d["id"] in ("helmut_lang_d", "yohji_yamamoto_d") and False:
            continue
        designers.append({"id": d["id"], "name": d["name"], "ru": d["ru"],
                          "eras": [{"brand_id": e["brands"][0], "brand": BRANDS[e["brands"][0]]["name"], "from": e["from"], "to": e["to"], "role": e["role"],
                                    "conf": e["conf"], "sources": e["sources"], "founder": e["founder"],
                                    "shows": _shows_of(d["id"], e["brands"][0])} for e in d["eras"]]})
    designers.sort(key=lambda x: x["name"].lower())
    return {
        "brands": sorted(({"id": b["id"], "name": b["name"], "popular": b["popular"]} for b in BRANDS.values()), key=lambda x: x["name"].lower()),
        "designers": designers,
        "groups": [{"id": g, "name": n, "cats": [{"id": c, "name": CATS[c]["name"]} for c in CAT_ORDER if CATS[c]["group"] == g]} for g, n in GROUPS],
        "sizes": SIZES, "colors": [{"id": c, "name": n} for c, n, _ in COLORS],
        "collections": [{"id": c["id"], "title": c["title"], "label": c["label"], "about": c["about"]} for c in COLLECTIONS],
    }
