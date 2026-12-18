"""Перевод названий и описаний. Провайдер выбирается в настройках.

google / mymemory / deepl / libretranslate - машинный перевод (нужен интернет); glossary - ограниченный офлайн-словарь.
Длинные тексты режутся на части по строкам. При ошибке онлайн-провайдера текст переводится словарём,
а текст ошибки возвращается наверх, чтобы показать его пользователю.
"""
import html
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
    """Делит описание на фрагменты по абзацам и границам предложений, не разрывая контекст."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    parts, current = [], ""

    def flush():
        nonlocal current
        if current:
            parts.append(current)
            current = ""

    for paragraph in text.split("\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            if current and not current.endswith("\n"):
                current += "\n"
            continue
        # Японские описания часто идут одной длинной строкой. Делим их по пунктуации,
        # а очень длинные предложения — по пробелам/символам как последний вариант.
        sentences = re.split(r"(?<=[。！？!?；;])", paragraph)
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            while len(sentence) > limit:
                cut = max(sentence.rfind(" ", 0, limit + 1), sentence.rfind("、", 0, limit + 1),
                          sentence.rfind("，", 0, limit + 1))
                if cut < limit // 2:
                    cut = limit
                piece, sentence = sentence[:cut].strip(), sentence[cut:].strip()
                if piece:
                    if current and len(current) + len(piece) + 1 > limit:
                        flush()
                    current = (current + " " + piece).strip()
                    flush()
            if current and len(current) + len(sentence) + 1 > limit:
                flush()
            current = (current + " " + sentence).strip()
        flush()
    flush()
    return parts or [""]


def _translate_online(text, provider, target, cfg):
    out = []
    # Декодируем HTML-сущности до перевода; иначе в выдаче остаются &amp; и &#...;.
    text = html.unescape(text or "")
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

    error_lock = __import__("threading").Lock()

    def one(text):
        text = html.unescape((text or "")[:12000]).strip()
        if not JP_RE.search(text):
            return text
        if provider == "glossary":
            return glossary.translate(text, to_ru)
        try:
            return _translate_online(text, provider, target, cfg)
        except Exception as e:
            with error_lock:
                if not errors:
                    errors.append(f"{provider}: {e}")
            return glossary.translate(text, to_ru)

    if provider == "glossary":
        return [one(t) for t in texts], None
    with ThreadPoolExecutor(max_workers=6) as pool:
        out = list(pool.map(one, texts))
    return out, (errors[0] + " (показан перевод по словарю)") if errors else None
