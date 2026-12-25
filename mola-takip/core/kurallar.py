"""İş Kanunu kural motoru.

Kaynak maddeler (4857 sayılı İş Kanunu ve Çalışma Süreleri Yönetmeliği):
- Ara dinlenme (Md. 68): 4 saat veya daha kısa çalışmada 15 dk,
  4 - 7,5 saat arası çalışmada 30 dk, 7,5 saatten fazla çalışmada 1 saat.
- Haftalık çalışma süresi (Md. 63): en çok 45 saat.
- Fazla çalışma ücreti (Md. 41): normal saat ücretinin %50 fazlası.
- Yıllık ücretli izin (Md. 53): kıdem 1-5 yıl: 14 gün, 5-15 yıl: 20 gün,
  15 yıl ve üzeri: 26 gün.
- Vardiyalar arası dinlenme: en az 11 saat (Çalışma Süreleri Yönetmeliği; günlük çalışma
  en çok 11 saat olabildiğinden ardışık iki vardiya arasında bu süre korunur).
- Yorgunluk uyarısı (4,5 saat molasız çalışma): KANUN MADDESİ DEĞİL, işletme kuralıdır.
  Md. 68 molanın "işin başlangıç ve bitiş saatleri göz önüne alınarak, örf ve âdete göre"
  verileceğini söyler; 4,5 saat eşiği bu projede seçilmiş bir işletme kuralıdır.
- Kasada en az kişi, minimum personel: işletme kuralı (Ayarlar'dan değiştirilir).
Not: Değerler proje amaçlıdır; gerçek kullanımda güncel mevzuattan kontrol edilmelidir.
"""
from datetime import datetime, date, timedelta

HAFTALIK_SINIR_SAAT = 45       # Md. 63
VARDIYA_ARASI_MIN_SAAT = 11    # Çalışma Süreleri Yönetmeliği
FAZLA_MESAI_ZAM = 0.5          # Md. 41
SON_DAKIKA_UYARI = 3           # mola bitimine 3 dk kala "turuncu"
YORGUNLUK_SAAT = 4.5           # işletme kuralı (kanun maddesi değil): molasız bu kadar çalışana uyarı


def saat_farki(bas, bit):
    """'HH:MM' iki saat arası süre (saat)."""
    b = datetime.strptime(bas, "%H:%M")
    e = datetime.strptime(bit, "%H:%M")
    if e <= b:
        e += timedelta(days=1)
    return (e - b).seconds / 3600


def mola_hakki_dk(calisma_saati):
    """Md. 68'e göre günlük toplam ara dinlenme süresi (dk)."""
    if calisma_saati <= 0:
        return 0
    if calisma_saati <= 4:
        return 15
    if calisma_saati <= 7.5:
        return 30
    return 60


def tek_mola_dk(calisma_saati):
    """Mola hakkı bölünerek kullanılır: 60 dk -> 2 x 30, 30 -> 2 x 15, 15 -> 1 x 15."""
    toplam = mola_hakki_dk(calisma_saati)
    return 30 if toplam == 60 else 15


def kidem_yil(ise_giris, bugun=None):
    bugun = bugun or date.today()
    g = datetime.strptime(ise_giris, "%Y-%m-%d").date()
    return (bugun - g).days / 365.25


def yillik_izin_gun(ise_giris, bugun=None):
    k = kidem_yil(ise_giris, bugun)
    if k < 1:
        return 0
    if k < 5:
        return 14
    if k < 15:
        return 20
    return 26


def mola_durumu(gecen_sn, hak_dk):
    """Molada geçen süreye göre renk: yesil / turuncu / kirmizi."""
    hak = hak_dk * 60
    if gecen_sn > hak:
        return "kirmizi"
    if gecen_sn >= hak - SON_DAKIKA_UYARI * 60:
        return "turuncu"
    return "yesil"


