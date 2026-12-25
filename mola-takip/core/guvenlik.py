"""Kimlik doğrulama ve cihaz güvenliği.

- Çalışan girişi: çalışan numarası + kişisel PIN. İlk girişte yöneticinin verdiği
  tek kullanımlık kodla girilir ve çalışan kendi PIN'ini belirler.
- 5 hatalı denemeden sonra hesap 10 dakika kilitlenir.
- Telefon bağlama: ilk girişte telefona sunucunun ürettiği rastgele bir anahtar
  (HttpOnly çerez) verilir; veritabanında yalnızca SHA-256 özeti tutulur.
- Kiosk: QR kodu sadece yöneticinin yetkilendirdiği kiosk cihazı alabilir.
- Oturum anahtarı: MOLA_SECRET yoksa rastgele üretilip veritabanında saklanır.
"""
import hashlib
import secrets
import time

from werkzeug.security import check_password_hash, generate_password_hash

from . import db, saat as saatmod

MAX_DENEME = 5
KILIT_SN = 10 * 60
CIHAZ_CEREZ = "mt_cihaz"
KIOSK_CEREZ = "mt_kiosk"
ZAYIF_PINLER = {"0000", "1111", "2222", "3333", "4444", "5555", "6666", "7777", "8888", "9999",
                "1234", "4321", "12345", "123456", "654321", "000000", "111111", "1212", "1122"}


def ozet(deger):
    return hashlib.sha256((deger or "").encode()).hexdigest()


def oturum_anahtari(ortam=None):
    if ortam:
        return ortam
    k = db.ayar_al("oturum_anahtari")
    if not k:
        k = secrets.token_hex(32)
        db.ayar_yaz("oturum_anahtari", k)
    return k


def yeni_ilk_kod():
    return f"{secrets.randbelow(900000) + 100000}"


# ------------------------------------------------------------------ PIN
def pin_kontrol(pin, calisan_no=""):
    """Yeni PIN kurallara uyuyor mu? Hata mesajı ya da None döner."""
    pin = pin or ""
    if not pin.isdigit() or not 4 <= len(pin) <= 6:
        return "PIN 4-6 haneli bir sayı olmalı."
    if pin in ZAYIF_PINLER or len(set(pin)) == 1:
        return "Bu PIN çok kolay tahmin edilir, başka bir PIN seç."
    artan = all(int(b) - int(a) == 1 for a, b in zip(pin, pin[1:]))
    azalan = all(int(a) - int(b) == 1 for a, b in zip(pin, pin[1:]))
    if artan or azalan:
        return "Ardışık rakamlardan oluşan PIN kullanılamaz."
    if calisan_no and pin == str(calisan_no):
        return "PIN çalışan numaran ile aynı olamaz."
    return None


def giris_dene(no, sifre):
    """Çalışan girişi. Dönüş: (calisan | None, durum, mesaj)

    durum: 'tamam' | 'pin_belirle' | 'kilitli' | 'hatali'
    """
    no = (no or "").strip()
    c = db.sorgu("SELECT * FROM calisan WHERE no=? AND aktif=1", (no,), tek=True)
    if not c:
        # Var olmayan numarada da aynı mesaj (numara tahminini zorlaştırır)
        return None, "hatali", "Çalışan numarası veya PIN hatalı."
    simdi = time.time()
    if c["kilit_bitis"] and c["kilit_bitis"] > simdi:
        dk = max(1, round((c["kilit_bitis"] - simdi) / 60))
        return None, "kilitli", f"Çok fazla hatalı deneme. Hesap {dk} dakika kilitli."
    if c["pin_hash"]:
        dogru = check_password_hash(c["pin_hash"], sifre or "")
        durum = "tamam"
    else:
        dogru = bool(c["ilk_kod"]) and secrets.compare_digest(c["ilk_kod"], (sifre or "").strip())
        durum = "pin_belirle"
    if not dogru:
        deneme = (c["hatali_deneme"] or 0) + 1
        kilit = simdi + KILIT_SN if deneme >= MAX_DENEME else None
        db.calistir("UPDATE calisan SET hatali_deneme=?, kilit_bitis=? WHERE id=?",
                    (0 if kilit else deneme, kilit, c["id"]))
        if kilit:
            return None, "kilitli", "Çok fazla hatalı deneme. Hesap 10 dakika kilitlendi."
        return None, "hatali", "Çalışan numarası veya PIN hatalı."
    db.calistir("UPDATE calisan SET hatali_deneme=0, kilit_bitis=NULL WHERE id=?", (c["id"],))
    return c, durum, ""


def pin_belirle(cid, pin):
    db.calistir("UPDATE calisan SET pin_hash=?, ilk_kod=NULL WHERE id=?", (generate_password_hash(pin), cid))


def pin_sifirla(cid):
    kod = yeni_ilk_kod()
    db.calistir("UPDATE calisan SET pin_hash=NULL, ilk_kod=?, hatali_deneme=0, kilit_bitis=NULL WHERE id=?", (kod, cid))
    return kod


# ------------------------------------------------------------------ telefon (cihaz) bağlama
def cihaz_bagla(cid):
    """Yeni bir cihaz anahtarı üretir; çereze yazılacak ham değeri döndürür."""
    ham = secrets.token_urlsafe(32)
    db.calistir("UPDATE calisan SET cihaz_id=? WHERE id=?", (ozet(ham), cid))
    return ham


def cihaz_dogru(calisan, cerez):
    return bool(calisan["cihaz_id"]) and bool(cerez) and secrets.compare_digest(calisan["cihaz_id"], ozet(cerez))


def cihaz_sifirla(cid):
    db.calistir("UPDATE calisan SET cihaz_id=NULL WHERE id=?", (cid,))


# ------------------------------------------------------------------ kiosk
def kiosk_olustur(sube_id, ad="Kiosk"):
    ham = secrets.token_urlsafe(32)
    db.calistir("INSERT INTO kiosk(sube_id, anahtar_hash, ad, olusturma) VALUES(?,?,?,?)",
                (sube_id, ozet(ham), ad, saatmod.simdi()))
    return ham


def kiosk_dogru(sube_id, cerez):
    if not cerez:
        return False
    k = db.sorgu("SELECT * FROM kiosk WHERE anahtar_hash=? AND aktif=1", (ozet(cerez),), tek=True)
    return bool(k) and k["sube_id"] == sube_id
