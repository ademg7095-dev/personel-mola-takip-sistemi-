"""JSON uç noktaları ve kiosk."""
import json

from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for

from core import ajanlar, db, guvenlik, kayit, qr, simulasyon, yogunluk
from core import saat as saatmod

from .okutma import okut
from .ortak import (aktif_cid, aktif_sube, calisan_gerekli, elle_kullaniyor, saat_mi, sayi, tarih_mi,
                    tarih_tr, yonetici_gerekli, yonetici_mi)

bp = Blueprint("api", __name__)


# ------------------------------------------------------------------ yönetici
def canli_ozet(sube_id):
    s = kayit.sube(sube_id)
    liste = kayit.canli(sube_id)
    an = yogunluk.anlik(s)
    simdi = saatmod.simdi_dt()
    bekleyen = db.sorgu("SELECT COUNT(*) n FROM izin i JOIN calisan c ON c.id=i.calisan_id WHERE c.sube_id=? AND i.durum='beklemede'", (sube_id,), tek=True)["n"]
    uyari = db.sorgu("SELECT COUNT(*) n FROM uyari WHERE sube_id=? AND cozuldu=0", (sube_id,), tek=True)["n"]
    return {
        "saat": simdi.strftime("%H:%M:%S"), "tarih": simdi.strftime("%Y-%m-%d"), "tarih_tr": tarih_tr(simdi.strftime("%Y-%m-%d"), True),
        "mod": saatmod.mod(), "hiz": saatmod.hiz(),
        "personel": liste,
        "icerde": sum(1 for x in liste if x["durum"] == "calisiyor"),
        "molada": sum(1 for x in liste if x["durum"] == "molada"),
        "izinde": sum(1 for x in liste if x["durum"] == "izinde"),
        "min_personel": s["min_personel"], "yogunluk": an, "bekleyen": bekleyen, "uyari": uyari,
        "sira": sum(1 for _ in db.sorgu("SELECT id FROM sim_plan WHERE islendi=0 AND tur='mola_basla' AND zaman<=?", (saatmod.simdi(),))),
    }


@bp.route("/api/canli")
@yonetici_gerekli
def canli():
    """Şubedeki herkesin canlı durumu: yalnızca yönetici görebilir."""
    simulasyon.tick()
    sid = sayi(request.args.get("sube"), session.get("sube_id", 1))
    if not kayit.sube(sid):
        return jsonify(hata="Şube bulunamadı."), 404
    return jsonify(canli_ozet(sid))


@bp.route("/api/saat", methods=["POST"])
@yonetici_gerekli
def saat():
    veri = request.get_json(silent=True) or {}
    if veri.get("mod") == "gercek":
        saatmod.ayarla(mod="gercek")
    else:
        hiz = veri.get("hiz", 1)
        saatmod.ayarla(mod="demo", hiz=float(hiz) if hiz in (1, 5, 20, "1", "5", "20") else 1.0)
    kayit.denetim("Yönetici", "saat", json.dumps(veri)[:100])
    return jsonify(ok=True, hiz=saatmod.hiz(), mod=saatmod.mod())


@bp.route("/api/ne-olursa", methods=["POST"])
@yonetici_gerekli
def ne_olursa():
    v = request.get_json(silent=True) or {}
    if not (tarih_mi(v.get("tarih")) and saat_mi(v.get("baslangic")) and saat_mi(v.get("bitis"))):
        return jsonify(hata="Tarih/saat hatalı."), 400
    kisi = sayi(v.get("kisi"), 1, 0, 50)
    rol = v.get("rol") if v.get("rol") in ("Kasa", "Reyon", "Depo") else None
    return jsonify(yogunluk.ne_olursa(aktif_sube(), v["tarih"], v["baslangic"], v["bitis"], kisi, rol))


# ------------------------------------------------------------------ çalışan
@bp.route("/api/c/durum")
@calisan_gerekli
def c_durum():
    simulasyon.tick()
    cid = aktif_cid()
    d = kayit.durum(cid)
    gm = kayit.gunluk_mola(cid)
    sira = kayit.mola_sirasi(cid) if d["durum"] == "calisiyor" else None
    return jsonify(durum=d["durum"], gecen_sn=d.get("gecen_sn"), hak_dk=d.get("hak_dk"), renk=d.get("renk"),
                   giris=d.get("giris"), gm=gm, sira=sira, saat=saatmod.simdi_dt().strftime("%H:%M:%S"))


@bp.route("/api/okut", methods=["POST"])
@calisan_gerekli
def api_okut():
    return jsonify(okut(aktif_cid(), request.get_json(silent=True), request.cookies.get(guvenlik.CIHAZ_CEREZ)))


