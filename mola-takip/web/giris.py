"""Giriş, ilk kurulum, PIN belirleme, çıkış."""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from core import db, guvenlik, kayit

bp = Blueprint("giris", __name__)

COOKIE_YIL = 3600 * 24 * 365


def yonetici_var():
    return bool(db.ayar_al("yonetici_kullanici")) and bool(db.ayar_al("yonetici_sifre"))


def yonetici_kaydet(kullanici, sifre_hash):
    db.ayar_yaz("yonetici_kullanici", kullanici)
    db.ayar_yaz("yonetici_sifre", sifre_hash)


def sifre_kontrol(s1, s2):
    if len(s1) < 8:
        return "Şifre en az 8 karakter olmalı."
    if s1.isdigit() or s1.isalpha():
        return "Şifrede hem harf hem rakam olmalı."
    if s1 != s2:
        return "Şifreler aynı değil."
    return None


def calisan_oturumu_ac(c):
    """Çalışan oturumunu açar ve telefonu hesaba bağlar (ilk girişte)."""
    session.clear()
    session.update(rol="calisan", cid=c["id"])
    session.permanent = True
    cerez = request.cookies.get(guvenlik.CIHAZ_CEREZ)
    yeni_anahtar = None
    if not c["cihaz_id"]:
        yeni_anahtar = guvenlik.cihaz_bagla(c["id"])
        kayit.denetim(kayit.ad_kisa(c), "cihaz_bagla", "Telefon hesaba bağlandı")
    elif not guvenlik.cihaz_dogru(c, cerez):
        flash("Bu telefon hesabına bağlı değil. Buradan yaptığın okutmalar incelemeye düşer. "
              "Telefon değiştirdiysen yöneticinden 'cihaz sıfırla' isteyebilirsin.")
        kayit.denetim(kayit.ad_kisa(c), "farkli_cihaz", "Bağlı olmayan bir cihazdan giriş")
    yanit = redirect(session.pop("sonra", None) or url_for("calisan.ana"))
    if yeni_anahtar:
        yanit.set_cookie(guvenlik.CIHAZ_CEREZ, yeni_anahtar, max_age=COOKIE_YIL, httponly=True,
                         samesite="Lax", secure=request.is_secure)
    return yanit


@bp.route("/")
def ana():
    if session.get("rol") == "yonetici":
        return redirect(url_for("yonetici.ana"))
    if session.get("rol") == "calisan":
        return redirect(url_for("calisan.ana"))
    return redirect(url_for("giris.giris"))


@bp.route("/kurulum", methods=["GET", "POST"])
def kurulum():
    """İlk açılış: yönetici kullanıcı adı ve şifresi belirlenir."""
    if yonetici_var():
        return redirect(url_for("giris.giris"))
    hata = None
    if request.method == "POST":
        k = (request.form.get("kullanici") or "").strip()
        s1, s2 = request.form.get("sifre") or "", request.form.get("sifre2") or ""
        hata = "Kullanıcı adı en az 3 karakter olmalı." if len(k) < 3 else sifre_kontrol(s1, s2)
        if not hata:
            yonetici_kaydet(k, generate_password_hash(s1))
            session.clear()
            session.update(rol="yonetici", sube_id=1)
            kayit.denetim("Yönetici", "kurulum", f"Yönetici hesabı oluşturuldu: {k}")
            flash(f"Hoş geldin {k}! Çalışanların ilk giriş kodları Personel sayfasında.")
            return redirect(url_for("yonetici.ana"))
    return render_template("kurulum.html", hata=hata)


@bp.route("/giris", methods=["GET", "POST"])
def giris():
    hata = None
    sekme = request.args.get("sekme", "yonetici")
    if request.method == "POST":
        if request.form.get("tur") == "yonetici":
            k = (request.form.get("kullanici") or "").strip()
            from time import time
            kilit = float(db.ayar_al("yonetici_kilit", "0") or 0)
            if kilit > time():
                hata = "Çok fazla hatalı deneme. Birkaç dakika sonra tekrar dene."
            elif k == db.ayar_al("yonetici_kullanici") and check_password_hash(db.ayar_al("yonetici_sifre"), request.form.get("sifre") or ""):
                db.ayar_yaz("yonetici_hatali", 0)
                session.clear()
                session.update(rol="yonetici", sube_id=1)
                kayit.denetim("Yönetici", "giris", "Yönetici paneline giriş")
                return redirect(session.pop("sonra", None) or url_for("yonetici.ana"))
            else:
                n = int(db.ayar_al("yonetici_hatali", "0") or 0) + 1
                db.ayar_yaz("yonetici_hatali", 0 if n >= guvenlik.MAX_DENEME else n)
                if n >= guvenlik.MAX_DENEME:
                    db.ayar_yaz("yonetici_kilit", time() + guvenlik.KILIT_SN)
                kayit.denetim("Yönetici", "hatali_giris", k[:30])
                hata = "Kullanıcı adı veya şifre hatalı."
        else:
            sekme = "calisan"
            c, durum, mesaj = guvenlik.giris_dene(request.form.get("no"), request.form.get("pin"))
            if durum == "tamam":
                return calisan_oturumu_ac(c)
            if durum == "pin_belirle":
                session.clear()
                session["pin_cid"] = c["id"]
                return redirect(url_for("giris.pin_belirle"))
            hata = mesaj
            if durum == "kilitli":
                kayit.denetim("Sistem", "hesap_kilitlendi", f"çalışan no {(request.form.get('no') or '')[:10]}")
    return render_template("giris.html", hata=hata, sekme=sekme)


@bp.route("/pin-belirle", methods=["GET", "POST"])
def pin_belirle():
    """İlk girişte (veya PIN sıfırlandıktan sonra) çalışan kendi PIN'ini belirler."""
    cid = session.get("pin_cid")
    c = kayit.calisan(cid) if cid else None
    if not c:
        return redirect(url_for("giris.giris", sekme="calisan"))
    hata = None
    if request.method == "POST":
        p1, p2 = request.form.get("pin") or "", request.form.get("pin2") or ""
        hata = guvenlik.pin_kontrol(p1, c["no"]) or (None if p1 == p2 else "PIN'ler aynı değil.")
        if not hata:
            guvenlik.pin_belirle(c["id"], p1)
            kayit.denetim(kayit.ad_kisa(c), "pin_belirle", "Kişisel PIN belirlendi")
            flash("PIN'in kaydedildi. Bundan sonra çalışan numaran ve bu PIN ile gireceksin.")
            return calisan_oturumu_ac(kayit.calisan(c["id"]))
    return render_template("pin_belirle.html", c=c, hata=hata)


@bp.route("/cikis")
def cikis():
    session.clear()
    return redirect(url_for("giris.giris"))
