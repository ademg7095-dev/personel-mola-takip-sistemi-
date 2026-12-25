"""Bütün sayfaların hatasız açıldığını ve temel akışların çalıştığını kontrol eder.

    python -m unittest tests.test_sayfalar -v
"""
import os
import tempfile
import unittest

os.environ["MOLA_DB"] = os.path.join(tempfile.mkdtemp(prefix="mola_test_"), "test.db")
os.environ["MOLA_TARAYICI"] = "0"

from core import ajanlar, db, kayit, qr, simulasyon  # noqa: E402
from web import uygulama  # noqa: E402


class Sayfalar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        simulasyon.kur(gecmis_hafta=1)
        cls.app = uygulama()
        cls.app.testing = True

    def test_1_kurulum_ve_yonetici(self):
        ist = self.app.test_client()
        self.assertIn("/kurulum", ist.get("/").headers["Location"])
        r = ist.post("/kurulum", data={"kullanici": "yonetici", "sifre": "kisa", "sifre2": "kisa"})
        self.assertIn("en az 8".encode(), r.data)
        r = ist.post("/kurulum", data={"kullanici": "yonetici", "sifre": "Market2025", "sifre2": "Market2025"})
        self.assertEqual(r.status_code, 302)
        for yol in ["/yonetici/", "/yonetici/izinler", "/yonetici/izinler?filtre=otomatik", "/yonetici/izinler?filtre=hepsi",
                    "/yonetici/vardiya", "/yonetici/takvim", "/yonetici/uyarilar", "/yonetici/raporlar", "/yonetici/degerlendirme",
                    "/yonetici/ayarlar", "/yonetici/harita", "/yonetici/personel", "/yonetici/kor-test", "/yonetici/calisan-ekrani",
                    "/yonetici/bildirimler.json", "/api/canli?sube=1", "/api/canli?sube=abc", "/kiosk/1", "/yonetici/raporlar/puantaj.csv",
                    "/c/", "/c/qr", "/c/vardiyam", "/c/izin", "/c/asistan", "/c/kayitlarim", "/c/bildirimler"]:
            r = ist.get(yol)
            self.assertIn(r.status_code, (200,), yol)
        # otomatik onay kapat → rahat saatteki talep yöneticiye düşmeli
        ist.post("/yonetici/ayarlar", data={"min_personel": 4, "kasa_min": 2, "geofence_m": 150, "saatlik_ucret": 150, "konum_zorunlu": "on"})
        self.assertEqual(db.ayar_al("otomatik_onay"), "0")
        # kör test kaydı
        sns = ajanlar.izin_senaryolari()
        veri = {"degerlendiren": "Deneme"}
        veri.update({f"s{x['id']}": "onay" for x in sns})
        ist.post("/yonetici/kor-test", data=veri)
        o = ajanlar.kor_test_ozet()
        self.assertEqual(o["karar"], len(sns))
        # personel ekle (isimde HTML temizlenmeli)
        ist.post("/yonetici/personel/ekle", data={"ad": "<b>Ali", "soyad": "Veli", "rol": "Kasa"})
        self.assertTrue(db.sorgu("SELECT id FROM calisan WHERE ad='bAli'", tek=True))

    def test_2_calisan_akisi(self):
        c = db.sorgu("SELECT * FROM calisan WHERE sube_id=1 AND pin_hash IS NULL ORDER BY id LIMIT 1", tek=True)
        ist = self.app.test_client()
        r = ist.post("/giris", data={"tur": "calisan", "no": c["no"], "pin": c["ilk_kod"]})
        self.assertIn("/pin-belirle", r.headers["Location"])
        r = ist.post("/pin-belirle", data={"pin": "5937", "pin2": "5937"})
        self.assertEqual(r.status_code, 302)
        for yol in ["/c/", "/c/qr", "/c/vardiyam", "/c/izin", "/c/asistan", "/c/kayitlarim", "/c/bildirimler", "/api/c/durum",
                    f"/q/1/{qr.pencere_simdi()}/{qr.anahtar(1)}"]:
            self.assertEqual(ist.get(yol).status_code, 200, yol)
        self.assertEqual(ist.get("/yonetici/").status_code, 302)
        r = ist.post("/api/asistan", json={"soru": "şirket araba veriyor mu"}).get_json()
        self.assertIsNone(r.get("madde"), r)
        r = ist.post("/api/asistan", json={"soru": "izin bankası nedir"}).get_json()
        self.assertEqual(r.get("madde"), 7, r)
        r = ist.post("/c/izin", data={"tarih": "bozuk"})
        self.assertEqual(r.status_code, 302)
        r = ist.post("/api/c/izin-kontrol", json={"tarih": "x"})
        self.assertEqual(r.status_code, 400)

    def test_3_kurallar(self):
        sn = {"tur": "saatlik", "en_kotu_seviye": "yesil", "banka_saat": 1, "sure_saat": 2, "vardiya_icinde": True}
        self.assertEqual(ajanlar.senaryo_karari(sn), "red")
        sn["banka_saat"] = 3
        self.assertEqual(ajanlar.senaryo_karari(sn), "onay")
        sn["en_kotu_seviye"] = "kirmizi"
        self.assertEqual(ajanlar.senaryo_karari(sn), "red")


if __name__ == "__main__":
    unittest.main(verbosity=2)
