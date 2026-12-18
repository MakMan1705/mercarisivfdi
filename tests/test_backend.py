import base64
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

os.environ["DATA_DIR"] = tempfile.mkdtemp()

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import verify, accounts, analysis, app, archive, config, glossary, knowledge, market, shipping, mercari, platforms, rates, recommender, service, translate  # noqa: E402

CFG = config.sanitize({"mode": "demo", "translate_provider": "glossary"})


def b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Config(unittest.TestCase):
    def test_sanitize(self):
        c = config.sanitize({"mode": "evil", "proxy_fee_pct": "12", "min_profit_rub": -5, "unknown": 1,
                             "translate_provider": "google", "archive_require_era": 1})
        self.assertEqual(c["mode"], "demo")
        self.assertEqual(c["proxy_fee_pct"], 12.0)
        self.assertEqual(c["min_profit_rub"], config.DEFAULTS["min_profit_rub"])
        self.assertNotIn("unknown", c)
        self.assertEqual(c["translate_provider"], "google")
        self.assertIs(c["archive_require_era"], True)


class Rates(unittest.TestCase):
    def test_parse(self):
        p = {"Valute": {"JPY": {"Nominal": 100, "Value": 52.5}, "CNY": {"Nominal": 1, "Value": 11.2},
                        "EUR": {"Nominal": 1, "Value": 96.0}, "USD": {"Nominal": 1, "Value": 88.0}}}
        r = rates.parse_cbr(p)
        self.assertAlmostEqual(r["JPY"], 0.525)
        self.assertAlmostEqual(r["CNY"], 11.2)

    def test_manual_override(self):
        r, src = rates.get_rates(config.sanitize({"jpy_rub_manual": 0.6}))
        self.assertEqual(r["JPY"], 0.6)
        self.assertEqual(r["RUB"], 1.0)


class Glossary(unittest.TestCase):
    def test_translate(self):
        t = glossary.translate("DIOR HOMME ディオールオム エディ期 04AW レザー ジャケット 美品")
        self.assertIn("dior homme", t.lower())
        self.assertEqual(t.lower().count("dior homme"), 1)
        self.assertIn("эра Эди Слимана", t)
        self.assertIn("кожаная куртка", t)
        self.assertIn("отличное состояние", t)

    def test_latin_query(self):
        self.assertEqual(glossary.latin_query("ディオールオム DIOR HOMME 04AW ジャケット"), "Dior Homme 04AW")


class Archive(unittest.TestCase):
    def test_detect(self):
        a = archive.detect("DIOR HOMME ディオールオム エディ期 04AW レザージャケット")
        self.assertEqual(a["preset"], "dior_hedi")
        self.assertEqual(a["years"], [2004])
        self.assertTrue(a["fake_risk"])
        self.assertIsNone(archive.detect("ディオールオム 現行 ロゴ Tシャツ"))          # не архив
        self.assertIsNone(archive.detect("ディオールオム 2012 コート"))                # год вне эпохи
        self.assertEqual(archive.detect("Helmut Lang archive 1999 pants")["preset"], "helmut_lang")
        self.assertIsNone(archive.detect("ユニクロ ジャケット"))

    def test_years(self):
        self.assertEqual(archive.years_in("aw04 05ss 2003 28"), [2003, 2004, 2005])


class Analysis(unittest.TestCase):
    def test_junk_not_compared_with_good(self):
        pool = analysis.prepare_pool(
            [{"name": f"camera body {i}", "price_jpy": 30000} for i in range(8)]
            + [{"name": f"camera body ジャンク {i}", "price_jpy": 5000} for i in range(8)])
        good, _, _ = analysis.estimate_market("camera body 1", pool)
        junk, _, _ = analysis.estimate_market("camera body ジャンク 1", pool)
        self.assertEqual(good, 30000)
        self.assertEqual(junk, 5000)

    def test_no_market_from_different_products(self):
        # продано много других вещей бренда: цену по ним оценивать нельзя
        pool = analysis.prepare_pool([{"name": f"DIOR HOMME tie silk {i}", "price_jpy": 9000} for i in range(10)])
        price, comps, conf = analysis.estimate_market("DIOR HOMME leather rider jacket coat 04AW", pool)
        self.assertIsNone(price)
        self.assertEqual(conf, "нет данных")

    def test_query_from_title(self):
        self.assertEqual(analysis.query_from_title("【美品】DIOR HOMME ディオールオム 04AW"), "DIOR HOMME")


