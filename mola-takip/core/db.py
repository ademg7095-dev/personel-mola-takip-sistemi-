"""Veritabanı katmanı (SQLite).

Tek dosyalık bir SQLite veritabanı kullanıyoruz: kurulum gerektirmez,
proje klasöründe `instance/mola.db` olarak oluşur.
"""
import os
import sqlite3
import threading

TEMEL_KLASOR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# MOLA_DB ortam değişkeniyle başka bir veritabanı kullanılabilir (testler geçici veritabanı kullanır)
DB_YOLU = os.environ.get("MOLA_DB") or os.path.join(TEMEL_KLASOR, "instance", "mola.db")

_kilit = threading.RLock()

SEMA = """
CREATE TABLE IF NOT EXISTS sube (
    id INTEGER PRIMARY KEY,
    ad TEXT NOT NULL,
    adres TEXT,
    enlem REAL, boylam REAL,
    geofence_m INTEGER DEFAULT 120,
    min_personel INTEGER DEFAULT 4,
    kasa_min INTEGER DEFAULT 2,
    musteri_carpani REAL DEFAULT 1.0
);
CREATE TABLE IF NOT EXISTS calisan (
    id INTEGER PRIMARY KEY,
    sube_id INTEGER NOT NULL REFERENCES sube(id),
    ad TEXT NOT NULL,
    soyad TEXT NOT NULL,
    rol TEXT NOT NULL,              -- Kasa / Reyon / Depo
    ise_giris TEXT NOT NULL,        -- YYYY-MM-DD (kıdem hesabı için)
    no TEXT UNIQUE,                 -- çalışan numarası (girişte kullanılır)
    pin_hash TEXT,                  -- çalışanın kendi belirlediği PIN (hash'li); NULL ise henüz belirlenmedi
    ilk_kod TEXT,                   -- yöneticinin verdiği tek kullanımlık ilk giriş kodu
    hatali_deneme INTEGER DEFAULT 0,
    kilit_bitis REAL,               -- çok sayıda hatalı denemeden sonra kilit (unix zamanı)
    cihaz_id TEXT,                  -- bağlı telefonun çerez anahtarının SHA-256 özeti
    aktif INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS vardiya (
    id INTEGER PRIMARY KEY,
    calisan_id INTEGER NOT NULL REFERENCES calisan(id),
    tarih TEXT NOT NULL,            -- YYYY-MM-DD
    baslangic TEXT NOT NULL,        -- HH:MM
    bitis TEXT NOT NULL,            -- HH:MM
    yayinlandi INTEGER DEFAULT 1,
    UNIQUE(calisan_id, tarih)
);
CREATE TABLE IF NOT EXISTS hareket (
    id INTEGER PRIMARY KEY,
    calisan_id INTEGER NOT NULL REFERENCES calisan(id),
    tur TEXT NOT NULL,              -- giris / cikis / mola_basla / mola_bitir
    zaman TEXT NOT NULL,            -- YYYY-MM-DD HH:MM:SS
    durum TEXT DEFAULT 'normal',    -- normal / uyari / inceleme / reddedildi
    konum_ok INTEGER DEFAULT 1,
    cihaz_ok INTEGER DEFAULT 1,
    qr_ok INTEGER DEFAULT 1,
    kaynak TEXT DEFAULT 'qr',       -- qr / simulasyon / manuel / cevrimdisi
    hile_gercek INTEGER DEFAULT 0,  -- simülasyonda planlanan hile denemesi mi (yalnız demo verisi)
    qr_kod TEXT,                    -- okutulan kod (aynı kodun ikinci kez kullanılmasını engellemek için)
    notlar TEXT
);
CREATE TABLE IF NOT EXISTS mola (
    id INTEGER PRIMARY KEY,
    calisan_id INTEGER NOT NULL REFERENCES calisan(id),
    tarih TEXT NOT NULL,
    baslangic TEXT NOT NULL,        -- YYYY-MM-DD HH:MM:SS
    bitis TEXT,                     -- açık molada NULL
    hak_dk INTEGER NOT NULL,        -- bu mola için hak edilen süre
    durum TEXT DEFAULT 'normal'
);
CREATE TABLE IF NOT EXISTS izin (
    id INTEGER PRIMARY KEY,
    calisan_id INTEGER NOT NULL REFERENCES calisan(id),
    tarih TEXT NOT NULL,
    baslangic TEXT,                 -- saatlik izinde HH:MM, günlükte NULL
    bitis TEXT,
    tur TEXT NOT NULL,              -- saatlik / gunluk / hastalik
    gerekce TEXT,
    durum TEXT NOT NULL,            -- otomatik_onay / beklemede / onaylandi / reddedildi
    seviye TEXT,                    -- yesil / sari / kirmizi
    ajan_karari TEXT,               -- onay / yonetici / red
    ajan_onerisi TEXT,
    yonetici_karari TEXT,           -- onay / red (gerçek yönetici kararı)
    karar_kaynagi TEXT,             -- ajan / yonetici / simulasyon
    gerekce_kaynagi TEXT,           -- kural / llm:<model>
    olusturma TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS uyari (
    id INTEGER PRIMARY KEY,
    sube_id INTEGER,
    calisan_id INTEGER,
    tur TEXT NOT NULL,              -- sure_asimi / supheli_qr / yorgunluk / fazla_mesai / personel_eksik / adalet
    seviye TEXT NOT NULL,           -- uyari / inceleme
    mesaj TEXT NOT NULL,
    anahtar TEXT UNIQUE,            -- aynı uyarının tekrar üretilmemesi için
    zaman TEXT NOT NULL,
    cozuldu INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS itiraz (
    id INTEGER PRIMARY KEY,
    calisan_id INTEGER NOT NULL,
    konu TEXT NOT NULL,
    mesaj TEXT NOT NULL,
    durum TEXT DEFAULT 'acik',      -- acik / kabul / red
    yanit TEXT,
    zaman TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS takas (
    id INTEGER PRIMARY KEY,
    isteyen_id INTEGER NOT NULL,
    hedef_id INTEGER NOT NULL,
    tarih TEXT NOT NULL,
    durum TEXT DEFAULT 'bekliyor',  -- bekliyor / kabul / red / onaylandi
    mesaj TEXT,
    zaman TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vardiya_teklif (
    id INTEGER PRIMARY KEY,
    sube_id INTEGER NOT NULL,
    tarih TEXT NOT NULL,
    baslangic TEXT NOT NULL,
    bitis TEXT NOT NULL,
    yerine_id INTEGER,              -- gelemeyen çalışan
    alan_id INTEGER,                -- teklifi kabul eden
    durum TEXT DEFAULT 'acik',
    zaman TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bildirim (
    id INTEGER PRIMARY KEY,
    hedef TEXT NOT NULL,            -- 'yonetici' veya çalışan id
    mesaj TEXT NOT NULL,
    link TEXT,
    zaman TEXT NOT NULL,
    okundu INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS denetim (
    id INTEGER PRIMARY KEY,
    zaman TEXT NOT NULL,
    aktor TEXT NOT NULL,
    eylem TEXT NOT NULL,
    detay TEXT
);
CREATE TABLE IF NOT EXISTS ayar (
    anahtar TEXT PRIMARY KEY,
    deger TEXT
);
CREATE TABLE IF NOT EXISTS kiosk (
    id INTEGER PRIMARY KEY,
    sube_id INTEGER NOT NULL,
    anahtar_hash TEXT NOT NULL UNIQUE,  -- kiosk cihazındaki çerezin SHA-256 özeti
    ad TEXT,
    olusturma TEXT NOT NULL,
    aktif INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS kor_karar (
    id INTEGER PRIMARY KEY,
    senaryo_id INTEGER NOT NULL,
    degerlendiren TEXT NOT NULL,
    karar TEXT NOT NULL,            -- onay / red
    zaman TEXT NOT NULL,
    UNIQUE(senaryo_id, degerlendiren)
);
CREATE TABLE IF NOT EXISTS sim_plan (
    id INTEGER PRIMARY KEY,
    calisan_id INTEGER NOT NULL,
    zaman TEXT NOT NULL,
    tur TEXT NOT NULL,
    veri TEXT,
    islendi INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_hareket_zaman ON hareket(zaman);
CREATE INDEX IF NOT EXISTS ix_mola_tarih ON mola(tarih);
CREATE INDEX IF NOT EXISTS ix_vardiya_tarih ON vardiya(tarih);
CREATE INDEX IF NOT EXISTS ix_plan ON sim_plan(islendi, zaman);
"""


