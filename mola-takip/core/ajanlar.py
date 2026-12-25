"""Yapay zekâ ajanları (API gerektirmez, kural tabanlı + basit bilgi getirme).

1) MolaDenetci       : uzun mola, şüpheli QR, yorgunluk ve fazla mesaiyi işaretler
2) PolitikaAsistani  : politika belgesinden ilgili maddeyi getirip soruyu yanıtlar (RAG)
                       + çalışanın kendi verisiyle ilgili soruları (bakiye, izin, mola) yanıtlar
3) IzinDegerlendirme : talebi yoğunluk motoru ve kurallara göre ön değerlendirir
4) RaporAjani        : haftalık özet, adalet göstergesi, fazla mesai ve ücret özeti

Her ajan sadece ÖNERİ verir; son karar yöneticidedir (insan katmanı).
"""
import json
import math
import os
import re
from collections import Counter
from datetime import datetime, timedelta

from . import db, kayit, kurallar, yogunluk, saat as saatmod

VERI_KLASORU = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


# =====================================================================
# Türkçe metin yardımcıları
# =====================================================================
_TR = str.maketrans("IİÇĞÖŞÜ", "ıiçğöşü")
DURAK = set("ve veya ile bir bu şu o da de mi mı mu mü ne için gibi daha en çok kaç nasıl nedir var yok ben benim bana sen mı ki ise olan olarak".split())


def kucuk(s):
    return s.translate(_TR).lower()


def kelimeler(s):
    ks = re.findall(r"[a-zçğıöşü0-9]+", kucuk(s))
    # Basit gövdeleme: ilk 5 harf (Türkçe ekleri kabaca atar)
    return [k[:5] for k in ks if k not in DURAK and len(k) > 1]