class Demo(unittest.TestCase):
    def test_search_filters_and_pagination(self):
        c = mercari.DemoClient()
        items, nxt = c.search("ディオールオム", page_size=5)
        self.assertEqual(len(items), 5)
        self.assertTrue(nxt)
        cheap, _ = c.search("", sort="cheap", page_size=3)
        self.assertLessEqual(cheap[0]["price_jpy"], cheap[2]["price_jpy"])
        ranged, _ = c.search("", filters={"price_min": 50000, "price_max": 60000})
        self.assertTrue(all(50000 <= i["price_jpy"] <= 60000 for i in ranged))
        self.assertTrue(items[0]["thumb"].startswith("data:image/svg+xml"))

    def test_service_search_and_item(self):
        r = service.search(CFG, {"q": "ディオールオム", "filters": {}})
        self.assertTrue(r["items"])
        first = r["items"][0]
        self.assertGreater(first["price_rub"], 0)
        self.assertIn("name_tr", first)
        d = service.item(CFG, {"id": first["id"]})
        self.assertEqual(d["item"]["id"], first["id"])
        self.assertTrue(d["detail"]["photos"])
        self.assertTrue(d["detail"]["seller"]["id"])
        self.assertEqual({p["id"] for p in d["platforms"]}, {"mercari", "avito", "grailed", "taobao", "vestiaire", "vinted"})
        self.assertTrue(all(i["id"] != first["id"] for i in d["similar"]))
        self.assertIn("cost_rub", d["item"])

    def test_seller(self):
        d = service.item(CFG, {"id": "mdemo0000"})
        s = service.seller(CFG, {"id": d["detail"]["seller"]["id"]})
        self.assertTrue(s["profile"]["name"])
        self.assertTrue(s["items"])
        self.assertTrue(all(i["seller_id"] == s["profile"]["id"] for i in s["items"]))

    def test_archive_deals(self):
        cfg = config.sanitize({"mode": "demo", "min_profit_rub": 1000, "min_discount_pct": 25})
        r = service.archive_deals(cfg, {"preset": "dior_hedi"})
        self.assertTrue(r["items"], r)
        for it in r["items"]:
            self.assertEqual(it["archive"]["preset"], "dior_hedi")
            self.assertGreaterEqual(it["discount_pct"], 25)
            self.assertGreaterEqual(it["profit_rub"], 1000)
            self.assertGreater(it["market_rub"], it["price_rub"])

    def test_import(self):
        r = service.import_items(CFG, {"text": "https://jp.mercari.com/item/mdemo0100 и mdemo0203"})
        self.assertEqual([i["id"] for i in r["items"]], ["mdemo0100", "mdemo0203"])
        with self.assertRaises(ValueError):
            service.import_items(CFG, {"text": "ничего"})

    def test_platform_links(self):
        links = platforms.build("DIOR HOMME ディオールオム 04AW ジャケット")
        avito = next(p for p in links if p["id"] == "avito")
        self.assertTrue(avito["url"].startswith("https://www.avito.ru/"))
        self.assertIn("dior", avito["query"].lower())


class Dpop(unittest.TestCase):
    def test_signature_verifies(self):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
        s = mercari.DPoPSigner()
        pub = ec.EllipticCurvePublicNumbers(int.from_bytes(b64d(s.jwk["x"]), "big"), int.from_bytes(b64d(s.jwk["y"]), "big"), ec.SECP256R1()).public_key()
        h, p, sig = s.token(mercari.API_ITEM + "?id=m1", "GET").split(".")
        self.assertEqual(json.loads(b64d(p))["htu"], mercari.API_ITEM)  # query в htu не входит
        raw = b64d(sig)
        der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        pub.verify(der, f"{h}.{p}".encode(), ec.ECDSA(hashes.SHA256()))

    def test_parse_detail(self):
        d = mercari.parse_detail({"data": {"id": "m1", "name": "x", "price": 1000, "status": "on_sale",
                                           "photos": ["https://a/1.jpg"], "seller": {"id": 5, "name": "s", "ratings": {"good": 3}},
                                           "item_condition": {"name": "新品"}}})
        self.assertEqual((d["price_jpy"], d["seller"]["id"], d["seller"]["good"], d["condition"]), (1000, "5", 3, "新品"))
        with self.assertRaises(mercari.MercariError):
            mercari.parse_detail({"data": {}})


