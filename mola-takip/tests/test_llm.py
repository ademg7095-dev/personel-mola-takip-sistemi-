"""LLM katmanının güvenlik denetimlerini sahte bir Ollama sunucusuyla test eder.

Gerçek modelin kalitesini ölçmez (onu degerlendir.py yapar); burada ölçülen:
  - model, kendisine verilmeyen bir madde numarası uydurursa cevap atılıyor mu?
  - rapor özetinde raporda olmayan bir sayı geçerse 'tutarsız' işaretleniyor mu?
  - izin açıklaması kararla çelişirse atılıyor mu?
  - Ollama kapalıyken her şey kural tabanlı yönteme düşüyor mu?

    python -m unittest tests.test_llm -v
"""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ["MOLA_DB"] = os.path.join(tempfile.mkdtemp(prefix="mola_test_"), "test.db")

from core import ajanlar, db, llm, simulasyon  # noqa: E402

CEVAP = {"chat": '{"madde": 5, "cevap": "Molayı aşarsan yöneticine bildirim gider."}'}


class SahteOllama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _yaz(self, veri):
        b = json.dumps(veri).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._yaz({"models": [{"name": "qwen2.5:3b"}, {"name": "bge-m3:latest"}]})

    def do_POST(self):
        istek = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/embed":
            vek = []
            for m in istek["input"]:
                k = ajanlar.kelimeler(m)
                vek.append([sum(1 for w in k if w.startswith(h)) for h in "abcçdefgğhıijklmnoöprsştuüvyz"])
            self._yaz({"embeddings": vek})
        else:
            self._yaz({"message": {"content": CEVAP["chat"]}})


class LLMDenetimleri(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        simulasyon.kur(gecmis_hafta=0)
        cls.sunucu = HTTPServer(("127.0.0.1", 0), SahteOllama)
        threading.Thread(target=cls.sunucu.serve_forever, daemon=True).start()
        db.ayar_yaz("ollama_url", f"http://127.0.0.1:{cls.sunucu.server_port}")
        llm.durum(zorla=True)

    @classmethod
    def tearDownClass(cls):
        cls.sunucu.shutdown()

    def test_1_durum(self):
        self.assertTrue(llm.kullanilabilir())
        self.assertTrue(llm.gomme_kullanilabilir())

    def test_2_gecerli_madde(self):
        CEVAP["chat"] = '{"madde": 5, "cevap": "Molayı aşarsan yöneticine bildirim gider."}'
        r = ajanlar.PolitikaAsistani.politika_yanit("molayı aşan çalışana ne yapılıyor", yontem="tfidf")
        # TF-IDF ilk 3 aday içinde Madde 5 varsa model cevabı kabul edilir
        adaylar = [m["no"] for _, m in ajanlar.PolitikaAsistani.getir_skorlu("molayı aşan çalışana ne yapılıyor", "tfidf", 3)]
        if 5 in adaylar:
            self.assertEqual(r["madde"], 5)
            self.assertTrue(r["llm"])

    def test_3_uydurma_madde(self):
        CEVAP["chat"] = '{"madde": 99, "cevap": "Madde 99a göre 3 gün ücretsiz izin var."}'
        r = ajanlar.PolitikaAsistani.politika_yanit("izin bankası nedir", yontem="tfidf")
        self.assertIsNone(r["llm"])          # model cevabı atıldı
        self.assertEqual(r["madde"], 7)      # kural tabanlı cevaba düştü

    def test_4_bulamadim(self):
        CEVAP["chat"] = '{"madde": null, "cevap": ""}'
        r = ajanlar.PolitikaAsistani.politika_yanit("yemek kartı yükleniyor mu", yontem="tfidf")
        self.assertIsNone(r["madde"])
        self.assertEqual(r["metin"], ajanlar.BULAMADIM)

    def test_5_bozuk_json(self):
        CEVAP["chat"] = "bu json değil"
        r = ajanlar.PolitikaAsistani.politika_yanit("izin bankası nedir", yontem="tfidf")
        self.assertEqual(r["madde"], 7)

    def test_6_rapor_sayi_denetimi(self):
        rapor = {"paragraflar": ["Bu hafta 120 mola kaydedildi, ortalama mola 14.5 dakika.", "Süre aşımı 9 kez oldu."]}
        CEVAP["chat"] = "Bu hafta 120 mola oldu, 9 kez süre aşıldı."
        self.assertTrue(ajanlar.llm_rapor_ozeti(rapor)["tutarli"])
        CEVAP["chat"] = "Bu hafta 120 mola oldu, aşımlar %40 arttı."
        o = ajanlar.llm_rapor_ozeti(rapor)
        self.assertFalse(o["tutarli"])
        self.assertIn("40", o["uydurulan"])

    def test_7_izin_aciklamasi_celiski(self):
        sonuc = {"karar": "red", "gerekce": ["Yoğun saatte otomatik izin kapalı (Madde 6)."], "alternatif": None}
        CEVAP["chat"] = "İznin onaylandı, iyi günler."
        self.assertIsNone(ajanlar.llm_izin_aciklamasi(sonuc, "2030-01-01", "18:00", "19:00"))
        CEVAP["chat"] = "Bu saat yoğun olduğu için iznin otomatik verilemedi, Madde 6 gereği."
        self.assertIsNotNone(ajanlar.llm_izin_aciklamasi(sonuc, "2030-01-01", "18:00", "19:00"))

    def test_8_gomme_hibrit_calisir(self):
        ajanlar.PolitikaAsistani._gomme = {}
        sk = ajanlar.PolitikaAsistani.getir_skorlu("izin bankası nedir", "hibrit", 3)
        self.assertEqual(len(sk), 3)

    def test_9_ollama_kapali(self):
        db.ayar_yaz("ollama_url", "http://127.0.0.1:9")
        llm.durum(zorla=True)
        self.assertFalse(llm.kullanilabilir())
        r = ajanlar.PolitikaAsistani.politika_yanit("izin bankası nedir")
        self.assertEqual(r["madde"], 7)
        self.assertIsNone(r["llm"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
