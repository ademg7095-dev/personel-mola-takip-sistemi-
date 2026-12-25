"""Yönetici paneli."""
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from urllib.parse import quote

from flask import Blueprint, Response, abort, flash, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from core import ajanlar, db, guvenlik, kayit, kurallar, llm, simulasyon, yogunluk
from core import saat as saatmod

from .api import canli_ozet
from .giris import sifre_kontrol, yonetici_kaydet
from .ortak import (aktif_sube, kayit_bul, ondalik, pazartesi, saat_mi, sayi, tarih_mi, tarih_tr,
                    yonetici_gerekli)

bp = Blueprint("yonetici", __name__, url_prefix="/yonetici")
KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@bp.before_request
def _yetki():
    """Bu blueprint'teki bütün sayfalar yalnızca yöneticiye açıktır."""
    if session.get("rol") != "yonetici":
        if request.path.endswith(".json") or request.is_json:
            return jsonify(hata="Yönetici girişi gerekli."), 401
        return redirect(url_for("giris.giris"))
    return None


@bp.route("/sube/<int:sid>")

def sube_sec(sid):
    if kayit.sube(sid):
        session["sube_id"] = sid
    return redirect(request.referrer or url_for("yonetici.ana"))


@bp.route("/")

def ana():
    simulasyon.tick()
    s = aktif_sube()
    ozet = canli_ozet(s["id"])
    bekleyen = db.sorgu("SELECT i.*, c.ad, c.soyad FROM izin i JOIN calisan c ON c.id=i.calisan_id WHERE c.sube_id=? AND i.durum='beklemede' ORDER BY i.olusturma DESC", (s["id"],))
    uyarilar = db.sorgu("SELECT * FROM uyari WHERE sube_id=? AND cozuldu=0 ORDER BY zaman DESC LIMIT 4", (s["id"],))
    profil = yogunluk.gun_profili(s, saatmod.bugun())
    return render_template("yonetici/ana.html", ozet=ozet, bekleyen=bekleyen, uyarilar=uyarilar, profil=profil,
                           simdi_saat=saatmod.simdi_dt().hour)


@bp.route("/izinler")

def izinler():
    s = aktif_sube()
    filtre = request.args.get("filtre", "bekleyen")
    sql = "SELECT i.*, c.ad, c.soyad, c.rol FROM izin i JOIN calisan c ON c.id=i.calisan_id WHERE c.sube_id=?"
    if filtre == "bekleyen":
        sql += " AND i.durum='beklemede'"
    elif filtre == "otomatik":
        sql += " AND i.durum='otomatik_onay'"
    izinler = db.sorgu(sql + " ORDER BY i.olusturma DESC LIMIT 80", (s["id"],))
    sayilar = {x["durum"]: x["n"] for x in db.sorgu("SELECT i.durum, COUNT(*) n FROM izin i JOIN calisan c ON c.id=i.calisan_id WHERE c.sube_id=? GROUP BY i.durum", (s["id"],))}
    return render_template("yonetici/izinler.html", izinler=izinler, filtre=filtre, sayilar=sayilar)


@bp.route("/izin/<int:iid>/<karar>", methods=["POST"])

def izin_karar(iid, karar):
    if karar not in ("onay", "red", "oner"):
        abort(400)
    i = kayit_bul("SELECT * FROM izin WHERE id=?", (iid,))
    c = kayit.calisan(i["calisan_id"])
    if i["durum"] != "beklemede":
        flash("Bu talep için karar zaten verilmiş.")
        return redirect(request.referrer or url_for("yonetici.izinler"))
    if karar == "oner":
        alt = ajanlar.IzinDegerlendirme.alternatif_bul(c["id"], i["tarih"], kurallar.saat_farki(i["baslangic"] or "08:00", i["bitis"] or "10:00"))
        if alt:
            db.calistir("UPDATE izin SET durum='reddedildi', yonetici_karari='red', karar_kaynagi='yonetici' WHERE id=?", (iid,))
            kayit.bildir(c["id"], f"Yöneticin {i['tarih'][5:]} {i['baslangic']}–{i['bitis']} yerine {alt['etiket']} saatini önerdi. İzin al ekranından bu saati seçebilirsin.", "/c/izin?tarih=" + alt["tarih"])
            flash(f"{kayit.ad_kisa(c)} için {alt['etiket']} önerildi.")
        else:
            flash("Uygun alternatif saat bulunamadı.")
        kayit.denetim("Yönetici", "izin_oneri", f"#{iid}")
        return redirect(request.referrer or url_for("yonetici.izinler"))
    yeni = "onaylandi" if karar == "onay" else "reddedildi"
    db.calistir("UPDATE izin SET durum=?, yonetici_karari=?, karar_kaynagi='yonetici' WHERE id=?", (yeni, "onay" if karar == "onay" else "red", iid))
    kayit.bildir(c["id"], f"{i['tarih'][5:]} {i['baslangic'] or ''}–{i['bitis'] or ''} izin talebin {'onaylandı' if karar == 'onay' else 'reddedildi'}.", "/c/izin")
    kayit.denetim("Yönetici", "izin_karari", f"#{iid} {kayit.ad_kisa(c)} → {yeni} (ajan: {i['ajan_karari']})")
    flash(f"{kayit.ad_kisa(c)} izni {'onaylandı' if karar == 'onay' else 'reddedildi'}.")
    return redirect(request.referrer or url_for("yonetici.izinler"))