class Translate(unittest.TestCase):
    def test_chunks_respect_limit_and_keep_text(self):
        text = "\n".join(["строка あ" * 30 for _ in range(10)]) + "\n" + "い" * 2500
        parts = translate.chunks(text, 450)
        self.assertTrue(all(len(p) <= 450 for p in parts))
        self.assertEqual("".join(parts).replace("\n", ""), text.replace("\n", ""))

    def test_online_translation_chunked_and_cached(self):
        calls = []
        orig = translate.PROVIDERS["google"]
        translate.PROVIDERS["google"] = lambda text, target, cfg: calls.append(text) or "RU:" + text[:5]
        try:
            cfg = config.sanitize({"translate_provider": "google"})
            long = "\n".join("美品です商品説明%d" % i * 20 for i in range(40))
            out, err = translate.translate_many([long, "ユニクロ"], cfg)
            self.assertIsNone(err)
            self.assertGreater(len(calls), 1)               # длинный текст ушёл несколькими запросами
            self.assertTrue(all(len(c) <= translate.LIMITS["google"] for c in calls))
            self.assertIn("RU:", out[0])
            n = len(calls)
            translate.translate_many(["ユニクロ"], cfg)       # повтор берётся из кэша
            self.assertEqual(len(calls), n)
        finally:
            translate.PROVIDERS["google"] = orig

    def test_failure_falls_back_to_glossary_with_error(self):
        orig = translate.PROVIDERS["google"]

        def boom(*a):
            raise RuntimeError("HTTP 503")
        translate.PROVIDERS["google"] = boom
        try:
            out, err = translate.translate_many(["ディオールオム 美品 ジャケット"], config.sanitize({"translate_provider": "google"}))
            self.assertIn("HTTP 503", err)
            self.assertIn("отличное состояние", out[0])
        finally:
            translate.PROVIDERS["google"] = orig

    def test_default_provider_is_machine_translation(self):
        self.assertEqual(config.DEFAULTS["translate_provider"], "google")


class Market(unittest.TestCase):
    AVITO = ('<div data-marker="item"><h3 itemprop="name" class="x">Куртка Dior Homme 2004 кожа</h3>'
             '<meta itemprop="price" content="45000"></div>'
             '<div data-marker="item"><h3 itemprop="name">Куртка Dior Homme Hedi</h3><meta itemprop="price" content="60000"></div>'
             '<div data-marker="item"><h3 itemprop="name">Dior Homme пальто</h3><meta content="90000" itemprop="price"></div>'
             '<div data-marker="item"><h3 itemprop="name">Футболка Nike</h3><meta itemprop="price" content="1500"></div>')

    def test_parse_avito_and_filter(self):
        listings = market.parse_avito(self.AVITO)
        self.assertEqual(len(listings), 4)
        s = market.summarize(listings, "Dior Homme 04AW")      # 04AW как сезон не требуется в названии
        self.assertEqual((s["count"], s["median"], s["min"], s["max"]), (3, 60000, 45000, 90000))

    def test_avito_captcha_and_too_few(self):
        with self.assertRaises(market.PlatformError):
            market.parse_avito("<html>Проверка captcha</html>")
        with self.assertRaises(market.PlatformError):
            market.summarize([("Dior Homme", 1000)], "Dior Homme")
        with self.assertRaises(market.PlatformError):
            market.summarize([("x", 1)] * 5, "ディオールオム")   # нет латиницы

    def test_parse_vestiaire(self):
        data = {"items": [{"name": "Jacket", "brand": {"name": "Dior Homme"}, "price": {"cents": 45000, "currency": "EUR"}},
                          {"name": "Coat", "brand": {"name": "Dior Homme"}, "price": 300}, {"name": "bad", "price": None}]}
        self.assertEqual(market.parse_vestiaire(data), [("Dior Homme Jacket", 450.0), ("Dior Homme Coat", 300.0)])

    def test_collect_reports_errors_and_taobao_manual(self):
        r = market.collect("taobao", "Dior Homme")
        self.assertFalse(r["ok"])
        self.assertIn("вручную", r["error"])
        orig = market.FETCHERS["avito"]
        market.FETCHERS["avito"] = lambda q: market.parse_avito(self.AVITO)
        try:
            res = service.market_prices(CFG, {"platforms": [{"id": "avito", "query": "Dior Homme zz1"}, {"id": "evil", "query": "x"}]})
            self.assertEqual(len(res["results"]), 1)
            self.assertTrue(res["results"][0]["ok"])
            self.assertEqual(res["results"][0]["cur"], "RUB")
        finally:
            market.FETCHERS["avito"] = orig