def vardiya_kontrolleri(vardiyalar, calisanlar, sube):
    """Bir haftalık vardiya planını kurallara göre kontrol eder.

    vardiyalar: [{calisan_id, tarih, baslangic, bitis}]
    Dönüş: [{seviye: tamam/uyari/eksik, mesaj}]
    """
    sonuc = []
    ad = {c["id"]: f'{c["ad"]} {c["soyad"][0]}.' for c in calisanlar}
    rol = {c["id"]: c["rol"] for c in calisanlar}
    # 1) haftalık saat
    toplam = {}
    for v in vardiyalar:
        toplam[v["calisan_id"]] = toplam.get(v["calisan_id"], 0) + saat_farki(v["baslangic"], v["bitis"])
    for cid, saat in toplam.items():
        if saat > HAFTALIK_SINIR_SAAT:
            sonuc.append({"seviye": "uyari", "mesaj": f"{ad.get(cid, cid)} haftada {saat:.0f} saat, yasal sınır {HAFTALIK_SINIR_SAAT} saat"})
    # 2) vardiyalar arası dinlenme
    ihlal = False
    by_c = {}
    for v in vardiyalar:
        by_c.setdefault(v["calisan_id"], []).append(v)
    for cid, liste in by_c.items():
        liste.sort(key=lambda x: x["tarih"])
        for a, b in zip(liste, liste[1:]):
            a_bit = datetime.strptime(a["tarih"] + " " + a["bitis"], "%Y-%m-%d %H:%M")
            b_bas = datetime.strptime(b["tarih"] + " " + b["baslangic"], "%Y-%m-%d %H:%M")
            ara = (b_bas - a_bit).total_seconds() / 3600
            if 0 < ara < VARDIYA_ARASI_MIN_SAAT:
                ihlal = True
                sonuc.append({"seviye": "uyari", "mesaj": f"{ad.get(cid, cid)}: {a['tarih'][5:]} → {b['tarih'][5:]} arası dinlenme {ara:.0f} saat (en az {VARDIYA_ARASI_MIN_SAAT})"})
    if not ihlal:
        sonuc.insert(0, {"seviye": "tamam", "mesaj": "Vardiyalar arası dinlenme süreleri yeterli"})
    # 3) gün gün kapsama (minimum personel ve akşam kasa)
    gunler = sorted({v["tarih"] for v in vardiyalar})
    if vardiyalar:
        ilk = datetime.strptime(min(gunler), "%Y-%m-%d").date()
        ilk = ilk - timedelta(days=ilk.weekday())
        tum_gunler = [(ilk + timedelta(days=i)).isoformat() for i in range(7)]
    else:
        tum_gunler = []
    for g in tum_gunler:
        gv = [v for v in vardiyalar if v["tarih"] == g]
        if not gv:
            sonuc.append({"seviye": "eksik", "mesaj": f"{_gun_adi(g)} günü hiç vardiya yok"})
            continue
        for saat in range(8, 22):
            var = [v for v in gv if _saatte(v, saat)]
            kasa = [v for v in var if rol.get(v["calisan_id"]) == "Kasa"]
            if len(var) < sube["min_personel"]:
                sonuc.append({"seviye": "uyari", "mesaj": f"{_gun_adi(g)} {saat:02d}:00 civarı {len(var)} kişi var, en az {sube['min_personel']} gerekli"})
                break
            if len(kasa) < sube["kasa_min"]:
                sonuc.append({"seviye": "uyari", "mesaj": f"{_gun_adi(g)} {saat:02d}:00 civarı kasada {len(kasa)} kişi, en az {sube['kasa_min']} gerekli"})
                break
    return sonuc


GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
GUN_KISA = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]


def _gun_adi(tarih):
    return GUN_ADLARI[datetime.strptime(tarih, "%Y-%m-%d").weekday()]


def _saatte(v, saat):
    b = int(v["baslangic"][:2])
    e = int(v["bitis"][:2])
    return b <= saat < e