@bp.route("/vardiya")

def vardiya():
    s = aktif_sube()
    pzt = pazartesi(request.args.get("hafta"))
    gunler = [(pzt + timedelta(days=i)).isoformat() for i in range(7)]
    calisanlar = db.sorgu("SELECT * FROM calisan WHERE sube_id=? AND aktif=1 ORDER BY CASE rol WHEN 'Kasa' THEN 1 WHEN 'Reyon' THEN 2 ELSE 3 END, ad", (s["id"],))
    vs = db.sorgu("SELECT v.* FROM vardiya v JOIN calisan c ON c.id=v.calisan_id WHERE c.sube_id=? AND v.tarih BETWEEN ? AND ?", (s["id"], gunler[0], gunler[-1]))
    izinler = db.sorgu("SELECT i.* FROM izin i JOIN calisan c ON c.id=i.calisan_id WHERE c.sube_id=? AND i.tarih BETWEEN ? AND ? AND i.durum IN ('otomatik_onay','onaylandi')", (s["id"], gunler[0], gunler[-1]))
    tablo = {}
    for v in vs:
        tablo[(v["calisan_id"], v["tarih"])] = v
    izin_t = {}
    for i in izinler:
        izin_t.setdefault((i["calisan_id"], i["tarih"]), []).append(i)
    saat_t = {c["id"]: sum(kurallar.saat_farki(v["baslangic"], v["bitis"]) for v in vs if v["calisan_id"] == c["id"]) for c in calisanlar}
    kisi = []
    for g in gunler:
        n = sum(1 for v in vs if v["tarih"] == g)
        kisi.append(n)
    taslak = any(not v["yayinlandi"] for v in vs)
    kontroller = kurallar.vardiya_kontrolleri(vs, calisanlar, s)
    takaslar = db.sorgu("SELECT t.*, a.ad a_ad, a.soyad a_soyad, b.ad b_ad, b.soyad b_soyad FROM takas t JOIN calisan a ON a.id=t.isteyen_id JOIN calisan b ON b.id=t.hedef_id WHERE a.sube_id=? AND t.durum IN ('kabul','bekliyor') ORDER BY t.zaman DESC", (s["id"],))
    teklifler = db.sorgu("SELECT * FROM vardiya_teklif WHERE sube_id=? ORDER BY zaman DESC LIMIT 5", (s["id"],))
    return render_template("yonetici/vardiya.html", gunler=gunler, calisanlar=calisanlar, tablo=tablo, izin_t=izin_t, saat_t=saat_t,
                           kisi=kisi, kontroller=kontroller, taslak=taslak, pzt=pzt, onceki=(pzt - timedelta(days=7)).isoformat(),
                           sonraki=(pzt + timedelta(days=7)).isoformat(), bugun=saatmod.bugun(), takaslar=takaslar, teklifler=teklifler,
                           ad={c["id"]: kayit.ad_kisa(c) for c in db.sorgu("SELECT * FROM calisan")})


@bp.route("/vardiya/ekle", methods=["POST"])

def vardiya_ekle():
    f = request.form
    cid = sayi(f.get("calisan"))
    c = kayit.calisan(cid) if cid else None
    if not (c and c["sube_id"] == aktif_sube()["id"] and tarih_mi(f.get("tarih")) and saat_mi(f.get("baslangic")) and saat_mi(f.get("bitis"))):
        flash("Vardiya bilgileri eksik veya hatalı.")
        return redirect(url_for("yonetici.vardiya"))
    if f.get("bitis") <= f.get("baslangic"):
        flash("Bitiş saati başlangıçtan sonra olmalı.")
    else:
        db.calistir("INSERT OR REPLACE INTO vardiya(calisan_id,tarih,baslangic,bitis,yayinlandi) VALUES(?,?,?,?,0)",
                    (cid, f["tarih"], f["baslangic"], f["bitis"]))
        kayit.denetim("Yönetici", "vardiya_ekle", f"{f['calisan']} {f['tarih']} {f['baslangic']}-{f['bitis']}")
        flash("Vardiya eklendi. Çalışanlara gitmesi için planı yayınla.")
    return redirect(url_for("yonetici.vardiya", hafta=pazartesi(f["tarih"]).isoformat()))