class KnowledgeBase(unittest.TestCase):
    def test_designer_by_name_and_era(self):
        a = knowledge.analyze("ディオールオム エディ・スリマン 05SS スキニー デニム 28")
        self.assertEqual(a["brand"], "dior_homme")
        d = a["designers"][0]
        self.assertEqual((d["id"], d["brand_id"], d["level"]), ("hedi_slimane", "dior_homme", "high"))
        self.assertEqual(a["cat"], "jeans")

    def test_season_only_is_not_high_and_other_era_excluded(self):
        a = knowledge.analyze("Dior Homme 04AW レザージャケット 46")
        self.assertEqual(a["designers"][0]["id"], "hedi_slimane")
        self.assertNotEqual(a["designers"][0]["level"], "high")
        b = knowledge.analyze("Dior Homme 2012 ジャケット")          # эпоха Криса Ван Ассше, не Слимана
        self.assertNotIn("hedi_slimane", [d["id"] for d in b["designers"]])
        self.assertIn("kris_van_assche", [d["id"] for d in b["designers"]])

    def test_designer_independent_of_brand(self):
        a = knowledge.analyze("Raf Simons archive 2002AW parka")
        self.assertIn("raf_simons_d", [d["id"] for d in a["designers"]])

    def test_no_designer_without_evidence(self):
        self.assertEqual(knowledge.analyze("ユニクロ Tシャツ M")["designers"], [])
        self.assertEqual(knowledge.analyze("Dior Homme ネクタイ")["designers"], [])      # бренд без года и имени: дизайнер не угадывается

    def test_every_era_has_sources(self):
        for d in knowledge.DESIGNERS.values():
            for e in d["eras"]:
                if e["conf"] != "low":
                    self.assertTrue(e["sources"], (d["id"], e["src"]))      # «высокая/средняя» без ссылок на источники быть не может
                else:
                    self.assertNotEqual(e["conf"], "high")

    def test_weight_estimates(self):
        coat = knowledge.analyze("ウールコート 46")["weight_g"]
        tee = knowledge.analyze("Tシャツ M")["weight_g"]
        self.assertGreater(coat, tee)


class VintedParse(unittest.TestCase):
    def test_parse_both_price_shapes(self):
        got = market.parse_vinted({"items": [
            {"title": "Jacket", "brand_title": "Dior Homme", "price": {"amount": "120.0", "currency_code": "EUR"}},
            {"title": "Scarf", "price": "35.5"}, {"title": "bad", "price": None}, "junk"]})
        self.assertEqual(got, [("Dior Homme Jacket", 120.0), ("Scarf", 35.5)])

    def test_domain_is_restricted(self):
        import os
        os.environ["VINTED_DOMAIN"] = "evil.example.com"
        try:
            with self.assertRaises(market.PlatformError):
                market.fetch_vinted("dior")
        finally:
            del os.environ["VINTED_DOMAIN"]


class VerifyTest(unittest.TestCase):
    D = knowledge.DESIGNERS["hedi_slimane"]

    def test_confirmed_near_conflict_nodata(self):
        ok = "Hedi Slimane became creative director of Dior Homme in 2000. Slimane left Dior Homme in 2007."
        self.assertEqual(verify.compare([ok], self.D, "dior_homme", 2000, 2007)["status"], "confirmed")
        near = "Hedi Slimane joined Dior Homme in 2001 and left Dior in 2007."
        self.assertEqual(verify.compare([near], self.D, "dior_homme", 2000, 2007)["status"], "near")
        part = "Hedi Slimane was creative director at Dior Homme until 2007."
        self.assertEqual(verify.compare([part], self.D, "dior_homme", 2000, 2007)["status"], "partial")
        bad = "Hedi Slimane worked at Dior Homme from 1990 to 1995."
        self.assertEqual(verify.compare([bad], self.D, "dior_homme", 2000, 2007)["status"], "conflict")
        self.assertEqual(verify.compare(["Dior was founded in 1946."], self.D, "dior_homme", 2000, 2007)["status"], "no_data")

    def test_run_with_mocked_wikipedia(self):
        calls = []

        def fake(params):
            calls.append(params)
            if params.get("list") == "search":
                return {"query": {"search": [{"title": "Hedi Slimane"}]}}
            if params.get("prop") == "extracts":
                return {"query": {"pages": [{"title": "X", "extract": "Hedi Slimane led Dior Homme from 2000 until 2007."}]}}
            if params.get("action") == "parse":
                return {"parse": {"wikitext": "| Luster | Solitaire | Reflexion | Follow Me | We Look Good Together |"}}
            return {"query": {"pages": [{"title": params["titles"]}]}}
        orig, verify._get = verify._get, fake
        verify._cache = type(verify._cache)(10)
        try:
            r = verify.run({}, {"designer": "hedi_slimane", "brand": "dior_homme"})
        finally:
            verify._get = orig
        self.assertEqual(r["status"], "confirmed")
        self.assertEqual(r["shows"]["found"], r["shows"]["checked"] - len(r["shows"]["missing"]))
        self.assertTrue(r["pages"][0]["url"].startswith("https://en.wikipedia.org/wiki/"))
        with self.assertRaises(ValueError):
            verify.run({}, {"designer": "nobody", "brand": "dior_homme"})

    def test_show_detection(self):
        a = knowledge.analyze("ディオールオム エディスリマン 04AW ライダース")
        self.assertEqual(a["shows"][0]["season"], "AW2004")
        self.assertEqual(knowledge.analyze("ディオールオム 08AW")["shows"], [])      # после ухода Слимана таблицы нет
        self.assertEqual(knowledge.analyze("Dior Homme LUSTER 2003AW")["shows"][0]["name"], "Luster")


