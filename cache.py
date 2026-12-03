"""Маленький потокобезопасный кэш с временем жизни записей."""
import threading
import time


class TTLCache:
    def __init__(self, maxsize=1000):
        self._data = {}
        self._lock = threading.Lock()
        self.maxsize = maxsize

    def get(self, key):
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            if entry[0] < time.time():
                del self._data[key]
                return None
            return entry[1]

    def set(self, key, value, ttl):
        with self._lock:
            if len(self._data) >= self.maxsize:
                now = time.time()
                for k in [k for k, (exp, _) in self._data.items() if exp < now]:
                    del self._data[k]
                if len(self._data) >= self.maxsize:
                    self._data.pop(next(iter(self._data)))
            self._data[key] = (time.time() + ttl, value)