@bp.route("/vardiya/sil", methods=["POST"])

def vardiya_sil():
    f = request.form
    if not (sayi(f.get("calisan")) and tarih_mi(f.get("tarih"))):
        abort(400)
    db.calistir("DELETE FROM vardiya WHERE calisan_id=? AND tarih=? AND calisan_id IN (SELECT id FROM calisan WHERE sube_id=?)",
                (sayi(f.get("calisan")), f["tarih"], aktif_sube()["id"]))
    kayit.denetim("Yönetici", "vardiya_sil", f"{f['calisan']} {f['tarih']}")
    flash("Vardiya silindi.")
    return redirect(url_for("yonetici.vardiya", hafta=pazartesi(f["tarih"]).isoformat()))


@bp.route("/vardiya/kopyala", methods=["POST"])

def vardiya_kopyala():
    s = aktif_sube()
    pzt = pazartesi(request.form.get("hafta"))
    onceki = pzt - timedelta(days=7)
    vs = db.sorgu("SELECT v.* FROM vardiya v JOIN calisan c ON c.id=v.calisan_id WHERE c.sube_id=? AND v.tarih BETWEEN ? AND ?",
                  (s["id"], onceki.isoformat(), (onceki + timedelta(days=6)).isoformat()))
    db.calistir("DELETE FROM vardiya WHERE tarih BETWEEN ? AND ? AND calisan_id IN (SELECT id FROM calisan WHERE sube_id=?)",
                (pzt.isoformat(), (pzt + timedelta(days=6)).isoformat(), s["id"]))
    db.coklu("INSERT INTO vardiya(calisan_id,tarih,baslangic,bitis,yayinlandi) VALUES(?,?,?,?,0)",
             [(v["calisan_id"], (datetime.strptime(v["tarih"], "%Y-%m-%d").date() + timedelta(days=7)).isoformat(), v["baslangic"], v["bitis"]) for v in vs])
    kayit.denetim("Yönetici", "vardiya_kopyala", f"{onceki} → {pzt}")
    flash(f"Geçen haftanın {len(vs)} vardiyası kopyalandı (taslak).")
    return redirect(url_for("yonetici.vardiya", hafta=pzt.isoformat()))


@bp.route("/vardiya/yayinla", methods=["POST"])

def vardiya_yayinla():
    s = aktif_sube()
    pzt = pazartesi(request.form.get("hafta"))
    bit = (pzt + timedelta(days=6)).isoformat()
    kisiler = db.sorgu("SELECT DISTINCT v.calisan_id FROM vardiya v JOIN calisan c ON c.id=v.calisan_id WHERE c.sube_id=? AND v.tarih BETWEEN ? AND ? AND v.yayinlandi=0",
                       (s["id"], pzt.isoformat(), bit))
    db.calistir("UPDATE vardiya SET yayinlandi=1 WHERE tarih BETWEEN ? AND ? AND calisan_id IN (SELECT id FROM calisan WHERE sube_id=?)", (pzt.isoformat(), bit, s["id"]))
    for k in kisiler:
        kayit.bildir(k["calisan_id"], f"Yeni vardiya yayınlandı: {tarih_tr(pzt.isoformat())} haftası. Vardiyam sekmesinden bakabilirsin.", "/c/vardiyam")
    kayit.denetim("Yönetici", "vardiya_yayinla", f"{pzt} haftası, {len(kisiler)} kişiye bildirim")
    flash(f"Plan yayınlandı, {len(kisiler)} çalışana bildirim gönderildi.")
    return redirect(url_for("yonetici.vardiya", hafta=pzt.isoformat()))


@bp.route("/takas/<int:tid>/<karar>", methods=["POST"])

def takas_karar(tid, karar):
    t = kayit_bul("SELECT * FROM takas WHERE id=?", (tid,))
    if karar == "onay" and t["durum"] == "kabul":
        v = db.sorgu("SELECT * FROM vardiya WHERE calisan_id=? AND tarih=?", (t["isteyen_id"], t["tarih"]), tek=True)
        if v:
            db.calistir("DELETE FROM vardiya WHERE id=?", (v["id"],))
            db.calistir("INSERT OR REPLACE INTO vardiya(calisan_id,tarih,baslangic,bitis,yayinlandi) VALUES(?,?,?,?,1)", (t["hedef_id"], t["tarih"], v["baslangic"], v["bitis"]))
        db.calistir("UPDATE takas SET durum='onaylandi' WHERE id=?", (tid,))
        for k in (t["isteyen_id"], t["hedef_id"]):
            kayit.bildir(k, f"{t['tarih'][5:]} vardiya takası yönetici tarafından onaylandı.", "/c/vardiyam")
        flash("Takas onaylandı, vardiya planı güncellendi.")
    else:
        db.calistir("UPDATE takas SET durum='red' WHERE id=?", (tid,))
        kayit.bildir(t["isteyen_id"], f"{t['tarih'][5:]} vardiya takası reddedildi.", "/c/vardiyam")
        flash("Takas reddedildi.")
    kayit.denetim("Yönetici", "takas", f"#{tid} {karar}")
    return redirect(url_for("yonetici.vardiya", hafta=pazartesi(t["tarih"]).isoformat()))


