"""QR okutma doğrulaması (giriş, çıkış, mola başlangıç/bitiş).

Kontroller (hepsi sunucuda yapılır, istemcinin söylediğine güvenilmez):
  1) QR kodu: şubenin gizli anahtarıyla imzalı olmalı ve şimdiki / bir önceki 20 sn'lik
     pencereye ait olmalı. Çevrimdışı kayıtta QR'daki pencere numarası imzayla birlikte
     doğrulanır; okutma zamanı istemcinin söylediği değil, o pencerenin zamanıdır.
  2) Aynı kod aynı çalışan tarafından ikinci kez kullanılamaz.
  3) Çevrimdışı kayıt 2 dakikadan geç gelirse incelemeye düşer.
  4) Konum: şube yarıçapı dışındaysa inceleme; konum hiç gelmediyse ve ayarlarda
     "konum zorunlu" açıksa yine inceleme.
  5) Cihaz: girişte telefona verilen HttpOnly çerez anahtarı eşleşmezse inceleme.
"""
from core import db, guvenlik, kayit, qr, saat as saatmod

from .ortak import elle_kullaniyor, ondalik, sayi

TURLER = (None, "giris", "cikis", "mola_basla", "mola_bitir")


def okut(cid, veri, cihaz_cerez):
    veri = veri if isinstance(veri, dict) else {}
    c = kayit.calisan(cid)
    s = kayit.sube(c["sube_id"])
    kaynak = "cevrimdisi" if veri.get("kaynak") == "cevrimdisi" else "qr"
    tur = veri.get("tur") if veri.get("tur") in TURLER else None
    kod = (veri.get("kod") or "")
    # Elle girişte karışan karakterler: kodda 0/1/8 yoktur, O/I/B kastedilmiştir
    kod = kod.strip().upper().replace(" ", "").replace("0", "O").replace("1", "I").replace("8", "B") if isinstance(kod, str) else ""
    sube_id = sayi(veri.get("sube"))
    pencere = sayi(veri.get("pencere"))

    ek = []
    zaman = None
    qr_sorun = None
    if sube_id != s["id"]:
        qr_ok, qr_sorun = False, "QR kodu senin şubene ait değil"
    elif not qr.kod_gecerli_bicim(kod):
        qr_ok, qr_sorun = False, "QR kodu geçersiz"
    elif kaynak == "cevrimdisi":
        qr_ok, _, gecikme = qr.dogrula_cevrimdisi(s["id"], kod, pencere)
        if qr_ok:
            zaman = saatmod.gecmis_an(gecikme)
            if gecikme > qr.GECIKME_SINIR_SN:
                ek.append(f"çevrimdışı kayıt {round(gecikme / 60)} dakika sonra gönderildi")
        else:
            qr_sorun = "çevrimdışı kaydın QR imzası doğrulanamadı"
    else:
        qr_ok = qr.dogrula(s["id"], kod, pencere)
    if qr_ok and db.sorgu("SELECT id FROM hareket WHERE calisan_id=? AND qr_kod=?", (cid, kod), tek=True):
        qr_ok, qr_sorun = False, "bu QR kodu zaten kullanıldı"

    lat, lon = ondalik(veri.get("lat")), ondalik(veri.get("lon"))
    if lat is not None and lon is not None:
        konum_ok = qr.mesafe_m(lat, lon, s["enlem"], s["boylam"]) <= s["geofence_m"]
    else:
        konum_ok = True
        if db.ayar_al("konum_zorunlu", "1") == "1":
            ek.append("konum bilgisi alınamadı")

    cihaz_ok = guvenlik.cihaz_dogru(c, cihaz_cerez)
    elle_kullaniyor(cid)
    r = kayit.hareket_kaydet(cid, tur, zaman, qr_ok=qr_ok, konum_ok=konum_ok, cihaz_ok=cihaz_ok, kaynak=kaynak,
                             ek_sorunlar=ek, qr_kod=kod if qr_ok else None, qr_sorun=qr_sorun)
    kayit.denetim(kayit.ad_kisa(c), "qr_okut", f"{r['tur']} → {r['durum']}" + (f" ({kaynak})" if kaynak != "qr" else ""))
    return r