# =====================================================================
# 3) İzin Değerlendirme ajanı
# =====================================================================
class IzinDegerlendirme:
    @staticmethod
    def degerlendir(cid, tarih, bas=None, bit=None, tur="saatlik"):
        c = kayit.calisan(cid)
        s = kayit.sube(c["sube_id"])
        gerekce = []
        simdi = saatmod.simdi_dt()
        if tarih < simdi.strftime("%Y-%m-%d") or (tarih == simdi.strftime("%Y-%m-%d") and bas and bas < simdi.strftime("%H:%M") and tur == "saatlik"):
            return {"karar": "red", "seviye": None, "gerekce": ["Geçmiş bir saat için izin alınamaz."], "oneri": "Geçmiş saat seçildi.", "alternatif": None}
        bakiye = kayit.izin_bakiyesi(cid)
        if tur == "hastalik":
            return {"karar": "onay", "seviye": None, "gerekce": ["Hastalık bildirimi kabul edilir, rapor sonradan teslim edilir (Madde 12)."],
                    "oneri": "Hastalık bildirimi alındı. Boşalan vardiya için uygun çalışanlara teklif gönderiliyor.", "alternatif": None}
        if tur == "gunluk":
            if bakiye["yillik_kalan"] <= 0:
                return {"karar": "red", "seviye": None, "gerekce": ["Yıllık izin bakiyesi yok (Madde 8)."], "oneri": "Yıllık izin hakkın kalmadı.", "alternatif": None}
            sev, _ = yogunluk.aralik_seviyesi(s, tarih, "08:00", "22:00", haric=(cid,))
            gerekce.append(f"Kalan yıllık izin: {bakiye['yillik_kalan']} gün.")
            gerekce.append(f"O gün sen olmadan en yoğun saat: {yogunluk.SEVIYE_AD[sev].lower()}.")
            egilim = "red" if sev == "kirmizi" else "onay"
            return {"karar": "yonetici", "egilim": egilim, "seviye": sev, "gerekce": gerekce + ["Günlük izinler her zaman yönetici onayına gider (Madde 8)."],
                    "oneri": ("Onay öneriliyor" if egilim == "onay" else "O gün çok yoğun, başka gün öneriliyor") + ". Karar yöneticide.", "alternatif": None}
        # --- saatlik izin
        v = kayit.bugunku_vardiya(cid, tarih)
        if not v:
            return {"karar": "red", "seviye": None, "gerekce": ["O gün vardiyan yok, izne gerek yok."], "oneri": "O gün zaten çalışmıyorsun.", "alternatif": None}
        if not (v["baslangic"] <= bas and bit <= v["bitis"]):
            gerekce.append(f"Vardiyan {v['baslangic']}–{v['bitis']}; izin vardiya içinde olmalı.")
            return {"karar": "red", "seviye": None, "gerekce": gerekce, "oneri": f"Vardiyan {v['baslangic']}–{v['bitis']}, seçilen saat vardiya dışında.",
                    "alternatif": IzinDegerlendirme.alternatif_bul(cid, tarih, kurallar.saat_farki(bas, bit), v)}
        sure = kurallar.saat_farki(bas, bit)
        sev, skorlar = yogunluk.aralik_seviyesi(s, tarih, bas, bit, haric=(cid,))
        gerekce.append(f"Sen olmadan bu saatlerde en kötü durum: {yogunluk.SEVIYE_AD[sev]} ({', '.join(str(x['personel']) + ' kişi' for x in skorlar[:3])}).")
        bakiye_yeter = bakiye["banka_saat"] >= sure
        gerekce.append(f"İzin bankası: {bakiye['banka_saat']} saat, talep {sure:g} saat.")
        if sev == "yesil" and bakiye_yeter:
            return {"karar": "onay", "seviye": sev, "gerekce": gerekce + ["Rahat saat ve bakiye yeterli: otomatik onay (Madde 6)."],
                    "oneri": f"{bas}–{bit} rahat saat. İzin yöneticiye sormadan anında onaylanır.", "alternatif": None}
        alt = IzinDegerlendirme.alternatif_bul(cid, tarih, sure, v)
        if sev == "kirmizi":
            oneri = "Bu saatler yoğun, otomatik izin kapalı."
            if alt:
                oneri += f" {alt['etiket']} rahat; oraya kaydırman öneriliyor."
            return {"karar": "red", "seviye": sev, "gerekce": gerekce + ["Yoğun saatte otomatik izin kapalı (Madde 6)."], "oneri": oneri, "alternatif": alt}
        egilim = "onay" if bakiye_yeter else "red"
        oneri = "Saat normal yoğunlukta, karar yöneticide."
        if not bakiye_yeter:
            oneri = "İzin bankası yetersiz, karar yöneticide."
        if alt:
            oneri += f" Alternatif: {alt['etiket']} rahat saat."
        return {"karar": "yonetici", "egilim": egilim, "seviye": sev, "gerekce": gerekce, "oneri": oneri, "alternatif": alt}

    @staticmethod
    def alternatif_bul(cid, tarih, sure, v=None):
        c = kayit.calisan(cid)
        s = kayit.sube(c["sube_id"])
        sure_s = max(1, math.ceil(sure))
        bas_g = datetime.strptime(tarih, "%Y-%m-%d").date()
        simdi = saatmod.simdi_dt()
        for gun_ek in range(0, 4):
            g = (bas_g + timedelta(days=gun_ek)).isoformat()
            vv = kayit.bugunku_vardiya(cid, g)
            if not vv:
                continue
            b0, e0 = int(vv["baslangic"][:2]), int(vv["bitis"][:2])
            for h in range(b0, e0 - sure_s + 1):
                if g == simdi.strftime("%Y-%m-%d") and h <= simdi.hour:
                    continue
                bas, bit = f"{h:02d}:00", f"{h + sure_s:02d}:00"
                sev, _ = yogunluk.aralik_seviyesi(s, g, bas, bit, haric=(cid,))
                if sev == "yesil":
                    fark = (datetime.strptime(g, "%Y-%m-%d").date() - simdi.date()).days
                    gun_adi = {0: "bugün", 1: "yarın"}.get(fark, kurallar.GUN_ADLARI[datetime.strptime(g, "%Y-%m-%d").weekday()])
                    return {"tarih": g, "baslangic": bas, "bitis": bit, "etiket": f"{gun_adi} {bas}–{bit}"}
        return None

    @staticmethod
    def olustur(cid, tarih, bas=None, bit=None, tur="saatlik", gerekce_metni="", zaman=None):
        sonuc = IzinDegerlendirme.degerlendir(cid, tarih, bas, bit, tur)
        durum = {"onay": "otomatik_onay", "yonetici": "beklemede", "red": "reddedildi"}[sonuc["karar"]]
        ajan = sonuc.get("egilim", sonuc["karar"])
        if ajan == "yonetici":
            ajan = "onay"
        # "Nihai karar insandadır": otomatik onay yönetici ayarıyla kapatılabilir.
        # Kapalıysa rahat saatteki talepler de yöneticiye gider (ajan önerisi 'onay' olarak görünür).
        if durum == "otomatik_onay" and tur == "saatlik" and db.ayar_al("otomatik_onay", "1") != "1":
            durum = "beklemede"
            sonuc["oneri"] = sonuc["oneri"].replace("İzin yöneticiye sormadan anında onaylanır.", "Otomatik onay kapalı; talep yöneticine gönderildi.")
            sonuc["karar"] = "yonetici"
        # Kural motoru 'kesin hayır' verdiyse (geçmiş saat, bakiye yok, vardiya dışı, yoğun saat) talep kayda red olarak geçer.
        karar_kaynagi = {"otomatik_onay": "kural", "reddedildi": "kural", "beklemede": None}[durum]
        iid = db.calistir(
            "INSERT INTO izin(calisan_id,tarih,baslangic,bitis,tur,gerekce,durum,seviye,ajan_karari,ajan_onerisi,olusturma,karar_kaynagi) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, tarih, bas, bit, tur, gerekce_metni, durum, sonuc["seviye"], ajan, sonuc["oneri"], zaman or saatmod.simdi(), karar_kaynagi))
        c = kayit.calisan(cid)
        if durum == "beklemede":
            kayit.bildir("yonetici", f"{kayit.ad_kisa(c)} izin talebi: {tarih[5:]} {bas or ''}–{bit or ''} · ajan önerisi: {sonuc['oneri']}", "/yonetici/izinler")
        kayit.denetim(kayit.ad_kisa(c), "izin_talebi", f"#{iid} {tur} {tarih} {bas}-{bit} → {durum}")
        sonuc["id"] = iid
        sonuc["durum"] = durum
        return sonuc


# =====================================================================
# 2) Politika Asistanı (RAG: getir + LLM ile cevap yaz)
# =====================================================================
BULAMADIM = "Politikada bu konuda bir madde bulamadım. Yöneticine sorabilirsin."


def madde_no(baslik):
    m = re.match(r"Madde (\d+)", baslik or "")
    return int(m.group(1)) if m else None


class PolitikaAsistani:
    """Getirme (retrieval) üç yöntemle yapılabilir:
        tfidf  : kelime eşleşmesi (her zaman çalışır, yedek yöntem)
        gomme  : çok dilli gömme modeliyle anlam benzerliği (Ollama + bge-m3 gerekir)
        hibrit : ikisinin ortalaması
    Cevap: LLM varsa getirilen ilk 3 madde ve soru modele verilir, model yalnızca o
    maddelere dayanarak cevap yazar ve madde numarasını verir. LLM yoksa getirilen
    maddeden ilgili iki cümle aynen gösterilir (çıkarımsal cevap).
    """
    _maddeler = None
    _gomme = {}
    # 'Bulamadım' eşikleri: yalnızca AYAR setiyle seçilir (data/test/politika_ayar.json,
    # degerlendir.py --esik). Test seti eşik seçiminde kullanılmaz.
    ESIK_TFIDF = 2.0
    ESIK_GOMME = 0.50
    ESIK_HIBRIT = 0.50

    @classmethod
    def esikleri_yukle(cls):
        yol = os.path.join(VERI_KLASORU, "test", "esikler.json")
        if os.path.exists(yol):
            try:
                e = json.load(open(yol, encoding="utf-8"))
                cls.ESIK_TFIDF = e.get("tfidf", cls.ESIK_TFIDF)
                cls.ESIK_GOMME = e.get("gomme", cls.ESIK_GOMME)
                cls.ESIK_HIBRIT = e.get("hibrit", cls.ESIK_HIBRIT)
            except (ValueError, OSError):
                pass

    @classmethod
    def maddeler(cls):
        if cls._maddeler is None:
            metin = open(os.path.join(VERI_KLASORU, "politika.md"), encoding="utf-8").read()
            parcalar = re.split(r"^## ", metin, flags=re.M)[1:]
            cls._maddeler = []
            for p in parcalar:
                baslik, _, govde = p.partition("\n")
                cls._maddeler.append({"baslik": baslik.strip(), "no": madde_no(baslik), "govde": govde.strip(),
                                      "kel": kelimeler(baslik + " " + baslik + " " + govde)})
            N = len(cls._maddeler)
            df = Counter()
            for m in cls._maddeler:
                df.update(set(m["kel"]))
            cls._idf = {k: math.log((N + 1) / (v + 0.5)) for k, v in df.items()}
            cls.esikleri_yukle()
        return cls._maddeler

    # ------------------------------------------------ getirme
    @classmethod
    def tfidf_skorlar(cls, soru):
        ms = cls.maddeler()
        q = set(kelimeler(soru))
        out = []
        for m in ms:
            tf = Counter(m["kel"])
            out.append((sum((1 + math.log(tf[w])) * cls._idf.get(w, 0) for w in q if tf[w]), m))
        return out

    @classmethod
    def gomme_skorlar(cls, soru):
        from . import llm
        ms = cls.maddeler()
        model = llm.ayarlar()["gomme"]
        if model not in cls._gomme:
            cls._gomme[model] = llm.gomme([m["baslik"] + "\n" + m["govde"] for m in ms])
        qv = llm.gomme([soru])[0]
        return [(llm.kosinus(qv, v), m) for v, m in zip(cls._gomme[model], ms)]

    @classmethod
    def getir_skorlu(cls, soru, yontem="tfidf", k=3):
        """[(skor, madde)] büyükten küçüğe. Eşik altındaysa 'bulunamadı' sayılır."""
        if yontem == "tfidf":
            sk = cls.tfidf_skorlar(soru)
        elif yontem == "gomme":
            sk = cls.gomme_skorlar(soru)
        else:  # hibrit: her iki skoru 0-1 aralığına çekip ortalama al
            t = cls.tfidf_skorlar(soru)
            g = cls.gomme_skorlar(soru)
            tmax = max(x[0] for x in t) or 1
            sk = [(0.5 * (a[0] / tmax) + 0.5 * b[0], a[1]) for a, b in zip(t, g)]
        sk.sort(key=lambda x: -x[0])
        return sk[:k]

    @classmethod
    def esik_gecti(cls, skor, yontem):
        if yontem == "tfidf":
            return skor >= cls.ESIK_TFIDF
        if yontem == "gomme":
            return skor >= cls.ESIK_GOMME
        return skor >= cls.ESIK_HIBRIT

    @classmethod
    def getir(cls, soru, k=1, yontem="tfidf"):
        sk = cls.getir_skorlu(soru, yontem, k)
        return [m for s, m in sk if cls.esik_gecti(s, yontem)]

    @classmethod
    def varsayilan_yontem(cls):
        from . import llm
        return "hibrit" if llm.gomme_kullanilabilir() else "tfidf"

    # ------------------------------------------------ cevap
    @classmethod
    def cikarimsal(cls, soru, m):
        q = set(kelimeler(soru))
        cumleler = re.split(r"(?<=[.!?])\s+", m["govde"])
        puanli = sorted(cumleler, key=lambda c: -len(q & set(kelimeler(c))))
        return " ".join(c for c in cumleler if c in puanli[:2])

    @classmethod
    def llm_cevap(cls, soru, adaylar):
        from . import llm
        metin = "\n\n".join(f"[{m['baslik']}]\n{m['govde']}" for m in adaylar)
        sistem = ("Sen bir marketin mola ve izin politikası asistanısın. Yalnızca sana verilen politika maddelerine "
                  "dayanarak Türkçe, kısa (en çok 3 cümle) ve sade bir cevap ver. Maddelerde cevap yoksa tahmin yürütme, "
                  "uydurma. Yanıtı yalnızca şu JSON biçiminde ver: "
                  '{"madde": <cevabın dayandığı madde numarası (sayı) ya da maddelerde cevap yoksa null>, "cevap": "<cevap>"}')
        ham = llm.sohbet(sistem, f"Politika maddeleri:\n{metin}\n\nSoru: {soru}", json_bicim=True)
        veri = json.loads(ham)
        no = veri.get("madde")
        if isinstance(no, str) and no.strip().isdigit():
            no = int(no.strip())
        gecerli = {m["no"] for m in adaylar}
        if no is not None and no not in gecerli:
            raise llm.LLMHata(f"model verilmeyen bir madde gösterdi: {no}")
        cevap = (veri.get("cevap") or "").strip()
        if no is None:
            return {"metin": BULAMADIM, "madde": None}
        if not cevap:
            raise llm.LLMHata("cevap boş")
        return {"metin": cevap, "madde": no}

    @classmethod
    def politika_yanit(cls, soru, yontem=None, llm_kullan=None):
        """Dönüş: {metin, kaynak, madde, yontem, llm}"""
        from . import llm
        yontem = yontem or cls.varsayilan_yontem()
        if llm_kullan is None:
            llm_kullan = llm.kullanilabilir()
        try:
            sk = cls.getir_skorlu(soru, yontem, 3)
        except llm.LLMHata:
            yontem = "tfidf"
            sk = cls.getir_skorlu(soru, yontem, 3)
        if llm_kullan:
            try:
                r = cls.llm_cevap(soru, [m for _, m in sk])
                m = next((x for x in cls.maddeler() if x["no"] == r["madde"]), None)
                return {"metin": r["metin"], "kaynak": m["baslik"] if m else None, "madde": r["madde"],
                        "yontem": yontem, "llm": llm.ayarlar()["model"]}
            except (llm.LLMHata, ValueError, KeyError, TypeError):
                pass  # LLM hata verirse çıkarımsal cevaba düş
        if not sk or not cls.esik_gecti(sk[0][0], yontem):
            return {"metin": BULAMADIM, "kaynak": None, "madde": None, "yontem": yontem, "llm": None}
        m = sk[0][1]
        return {"metin": cls.cikarimsal(soru, m), "kaynak": m["baslik"], "madde": m["no"], "yontem": yontem, "llm": None}

    # ------------------------------------------------ niyet çözümleme
    @staticmethod
    def tarih_coz(s):
        bugun = saatmod.simdi_dt().date()
        if "öbür gün" in s or "yarından sonra" in s:
            return (bugun + timedelta(days=2)).isoformat()
        if "yarın" in s:
            return (bugun + timedelta(days=1)).isoformat()
        for i, ad in enumerate(["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]):
            if re.search(r"\b" + ad, s) and not (ad == "pazar" and "pazartesi" in s and "pazar " not in s):
                fark = (i - bugun.weekday()) % 7
                return (bugun + timedelta(days=fark)).isoformat()
        return bugun.isoformat()

    @staticmethod
    def saat_coz(s, tarih, cid):
        sure = 2
        m = re.search(r"(\d+(?:[.,]5)?)\s*saat(?!e|\s*\d)", s)
        if m:
            sure = float(m.group(1).replace(",", "."))
        m2 = re.search(r"(?:saat\s*)?(\d{1,2})[:.](\d{2})", s) or re.search(r"saat\s*(\d{1,2})(?:'?[dt][ae])?\b", s) or re.search(r"\b(\d{1,2})'?[dt][ae]n?\b", s)
        v = kayit.bugunku_vardiya(cid, tarih)
        if m2:
            h = int(m2.group(1))
        elif "akşam" in s:
            h = 18
        elif "öğle" in s:
            h = 13
        elif "sabah" in s:
            h = 9 if not v else int(v["baslangic"][:2])
        else:
            h = None
        sure_s = max(1, round(sure))
        if h is None:
            # en yakın uygun (yeşil) saat aranacak
            return None, None, sure_s
        return f"{h:02d}:00", f"{h + sure_s:02d}:00", sure_s

    @classmethod
    def sor(cls, cid, soru):
        s = kucuk(soru)
        c = kayit.calisan(cid)
        izin_gecti = "izin" in s or "izn" in s
        # Bakiye sorusu
        if izin_gecti and any(k in s for k in ["kaç", "bakiye", "kald", "hakkım", "ne kadar"]) and not any(k in s for k in ["alabilir", "almak", "alayım", "istiyorum"]):
            b = kayit.izin_bakiyesi(cid)
            metin = (f"Yıllık izin hakkın {b['yillik_hak']} gün, bu yıl {b['yillik_kalan']} gün kaldı. "
                     f"İzin bankanda {b['banka_saat']:g} saat var; bunu saatlik izin olarak kullanabilirsin. Kıdemin {b['kidem_yil']} yıl.")
            return {"metin": metin, "kaynak": "Madde 7, Madde 8 · senin kayıtların"}
        # İzin isteği (kişisel): bir gün/saat ifadesi de olmalı, yoksa genel politika sorusudur
        zaman_ifadesi = bool(re.search(r"\b(bugün|yarın|öbür gün|pazartesi|salı|çarşamba|perşembe|cuma|cumartesi|pazar|sabah|öğle|akşam|saat)\b|\d", s))
        if izin_gecti and zaman_ifadesi and any(k in s for k in ["alabilir", "almak", "alayım", "istiyorum", "lazım", "çıkabilir"]):
            tarih = cls.tarih_coz(s)
            bas, bit, sure = cls.saat_coz(s, tarih, cid)
            v = kayit.bugunku_vardiya(cid, tarih)
            if not v:
                return {"metin": f"{tarih[8:10]}.{tarih[5:7]} günü vardiyan yok, izne gerek yok.", "kaynak": "Vardiya planı"}
            if bas is None:
                alt = IzinDegerlendirme.alternatif_bul(cid, tarih, sure, v)
                if alt:
                    return {"metin": f"Saat belirtmedin. En yakın rahat saat {alt['etiket']}; bu saate {sure} saatlik izin anında onaylanır.",
                            "kaynak": "Yoğunluk motoru · Madde 6", "aksiyon": {"tarih": alt["tarih"], "baslangic": alt["baslangic"], "bitis": alt["bitis"]}}
                return {"metin": "Önümüzdeki günlerde rahat saat bulamadım. İzin al ekranından bir saat seçersen yöneticine gönderebilirim.", "kaynak": "Yoğunluk motoru"}
            d = IzinDegerlendirme.degerlendir(cid, tarih, bas, bit, "saatlik")
            gun = "bugün" if tarih == saatmod.bugun() else f"{tarih[8:10]}.{tarih[5:7]}"
            if d["karar"] == "onay":
                metin = f"Evet, {gun} {bas}–{bit} rahat saat. İzni hemen alabilirsin, yöneticiye sormadan onaylanır."
                aks = {"tarih": tarih, "baslangic": bas, "bitis": bit}
            elif d["karar"] == "yonetici":
                metin = f"{gun} {bas}–{bit} normal yoğunlukta; talep yöneticine gider. {d['oneri']}"
                aks = {"tarih": tarih, "baslangic": bas, "bitis": bit}
            else:
                metin = f"{gun} {bas}–{bit} için izin alamazsın. {d['oneri']}"
                aks = d.get("alternatif")
                if aks and aks["etiket"] not in metin:
                    metin += f" Uygun saat: {aks['etiket']}."
            return {"metin": metin, "kaynak": "Yoğunluk motoru · Madde 6", "aksiyon": aks}
        # Mola sorusu (kişisel, canlı durum)
        if "mola" in s and any(k in s for k in ["çıkabilir miyim", "çıkayım", "şimdi", "sıram"]):
            r = kayit.mola_sirasi(cid)
            return {"metin": r["mesaj"], "kaynak": "Madde 4 · canlı durum"}
        # Vardiya sorusu (kişisel: "vardiyam", "çalışıyor muyum")
        if "vardiyam" in s or "çalışıyor muyum" in s or "kaçta başlıyorum" in s:
            tarih = cls.tarih_coz(s)
            v = kayit.bugunku_vardiya(cid, tarih)
            gun = "Bugün" if tarih == saatmod.bugun() else f"{tarih[8:10]}.{tarih[5:7]}"
            if v:
                return {"metin": f"{gun} vardiyan {v['baslangic']}–{v['bitis']}.", "kaynak": "Vardiya planı"}
            return {"metin": f"{gun} vardiyan yok, hafta tatilindesin.", "kaynak": "Vardiya planı"}
        r = cls.politika_yanit(soru)
        kaynak = r["kaynak"]
        if kaynak and r.get("llm"):
            kaynak += f" · {r['llm']} ile yazıldı"
        return {"metin": r["metin"], "kaynak": kaynak, "madde": r["madde"]}


# Değerlendirme için elle hazırlanmış soru seti: (soru, beklenen madde başlığının başı)


# =====================================================================
# 1) Mola Denetçisi ajanı
# =====================================================================
class MolaDenetci:
    @staticmethod
    def _uyari(sube_id, cid, tur, seviye, mesaj, anahtar, zaman=None):
        try:
            db.calistir("INSERT INTO uyari(sube_id,calisan_id,tur,seviye,mesaj,anahtar,zaman) VALUES(?,?,?,?,?,?,?)",
                        (sube_id, cid, tur, seviye, mesaj, anahtar, zaman or saatmod.simdi()))
            return True
        except Exception:
            return False  # aynı uyarı zaten var

    @classmethod
    def calistir(cls, sube_id, tarih=None):
        tarih = tarih or saatmod.bugun()
        simdi = saatmod.simdi_dt()
        bugun_mu = tarih == simdi.strftime("%Y-%m-%d")
        yeni = 0
        calisanlar = {c["id"]: c for c in db.sorgu("SELECT * FROM calisan WHERE sube_id=?", (sube_id,))}
        # Süre aşımı (açık ve kapanmış molalar)
        for m in db.sorgu("SELECT m.* FROM mola m JOIN calisan c ON c.id=m.calisan_id WHERE c.sube_id=? AND m.tarih=?", (sube_id, tarih)):
            bit = saatmod.dt(m["bitis"]) if m["bitis"] else (simdi if bugun_mu else None)
            if not bit:
                continue
            gecen = (bit - saatmod.dt(m["baslangic"])).total_seconds()
            if gecen > m["hak_dk"] * 60 + 30:
                c = calisanlar[m["calisan_id"]]
                if cls._uyari(sube_id, c["id"], "sure_asimi", "uyari",
                              f"{kayit.ad_kisa(c)} molası {round(gecen/60)} dk sürdü (hak {m['hak_dk']} dk)", f"asim-{m['id']}", m["baslangic"]):
                    yeni += 1
                    kayit.bildir("yonetici", f"Süre aşımı: {kayit.ad_kisa(c)} molası {m['hak_dk']} dk'yı aştı", "/yonetici/uyarilar")
        # Şüpheli QR / konum / cihaz
        for h in db.sorgu("SELECT h.* FROM hareket h JOIN calisan c ON c.id=h.calisan_id WHERE c.sube_id=? AND h.zaman LIKE ? AND h.durum IN ('inceleme','reddedildi')", (sube_id, tarih + "%")):
            c = calisanlar[h["calisan_id"]]
            if cls._uyari(sube_id, c["id"], "supheli_qr", "inceleme", f"Şüpheli kayıt · {kayit.ad_kisa(c)}: {h['notlar'] or 'doğrulama başarısız'}", f"qr-{h['id']}", h["zaman"]):
                yeni += 1
        # Yorgunluk (sadece bugün, çalışanlar)
        if bugun_mu:
            for cid, c in calisanlar.items():
                d = kayit.durum(cid)
                if d["durum"] != "calisiyor":
                    continue
                son = db.sorgu("SELECT zaman FROM hareket WHERE calisan_id=? AND zaman LIKE ? AND tur IN ('giris','mola_bitir') AND durum!='reddedildi' ORDER BY zaman DESC LIMIT 1",
                               (cid, tarih + "%"), tek=True)
                if son and (simdi - saatmod.dt(son["zaman"])).total_seconds() > kurallar.YORGUNLUK_SAAT * 3600:
                    saat_ = (simdi - saatmod.dt(son["zaman"])).total_seconds() / 3600
                    if cls._uyari(sube_id, cid, "yorgunluk", "uyari", f"{kayit.ad_kisa(c)} {saat_:.1f} saattir mola kullanmadı", f"yorg-{cid}-{tarih}"):
                        yeni += 1
        # Haftalık planlı saat > 45
        g = datetime.strptime(tarih, "%Y-%m-%d").date()
        pzt = g - timedelta(days=g.weekday())
        for cid, c in calisanlar.items():
            p = kayit.planli_saat(cid, pzt.isoformat(), (pzt + timedelta(days=6)).isoformat())
            if p > kurallar.HAFTALIK_SINIR_SAAT:
                if cls._uyari(sube_id, cid, "fazla_mesai", "uyari", f"{kayit.ad_kisa(c)} bu hafta {p:.0f} saat planlı (sınır 45)", f"fm-{cid}-{pzt}"):
                    yeni += 1
        return yeni


# =====================================================================
# 4) Rapor ajanı
# =====================================================================
class RaporAjani:
    @staticmethod
    def hafta_ozet(sube_id, pzt):
        bitis = (pzt + timedelta(days=6)).isoformat()
        bas = pzt.isoformat()
        molalar = db.sorgu("SELECT m.* FROM mola m JOIN calisan c ON c.id=m.calisan_id WHERE c.sube_id=? AND m.tarih BETWEEN ? AND ? AND m.bitis IS NOT NULL", (sube_id, bas, bitis))
        sureler = [(saatmod.dt(m["bitis"]) - saatmod.dt(m["baslangic"])).total_seconds() / 60 for m in molalar]
        asim = sum(1 for m, s in zip(molalar, sureler) if s > m["hak_dk"] + 0.5)
        izin = db.sorgu("SELECT i.durum, COUNT(*) n FROM izin i JOIN calisan c ON c.id=i.calisan_id WHERE c.sube_id=? AND i.tarih BETWEEN ? AND ? GROUP BY i.durum", (sube_id, bas, bitis))
        izin = {x["durum"]: x["n"] for x in izin}
        supheli = db.sorgu("SELECT COUNT(*) n FROM hareket h JOIN calisan c ON c.id=h.calisan_id WHERE c.sube_id=? AND substr(h.zaman,1,10) BETWEEN ? AND ? AND h.durum IN ('inceleme','reddedildi')", (sube_id, bas, bitis), tek=True)["n"]
        return {"mola": len(molalar), "ort_dk": round(sum(sureler) / len(sureler), 1) if sureler else 0, "asim": asim,
                "asim_oran": round(100 * asim / len(molalar), 1) if molalar else 0,
                "oto": izin.get("otomatik_onay", 0), "bekleyen": izin.get("beklemede", 0),
                "onay": izin.get("onaylandi", 0), "red": izin.get("reddedildi", 0), "supheli": supheli}

    @classmethod
    def haftalik(cls, sube_id, pzt=None):
        bugun = saatmod.simdi_dt().date()
        pzt = pzt or (bugun - timedelta(days=bugun.weekday()))
        bu = cls.hafta_ozet(sube_id, pzt)
        once = cls.hafta_ozet(sube_id, pzt - timedelta(days=7))
        s = kayit.sube(sube_id)
        # Yoğun / eksik saatler
        isi = yogunluk.hafta_isi(s, pzt)
        kirmizi = []
        for g in isi:
            for x in g["saatler"]:
                if x["seviye"] == "kirmizi":
                    kirmizi.append((g["tarih"], x["saat"], x["personel"]))
        en_yogun = Counter((datetime.strptime(t, "%Y-%m-%d").weekday(), h) for t, h, _ in kirmizi).most_common(3)
        # Adalet: son 4 hafta sonu
        adalet = []
        for c in db.sorgu("SELECT * FROM calisan WHERE sube_id=? AND aktif=1", (sube_id,)):
            say = 0
            for k in range(1, 5):
                cmt = pzt - timedelta(days=7 * k) + timedelta(days=5)
                paz = cmt + timedelta(days=1)
                if db.sorgu("SELECT id FROM vardiya WHERE calisan_id=? AND tarih IN (?,?)", (c["id"], cmt.isoformat(), paz.isoformat())):
                    say += 1
            adalet.append({"ad": kayit.ad_kisa(c), "id": c["id"], "hafta_sonu": say})
        adalet.sort(key=lambda x: -x["hafta_sonu"])
        # Fazla mesai ve ücret (geçen tam hafta, fiili saat)
        ucret = float(db.ayar_al("saatlik_ucret", "150"))
        gecen_pzt = pzt - timedelta(days=7)
        mesai = []
        for c in db.sorgu("SELECT * FROM calisan WHERE sube_id=? AND aktif=1", (sube_id,)):
            fiili = kayit.calisma_saati(c["id"], gecen_pzt.isoformat(), (gecen_pzt + timedelta(days=6)).isoformat())
            planli = kayit.planli_saat(c["id"], pzt.isoformat(), (pzt + timedelta(days=6)).isoformat())
            fazla = max(0, fiili - kurallar.HAFTALIK_SINIR_SAAT)
            mesai.append({"ad": kayit.ad_kisa(c), "fiili": round(fiili, 1), "planli": round(planli, 1), "fazla": round(fazla, 1),
                          "fazla_ucret": round(fazla * ucret * (1 + kurallar.FAZLA_MESAI_ZAM))})
        mesai.sort(key=lambda x: -x["planli"])

        def degisim(a, b):
            if not b:
                return ""
            p = round(100 * (a - b) / b)
            return f"%{abs(p)} {'arttı' if p > 0 else 'azaldı'}" if p else "değişmedi"
        paragraflar = [
            f"Bu hafta {bu['mola']} mola kaydedildi, ortalama mola {bu['ort_dk']} dakika. "
            f"Süre aşımı {bu['asim']} kez oldu (%{bu['asim_oran']}); geçen haftaya göre {degisim(bu['asim'], once['asim']) or 'karşılaştırma yok'}.",
            f"{bu['oto']} izin yöneticiye sormadan otomatik onaylandı, {bu['bekleyen'] + bu['onay']} izin yöneticiye düştü, {bu['red']} talep yoğun saat nedeniyle reddedildi.",
        ]
        if en_yogun:
            ad = ", ".join(f"{kurallar.GUN_ADLARI[g]} {h:02d}:00" for (g, h), _ in en_yogun)
            paragraflar.append(f"En yoğun saatler: {ad}. Bu saatlerde personel takviyesi öneriliyor.")
        if bu["supheli"]:
            paragraflar.append(f"{bu['supheli']} şüpheli QR / konum kaydı incelemeye alındı.")
        yuksek = [a for a in adalet if a["hafta_sonu"] >= 4]
        if yuksek:
            paragraflar.append("Adalet: " + ", ".join(a["ad"] for a in yuksek[:3]) + " son 4 hafta sonunun hepsinde çalıştı; dönüşüm öneriliyor.")
        asanlar = [m for m in mesai if m["planli"] > kurallar.HAFTALIK_SINIR_SAAT]
        if asanlar:
            paragraflar.append("Bu haftaki planda 45 saati aşan: " + ", ".join(f"{m['ad']} ({m['planli']:.0f} sa)" for m in asanlar) + ".")
        return {"bu": bu, "once": once, "paragraflar": paragraflar, "adalet": adalet, "mesai": mesai,
                "kirmizi_saat": len(kirmizi), "pzt": pzt.isoformat(), "ucret": ucret}


# =====================================================================
# LLM ile metin yazımı (karar her zaman kural motorunda kalır)
# =====================================================================
def sayilar(metin):
    return [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", metin)]


def llm_izin_aciklamasi(sonuc, tarih, bas, bit):
    """Kural motorunun verdiği kararı çalışana sade dille anlatır. Karar DEĞİŞMEZ.
    Model kararla çelişen bir ifade yazarsa ya da girdide olmayan bir sayı uydurursa
    metin atılır ve kural motorunun kendi cümlesi kullanılır. Dönüş: metin ya da None."""
    from . import llm
    if not llm.kullanilabilir():
        return None
    karar = {"onay": "ONAYLANDI", "red": "REDDEDİLDİ", "yonetici": "YÖNETİCİ ONAYINA GÖNDERİLDİ"}[sonuc["karar"]]
    girdi = (f"Talep: {tarih} {bas or ''}-{bit or ''}\nKarar (değiştirilemez): {karar}\nGerekçeler:\n- " + "\n- ".join(sonuc["gerekce"]) +
             (f"\nAlternatif saat: {sonuc['alternatif']['etiket']}" if sonuc.get("alternatif") else ""))
    sistem = ("Bir marketin izin sistemi için çalışana gidecek kısa bir açıklama yaz. Kararı değiştirme, yorum katma, "
              "yalnızca verilen gerekçeleri kullan. En çok 2 cümle, Türkçe, 'sen' diye hitap et. Yalnızca açıklamayı yaz.")
    try:
        metin = llm.sohbet(sistem, girdi, zaman_asimi=25).strip().strip('"')
    except llm.LLMHata:
        return None
    k = kucuk(metin)
    celiski = {"onay": ["reddedil", "onaylanmadı", "alamazsın"], "red": ["onaylandı", "alabilirsin"],
               "yonetici": ["onaylandı", "reddedildi"]}[sonuc["karar"]]
    if not metin or any(x in k for x in celiski):
        return None
    if not set(sayilar(metin)) <= set(sayilar(girdi)):
        return None
    return metin


def llm_rapor_ozeti(rapor):
    """Haftalık raporun sayılarından kısa bir yönetici özeti yazdırır.
    Özette geçen her sayı, rapordaki sayılarda bulunmak zorundadır (sayı tutarlılık denetimi).
    Dönüş: {"metin", "tutarli", "uydurulan"} ya da LLM yoksa None."""
    from . import llm
    if not llm.kullanilabilir():
        return None
    girdi = "\n".join(rapor["paragraflar"])
    sistem = ("Bir market şube yöneticisi için haftalık raporu 3-4 cümlede özetle. Yalnızca verilen sayıları kullan, "
              "yeni sayı ya da yüzde hesaplama, tahmin yürütme. Türkçe yaz.")
    try:
        metin = llm.sohbet(sistem, girdi, zaman_asimi=60).strip()
    except llm.LLMHata as e:
        return {"metin": None, "hata": str(e), "tutarli": False, "uydurulan": []}
    izinli = set(sayilar(girdi))
    uydurulan = sorted({x for x in sayilar(metin) if x not in izinli})
    return {"metin": metin, "tutarli": not uydurulan, "uydurulan": [f"{x:g}" for x in uydurulan], "model": llm.ayarlar()["model"]}


# =====================================================================
# Değerlendirme
# =====================================================================
def degerlendirme():
    """Değerlendirme sayfasının verileri. Döngüsel (sistemin kendi ürettiği etiketlerle
    kendini ölçen) metrikler kaldırıldı:
      - Hile tespiti   → tests/test_saldiri.py gerçek HTTP uç noktalarına saldırı senaryoları dener
      - Politika       → degerlendir.py ayarlamada kullanılmamış test setinde ölçer
      - İzin kararları → kör test: gerçek yöneticinin, ajan önerisini görmeden verdiği kararlar
    """
    kok = os.path.join(VERI_KLASORU, "test")

    def oku(ad):
        yol = os.path.join(kok, ad)
        if os.path.exists(yol):
            try:
                return json.load(open(yol, encoding="utf-8"))
            except ValueError:
                return None
        return None
    return {"politika": oku("sonuclar.json"), "saldiri": oku("saldiri_sonuc.json"), "kor": kor_test_ozet()}


def izin_senaryolari():
    return json.load(open(os.path.join(VERI_KLASORU, "izin_senaryolari.json"), encoding="utf-8"))["senaryolar"]


def senaryo_karari(sn):
    """Kör test senaryosu için kural motorunun kararı (veritabanından bağımsız saf fonksiyon)."""
    if sn["tur"] == "hastalik":
        return "onay"
    if sn["tur"] == "gunluk":
        if sn["yillik_kalan"] <= 0:
            return "red"
        return "red" if sn["en_kotu_seviye"] == "kirmizi" else "onay"
    if not sn.get("vardiya_icinde", True):
        return "red"
    if sn["en_kotu_seviye"] == "kirmizi":
        return "red"
    return "onay" if sn["banka_saat"] >= sn["sure_saat"] else "red"


def kor_test_ozet():
    try:
        sns = {x["id"]: x for x in izin_senaryolari()}
    except (OSError, ValueError):
        return None
    kararlar = db.sorgu("SELECT * FROM kor_karar")
    kisiler = sorted({k["degerlendiren"] for k in kararlar})
    uyum = [(k, senaryo_karari(sns[k["senaryo_id"]])) for k in kararlar if k["senaryo_id"] in sns]
    esit = sum(1 for k, a in uyum if k["karar"] == a)
    # Kararsız kalınan / ajanla ayrışan senaryolar
    ayrisan = []
    for sid, sn in sns.items():
        ks = [k["karar"] for k in kararlar if k["senaryo_id"] == sid]
        a = senaryo_karari(sn)
        if ks and any(x != a for x in ks):
            ayrisan.append({"id": sid, "ozet": sn["ozet"], "ajan": a, "yonetici": ", ".join(ks)})
    return {"senaryo": len(sns), "karar": len(uyum), "kisi": len(kisiler), "esit": esit,
            "oran": round(100 * esit / len(uyum), 1) if uyum else None, "ayrisan": ayrisan}
