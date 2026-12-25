"""Yoğunluk motoru — projenin kalbi.

Her şube için saat saat bir yoğunluk skoru hesaplar:
    oran = beklenen müşteri / (o saatte çalışan personel x kişi başı kapasite)
Sonuç üç renge çevrilir:
    yeşil  -> rahat, izin ve mola otomatik onaylanır
    sarı   -> normal, karar yöneticiye düşer
    kırmızı-> yoğun, izin kapalı
"""
import math
from datetime import date, datetime, timedelta

from . import db, saat as saatmod

ACILIS, KAPANIS = 8, 22
SAATLER = list(range(ACILIS, KAPANIS))
# Saat başına ortalama müşteri (08:00 ... 21:00)
SAAT_PROFILI = [18, 25, 40, 45, 55, 38, 42, 55, 70, 92, 100, 88, 60, 30]
# Haftanın günü çarpanı (Pzt ... Paz)
GUN_CARPANI = [1.0, 0.95, 0.95, 1.0, 1.15, 1.35, 1.2]
KISI_BASI_KAPASITE = 19       # bir çalışanın saatte rahat karşılayabileceği müşteri
ESIK_YESIL, ESIK_SARI = 0.62, 0.88

SEVIYE_AD = {"yesil": "Rahat", "sari": "Normal", "kirmizi": "Yoğun"}


def _tarih(t):
    if isinstance(t, str):
        return datetime.strptime(t[:10], "%Y-%m-%d").date()
    return t


def ozel_gun_mu(t):
    """Maaş günleri (ayın 1'i ve 15'i) ve ay sonu yoğun kabul edilir."""
    t = _tarih(t)
    ay_sonu = (t + timedelta(days=1)).day == 1
    return t.day in (1, 15) or ay_sonu


def ozel_gun_notu(t):
    t = _tarih(t)
    if t.day in (1, 15):
        return "maaş günü"
    if (t + timedelta(days=1)).day == 1:
        return "ay sonu"
    return ""


def beklenen_musteri(sube, t, saat):
    t = _tarih(t)
    if saat < ACILIS or saat >= KAPANIS:
        return 0
    m = SAAT_PROFILI[saat - ACILIS] * GUN_CARPANI[t.weekday()] * sube.get("musteri_carpani", 1.0)
    if ozel_gun_mu(t):
        m *= 1.25
    return round(m)


def _izinli_mi(izinler, cid, saat):
    for i in izinler:
        if i["calisan_id"] != cid:
            continue
        if i["tur"] in ("gunluk", "hastalik") or not i["baslangic"]:
            return True
        b, e = int(i["baslangic"][:2]), int(i["bitis"][:2])
        if b <= saat < e:
            return True
    return False


def gun_verisi(sube_id, t):
    """Bir günün vardiya ve onaylı izinlerini tek seferde çeker."""
    t = _tarih(t).isoformat()
    vardiya = db.sorgu(
        "SELECT v.*, c.rol, c.ad, c.soyad FROM vardiya v JOIN calisan c ON c.id=v.calisan_id "
        "WHERE c.sube_id=? AND v.tarih=? AND v.yayinlandi=1 AND c.aktif=1", (sube_id, t))
    izinler = db.sorgu(
        "SELECT i.* FROM izin i JOIN calisan c ON c.id=i.calisan_id WHERE c.sube_id=? AND i.tarih=? "
        "AND i.durum IN ('otomatik_onay','onaylandi')", (sube_id, t))
    return vardiya, izinler


def saatte_calisanlar(vardiya, izinler, saat, haric=()):
    sonuc = []
    for v in vardiya:
        if v["calisan_id"] in haric:
            continue
        b, e = int(v["baslangic"][:2]), int(v["bitis"][:2])
        if b <= saat < e and not _izinli_mi(izinler, v["calisan_id"], saat):
            sonuc.append(v)
    return sonuc


def seviye_hesapla(musteri, personel, kasa, sube):
    if personel <= 0:
        return 9.9, "kirmizi"
    oran = musteri / (personel * KISI_BASI_KAPASITE)
    if oran < ESIK_YESIL:
        sev = "yesil"
    elif oran < ESIK_SARI:
        sev = "sari"
    else:
        sev = "kirmizi"
    # Minimum personel kuralları rengi yükseltir
    if personel < sube["min_personel"] or kasa < sube["kasa_min"]:
        sev = "kirmizi"
    elif (personel == sube["min_personel"] or kasa == sube["kasa_min"]) and sev == "yesil":
        sev = "sari"
    return round(oran, 2), sev


def saat_skoru(sube, t, saat, haric=(), veri=None):
    vardiya, izinler = veri or gun_verisi(sube["id"], t)
    calisan = saatte_calisanlar(vardiya, izinler, saat, haric)
    kasa = sum(1 for v in calisan if v["rol"] == "Kasa")
    musteri = beklenen_musteri(sube, t, saat)
    oran, sev = seviye_hesapla(musteri, len(calisan), kasa, sube)
    return {"saat": saat, "musteri": musteri, "personel": len(calisan), "kasa": kasa,
            "oran": oran, "seviye": sev, "seviye_ad": SEVIYE_AD[sev]}


def gun_profili(sube, t, haric=()):
    veri = gun_verisi(sube["id"], t)
    return [saat_skoru(sube, t, s, haric, veri) for s in SAATLER]


def hafta_isi(sube, pazartesi):
    pazartesi = _tarih(pazartesi)
    gunler = []
    for i in range(7):
        g = pazartesi + timedelta(days=i)
        gunler.append({"tarih": g.isoformat(), "not": ozel_gun_notu(g), "saatler": gun_profili(sube, g)})
    return gunler


