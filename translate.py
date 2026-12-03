"""Перевод названий и описаний. Провайдер выбирается в настройках.

google / mymemory / deepl / libretranslate - машинный перевод (нужен интернет); glossary - ограниченный офлайн-словарь.
Длинные тексты режутся на части по строкам. При ошибке онлайн-провайдера текст переводится словарём,
а текст ошибки возвращается наверх, чтобы показать его пользователю.
"""
import json
import os
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import glossary
from cache import TTLCache

JP_RE = re.compile(r"[぀-ヿ一-鿿]")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
LIMITS = {"google": 1200, "mymemory": 450, "deepl": 3000, "libretranslate": 1500}
_cache = TTLCache(5000)


def _http_json(url, data=None, headers=None, timeout=10):
    req = urllib.request.Request(url, data=data, headers=headers or {"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _google(text, target, cfg):
    body = urllib.parse.urlencode({"client": "gtx", "sl": "ja", "tl": target, "dt": "t", "q": text}).encode()
    data = _http_json("https://translate.googleapis.com/translate_a/single", data=body,
                      headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": UA})
    return "".join(part[0] for part in data[0] if part and part[0])


def _mymemory(text, target, cfg):
    q = urllib.parse.urlencode({"q": text, "langpair": f"ja|{target}"})
    data = _http_json("https://api.mymemory.translated.net/get?" + q)
    if data.get("responseStatus") not in (200, "200"):
        raise RuntimeError(str(data.get("responseDetails") or "ошибка MyMemory"))
    return data["responseData"]["translatedText"]


def _deepl(text, target, cfg):
    key = cfg.get("deepl_key") or os.environ.get("DEEPL_KEY", "")
    if not key:
        raise RuntimeError("не указан ключ DeepL (Настройки)")
    host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
    body = urllib.parse.urlencode({"text": text, "source_lang": "JA", "target_lang": target.upper()}).encode()
    data = _http_json(f"https://{host}/v2/translate", data=body,
                      headers={"Authorization": "DeepL-Auth-Key " + key,
                               "Content-Type": "application/x-www-form-urlencoded"})
    return data["translations"][0]["text"]


def _libre(text, target, cfg):
    base = os.environ.get("LIBRETRANSLATE_URL", "").rstrip("/")  # адрес берётся только из окружения сервера
    if not base:
        raise RuntimeError("LIBRETRANSLATE_URL не задан на сервере")
    body = json.dumps({"q": text, "source": "ja", "target": target, "format": "text"}).encode()
    return _http_json(base + "/translate", data=body, headers={"Content-Type": "application/json"})["translatedText"]


PROVIDERS = {"google": _google, "mymemory": _mymemory, "deepl": _deepl, "libretranslate": _libre}


def chunks(text, limit):
    """Режет текст на части не длиннее limit, по границам строк (длинные строки режутся жёстко)."""
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(line[:limit])
            line = line[limit:]
        if cur and len(cur) + len(line) + 1 > limit:
            parts.append(cur)
            cur = ""
        cur = cur + "\n" + line if cur else line
    if cur or not parts:
        parts.append(cur)
    return parts


def _translate_online(text, provider, target, cfg):
    out = []
    for part in chunks(text, LIMITS[provider]):
        if not JP_RE.search(part):
            out.append(part)
            continue
        key = (provider, target, part)
        hit = _cache.get(key)
        if hit is None:
            hit = PROVIDERS[provider](part, target, cfg).strip("\n")
            if not hit.strip():
                raise RuntimeError("пустой ответ переводчика")
            _cache.set(key, hit, 24 * 3600)
        out.append(hit)
    return "\n".join(out)


def translate_many(texts, cfg):
    """Возвращает (список переводов в том же порядке, текст ошибки или None)."""
    provider, target = cfg["translate_provider"], cfg["translate_target"]
    to_ru = target == "ru"
    if provider == "off":
        return list(texts), None
    errors = []

    def one(text):
        text = (text or "")[:6000]
        if not JP_RE.search(text):
            return text
        if provider == "glossary":
            return glossary.translate(text, to_ru)
        try:
            return _translate_online(text, provider, target, cfg)
        except Exception as e:
            errors.append(f"{provider}: {e}")
            return glossary.translate(text, to_ru)

    if provider == "glossary":
        return [one(t) for t in texts], None
    with ThreadPoolExecutor(max_workers=6) as pool:
        out = list(pool.map(one, texts))
    return out, (errors[0] + " (показан перевод по словарю)") if errors else None