@bp.route("/q/<int:sid>/<int:pencere>/<kod>")
def qr_link(sid, pencere, kod):
    """Telefonun normal kamerasıyla okutulursa bu adres açılır; sayfa konumu alıp kaydı gönderir."""
    if session.get("rol") != "calisan":
        session["sonra"] = request.path
        flash("Kaydı tamamlamak için önce giriş yap.")
        return redirect(url_for("giris.giris", sekme="calisan"))
    c = kayit.calisan(session["cid"])
    return render_template("calisan/q.html", c=c, s=kayit.sube(c["sube_id"]), okunmamis=0, aktif="ana",
                           sube=sid, pencere=pencere, kod=kod[:8])


@bp.route("/api/c/izin-kontrol", methods=["POST"])
@calisan_gerekli
def izin_kontrol():
    v = request.get_json(silent=True) or {}
    tur = v.get("tur") if v.get("tur") in ("saatlik", "gunluk") else "saatlik"
    if not tarih_mi(v.get("tarih")) or (tur == "saatlik" and not (saat_mi(v.get("baslangic")) and saat_mi(v.get("bitis")))):
        return jsonify(hata="Tarih/saat hatalı."), 400
    return jsonify(ajanlar.IzinDegerlendirme.degerlendir(aktif_cid(), v["tarih"], v.get("baslangic"), v.get("bitis"), tur))


@bp.route("/api/asistan", methods=["POST"])
@calisan_gerekli
def asistan():
    soru = ((request.get_json(silent=True) or {}).get("soru") or "")
    soru = soru.strip()[:300] if isinstance(soru, str) else ""
    if not soru:
        return jsonify(metin="Bir soru yazar mısın?", kaynak=None)
    return jsonify(ajanlar.PolitikaAsistani.sor(aktif_cid(), soru))


@bp.route("/api/asistan/izin-al", methods=["POST"])
@calisan_gerekli
def asistan_izin():
    v = request.get_json(silent=True) or {}
    if not (tarih_mi(v.get("tarih")) and saat_mi(v.get("baslangic")) and saat_mi(v.get("bitis"))):
        return jsonify(durum="hata", mesaj="Tarih/saat hatalı."), 400
    elle_kullaniyor(aktif_cid())
    r = ajanlar.IzinDegerlendirme.olustur(aktif_cid(), v["tarih"], v["baslangic"], v["bitis"], "saatlik", "Asistan üzerinden")
    return jsonify(durum=r["durum"], mesaj={"otomatik_onay": "İzin onaylandı ✓", "beklemede": "Talep yöneticine gönderildi.",
                                            "reddedildi": "İzin alınamadı: " + r["oneri"]}[r["durum"]])


# ------------------------------------------------------------------ kiosk
@bp.route("/kiosk")
@bp.route("/kiosk/<int:sid>")
def kiosk(sid=1):
    s = kayit.sube(sid)
    if not s:
        return redirect(url_for("api.kiosk", sid=1))
    yetkili = guvenlik.kiosk_dogru(sid, request.cookies.get(guvenlik.KIOSK_CEREZ))
    if not yetkili:
        return render_template("kiosk_yetki.html", s=s, yonetici=yonetici_mi())
    return render_template("kiosk.html", s=s)


@bp.route("/kiosk/<int:sid>/yetkilendir", methods=["POST"])
@yonetici_gerekli
def kiosk_yetkilendir(sid):
    """Yönetici bu tarayıcıyı şubenin kiosku olarak yetkilendirir (QR'ı yalnızca bu cihaz alabilir)."""
    s = kayit.sube(sid)
    if not s:
        return redirect(url_for("yonetici.ayarlar"))
    ad = (request.form.get("ad") or "Giriş kiosku").strip()[:40]
    ham = guvenlik.kiosk_olustur(sid, ad)
    kayit.denetim("Yönetici", "kiosk_yetki", f"{s['ad']}: {ad}")
    yanit = redirect(url_for("api.kiosk", sid=sid))
    yanit.set_cookie(guvenlik.KIOSK_CEREZ, ham, max_age=3600 * 24 * 365, httponly=True, samesite="Strict", secure=request.is_secure)
    return yanit


@bp.route("/api/kiosk/<int:sid>")
def api_kiosk(sid):
    if not guvenlik.kiosk_dogru(sid, request.cookies.get(guvenlik.KIOSK_CEREZ)):
        return jsonify(hata="Bu cihaz kiosk olarak yetkilendirilmemiş."), 403
    p = qr.pencere_simdi()
    kod = qr.anahtar(sid, p)
    url = request.host_url.rstrip("/") + f"/q/{sid}/{p}/{kod}"
    return jsonify(svg=qr.svg(url), kalan=qr.kalan_sn(), kod=kod, url=url)
