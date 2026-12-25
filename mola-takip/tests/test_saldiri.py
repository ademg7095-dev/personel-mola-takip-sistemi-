"""Saldırı (hile) senaryoları — sistemin gerçek HTTP uç noktalarına istek gönderir.

Çalıştırma (proje klasöründe):
    python -m unittest tests.test_saldiri -v

Testler geçici bir veritabanında çalışır (MOLA_DB), gerçek verine dokunmaz.
Sonuçlar data/test/saldiri_sonuc.json dosyasına yazılır ve Değerlendirme sayfasında görünür.
Bir senaryonun "geçmesi" = hile denemesi reddedildi ya da incelemeye düştü; normal kullanım ise
normal kaydedildi (yanlış alarm yok).
"""
import json
import os
import re
import tempfile
import time
import unittest

if not os.environ.get("MOLA_DB") or "mola_test" not in os.environ["MOLA_DB"]:
    os.environ["MOLA_DB"] = os.path.join(tempfile.mkdtemp(prefix="mola_test_"), "test.db")
os.environ["MOLA_TARAYICI"] = "0"

from werkzeug.security import generate_password_hash  # noqa: E402

from core import db, guvenlik, kayit, qr, simulasyon  # noqa: E402
from web import uygulama  # noqa: E402

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SONUC = []
YENI_PIN = "4826"


def kaydet_sonuc(ad, beklenen, gercek, ok):
    SONUC.append({"ad": ad, "beklenen": beklenen, "gercek": gercek, "ok": bool(ok)})


class Ortam:
    app = None
    calisanlar = []
    sira = 0

    @classmethod
    def kur(cls):
        if cls.app:
            return
        simulasyon.kur(gecmis_hafta=0)
        db.ayar_yaz("yonetici_kullanici", "test_yonetici")
        db.ayar_yaz("yonetici_sifre", generate_password_hash("Test1234"))
        cls.app = uygulama()
        cls.app.testing = True
        cls.calisanlar = db.sorgu("SELECT * FROM calisan WHERE aktif=1 ORDER BY sube_id, id")

    @classmethod
    def sonraki(cls, sube=None):
        """Her senaryoya temiz bir çalışan (aynı kodun 2. kullanım kontrolü diğer testleri etkilemesin)."""
        while cls.sira < len(cls.calisanlar):
            c = cls.calisanlar[cls.sira]
            cls.sira += 1
            if sube is None or c["sube_id"] == sube:
                return kayit.calisan(c["id"])
        # demo çalışanları bitti: test için yeni çalışan aç
        sid = sube or 1
        cid = db.calistir("INSERT INTO calisan(sube_id,ad,soyad,rol,ise_giris,ilk_kod) VALUES(?,?,?,?,?,?)",
                          (sid, "Test", f"Kisi{cls.sira}", "Reyon", "2023-01-01", guvenlik.yeni_ilk_kod()))
        db.calistir("UPDATE calisan SET no=? WHERE id=?", (str(1000 + cid), cid))
        cls.sira += 1
        return kayit.calisan(cid)


def calisan_istemci(c, app):
    """Çalışanı ilk giriş koduyla sokar, PIN belirletir; istemcide cihaz çerezi oluşur."""
    ist = app.test_client()
    c = kayit.calisan(c["id"])
    if c["pin_hash"]:
        r = ist.post("/giris", data={"tur": "calisan", "no": c["no"], "pin": YENI_PIN})
    else:
        r = ist.post("/giris", data={"tur": "calisan", "no": c["no"], "pin": c["ilk_kod"]})
        assert "/pin-belirle" in r.headers.get("Location", ""), r.headers
        r = ist.post("/pin-belirle", data={"pin": YENI_PIN, "pin2": YENI_PIN})
    assert r.status_code == 302 and "/c/" in r.headers["Location"], (r.status_code, r.headers.get("Location"))
    return ist


def yonetici_istemci(app):
    ist = app.test_client()
    r = ist.post("/giris", data={"tur": "yonetici", "kullanici": "test_yonetici", "sifre": "Test1234"})
    assert r.status_code == 302
    return ist


def konum(s, uzak=False):
    return {"lat": s["enlem"] + (0.05 if uzak else 0.0001), "lon": s["boylam"]}


def okut(ist, veri):
    r = ist.post("/api/okut", json=veri)
    try:
        return r.status_code, r.get_json() or {}
    except Exception:
        return r.status_code, {}