def baglan():
    os.makedirs(os.path.dirname(DB_YOLU), exist_ok=True)
    con = sqlite3.connect(DB_YOLU, check_same_thread=False, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


_con = None


def con():
    """Uygulama boyunca tek bağlantı kullanılır (kilitli)."""
    global _con
    if _con is None:
        _con = baglan()
        _con.executescript(SEMA)
    return _con


def sorgu(sql, params=(), tek=False):
    with _kilit:
        cur = con().execute(sql, params)
        satirlar = cur.fetchall()
    satirlar = [dict(s) for s in satirlar]
    if tek:
        return satirlar[0] if satirlar else None
    return satirlar


def calistir(sql, params=()):
    with _kilit:
        cur = con().execute(sql, params)
        con().commit()
        return cur.lastrowid


def coklu(sql, liste):
    with _kilit:
        con().executemany(sql, liste)
        con().commit()


def ayar_al(anahtar, varsayilan=None):
    s = sorgu("SELECT deger FROM ayar WHERE anahtar=?", (anahtar,), tek=True)
    return s["deger"] if s else varsayilan


def ayar_yaz(anahtar, deger):
    calistir("INSERT INTO ayar(anahtar, deger) VALUES(?, ?) "
             "ON CONFLICT(anahtar) DO UPDATE SET deger=excluded.deger", (anahtar, str(deger)))


def sifirla():
    """Veritabanını silip baştan oluşturur."""
    global _con
    with _kilit:
        if _con is not None:
            _con.close()
            _con = None
        if os.path.exists(DB_YOLU):
            os.remove(DB_YOLU)
    con()