@bp.route("/takvim")

def takvim():
    s = aktif_sube()
    pzt = pazartesi(request.args.get("hafta"))
    isi = yogunluk.hafta_isi(s, pzt)
    sonraki = pzt + timedelta(days=7)
    tahmin = yogunluk.ihtiyac_tahmini(s, sonraki)
    return render_template("yonetici/takvim.html", isi=isi, pzt=pzt, tahmin=tahmin, sonraki=sonraki.isoformat(),
                           onceki=(pzt - timedelta(days=7)).isoformat(), bugun=saatmod.bugun(), saatler=yogunluk.SAATLER)


@bp.route("/uyarilar")

def uyarilar():
    s = aktif_sube()
    acik = db.sorgu("SELECT * FROM uyari WHERE sube_id=? AND cozuldu=0 ORDER BY zaman DESC", (s["id"],))
    gecmis = db.sorgu("SELECT * FROM uyari WHERE sube_id=? AND cozuldu=1 ORDER BY zaman DESC LIMIT 30", (s["id"],))
    itirazlar = db.sorgu("SELECT i.*, c.ad, c.soyad FROM itiraz i JOIN calisan c ON c.id=i.calisan_id WHERE c.sube_id=? ORDER BY i.durum='acik' DESC, i.zaman DESC LIMIT 20", (s["id"],))
    supheli = db.sorgu("SELECT h.*, c.ad, c.soyad FROM hareket h JOIN calisan c ON c.id=h.calisan_id WHERE c.sube_id=? AND h.durum IN ('inceleme','reddedildi') ORDER BY h.zaman DESC LIMIT 20", (s["id"],))
    denetim = db.sorgu("SELECT * FROM denetim ORDER BY id DESC LIMIT 40")
    db.calistir("UPDATE bildirim SET okundu=1 WHERE hedef='yonetici'")
    bildirimler = db.sorgu("SELECT * FROM bildirim WHERE hedef='yonetici' ORDER BY id DESC LIMIT 15")
    return render_template("yonetici/uyarilar.html", acik=acik, gecmis=gecmis, itirazlar=itirazlar, supheli=supheli,
                           denetim=denetim, bildirimler=bildirimler)


@bp.route("/uyari/<int:uid>/coz", methods=["POST"])

def uyari_coz(uid):
    db.calistir("UPDATE uyari SET cozuldu=1 WHERE id=?", (uid,))
    kayit.denetim("Yönetici", "uyari_incelendi", f"#{uid}")
    return redirect(request.referrer or url_for("yonetici.uyarilar"))


@bp.route("/kayit/<int:hid>/<karar>", methods=["POST"])

def kayit_karar(hid, karar):
    kayit_bul("SELECT id FROM hareket WHERE id=?", (hid,))
    yeni = "normal" if karar == "onay" else "reddedildi"
    db.calistir("UPDATE hareket SET durum=?, notlar=COALESCE(notlar,'') || ' · yönetici: ' || ? WHERE id=?", (yeni, "düzeltildi" if karar == "onay" else "reddedildi", hid))
    kayit.denetim("Yönetici", "kayit_duzeltme", f"hareket #{hid} → {yeni}")
    flash("Kayıt güncellendi.")
    return redirect(request.referrer or url_for("yonetici.uyarilar"))


@bp.route("/itiraz/<int:iid>/<karar>", methods=["POST"])

def itiraz_karar(iid, karar):
    if karar not in ("kabul", "red"):
        abort(400)
    i = kayit_bul("SELECT * FROM itiraz WHERE id=?", (iid,))
    yanit = (request.form.get("yanit") or "")[:300] or ("Kaydın düzeltildi." if karar == "kabul" else "Kayıt doğru, itiraz reddedildi.")
    db.calistir("UPDATE itiraz SET durum=?, yanit=? WHERE id=?", (karar, yanit, iid))
    kayit.bildir(i["calisan_id"], f"İtirazın {'kabul edildi' if karar == 'kabul' else 'reddedildi'}: {yanit}", "/c/kayitlarim")
    kayit.denetim("Yönetici", "itiraz", f"#{iid} → {karar}")
    return redirect(url_for("yonetici.uyarilar"))