class Saldiri(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Ortam.kur()
        cls.app = Ortam.app

    # ------------------------------------------------------------ QR kodu
    def test_01_gecerli_okutma_normal(self):
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        p = qr.pencere_simdi()
        kod, j = okut(ist, dict(sube=1, pencere=p, kod=qr.anahtar(1, p), tur="giris", **konum(s)))
        ok = kod == 200 and j.get("durum") == "normal"
        kaydet_sonuc("Kontrol: kioskta geçerli QR, şubede, kendi telefonu", "normal kayıt", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_02_suresi_dolmus_qr(self):
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        p = qr.pencere_simdi() - 6  # 2 dakika önceki ekran görüntüsü
        kod, j = okut(ist, dict(sube=1, pencere=p, kod=qr.anahtar(1, p), tur="giris", **konum(s)))
        ok = j.get("durum") == "reddedildi"
        kaydet_sonuc("Ekran görüntüsü: 2 dk önceki QR'ı okutmak", "red", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_03_uydurma_kod(self):
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        kod, j = okut(ist, dict(sube=1, kod="AAAAAAAA", tur="giris", **konum(s)))
        ok = j.get("durum") == "reddedildi"
        kaydet_sonuc("Uydurma 8 haneli kod", "red", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_04_kod_1_cevrimdisi(self):
        """Önceki sürümde çevrimdışı kayıtta '1' gibi her kod kabul ediliyordu."""
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        kod, j = okut(ist, dict(sube=1, kod="1", kaynak="cevrimdisi", tur="giris", **konum(s)))
        ok = kod == 200 and j.get("durum") == "reddedildi"
        kaydet_sonuc("Çevrimdışı gibi gönderip kod='1'", "red", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_05_cevrimdisi_uydurma_imza(self):
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        kod, j = okut(ist, dict(sube=1, pencere=qr.pencere_simdi(), kod="ABCDEFGH", kaynak="cevrimdisi", tur="giris", **konum(s)))
        ok = j.get("durum") == "reddedildi"
        kaydet_sonuc("Çevrimdışı + doğru biçimde ama imzasız kod", "red", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_06_cevrimdisi_gec_gonderim(self):
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        p = qr.pencere_simdi() - 30  # 10 dakika önce gerçekten kioskta okutulmuş
        kod, j = okut(ist, dict(sube=1, pencere=p, kod=qr.anahtar(1, p), kaynak="cevrimdisi", tur="giris", **konum(s)))
        ok = j.get("durum") == "inceleme"
        kaydet_sonuc("Çevrimdışı kayıt 10 dk sonra gönderiliyor", "inceleme", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_07_cevrimdisi_cok_eski(self):
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        p = qr.pencere_simdi() - int(13 * 3600 / qr.PENCERE_SN)
        kod, j = okut(ist, dict(sube=1, pencere=p, kod=qr.anahtar(1, p), kaynak="cevrimdisi", tur="giris", **konum(s)))
        ok = j.get("durum") == "reddedildi"
        kaydet_sonuc("Çevrimdışı kayıt 13 saat sonra (dünkü kod)", "red", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_08_gecikme_ile_geriye_tarih(self):
        """Önceki sürümde istemci 'gecikme' alanıyla kaydı geçmişe atabiliyordu."""
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        p = qr.pencere_simdi()
        once = time.time()
        okut(ist, dict(sube=1, pencere=p, kod=qr.anahtar(1, p), tur="giris", gecikme=3 * 3600, **konum(s)))
        h = db.sorgu("SELECT * FROM hareket WHERE calisan_id=? ORDER BY id DESC LIMIT 1", (c["id"],), tek=True)
        from core import saat as saatmod
        fark = abs((saatmod.simdi_dt() - saatmod.dt(h["zaman"])).total_seconds())
        ok = fark < 120 + (time.time() - once) * saatmod.hiz() * 2
        kaydet_sonuc("İstemci 'gecikme=3 saat' gönderip girişi geçmişe atmaya çalışıyor", "zaman = sunucu saati", f"fark {fark:.0f} sn", ok)
        self.assertTrue(ok)

    def test_09_baska_subenin_qrsi(self):
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        p = qr.pencere_simdi()
        kod, j = okut(ist, dict(sube=2, pencere=p, kod=qr.anahtar(2, p), tur="giris", **konum(s)))
        ok = j.get("durum") == "reddedildi"
        kaydet_sonuc("Başka şubenin QR'ını okutmak", "red", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_10_ayni_kod_iki_kez(self):
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        p = qr.pencere_simdi(); k = qr.anahtar(1, p)
        okut(ist, dict(sube=1, pencere=p, kod=k, tur="giris", **konum(s)))
        kod, j = okut(ist, dict(sube=1, pencere=p, kod=k, tur="cikis", **konum(s)))
        ok = j.get("durum") == "reddedildi"
        kaydet_sonuc("Aynı QR kodunu ikinci kez kullanmak", "red", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_11_harfli_sube(self):
        c = Ortam.sonraki(1); ist = calisan_istemci(c, self.app)
        kod, j = okut(ist, dict(sube="abc", kod="ABCDEFGH", pencere="x", lat="nan", lon=[1], tur="<script>"))
        ok = kod == 200 and j.get("durum") == "reddedildi"
        kaydet_sonuc("Bozuk veri (şube='abc', lat='nan', tür='<script>')", "red, sunucu hatası yok", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, (kod, j))

    # ------------------------------------------------------------ konum ve cihaz
    def test_12_konum_yok(self):
        c = Ortam.sonraki(1); ist = calisan_istemci(c, self.app)
        p = qr.pencere_simdi()
        kod, j = okut(ist, dict(sube=1, pencere=p, kod=qr.anahtar(1, p), tur="giris"))
        ok = j.get("durum") == "inceleme"
        kaydet_sonuc("Konum izni kapatılarak okutma", "inceleme", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_13_sube_disi_konum(self):
        c = Ortam.sonraki(1); s = kayit.sube(1); ist = calisan_istemci(c, self.app)
        p = qr.pencere_simdi()
        kod, j = okut(ist, dict(sube=1, pencere=p, kod=qr.anahtar(1, p), tur="giris", **konum(s, uzak=True)))
        ok = j.get("durum") == "inceleme"
        kaydet_sonuc("Arkadaşın gönderdiği canlı kodu evden okutmak (5 km uzak)", "inceleme", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_14_baska_telefon(self):
        c = Ortam.sonraki(1); s = kayit.sube(1)
        calisan_istemci(c, self.app)              # kendi telefonu bağlandı
        ikinci = calisan_istemci(c, self.app)     # arkadaşının telefonundan aynı hesapla giriş
        ikinci.delete_cookie(guvenlik.CIHAZ_CEREZ)
        p = qr.pencere_simdi()
        kod, j = okut(ikinci, dict(sube=1, pencere=p, kod=qr.anahtar(1, p), tur="giris", **konum(s)))
        ok = j.get("durum") == "inceleme"
        kaydet_sonuc("Arkadaşı onun hesabıyla kendi telefonundan okutuyor", "inceleme", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    def test_15_uydurma_cihaz_cerezi(self):
        c = Ortam.sonraki(1); s = kayit.sube(1)
        calisan_istemci(c, self.app)
        ikinci = calisan_istemci(c, self.app)
        ikinci.set_cookie(guvenlik.CIHAZ_CEREZ, "uydurma-anahtar")
        p = qr.pencere_simdi()
        kod, j = okut(ikinci, dict(sube=1, pencere=p, kod=qr.anahtar(1, p), tur="giris", **konum(s)))
        ok = j.get("durum") == "inceleme"
        kaydet_sonuc("Cihaz çerezini elle uydurmak", "inceleme", f"{kod} {j.get('durum')}", ok)
        self.assertTrue(ok, j)

    # ------------------------------------------------------------ uç noktalar
    def test_16_demo_kod_kaldirildi(self):
        c = Ortam.sonraki(1); ist = calisan_istemci(c, self.app)
        r = ist.get("/api/demo-kod")
        ok = r.status_code == 404
        kaydet_sonuc("Eski /api/demo-kod ucundan geçerli kodu almak", "404 (uç yok)", str(r.status_code), ok)
        self.assertTrue(ok)

    def test_17_kiosk_api_yetkisiz(self):
        c = Ortam.sonraki(1); ist = calisan_istemci(c, self.app)
        r1 = self.app.test_client().get("/api/kiosk/1")
        r2 = ist.get("/api/kiosk/1")
        ok = r1.status_code == 403 and r2.status_code == 403
        kaydet_sonuc("Kiosk QR'ını evden / çalışan oturumuyla almak (/api/kiosk/1)", "403", f"{r1.status_code}, {r2.status_code}", ok)
        self.assertTrue(ok)

    def test_18_kiosk_yetkili(self):
        y = yonetici_istemci(self.app)
        r = y.post("/kiosk/1/yetkilendir", data={"ad": "Test kiosku"})
        r2 = y.get("/api/kiosk/1")
        j = r2.get_json() or {}
        ok = r.status_code == 302 and r2.status_code == 200 and re.search(r"/q/1/\d+/[A-Z2-7]{8}$", j.get("url", ""))
        kaydet_sonuc("Kontrol: yöneticinin yetkilendirdiği kiosk QR alabiliyor", "200 + imzalı adres", f"{r2.status_code}", bool(ok))
        self.assertTrue(ok)

    def test_19_kiosk_yetkilendirme_calisan(self):
        c = Ortam.sonraki(1); ist = calisan_istemci(c, self.app)
        r = ist.post("/kiosk/1/yetkilendir", data={"ad": "sahte"})
        ok = r.status_code in (302, 401) and guvenlik.KIOSK_CEREZ not in (r.headers.get("Set-Cookie") or "")
        kaydet_sonuc("Çalışanın kendi telefonunu kiosk yapmaya çalışması", "izin yok", str(r.status_code), ok)
        self.assertTrue(ok)

    def test_20_canli_api(self):
        c = Ortam.sonraki(1); ist = calisan_istemci(c, self.app)
        r1 = self.app.test_client().get("/api/canli?sube=1")
        r2 = ist.get("/api/canli?sube=1")
        ok = r1.status_code == 401 and r2.status_code == 401
        kaydet_sonuc("Herkesin canlı durumunu girişsiz / çalışan olarak okumak (/api/canli)", "401", f"{r1.status_code}, {r2.status_code}", ok)
        self.assertTrue(ok)

    def test_21_onizleme_salt_okunur(self):
        y = yonetici_istemci(self.app)
        y.get("/yonetici/calisan-ekrani")
        p = qr.pencere_simdi()
        r = y.post("/api/okut", json=dict(sube=1, pencere=p, kod=qr.anahtar(1, p), tur="giris"))
        r2 = y.post("/c/izin", data={"tarih": "2030-01-01", "baslangic": "10:00", "bitis": "11:00"})
        ok = r.status_code == 403 and r2.status_code == 302
        kaydet_sonuc("Yönetici önizlemesinden çalışan adına kayıt / izin oluşturmak", "403 / engellendi", f"{r.status_code}, {r2.status_code}", ok)
        self.assertTrue(ok)

    def test_21b_calisan_yonetici_sayfasi(self):
        c = Ortam.sonraki(1); ist = calisan_istemci(c, self.app)
        iz = db.sorgu("SELECT id FROM izin WHERE durum='beklemede' LIMIT 1", tek=True)
        r1 = ist.get("/yonetici/")
        r2 = ist.post(f"/yonetici/izin/{iz['id'] if iz else 1}/onay")
        r3 = ist.post("/yonetici/personel/1/pin-sifirla")
        r4 = ist.get("/yonetici/raporlar/puantaj.csv")
        sonra = db.sorgu("SELECT durum FROM izin WHERE id=?", (iz["id"],), tek=True)["durum"] if iz else "beklemede"
        ok = all(r.status_code == 302 and "/giris" in r.headers["Location"] for r in (r1, r2, r3, r4)) and sonra == "beklemede"
        kaydet_sonuc("Çalışanın yönetici sayfalarını açması / kendi iznini onaylaması", "girişe yönlendirilir", f"{r1.status_code}, {r2.status_code}, {r3.status_code}, {r4.status_code}", ok)
        self.assertTrue(ok)

    # ------------------------------------------------------------ hesaplar
    def test_22_eski_ortak_pin(self):
        c = Ortam.sonraki(1)
        r = self.app.test_client().post("/giris", data={"tur": "calisan", "no": c["no"], "pin": "1234"})
        ok = r.status_code == 200 and b"hatal" in r.data
        kaydet_sonuc("Herkesin bildiği eski PIN (1234) ile giriş", "giriş yok", str(r.status_code), ok)
        self.assertTrue(ok)

    def test_23_kaba_kuvvet_kilit(self):
        c = Ortam.sonraki(2)
        ist = self.app.test_client()
        for i in range(guvenlik.MAX_DENEME):
            ist.post("/giris", data={"tur": "calisan", "no": c["no"], "pin": f"{100000 + i}"})
        r = ist.post("/giris", data={"tur": "calisan", "no": c["no"], "pin": kayit.calisan(c["id"])["ilk_kod"]})
        ok = r.status_code == 200 and "kilit".encode() in r.data
        kaydet_sonuc("5 yanlış denemeden sonra doğru kodla giriş", "hesap kilitli", str(r.status_code), ok)
        self.assertTrue(ok)

    def test_24_zayif_pin(self):
        c = Ortam.sonraki(2)
        ist = self.app.test_client()
        ist.post("/giris", data={"tur": "calisan", "no": c["no"], "pin": c["ilk_kod"]})
        r = ist.post("/pin-belirle", data={"pin": "1234", "pin2": "1234"})
        ok = r.status_code == 200 and kayit.calisan(c["id"])["pin_hash"] is None
        kaydet_sonuc("PIN olarak 1234 belirlemek", "kabul edilmez", str(r.status_code), ok)
        self.assertTrue(ok)

    def test_25_ilk_kod_tek_kullanimlik(self):
        c = Ortam.sonraki(2)
        kod = c["ilk_kod"]
        calisan_istemci(c, self.app)
        r = self.app.test_client().post("/giris", data={"tur": "calisan", "no": c["no"], "pin": kod})
        ok = r.status_code == 200
        kaydet_sonuc("İlk giriş kodunu PIN belirlendikten sonra tekrar kullanmak", "giriş yok", str(r.status_code), ok)
        self.assertTrue(ok)

    def test_26_oturum_anahtari(self):
        ok = self.app.secret_key not in ("mola-takip-demo-anahtari", "", None) and len(self.app.secret_key) >= 32
        kaydet_sonuc("Oturum çerezi sabit, herkesin bildiği anahtarla imzalanıyor mu", "rastgele anahtar", "rastgele" if ok else "sabit", ok)
        self.assertTrue(ok)

    def test_27_cerez_ayarlari(self):
        c = Ortam.sonraki(2)
        ist = self.app.test_client()
        ist.post("/giris", data={"tur": "calisan", "no": c["no"], "pin": c["ilk_kod"]})
        r = ist.post("/pin-belirle", data={"pin": YENI_PIN, "pin2": YENI_PIN})
        cerezler = r.headers.getlist("Set-Cookie")
        cihaz = [x for x in cerezler if x.startswith(guvenlik.CIHAZ_CEREZ + "=")]
        oturum = [x for x in cerezler if x.startswith("session=")]
        ok = cihaz and "HttpOnly" in cihaz[0] and oturum and "HttpOnly" in oturum[0] and "SameSite=Lax" in oturum[0]
        kaydet_sonuc("Cihaz / oturum çerezini JavaScript ile çalmak (HttpOnly, SameSite)", "HttpOnly + SameSite", "uygun" if ok else str(cerezler)[:80], bool(ok))
        self.assertTrue(ok)

    # ------------------------------------------------------------ yanlış alarm
    def test_99_yanlis_alarm(self):
        """Kurallara uygun normal kullanım (kioskta, şubede, kendi telefonu) incelemeye düşmemeli."""
        temiz, alarm = 0, 0
        for i in range(10):
            sube = 1 + i % 2
            c = Ortam.sonraki(sube); s = kayit.sube(sube); ist = calisan_istemci(c, self.app)
            p = qr.pencere_simdi()
            kod, j = okut(ist, dict(sube=sube, pencere=p, kod=qr.anahtar(sube, p), tur="giris", **konum(s)))
            temiz += 1
            alarm += j.get("durum") != "normal"
        SONUC_EK.update(temiz_toplam=temiz, yanlis_alarm=alarm)
        kaydet_sonuc(f"Kontrol: {temiz} normal okutmada yanlış alarm", "0", str(alarm), alarm == 0)
        self.assertEqual(alarm, 0)


SONUC_EK = {}


def tearDownModule():
    cikti = {"zaman": time.strftime("%Y-%m-%d %H:%M"), "toplam": len(SONUC), "engellenen": sum(1 for x in SONUC if x["ok"]),
             "senaryolar": SONUC, **SONUC_EK}
    yol = os.path.join(KOK, "data", "test", "saldiri_sonuc.json")
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol, "w", encoding="utf-8") as f:
        json.dump(cikti, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
