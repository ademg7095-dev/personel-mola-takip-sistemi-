"""Politika asistanı ölçümü: TF-IDF / gömme / hibrit getirme, LLM'li ve LLM'siz.

Kullanım:
    python degerlendir.py            # tüm yöntemleri dener (Ollama yoksa yalnız TF-IDF)
    python degerlendir.py --hizli    # LLM'siz yöntemler

1) 'Bulamadım' eşiği YALNIZCA ayar setinde (data/test/politika_ayar.json) seçilir,
   data/test/esikler.json dosyasına yazılır.
2) Ölçüm, ayarlamada hiç kullanılmamış test setinde (data/test/politika_test.json) yapılır.
3) Sonuçlar data/test/sonuclar.json dosyasına yazılır; Değerlendirme sayfası bunu gösterir.

Doğru sayılma: beklenen madde numarası verildiyse; beklenen 'null' ise 'bulamadım' denmişse.
"""
import json
import os
import sys
import time

os.environ.setdefault("MOLA_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance", "mola.db"))
from core import llm
from core.ajanlar import PolitikaAsistani as P

KOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "test")


def yukle(ad):
    return json.load(open(os.path.join(KOK, ad), encoding="utf-8"))["sorular"]


def tahmin_getirme(soru, yontem, esik):
    sk = P.getir_skorlu(soru, yontem, 1)
    return sk[0][1]["no"] if sk and sk[0][0] >= esik else None, sk[0][0] if sk else 0


def esik_sec(ayar, yontem):
    """Ayar setinde en yüksek doğruluğu veren eşik (eşitlikte küçük olan)."""
    skorlar = []
    for q in ayar:
        sk = P.getir_skorlu(q["soru"], yontem, 1)[0]
        skorlar.append((sk[0], sk[1]["no"], q["madde"]))
    adaylar = sorted({0.0} | {round(s, 3) for s, _, _ in skorlar} | {round(s + 1e-3, 3) for s, _, _ in skorlar})
    en_iyi = (-1, 0.0)
    for e in adaylar:
        d = sum(1 for s, no, b in skorlar if (no if s >= e else None) == b)
        if d > en_iyi[0]:
            en_iyi = (d, e)
    return en_iyi[1], en_iyi[0] / len(ayar)


def olc(test, ad, fn):
    satirlar, dogru, t0 = [], 0, time.time()
    for q in test:
        try:
            no, ek = fn(q["soru"])
            hata = None
        except Exception as ex:  # ölçümde hatayı yanlış sayarız, devam ederiz
            no, ek, hata = None, None, str(ex)[:120]
        ok = no == q["madde"]
        dogru += ok
        satirlar.append({"soru": q["soru"], "tur": q["tur"], "beklenen": q["madde"], "tahmin": no, "dogru": ok, "ek": ek, "hata": hata})
    tur = {}
    for r in satirlar:
        t = tur.setdefault(r["tur"], [0, 0])
        t[0] += r["dogru"]; t[1] += 1
    return {"yontem": ad, "dogru": dogru, "toplam": len(test), "oran": round(dogru / len(test), 3),
            "tur": {k: f"{a}/{b}" for k, (a, b) in tur.items()}, "sure_sn": round(time.time() - t0, 1), "satirlar": satirlar}


def main():
    hizli = "--hizli" in sys.argv
    ayar, test = yukle("politika_ayar.json"), yukle("politika_test.json")
    P.maddeler()
    yontemler = ["tfidf"]
    if llm.gomme_kullanilabilir():
        yontemler += ["gomme", "hibrit"]
    esikler = {}
    for y in yontemler:
        e, acc = esik_sec(ayar, y)
        esikler[y] = e
        print(f"[ayar] {y:7s} eşik={e:.3f}  ayar doğruluğu={acc:.0%}")
    json.dump(esikler, open(os.path.join(KOK, "esikler.json"), "w"), indent=1)
    P.ESIK_TFIDF = esikler.get("tfidf", P.ESIK_TFIDF)
    P.ESIK_GOMME = esikler.get("gomme", P.ESIK_GOMME)
    P.ESIK_HIBRIT = esikler.get("hibrit", P.ESIK_HIBRIT)

    sonuc = []
    for y in yontemler:
        sonuc.append(olc(test, f"{y} (LLM yok)", lambda s, y=y: (lambda r: (r[0], round(r[1], 3)))(tahmin_getirme(s, y, esikler[y]))))
    if not hizli and llm.kullanilabilir():
        model = llm.ayarlar()["model"]
        for y in yontemler:
            def f(s, y=y):
                r = P.politika_yanit(s, yontem=y, llm_kullan=True)
                return r["madde"], r["metin"][:160]
            sonuc.append(olc(test, f"{y} + {model}", f))
    durum = llm.durum()
    cikti = {"zaman": time.strftime("%Y-%m-%d %H:%M"), "test_soru": len(test), "ayar_soru": len(ayar), "esikler": esikler,
             "ollama": {"erisim": durum["erisim"], "model": llm.ayarlar()["model"] if durum["model_var"] else None,
                        "gomme": llm.ayarlar()["gomme"] if durum["gomme_var"] else None},
             "sonuclar": sonuc}
    json.dump(cikti, open(os.path.join(KOK, "sonuclar.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print()
    for r in sonuc:
        print(f"[test] {r['yontem']:28s} {r['dogru']}/{r['toplam']} = {r['oran']:.0%}   {r['tur']}")
    if not durum["erisim"]:
        print("\nNot: Ollama çalışmıyor, yalnız TF-IDF ölçüldü. Kurulum için README > 'Yerel yapay zekâ'.")


if __name__ == "__main__":
    main()