@bp.route("/raporlar")

def raporlar():
    s = aktif_sube()
    r = ajanlar.RaporAjani.haftalik(s["id"])
    karsilastirma = []
    pzt = pazartesi()
    for sb in db.sorgu("SELECT * FROM sube"):
        o = ajanlar.RaporAjani.hafta_ozet(sb["id"], pzt - timedelta(days=7))
        o["ad"] = sb["ad"]
        o["personel"] = db.sorgu("SELECT COUNT(*) n FROM calisan WHERE sube_id=?", (sb["id"],), tek=True)["n"]
        karsilastirma.append(o)
    # Günlük mola grafiği (son 7 gün)
    gunluk = []
    for k in range(6, -1, -1):
        t = (saatmod.simdi_dt().date() - timedelta(days=k)).isoformat()
        ms = db.sorgu("SELECT m.* FROM mola m JOIN calisan c ON c.id=m.calisan_id WHERE c.sube_id=? AND m.tarih=? AND m.bitis IS NOT NULL", (s["id"], t))
        asim = sum(1 for m in ms if (saatmod.dt(m["bitis"]) - saatmod.dt(m["baslangic"])).total_seconds() > m["hak_dk"] * 60 + 30)
        gunluk.append({"tarih": t, "toplam": len(ms), "asim": asim})
    return render_template("yonetici/raporlar.html", r=r, karsilastirma=karsilastirma, gunluk=gunluk)


@bp.route("/raporlar/puantaj.csv")

def puantaj():
    s = aktif_sube()
    pzt = pazartesi() - timedelta(days=7)
    gunler = [(pzt + timedelta(days=i)).isoformat() for i in range(7)]
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Çalışan", "Rol"] + [tarih_tr(g) for g in gunler] + ["Toplam saat", "Fazla mesai (saat)", "Mola aşımı"])
    for c in db.sorgu("SELECT * FROM calisan WHERE sube_id=? ORDER BY ad", (s["id"],)):
        satir = [f'{c["ad"]} {c["soyad"]}', c["rol"]]
        toplam = 0
        for g in gunler:
            h = kayit.calisma_saati(c["id"], g, g)
            toplam += h
            satir.append(f"{h:.1f}".replace(".", ",") if h else "-")
        asim = sum(1 for m in db.sorgu("SELECT * FROM mola WHERE calisan_id=? AND tarih BETWEEN ? AND ? AND bitis IS NOT NULL", (c["id"], gunler[0], gunler[-1]))
                   if (saatmod.dt(m["bitis"]) - saatmod.dt(m["baslangic"])).total_seconds() > m["hak_dk"] * 60 + 30)
        satir += [f"{toplam:.1f}".replace(".", ","), f"{max(0, toplam - 45):.1f}".replace(".", ","), asim]
        w.writerow(satir)
    kayit.denetim("Yönetici", "puantaj_indir", f"{s['ad']} {pzt}")
    ad = quote(f"puantaj_{s['ad']}_{pzt}.csv")
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=puantaj_sube{s['id']}_{pzt}.csv; filename*=UTF-8''{ad}"})


@bp.route("/degerlendirme")
def degerlendirme():
    return render_template("yonetici/degerlendirme.html", d=ajanlar.degerlendirme(), llm_durum=llm.durum())


def _calistir(komut, sure):
    """Testleri ayrı bir süreçte, geçici bir veritabanıyla çalıştırır (canlı veriye dokunmaz)."""
    gecici = tempfile.mkdtemp(prefix="mola_test_")
    ortam = dict(os.environ, MOLA_DB=os.path.join(gecici, "test.db"), MOLA_TARAYICI="0", PYTHONIOENCODING="utf-8")
    try:
        r = subprocess.run([sys.executable] + komut, cwd=KOK, env=ortam, capture_output=True, text=True, timeout=sure, encoding="utf-8")
        return r.returncode == 0, (r.stdout + r.stderr)[-3000:]
    except subprocess.TimeoutExpired:
        return False, "Zaman aşımı."


@bp.route("/degerlendirme/calistir", methods=["POST"])
def degerlendirme_calistir():
    hangi = request.form.get("test")
    if hangi == "saldiri":
        ok, cikti = _calistir(["-m", "unittest", "tests.test_saldiri"], 600)
    elif hangi == "politika":
        ok, cikti = _calistir(["degerlendir.py"], 1800)
    else:
        abort(400)
    kayit.denetim("Yönetici", "test_calistir", f"{hangi}: {'başarılı' if ok else 'hata'}")
    flash(("Test tamamlandı." if ok else "Test bitti ama hata/başarısız senaryo var, ayrıntı aşağıda.") )
    session["test_cikti"] = cikti[-1500:]
    return redirect(url_for("yonetici.degerlendirme"))


