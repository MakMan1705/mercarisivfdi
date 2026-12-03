"""Ссылки для сравнения цены на других площадках.

Taobao, Vestiaire Collective и Avito защищены от автоматического сбора, поэтому приложение не парсит их:
оно строит готовую ссылку на поиск, а цену вы вписываете вручную (приложение пересчитает её в рубли и покажет прибыль).
"""
from urllib.parse import quote

import analysis
import glossary

PLATFORMS = [
    ("mercari", "Mercari (проданные)", "JPY", "https://jp.mercari.com/search?keyword={q}&status=sold_out"),
    ("avito", "Avito", "RUB", "https://www.avito.ru/rossiya?q={q}"),
    ("grailed", "Grailed", "USD", "https://www.grailed.com/shop?query={q}"),
    ("vinted", "Vinted", "EUR", "https://www.vinted.fr/catalog?search_text={q}"),
    ("taobao", "Taobao", "CNY", "https://s.taobao.com/search?q={q}"),
    ("vestiaire", "Vestiaire Collective", "EUR", "https://www.vestiairecollective.com/search/?q={q}"),
]


def build(name, preset_latin=None):
    """Список площадок со ссылками поиска; запрос для Mercari японский, для остальных латиницей."""
    jp = analysis.query_from_title(name) or name[:40]
    latin = glossary.latin_query(name) or preset_latin or jp
    out = []
    for pid, title, cur, url in PLATFORMS:
        q = jp if pid == "mercari" else latin
        out.append({"id": pid, "name": title, "cur": cur, "query": q, "url": url.format(q=quote(q))})
    return out
