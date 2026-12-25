"""Blueprint'lerin ortak yardımcıları: yetki kontrolleri, tarih biçimleri, güvenli sayı okuma."""
from datetime import datetime, timedelta
from functools import wraps

from flask import abort, flash, jsonify, redirect, request, session, url_for

from core import db, kayit, kurallar, saat as saatmod

ROL_RENK = {"Kasa": "#2563EB", "Reyon": "#7C3AED", "Depo": "#B45309"}
DURUM_AD = {"calisiyor": "Çalışıyor", "molada": "Molada", "izinde": "İzinde", "disarida": "Gelmedi",
            "vardiya_yok": "Vardiyası yok"}
IZIN_DURUM_AD = {"otomatik_onay": "Otomatik onay", "beklemede": "Senin kararın", "onaylandi": "Onaylandı",
                 "reddedildi": "Reddedildi", "iptal": "Geri alındı"}


def sayi(deger, varsayilan=None, en_az=None, en_cok=None):
    """Formdan / JSON'dan gelen değeri güvenle tam sayıya çevirir (hatalıysa varsayılan)."""
    try:
        n = int(str(deger).strip())
    except (TypeError, ValueError):
        return varsayilan
    if en_az is not None and n < en_az:
        return varsayilan
    if en_cok is not None and n > en_cok:
        return varsayilan
    return n


def ondalik(deger):
    try:
        x = float(deger)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) < 1000 else None  # NaN ve saçma değerleri ele


def tarih_mi(t):
    try:
        datetime.strptime(t or "", "%Y-%m-%d")
        return True
    except ValueError:
        return False


def saat_mi(s):
    try:
        datetime.strptime(s or "", "%H:%M")
        return True
    except ValueError:
        return False


def yonetici_mi():
    return session.get("rol") == "yonetici"


def yonetici_gerekli(f):
    @wraps(f)
    def sar(*a, **k):
        if not yonetici_mi():
            if request.path.startswith("/api/"):
                return jsonify(hata="Yönetici girişi gerekli."), 401
            return redirect(url_for("giris.giris"))
        return f(*a, **k)
    return sar


def onizleme_mi():
    """Yönetici, çalışan ekranını önizliyor mu? (salt okunur)"""
    return session.get("rol") == "yonetici" and bool(session.get("onizleme_cid"))


def aktif_cid():
    if session.get("rol") == "calisan":
        return session.get("cid")
    if onizleme_mi():
        return session.get("onizleme_cid")
    return None


def calisan_gerekli(f):
    @wraps(f)
    def sar(*a, **k):
        cid = aktif_cid()
        if not cid or not kayit.calisan(cid):
            if request.path.startswith("/api/"):
                return jsonify(hata="Giriş gerekli."), 401
            return redirect(url_for("giris.giris", sekme="calisan"))
        if onizleme_mi() and request.method == "POST":
            # Önizleme salt okunurdur: yönetici, çalışan adına kayıt / izin oluşturamaz
            if request.path.startswith("/api/"):
                return jsonify(ok=False, durum="onizleme", mesaj="Önizleme modunda işlem yapılamaz."), 403
            flash("Önizleme modunda işlem yapılamaz; bu ekran yalnızca görüntüleme içindir.")
            return redirect(request.referrer or url_for("calisan.ana"))
        return f(*a, **k)
    return sar


def aktif_sube():
    return kayit.sube(session.get("sube_id", 1)) or kayit.sube(1)


def elle_kullaniyor(cid):
    """Çalışan kendi telefonundan işlem yaptıysa simülasyon o gün ona karışmaz."""
    db.ayar_yaz(f"elle_{cid}_{saatmod.bugun()}", 1)


def tarih_tr(t, uzun=False):
    d = datetime.strptime(t[:10], "%Y-%m-%d")
    aylar = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
    gun = kurallar.GUN_ADLARI[d.weekday()] if uzun else kurallar.GUN_KISA[d.weekday()]
    return f"{gun}, {d.day} {aylar[d.month - 1]}" if uzun else f"{gun} {d.day}"


def pazartesi(t=None):
    d = datetime.strptime(t, "%Y-%m-%d").date() if t and tarih_mi(t) else saatmod.simdi_dt().date()
    return d - timedelta(days=d.weekday())


def kayit_bul(sql, args):
    x = db.sorgu(sql, args, tek=True)
    if not x:
        abort(404)
    return x
