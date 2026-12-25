"""Yerel dil modeli (LLM) bağlantısı — Ollama.

Ollama bilgisayarda çalışan ücretsiz bir LLM sunucusudur (https://ollama.com).
Kurulum sonrası modeller indirilir:
    ollama pull qwen2.5:3b        # cevap ve metin yazan model (Türkçe destekli)
    ollama pull bge-m3            # çok dilli gömme (embedding) modeli
Ollama çalışmıyorsa uygulama LLM'siz (kural tabanlı + TF-IDF) çalışmaya devam eder.

Sadece Python standart kütüphanesi kullanılır (ek paket gerekmez).
"""
import json
import time
import urllib.error
import urllib.request

from . import db

VARSAYILAN_URL = "http://localhost:11434"
VARSAYILAN_MODEL = "qwen2.5:3b"
VARSAYILAN_GOMME = "bge-m3"
_durum_onbellek = {"t": 0, "v": None}


class LLMHata(Exception):
    pass


def ayarlar():
    return {
        "acik": db.ayar_al("llm_acik", "1") == "1",
        "url": (db.ayar_al("ollama_url") or VARSAYILAN_URL).rstrip("/"),
        "model": db.ayar_al("llm_model") or VARSAYILAN_MODEL,
        "gomme": db.ayar_al("gomme_model") or VARSAYILAN_GOMME,
    }


def _istek(yol, veri=None, zaman_asimi=30):
    a = ayarlar()
    url = a["url"] + yol
    gov = json.dumps(veri).encode() if veri is not None else None
    req = urllib.request.Request(url, data=gov, headers={"Content-Type": "application/json"},
                                 method="POST" if gov else "GET")
    try:
        with urllib.request.urlopen(req, timeout=zaman_asimi) as r:
            return json.loads(r.read().decode())
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as e:
        raise LLMHata(str(e))


def durum(zorla=False):
    """Ollama erişilebilir mi, modeller yüklü mü? (30 sn önbellekli)"""
    if not zorla and _durum_onbellek["v"] and time.time() - _durum_onbellek["t"] < 30:
        return _durum_onbellek["v"]
    a = ayarlar()
    v = {"acik": a["acik"], "erisim": False, "modeller": [], "model": a["model"], "gomme": a["gomme"],
         "model_var": False, "gomme_var": False, "url": a["url"]}
    if a["acik"]:
        try:
            r = _istek("/api/tags", zaman_asimi=1.5)
            adlar = [m.get("name", "") for m in r.get("models", [])]
            v["erisim"] = True
            v["modeller"] = adlar

            def var(ad):
                return any(x == ad or x.split(":")[0] == ad or x == ad + ":latest" for x in adlar)
            v["model_var"] = var(a["model"])
            v["gomme_var"] = var(a["gomme"])
        except LLMHata:
            pass
    _durum_onbellek.update(t=time.time(), v=v)
    return v


def kullanilabilir():
    d = durum()
    return d["acik"] and d["erisim"] and d["model_var"]


def gomme_kullanilabilir():
    d = durum()
    return d["acik"] and d["erisim"] and d["gomme_var"]


def sohbet(sistem, kullanici, json_bicim=False, zaman_asimi=45, sicaklik=0.1):
    a = ayarlar()
    veri = {"model": a["model"], "stream": False,
            "messages": [{"role": "system", "content": sistem}, {"role": "user", "content": kullanici}],
            "options": {"temperature": sicaklik}}
    if json_bicim:
        veri["format"] = "json"
    r = _istek("/api/chat", veri, zaman_asimi)
    metin = (r.get("message") or {}).get("content", "").strip()
    if not metin:
        raise LLMHata("boş yanıt")
    return metin


def gomme(metinler, zaman_asimi=60):
    a = ayarlar()
    r = _istek("/api/embed", {"model": a["gomme"], "input": list(metinler)}, zaman_asimi)
    v = r.get("embeddings")
    if not v or len(v) != len(metinler):
        raise LLMHata("gömme yanıtı hatalı")
    return v


def kosinus(a, b):
    na = sum(x * x for x in a) ** 0.5
    nb = sum(x * x for x in b) ** 0.5
    if not na or not nb:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)