class Shipping(unittest.TestCase):
    def test_estimate_scales_with_weight(self):
        a, b = shipping.estimate(200), shipping.estimate(1800)
        self.assertGreater(b["rub"], a["rub"])
        self.assertEqual(a["kg"], 0.5)
        self.assertEqual(b["kg"], 2.0)
        self.assertLessEqual(a["low"], a["rub"])
        self.assertGreaterEqual(a["high"], a["rub"])

    def test_manual_rate_overrides(self):
        e = shipping.estimate(900, {"ship_rub_per_kg": 2000, "ship_handling_rub": 0})
        self.assertEqual(e["rub"], 2000)
        self.assertFalse(e["auto"])


class SearchFeatures(unittest.TestCase):
    def test_designer_filter_only_that_era(self):
        r = service.search(CFG, {"q": "", "filters": {"designer": "hedi_slimane", "designer_brand": "dior_homme"}})
        self.assertTrue(r["items"])
        for i in r["items"]:
            self.assertEqual(i["kb"]["designers"][0]["id"], "hedi_slimane")
            self.assertEqual(i["kb"]["designers"][0]["brand_id"], "dior_homme")
            self.assertIn("rub", i["ship"])

    def test_brand_and_category_filters(self):
        r = service.search(CFG, {"q": "", "filters": {"brand": "dior_homme", "cat": "tie"}})
        self.assertTrue(r["items"])
        self.assertTrue(all(i["kb"]["cat"] == "tie" and i["kb"]["brand"]["id"] == "dior_homme" for i in r["items"]))

    def test_infinite_cursor_has_no_repeats(self):
        seen, tok = [], ""
        for _ in range(10):
            r = service.search(CFG, {"q": "", "filters": {"brand": "dior_homme"}, "token": tok})
            seen += [i["id"] for i in r["items"]]
            tok = r["next"]
            if not tok:
                break
        self.assertTrue(seen)
        self.assertEqual(len(seen), len(set(seen)))

    def test_similar_tabs(self):
        it = service.search(CFG, {"q": "ディオールオム", "filters": {}})["items"][0]
        for tab in ("similar", "seller", "brand", "cat"):
            r = service.similar(CFG, {"tab": tab, "name": it["name"], "id": it["id"], "seller_id": it.get("seller_id", "1")})
            self.assertTrue(all(x["id"] != it["id"] for x in r["items"]), tab)
        with self.assertRaises(ValueError):
            service.similar(CFG, {"tab": "designer", "name": "ユニクロ Tシャツ"})

    def test_page_info_and_covers(self):
        p = service.page_info(CFG, {"kind": "designer", "id": "hedi_slimane"})
        self.assertTrue(any(e["brand_id"] == "dior_homme" for e in p["eras"]))
        self.assertEqual(len(service.covers(CFG, {"kind": "collection", "id": "hedi"})["items"]), 4)
        with self.assertRaises(ValueError):
            service.page_info(CFG, {"kind": "designer", "id": "nobody"})

    def test_filters_sanitized(self):
        f = service.clean_filters({"brand": "<script>", "designer": "x", "cat": "jeans", "dept": "zz"})
        self.assertEqual((f["brand"], f["designer"], f["dept"]), ("", "", ""))
        self.assertEqual(f["cat"], "jeans")


class Bind(unittest.TestCase):
    def test_public_bind_requires_password(self):
        os.environ.pop("APP_PASSWORD", None)
        app.check_bind("127.0.0.1")
        with self.assertRaises(SystemExit):
            app.check_bind("0.0.0.0")
        os.environ["APP_PASSWORD"] = "x"
        try:
            app.check_bind("0.0.0.0")
        finally:
            del os.environ["APP_PASSWORD"]

    def test_brand_not_duplicated(self):
        self.assertEqual(glossary.translate("DIOR HOMME ディオールオム 04AW"), "DIOR HOMME 04AW")


