"""Flask uygulaması: blueprint'ler burada birleştirilir.

    giris    : /, /kurulum, /giris, /pin-belirle, /cikis
    yonetici : /yonetici/...
    calisan  : /c/...            (telefon uygulaması, PWA)
    api      : /api/..., /q/..., /kiosk/...
"""
import os
import secrets
from datetime import timedelta

from flask import Flask, redirect, request, send_from_directory, session, url_for

from core import db, simulasyon, yogunluk
from core import saat as saatmod

from . import api, calisan, giris, yonetici
from .ortak import DURUM_AD, IZIN_DURUM_AD, ROL_RENK, aktif_sube, onizleme_mi, tarih_tr

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def oturum_anahtari():
    """MOLA_SECRET ortam değişkeni ya da instance/ içinde ilk çalıştırmada üretilen rastgele anahtar.
    Anahtar koda gömülü değildir ve git'e girmez (instance/ .gitignore'da)."""
    if os.environ.get("MOLA_SECRET"):
        return os.environ["MOLA_SECRET"]
    yol = os.path.join(os.path.dirname(db.DB_YOLU), "oturum.key")
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    if not os.path.exists(yol):
        with open(yol, "w") as f:
            f.write(secrets.token_hex(32))
    with open(yol) as f:
        return f.read().strip()


def uygulama(https=False):
    app = Flask(__name__, root_path=KOK, template_folder="templates", static_folder="static")
    app.secret_key = oturum_anahtari()
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",       # başka sitelerden gelen POST isteklerinde oturum çerezi gönderilmez
        SESSION_COOKIE_SECURE=https,
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    for m in (giris, yonetici, calisan, api):
        app.register_blueprint(m.bp)

    @app.context_processor
    def ortak():
        veri = {"tema": db.ayar_al("tema", "acik"), "saat_mod": saatmod.mod(), "saat_hiz": saatmod.hiz(), "ROL_RENK": ROL_RENK,
                "DURUM_AD": DURUM_AD, "IZIN_DURUM_AD": IZIN_DURUM_AD, "tarih_tr": tarih_tr,
                "SEVIYE_AD": yogunluk.SEVIYE_AD, "onizleme": onizleme_mi()}
        if session.get("rol") == "yonetici":
            veri["subeler"] = db.sorgu("SELECT * FROM sube")
            veri["aktif_sube"] = aktif_sube()
            veri["okunmamis"] = db.sorgu("SELECT COUNT(*) n FROM bildirim WHERE hedef='yonetici' AND okundu=0", tek=True)["n"]
        return veri

    @app.before_request
    def hazirla():
        if not os.path.exists(db.DB_YOLU) or not db.ayar_al("kurulum"):
            simulasyon.kur()
        if not giris.yonetici_var() and request.endpoint not in ("giris.kurulum", "static", "manifest", "sw"):
            return redirect(url_for("giris.kurulum"))

    @app.after_request
    def basliklar(r):
        r.headers.setdefault("X-Content-Type-Options", "nosniff")
        r.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        r.headers.setdefault("Referrer-Policy", "same-origin")
        return r

    @app.route("/manifest.webmanifest")
    def manifest():
        return send_from_directory(os.path.join(KOK, "static"), "manifest.webmanifest", mimetype="application/manifest+json")

    @app.route("/sw.js")
    def sw():
        r = send_from_directory(os.path.join(KOK, "static", "js"), "sw.js", mimetype="application/javascript")
        r.headers["Service-Worker-Allowed"] = "/"
        return r

    return app