def en_kotu(seviyeler):
    sira = {"yesil": 0, "sari": 1, "kirmizi": 2}
    return max(seviyeler, key=lambda s: sira[s]) if seviyeler else "yesil"


def aralik_seviyesi(sube, t, bas, bit, haric=()):
    """Bir saat aralığında (izin süresince) en kötü seviye."""
    b, e = int(bas[:2]), int(bit[:2]) + (1 if bit[3:5] != "00" else 0)
    veri = gun_verisi(sube["id"], t)
    skorlar = [saat_skoru(sube, t, s, haric, veri) for s in range(max(b, ACILIS), min(max(e, b + 1), KAPANIS))]
    return en_kotu([s["seviye"] for s in skorlar]), skorlar


def ne_olursa(sube, t, bas, bit, kisi_sayisi, rol=None):
    """'Şu saatlerde X kişi izinli olursa ne olur?' simülasyonu."""
    vardiya, izinler = gun_verisi(sube["id"], t)
    b, e = int(bas[:2]), int(bit[:2])
    aday = [v for v in saatte_calisanlar(vardiya, izinler, b) if (not rol or v["rol"] == rol)]
    # Önce kasa dışı rolleri çıkar (gerçekçi: kasayı en son boşaltırız) — ama rol seçildiyse o rol
    aday.sort(key=lambda v: (v["rol"] == "Kasa", v["calisan_id"]))
    haric = tuple(v["calisan_id"] for v in aday[:kisi_sayisi])
    once = [saat_skoru(sube, t, s, (), (vardiya, izinler)) for s in range(b, e)]
    sonra = [saat_skoru(sube, t, s, haric, (vardiya, izinler)) for s in range(b, e)]
    cikan = [f'{v["ad"]} {v["soyad"][0]}.' for v in aday[:kisi_sayisi]]
    return {"once": once, "sonra": sonra, "cikan": cikan,
            "sonuc": en_kotu([s["seviye"] for s in sonra])}


def ihtiyac_tahmini(sube, pazartesi):
    """Gelecek hafta için saat saat eksik personel tahmini."""
    eksikler = []
    for gun in hafta_isi(sube, pazartesi):
        for s in gun["saatler"]:
            gereken = max(sube["min_personel"], math.ceil(s["musteri"] / (KISI_BASI_KAPASITE * ESIK_SARI)))
            if s["personel"] < gereken:
                eksikler.append({"tarih": gun["tarih"], "saat": s["saat"], "eksik": gereken - s["personel"]})
    # ardışık saatleri birleştir
    birlesik = []
    for e in eksikler:
        if birlesik and birlesik[-1]["tarih"] == e["tarih"] and birlesik[-1]["bitis"] == e["saat"]:
            birlesik[-1]["bitis"] = e["saat"] + 1
            birlesik[-1]["eksik"] = max(birlesik[-1]["eksik"], e["eksik"])
        else:
            birlesik.append({"tarih": e["tarih"], "baslangic": e["saat"], "bitis": e["saat"] + 1, "eksik": e["eksik"]})
    return birlesik


def anlik(sube):
    """Şu anki saatin skoru (canlı ekran için)."""
    simdi = saatmod.simdi_dt()
    return saat_skoru(sube, simdi.date(), min(max(simdi.hour, ACILIS), KAPANIS - 1))


def varsayimlar():
    """Yoğunluk motorunun dayandığı varsayımlar (Ayarlar ve Takvim sayfasında tablo olarak gösterilir).

    Bu değerler gerçek bir şubenin kasa / ciro verisinden ölçülmemiştir; örnek bir mahalle
    marketi için makul tahminlerdir. Gerçek kullanımda şubenin saatlik fiş sayısıyla
    kalibre edilmelidir (Final raporu > Sınırlılıklar).
    """
    return [
        {"ad": "Saatlik müşteri profili", "deger": f"{SAAT_PROFILI[0]}–{max(SAAT_PROFILI)} müşteri/saat (en yoğun 18:00–19:00)",
         "kaynak": "Tahmin: tipik mahalle marketi akşam yoğunluğu", "nasil": "Kasa sisteminden saatlik fiş sayısı alınarak"},
        {"ad": "Gün çarpanı", "deger": "Pzt 1,0 · Cum 1,15 · Cmt 1,35 · Paz 1,2", "kaynak": "Tahmin: hafta sonu daha yoğun",
         "nasil": "Son 8 haftanın gün bazlı fiş ortalamasıyla"},
        {"ad": "Maaş günü / ay sonu", "deger": "×1,25 (ayın 1'i, 15'i, son günü)", "kaynak": "Tahmin",
         "nasil": "Maaş günlerindeki fiş sayısının normal günlere oranıyla"},
        {"ad": "Kişi başı kapasite", "deger": f"{KISI_BASI_KAPASITE} müşteri/saat/çalışan", "kaynak": "Tahmin: kasa + reyon ortalaması",
         "nasil": "Yöneticinin 'rahat' dediği saatlerdeki müşteri/personel oranıyla"},
        {"ad": "Renk eşikleri", "deger": f"oran < {ESIK_YESIL} rahat · < {ESIK_SARI} normal · üstü yoğun", "kaynak": "Tahmin",
         "nasil": "Kör testteki yönetici kararlarıyla en iyi uyan eşik seçilerek"},
        {"ad": "Şube çarpanı", "deger": "Merkez 1,0 · diğer şube ayara göre", "kaynak": "Örnek veri",
         "nasil": "Şubelerin ortalama fiş sayıları oranıyla"},
    ]