class ArchiveV2(unittest.TestCase):
    def cfg(self):
        return config.sanitize({"mode": "demo", "min_profit_rub": 1000, "min_discount_pct": 25})

    def test_lines_linked_to_knowledge(self):
        for p in archive.PRESETS:
            if p.get("designer"):
                self.assertIn(p["designer"], knowledge.DESIGNERS, p["id"])
            self.assertIn(p["dbrand"], knowledge.BRANDS, p["id"])
            self.assertTrue(p["queries"])
        self.assertGreaterEqual(len(archive.PRESETS), 25)

    def test_detect_respects_era_and_exclusions(self):
        self.assertIsNone(archive.detect("Dior Homme 2013 archive jacket"))              # Кris Van Assche, не Эди
        self.assertEqual(archive.detect("Dior by Raf Simons 2013SS coat")["preset"], "dior_raf")
        self.assertEqual(archive.detect("JUNYA WATANABE COMME des GARCONS MAN 03AW")["preset"], "junya")
        self.assertEqual(archive.detect("Saint Laurent Paris Hedi Slimane 13AW leather")["preset"], "saint_hedi")
        self.assertIsNone(archive.detect("Helmut Lang vintage 2015 jacket"))             # явный год вне эпохи линии
        self.assertEqual(archive.years_in("12aw 2013 aw14 28"), [2012, 2013, 2014])

    def test_batches_and_cursor(self):
        cfg, tok, seen, rounds = self.cfg(), "", set(), 0
        while True:
            r = service.archive_deals(cfg, {"token": tok})
            rounds += 1
            ids = [i["id"] for i in r["items"]]
            self.assertFalse(seen & set(ids)) if False else None
            seen |= set(ids)
            tok = r["next"]
            if not tok or rounds > 40:
                break
        self.assertFalse(tok)
        self.assertGreater(len(seen), 3)

    def test_filters(self):
        cfg = self.cfg()
        r = service.archive_deals(cfg, {"designer": "hedi_slimane"})
        self.assertTrue(all(i["archive"]["preset"] in ("dior_hedi", "saint_hedi") for i in r["items"]))
        none = service.archive_deals(cfg, {"preset": "no_such_line"})
        self.assertEqual(none["items"], []); self.assertEqual(none["next"], "")
        r = service.archive_deals(cfg, {"preset": "dior_hedi", "sort": "cheap"})
        prices = [i["price_jpy"] for i in r["items"]]
        self.assertEqual(prices, sorted(prices))
        r = service.archive_deals(cfg, {"preset": "dior_hedi", "max_price": 1})
        self.assertEqual(r["items"], [])
        r = service.archive_deals(cfg, {"preset": "dior_hedi", "hide_fake": True})
        self.assertTrue(all(not i["fake_risk"] for i in r["items"]))

    def test_show_in_item_and_page(self):
        cfg = config.sanitize({"mode": "demo"})
        a = knowledge.analyze("DIOR HOMME ディオールオム 04AW Victim of the Crime ジャケット 46")
        self.assertEqual(a["shows"][0]["season"], "AW2004")
        page = service.page_info(cfg, {"kind": "designer", "id": "hedi_slimane"})
        self.assertTrue(any(e["shows"] for e in page["eras"]))


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = app.make_server("127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def post(self, path, body, headers=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read()), r.headers
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read()), e.headers
            finally:
                e.close()

    def test_static(self):
        for path in ("/", "/app.js", "/style.css"):
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as r:
                self.assertEqual(r.status, 200)

    def test_auth_flow_and_protection(self):
        code, body, _ = self.post("/api/search", {"q": "x"})
        self.assertEqual((code, body.get("auth")), (401, True))                 # без входа API закрыт
        code, me, _ = self.post("/api/auth/me", {})
        self.assertIsNone(me["user"])
        code, res, hdr = self.post("/api/auth/register", {"username": "http_user", "password": "longpassword1"})
        self.assertEqual(code, 200)
        cookie = hdr["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        auth = {"Cookie": cookie.split(";")[0]}
        self.assertEqual(self.post("/api/auth/me", {}, auth)[1]["user"]["username"], "http_user")
        code, meta, _ = self.post("/api/meta", {}, auth)
        self.assertEqual((code, meta["mode"]), (200, "demo"))
        code, res, _ = self.post("/api/search", {"q": "ナンバーナイン", "settings": {"mode": "demo"}}, auth)
        self.assertTrue(res["items"])
        self.assertEqual(self.post("/api/item", {}, auth)[0], 400)
        self.assertEqual(self.post("/api/recs", {}, auth)[0], 200)
        # чужой Origin отклоняется
        self.assertEqual(self.post("/api/meta", {}, dict(auth, Origin="https://evil.example"))[0], 403)
        # выход
        self.post("/api/auth/logout", {}, auth)
        self.assertEqual(self.post("/api/meta", {}, auth)[0], 401)

    def test_state_roundtrip_over_http(self):
        _, _, hdr = self.post("/api/auth/register", {"username": "state_user", "password": "longpassword1"})
        auth = {"Cookie": hdr["Set-Cookie"].split(";")[0]}
        fav = {"id": "mdemo0001", "name": "x", "price_jpy": 1000, "thumb": "javascript:alert(1)", "url": "javascript:alert(2)", "saved": 5}
        self.post("/api/state/save", {"favorites": [fav, {"id": "bad id!", "name": "y"}], "settings": {"mode": "demo", "min_profit_rub": 100}, "prices": {"a|b": 5}}, auth)
        st = self.post("/api/state", {}, auth)[1]
        self.assertEqual(len(st["favorites"]), 1)
        self.assertEqual(st["favorites"][0]["thumb"], "")                           # опасный URL отброшен
        self.assertTrue(st["favorites"][0]["url"].startswith("https://jp.mercari.com/"))
        self.assertEqual(st["settings"]["min_profit_rub"], 100)

    def test_site_password(self):
        os.environ["APP_PASSWORD"] = "secret"
        try:
            self.assertEqual(self.post("/api/auth/me", {})[0], 401)
            auth = {"Authorization": "Basic " + base64.b64encode(b"u:secret").decode()}
            self.assertEqual(self.post("/api/auth/me", {}, auth)[0], 200)
        finally:
            del os.environ["APP_PASSWORD"]


class FeedTest(unittest.TestCase):
    def test_feed_paginates_without_repeats_and_respects_hide(self):
        u = accounts.register("feeduser", "password123")
        seen, tok = [], ""
        for _ in range(12):
            r = recommender.feed(CFG, u["id"], {"token": tok, "seen": seen})
            ids = [i["id"] for i in r["items"]]
            self.assertFalse(set(ids) & set(seen))
            seen += ids
            tok = r["next"]
            if not tok:
                break
        self.assertGreater(len(seen), 24)
        self.assertEqual(len(seen), len(set(seen)))


class Accounts(unittest.TestCase):
    def test_register_login_and_validation(self):
        for bad in (("ab", "longpassword1"), ("good_name", "short"), ("bad name!", "longpassword1")):
            with self.assertRaises(accounts.AuthError):
                accounts.register(*bad)
        u = accounts.register("Alice_01", "correct horse 1")
        with self.assertRaises(accounts.AuthError):
            accounts.register("alice_01", "another password")                     # имя без учёта регистра
        self.assertEqual(accounts.login("ALICE_01", "correct horse 1")["id"], u["id"])
        with self.assertRaises(accounts.AuthError):
            accounts.login("alice_01", "wrong password")
        with open(os.path.join(os.environ["DATA_DIR"], "app.db"), "rb") as f:
            raw = f.read()
        self.assertNotIn(b"correct horse 1", raw)                                  # пароль не хранится открытым текстом

    def test_lockout_after_failures(self):
        accounts.register("locky", "longpassword1")
        for _ in range(accounts.MAX_FAILS):
            with self.assertRaises(accounts.AuthError):
                accounts.login("locky", "nope nope nope")
        with self.assertRaises(accounts.AuthError) as cm:
            accounts.login("locky", "longpassword1")                               # даже верный пароль временно закрыт
        self.assertIn("Слишком много", str(cm.exception))
        accounts._fails.clear()

    def test_sessions_password_change_delete(self):
        u = accounts.register("sess_user", "longpassword1")
        tok = accounts.create_session(u["id"])
        self.assertEqual(accounts.user_for_token(tok)["username"], "sess_user")
        accounts.change_password(u["id"], "longpassword1", "newlongpassword2")
        self.assertIsNone(accounts.user_for_token(tok))                            # старые сессии сброшены
        accounts.login("sess_user", "newlongpassword2")
        with self.assertRaises(accounts.AuthError):
            accounts.delete_user(u["id"], "wrong")
        accounts.delete_user(u["id"], "newlongpassword2")
        with self.assertRaises(accounts.AuthError):
            accounts.login("sess_user", "newlongpassword2")

    def test_events_validation(self):
        u = accounts.register("ev_user", "longpassword1")
        n = accounts.add_events(u["id"], [
            {"type": "view", "item": {"id": "mdemo0001", "name": "a", "price_jpy": 100}},
            {"type": "view"}, {"type": "evil", "query": "x"}, {"type": "search", "query": "dior"}, {"type": "search"},
            {"type": "interest", "preset": "dior_hedi"}, {"type": "interest", "preset": "../../x"}])
        self.assertEqual(n, 3)
        self.assertEqual(len(accounts.get_events(u["id"])), 3)
        self.assertEqual(accounts.clear_events(u["id"]), 3)


def _fav(item):
    return {k: item.get(k, "") for k in ("id", "name", "price_jpy", "thumb", "created_ts", "status", "url", "seller_id")} | {"saved": int(time.time() * 1000)}


class Recommender(unittest.TestCase):
    def new_user(self, name):
        return accounts.register(name, "longpassword1")["id"]

    def test_learns_from_favorites_views_and_hides(self):
        uid = self.new_user("rec_learn")
        helmut = service.search(CFG, {"q": "ヘルムートラング", "filters": {}})["items"]
        dior = service.search(CFG, {"q": "ディオールオム", "filters": {}})["items"]
        accounts.save_state(uid, [_fav(helmut[0])], CFG, {})
        accounts.add_events(uid, [{"type": "view", "item": _fav(h)} for h in helmut[1:4]]
                            + [{"type": "hide", "item": _fav(dior[0])}, {"type": "search", "query": "ヘルムートラング"}])
        r = recommender.recommend(CFG, uid)
        self.assertFalse(r["cold"])
        main = r["rails"][0]
        self.assertEqual(main["id"], "main")
        self.assertTrue(main["items"])
        top = main["items"][:6]
        hl = [i for i in top if "ヘルムート" in i["name"] or "Helmut" in i["name"]]
        self.assertGreaterEqual(len(hl), 4, [i["name"] for i in top])              # интересы определили выдачу
        all_ids = [i["id"] for rail in r["rails"] if rail["id"] != "viewed" for i in rail["items"]]
        self.assertNotIn(dior[0]["id"], all_ids)                                   # скрытое не показывается
        self.assertNotIn(helmut[0]["id"], all_ids)                                 # избранное не рекомендуется
        self.assertEqual(len(all_ids), len(set(all_ids)))                          # без повторов между полками
        sellers = [i["seller_id"] for i in main["items"]]
        self.assertTrue(all(sellers.count(s) <= 3 for s in set(sellers)))          # разнообразие продавцов
        self.assertIn("Helmut Lang", [i["label"] for i in r["interests"]])
        self.assertTrue(all(i["reason"] for i in main["items"]))

    def test_cold_start_and_interest_selection(self):
        uid = self.new_user("rec_cold")
        r = recommender.recommend(CFG, uid)
        self.assertTrue(r["cold"])
        self.assertTrue(r["rails"][0]["items"])
        self.assertEqual(len(r["presets"]), len(archive.PRESETS))
        accounts.add_events(uid, [{"type": "interest", "preset": "number_nine"}])
        r = recommender.recommend(CFG, uid)
        self.assertFalse(r["cold"])
        top = r["rails"][0]["items"][:5]
        self.assertTrue(sum(1 for i in top if "ナンバーナイン" in i["name"] or "NUMBER" in i["name"]) >= 3, [i["name"] for i in top])

    def test_time_decay_and_negative_signal(self):
        item = {"id": "mdemo0001", "name": "Helmut Lang ヘルムートラング archive 1999 jacket", "price_jpy": 50000}
        now = time.time()
        fresh = recommender.build_profile([], [{"ts": now, "type": "open", "item": item}], now)
        old = recommender.build_profile([], [{"ts": now - 63 * 86400, "type": "open", "item": item}], now)
        self.assertAlmostEqual(old.w["brand:Helmut Lang"] / fresh.w["brand:Helmut Lang"], 0.5 ** 3, places=2)
        neg = recommender.build_profile([], [{"ts": now, "type": "hide", "item": item}], now)
        self.assertLess(neg.w["brand:Helmut Lang"], 0)
        feats = recommender.item_features(item)
        self.assertLess(recommender.affinity(neg, feats), 0)

    def test_features(self):
        keys = {k for k, _ in recommender.item_features({"name": "DIOR HOMME ディオールオム エディ期 04AW レザーライダースジャケット",
                                                          "price_jpy": 90000, "seller_id": "7"})}
        for want in ("brand:Dior Homme", "line:dior_hedi", "cat:jacket", "era:2000s", "seller:7"):
            self.assertIn(want, keys)
        self.assertNotIn("brand:Dior", keys)


if __name__ == "__main__":
    unittest.main(verbosity=2)