@bp.route("/kor-test", methods=["GET", "POST"])
def kor_test():
    """Kör test: yönetici, ajan önerisini görmeden senaryolara karar verir."""
    senaryolar = ajanlar.izin_senaryolari()
    if request.method == "POST":
        kim = (request.form.get("degerlendiren") or "").strip()[:40]
        if not kim:
            flash("Değerlendirenin adını (ya da rumuzunu) yaz.")
            return redirect(url_for("yonetici.kor_test"))
        n = 0
        for sn in senaryolar:
            k = request.form.get(f"s{sn['id']}")
            if k in ("onay", "red"):
                db.calistir("INSERT OR REPLACE INTO kor_karar(senaryo_id,degerlendiren,karar,zaman) VALUES(?,?,?,?)",
                            (sn["id"], kim, k, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                n += 1
        kayit.denetim("Yönetici", "kor_test", f"{kim}: {n} karar")
        flash(f"{n} karar kaydedildi. Sonuçlar Değerlendirme sayfasında.")
        return redirect(url_for("yonetici.degerlendirme"))
    return render_template("yonetici/kor_test.html", senaryolar=senaryolar)


@bp.route("/kor-test/sil", methods=["POST"])
def kor_test_sil():
    db.calistir("DELETE FROM kor_karar")
    kayit.denetim("Yönetici", "kor_test_sil", "")
    flash("Kör test kararları silindi.")
    return redirect(url_for("yonetici.degerlendirme"))


@bp.route("/ayarlar", methods=["GET", "POST"])
def ayarlar():
    s = aktif_sube()
    if request.method == "POST":
        f = request.form
        mp, km, gf = sayi(f.get("min_personel"), None, 1, 50), sayi(f.get("kasa_min"), None, 0, 20), sayi(f.get("geofence_m"), None, 20, 5000)
        ucret = sayi(f.get("saatlik_ucret"), None, 1, 100000)
        if None in (mp, km, gf, ucret):
            flash("Ayarlar kaydedilmedi: değerlerden biri hatalı.")
            return redirect(url_for("yonetici.ayarlar"))
        db.calistir("UPDATE sube SET min_personel=?, kasa_min=?, geofence_m=? WHERE id=?", (mp, km, gf, s["id"]))
        db.ayar_yaz("saatlik_ucret", ucret)
        db.ayar_yaz("otomatik_onay", "1" if f.get("otomatik_onay") else "0")
        db.ayar_yaz("konum_zorunlu", "1" if f.get("konum_zorunlu") else "0")
        db.ayar_yaz("llm_acik", "1" if f.get("llm_acik") else "0")
        url = (f.get("ollama_url") or "").strip()
        if url.startswith("http://") or url.startswith("https://"):
            db.ayar_yaz("ollama_url", url[:100])
        for k in ("llm_model", "gomme_model"):
            v = (f.get(k) or "").strip()
            if v and all(ch.isalnum() or ch in ".:-_/" for ch in v):
                db.ayar_yaz(k, v[:60])
        llm.durum(zorla=True)
        kayit.denetim("Yönetici", "ayarlar", json.dumps({k: v for k, v in f.items()}, ensure_ascii=False)[:300])
        flash("Ayarlar kaydedildi.")
        return redirect(url_for("yonetici.ayarlar"))
    kiosklar = db.sorgu("SELECT * FROM kiosk WHERE aktif=1 ORDER BY sube_id, id")
    return render_template("yonetici/ayarlar.html", s=s, ucret=db.ayar_al("saatlik_ucret", "150"), kullanici=db.ayar_al("yonetici_kullanici"),
                           otomatik_onay=db.ayar_al("otomatik_onay", "1") == "1", konum_zorunlu=db.ayar_al("konum_zorunlu", "1") == "1",
                           llm_ayar=llm.ayarlar(), llm_durum=llm.durum(), kiosklar=kiosklar, varsayimlar=yogunluk.varsayimlar(),
                           subeler_ad={x["id"]: x["ad"] for x in db.sorgu("SELECT * FROM sube")})


@bp.route("/sube-konum", methods=["POST"])
def sube_konum():
    """Şubenin konumunu yöneticinin o an bulunduğu yerden ayarlar (tarayıcı konumu)."""
    v = request.get_json(silent=True) or {}
    lat, lon = ondalik(v.get("lat")), ondalik(v.get("lon"))
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return jsonify(ok=False, mesaj="Konum alınamadı."), 400
    s = aktif_sube()
    db.calistir("UPDATE sube SET enlem=?, boylam=? WHERE id=?", (lat, lon, s["id"]))
    kayit.denetim("Yönetici", "sube_konum", f"{s['ad']}: {lat:.5f},{lon:.5f}")
    return jsonify(ok=True, mesaj=f"{s['ad']} şubesinin konumu güncellendi.")


@bp.route("/kiosk/<int:kid>/iptal", methods=["POST"])
def kiosk_iptal(kid):
    db.calistir("UPDATE kiosk SET aktif=0 WHERE id=?", (kid,))
    kayit.denetim("Yönetici", "kiosk_iptal", f"#{kid}")
    flash("Kiosk yetkisi kaldırıldı.")
    return redirect(url_for("yonetici.ayarlar"))


@bp.route("/tema", methods=["POST"])
def tema_degistir():
    tema = "koyu" if request.form.get("tema") == "koyu" else "acik"
    db.ayar_yaz("tema", tema)
    kayit.denetim("Yönetici", "tema", tema)
    flash("Koyu tema açıldı." if tema == "koyu" else "Açık tema açıldı.")
    return redirect(url_for("yonetici.ayarlar"))


@bp.route("/sifre", methods=["POST"])
def sifre_degistir():
    f = request.form
    hata = None
    if not check_password_hash(db.ayar_al("yonetici_sifre"), f.get("eski") or ""):
        hata = "Mevcut şifre hatalı."
    else:
        hata = sifre_kontrol(f.get("yeni") or "", f.get("yeni2") or "")
    if hata:
        flash(hata)
    else:
        yonetici_kaydet((f.get("kullanici") or "").strip() or db.ayar_al("yonetici_kullanici"), generate_password_hash(f["yeni"]))
        kayit.denetim("Yönetici", "sifre_degisti", "")
        flash("Kullanıcı adı ve şifre güncellendi.")
    return redirect(url_for("yonetici.ayarlar"))


KORUNAN_AYARLAR = ("yonetici_kullanici", "yonetici_sifre", "tema", "otomatik_onay", "konum_zorunlu",
                   "llm_acik", "ollama_url", "llm_model", "gomme_model")


@bp.route("/sifirla", methods=["POST"])
def sifirla():
    sakla = {k: db.ayar_al(k) for k in KORUNAN_AYARLAR}
    kiosklar = db.sorgu("SELECT * FROM kiosk WHERE aktif=1")
    kor = db.sorgu("SELECT * FROM kor_karar")
    simulasyon.kur()
    for k, v in sakla.items():
        if v is not None:
            db.ayar_yaz(k, v)
    for k in kiosklar:  # kiosk yetkileri ve kör test kararları demo verisinden bağımsızdır, korunur
        db.calistir("INSERT INTO kiosk(sube_id,anahtar_hash,ad,olusturma,aktif) VALUES(?,?,?,?,1)", (k["sube_id"], k["anahtar_hash"], k["ad"], k["olusturma"]))
    for k in kor:
        db.calistir("INSERT INTO kor_karar(senaryo_id,degerlendiren,karar,zaman) VALUES(?,?,?,?)", (k["senaryo_id"], k["degerlendiren"], k["karar"], k["zaman"]))
    session.update(rol="yonetici", sube_id=1)
    session.pop("onizleme_cid", None)
    flash("Demo verisi baştan oluşturuldu. Çalışanların yeni ilk giriş kodları Personel sayfasında.")
    return redirect(url_for("yonetici.ana"))


# ------------------------------------------------------------------ personel ve hesaplar
@bp.route("/personel")
def personel():
    s = aktif_sube()
    liste = db.sorgu("SELECT * FROM calisan WHERE sube_id=? ORDER BY aktif DESC, CAST(no AS INTEGER)", (s["id"],))
    import time
    return render_template("yonetici/personel.html", liste=liste, s=s, now_ts=time.time())


@bp.route("/personel/ekle", methods=["POST"])
def personel_ekle():
    s = aktif_sube()
    f = request.form
    # Yalnızca harf, boşluk, '-' ve '.' kabul edilir (isimler sayfalarda JavaScript ile de gösterildiği için)
    temiz = lambda x: "".join(ch for ch in (x or "") if ch.isalpha() or ch in " -.").strip()[:30]
    ad, soyad = temiz(f.get("ad")), temiz(f.get("soyad"))
    rol = f.get("rol") if f.get("rol") in ("Kasa", "Reyon", "Depo") else None
    giris = f.get("ise_giris") if tarih_mi(f.get("ise_giris")) else saatmod.bugun()
    if not (ad and soyad and rol):
        flash("Ad, soyad ve görev gerekli.")
        return redirect(url_for("yonetici.personel"))
    cid = db.calistir("INSERT INTO calisan(sube_id,ad,soyad,rol,ise_giris,ilk_kod) VALUES(?,?,?,?,?,?)",
                      (s["id"], ad, soyad, rol, giris, guvenlik.yeni_ilk_kod()))
    db.calistir("UPDATE calisan SET no=? WHERE id=?", (str(1000 + cid), cid))
    kayit.denetim("Yönetici", "personel_ekle", f"{ad} {soyad[:1]}. ({rol})")
    flash(f"{ad} {soyad} eklendi. Çalışan no: {1000 + cid}. İlk giriş kodu listede görünüyor.")
    return redirect(url_for("yonetici.personel"))


@bp.route("/personel/<int:cid>/<islem>", methods=["POST"])
def personel_islem(cid, islem):
    c = kayit_bul("SELECT * FROM calisan WHERE id=?", (cid,))
    ad = kayit.ad_kisa(c)
    if islem == "pin-sifirla":
        kod = guvenlik.pin_sifirla(cid)
        flash(f"{ad} için yeni ilk giriş kodu: {kod}. Çalışan bu kodla girip yeni PIN belirleyecek.")
    elif islem == "cihaz-sifirla":
        guvenlik.cihaz_sifirla(cid)
        flash(f"{ad} hesabının telefon bağlantısı kaldırıldı. Bir sonraki girişte yeni telefonu bağlanacak.")
    elif islem == "kilit-ac":
        db.calistir("UPDATE calisan SET hatali_deneme=0, kilit_bitis=NULL WHERE id=?", (cid,))
        flash(f"{ad} hesabının kilidi açıldı.")
    elif islem in ("pasif", "aktif"):
        db.calistir("UPDATE calisan SET aktif=? WHERE id=?", (1 if islem == "aktif" else 0, cid))
        flash(f"{ad} {'yeniden aktif' if islem == 'aktif' else 'pasif'} yapıldı.")
    else:
        abort(400)
    kayit.denetim("Yönetici", "personel_" + islem.replace("-", "_"), ad)
    return redirect(url_for("yonetici.personel"))


@bp.route("/izin/<int:iid>/geri-al", methods=["POST"])
def izin_geri_al(iid):
    """Otomatik onaylanan bir izni yönetici geri alabilir (nihai karar insanda)."""
    i = kayit_bul("SELECT * FROM izin WHERE id=?", (iid,))
    if i["durum"] != "otomatik_onay":
        flash("Yalnızca otomatik onaylanan izinler geri alınabilir.")
        return redirect(request.referrer or url_for("yonetici.izinler"))
    neden = (request.form.get("neden") or "Yönetici kararı").strip()[:200]
    db.calistir("UPDATE izin SET durum='iptal', yonetici_karari='red', karar_kaynagi='yonetici' WHERE id=?", (iid,))
    c = kayit.calisan(i["calisan_id"])
    kayit.bildir(c["id"], f"{i['tarih'][5:]} {i['baslangic'] or ''}–{i['bitis'] or ''} otomatik onaylanan iznin yöneticin tarafından geri alındı: {neden}", "/c/izin")
    kayit.denetim("Yönetici", "izin_geri_al", f"#{iid} {kayit.ad_kisa(c)}: {neden}")
    flash(f"{kayit.ad_kisa(c)} için otomatik onay geri alındı, çalışana bildirildi.")
    return redirect(request.referrer or url_for("yonetici.izinler", filtre="otomatik"))


@bp.route("/raporlar/ozet", methods=["POST"])
def rapor_ozet():
    """Haftalık raporun LLM ile yazılmış özeti (sayı tutarlılık denetimiyle)."""
    r = ajanlar.RaporAjani.haftalik(aktif_sube()["id"])
    o = ajanlar.llm_rapor_ozeti(r)
    if o is None:
        return jsonify(ok=False, mesaj="Yerel yapay zekâ (Ollama) çalışmıyor; rapor kural tabanlı metinle gösteriliyor.")
    return jsonify(ok=bool(o.get("metin")), **o)


@bp.route("/harita")

def harita():
    return render_template("yonetici/harita.html")


@bp.route("/calisan-ekrani")

def calisan_onizleme():
    s = aktif_sube()
    calisanlar = db.sorgu("SELECT * FROM calisan WHERE sube_id=? AND aktif=1 ORDER BY ad", (s["id"],))
    ids = {c["id"] for c in calisanlar}
    cid = sayi(request.args.get("cid"))
    cid = cid if cid in ids else calisanlar[0]["id"]
    session["onizleme_cid"] = cid
    return render_template("yonetici/calisan_onizleme.html", calisanlar=calisanlar, cid=cid)


@bp.route("/bildirimler.json")

def bildirim_json():
    return jsonify(db.sorgu("SELECT * FROM bildirim WHERE hedef='yonetici' ORDER BY id DESC LIMIT 10"))


