"""Çalışan uygulaması (PWA)."""
from datetime import timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for

from core import ajanlar, db, kayit, kurallar, simulasyon, yogunluk
from core import saat as saatmod

from .ortak import aktif_cid, calisan_gerekli, elle_kullaniyor, onizleme_mi, pazartesi, saat_mi, sayi, tarih_mi

bp = Blueprint("calisan", __name__, url_prefix="/c")


@bp.before_request
@calisan_gerekli
def _yetki():
    return None


# ------------------------------------------------------------------ ÇALIŞAN (PWA)
def baglam():
    cid = aktif_cid()
    c = kayit.calisan(cid)
    s = kayit.sube(c["sube_id"])
    okunmamis = db.sorgu("SELECT COUNT(*) n FROM bildirim WHERE hedef=? AND okundu=0", (str(cid),), tek=True)["n"]
    return c, s, okunmamis


@bp.route("/")
def ana():
    simulasyon.tick()
    c, s, okunmamis = baglam()
    d = kayit.durum(c["id"])
    gm = kayit.gunluk_mola(c["id"])
    sira = kayit.mola_sirasi(c["id"]) if d["durum"] == "calisiyor" else None
    son_bildirim = db.sorgu("SELECT * FROM bildirim WHERE hedef=? AND okundu=0 ORDER BY id DESC LIMIT 1", (str(c["id"]),), tek=True)
    return render_template("calisan/ana.html", c=c, s=s, d=d, gm=gm, sira=sira, bakiye=kayit.izin_bakiyesi(c["id"]),
                           okunmamis=okunmamis, son_bildirim=son_bildirim, simdi=saatmod.simdi_dt(), aktif="ana")


@bp.route("/qr")
def qr():
    c, s, okunmamis = baglam()
    return render_template("calisan/qr.html", c=c, s=s, okunmamis=okunmamis, aktif="ana")


@bp.route("/vardiyam")
def vardiyam():
    c, s, okunmamis = baglam()
    pzt = pazartesi(request.args.get("hafta"))
    gunler = []
    toplam = 0
    for i in range(7):
        g = (pzt + timedelta(days=i)).isoformat()
        v = db.sorgu("SELECT * FROM vardiya WHERE calisan_id=? AND tarih=? AND yayinlandi=1", (c["id"], g), tek=True)
        iz = kayit.izinli_mi(c["id"], g)
        if v:
            toplam += kurallar.saat_farki(v["baslangic"], v["bitis"])
        gunler.append({"tarih": g, "v": v, "izin": iz, "not": yogunluk.ozel_gun_notu(g)})
    yeni = db.sorgu("SELECT * FROM bildirim WHERE hedef=? AND mesaj LIKE 'Yeni vardiya%' AND okundu=0 ORDER BY id DESC LIMIT 1", (str(c["id"]),), tek=True)
    arkadaslar = db.sorgu("SELECT * FROM calisan WHERE sube_id=? AND id!=? AND aktif=1 ORDER BY ad", (c["sube_id"], c["id"]))
    takaslar = db.sorgu("SELECT t.*, a.ad a_ad, b.ad b_ad FROM takas t JOIN calisan a ON a.id=t.isteyen_id JOIN calisan b ON b.id=t.hedef_id WHERE (t.isteyen_id=? OR t.hedef_id=?) ORDER BY t.zaman DESC LIMIT 5", (c["id"], c["id"]))
    bugun_v = kayit.bugunku_vardiya(c["id"])
    return render_template("calisan/vardiyam.html", c=c, s=s, okunmamis=okunmamis, gunler=gunler, toplam=toplam, pzt=pzt,
                           bugun=saatmod.bugun(), yeni=yeni, arkadaslar=arkadaslar, takaslar=takaslar, bugun_v=bugun_v,
                           gm=kayit.gunluk_mola(c["id"]), onceki=(pzt - timedelta(days=7)).isoformat(),
                           sonraki=(pzt + timedelta(days=7)).isoformat(), aktif="vardiyam")


@bp.route("/takas", methods=["POST"])
def takas():
    cid = aktif_cid()
    f = request.form
    hedef = sayi(f.get("hedef"))
    h = kayit.calisan(hedef) if hedef else None
    c = kayit.calisan(cid)
    if not (h and h["sube_id"] == c["sube_id"] and h["id"] != cid and tarih_mi(f.get("tarih")) and kayit.bugunku_vardiya(cid, f["tarih"])):
        flash("Takas isteği hatalı: arkadaşını ve kendi vardiya gününü seç.")
    elif db.sorgu("SELECT id FROM vardiya WHERE calisan_id=? AND tarih=?", (hedef, f["tarih"])):
        flash("Seçtiğin arkadaşının o gün zaten vardiyası var.")
    else:
        db.calistir("INSERT INTO takas(isteyen_id,hedef_id,tarih,mesaj,zaman) VALUES(?,?,?,?,?)", (cid, hedef, f["tarih"], (f.get("mesaj") or "")[:200], saatmod.simdi()))
        kayit.bildir(hedef, f"{kayit.ad_kisa(c)} {f['tarih'][5:]} vardiyasını seninle takas etmek istiyor.", "/c/bildirimler")
        flash("Takas isteği gönderildi.")
    return redirect(url_for("calisan.vardiyam"))


@bp.route("/takas/<int:tid>/<karar>", methods=["POST"])
def takas_karar(tid, karar):
    t = db.sorgu("SELECT * FROM takas WHERE id=? AND hedef_id=?", (tid, aktif_cid()), tek=True)
    if t:
        db.calistir("UPDATE takas SET durum=? WHERE id=?", ("kabul" if karar == "kabul" else "red", tid))
        if karar == "kabul":
            kayit.bildir("yonetici", "Vardiya takası onayını bekliyor", "/yonetici/vardiya")
        kayit.bildir(t["isteyen_id"], f"Takas isteğin {'kabul edildi, yönetici onayı bekleniyor' if karar == 'kabul' else 'reddedildi'}.", "/c/vardiyam")
    return redirect(url_for("calisan.bildirimler"))


@bp.route("/acil", methods=["POST"])
def acil():
    """Bugün gelemiyorum: hastalık bildirimi + boşalan vardiyaya teklif."""
    cid = aktif_cid()
    c = kayit.calisan(cid)
    t = saatmod.bugun()
    v = kayit.bugunku_vardiya(cid, t)
    elle_kullaniyor(cid)
    ajanlar.IzinDegerlendirme.olustur(cid, t, None, None, "hastalik", (request.form.get("gerekce") or "Hastalık")[:200])
    if v:
        tid = db.calistir("INSERT INTO vardiya_teklif(sube_id,tarih,baslangic,bitis,yerine_id,zaman) VALUES(?,?,?,?,?,?)",
                          (c["sube_id"], t, v["baslangic"], v["bitis"], cid, saatmod.simdi()))
        pzt = pazartesi(t)
        adaylar = []
        for a in db.sorgu("SELECT * FROM calisan WHERE sube_id=? AND id!=? AND aktif=1", (c["sube_id"], cid)):
            if kayit.bugunku_vardiya(a["id"], t):
                continue
            hafta = kayit.planli_saat(a["id"], pzt.isoformat(), (pzt + timedelta(days=6)).isoformat())
            fazla = hafta + kurallar.saat_farki(v["baslangic"], v["bitis"]) > kurallar.HAFTALIK_SINIR_SAAT
            adaylar.append((a, fazla))
        # Önce 45 saati aşmayacak olanlar; yoksa fazla mesai olacağı belirtilerek herkese
        uygun = [x for x in adaylar if not x[1]] or adaylar
        adaylar = [a for a, _ in uygun]
        for a, fazla in uygun:
            ek = " (Bu hafta 45 saati aşacağın için fazla mesai ücreti ödenir.)" if fazla else ""
            kayit.bildir(a["id"], f"Bugün {v['baslangic']}–{v['bitis']} vardiyası boşaldı ({c['rol']}). Alır mısın?{ek}", f"/c/bildirimler#teklif{tid}")
        kayit.bildir("yonetici", f"{kayit.ad_kisa(c)} bugün gelemiyor (hastalık). {len(adaylar)} çalışana vardiya teklifi gönderildi.", "/yonetici/vardiya")
        flash(f"Geçmiş olsun. Yöneticine haber verildi, vardiyan için {len(adaylar)} arkadaşına teklif gönderildi.")
    else:
        flash("Bugün vardiyan yok, yine de yöneticine bildirildi.")
    return redirect(url_for("calisan.ana"))


@bp.route("/teklif/<int:tid>/al", methods=["POST"])
def teklif_al(tid):
    cid = aktif_cid()
    t = db.sorgu("SELECT * FROM vardiya_teklif WHERE id=?", (tid,), tek=True)
    if not t or t["durum"] != "acik":
        flash("Bu vardiya başka bir arkadaşın tarafından alındı.")
    elif kayit.bugunku_vardiya(cid, t["tarih"]):
        flash("O gün zaten vardiyan var, bu teklifi alamazsın.")
    else:
        db.calistir("UPDATE vardiya_teklif SET durum='alindi', alan_id=? WHERE id=?", (cid, tid))
        db.calistir("INSERT OR REPLACE INTO vardiya(calisan_id,tarih,baslangic,bitis,yayinlandi) VALUES(?,?,?,?,1)", (cid, t["tarih"], t["baslangic"], t["bitis"]))
        c = kayit.calisan(cid)
        kayit.bildir("yonetici", f"{kayit.ad_kisa(c)} boşalan {t['baslangic']}–{t['bitis']} vardiyasını aldı.", "/yonetici/vardiya")
        kayit.denetim(kayit.ad_kisa(c), "vardiya_teklif_al", f"#{tid}")
        flash("Vardiyayı aldın, teşekkürler! Vardiyam sekmesine eklendi.")
    return redirect(url_for("calisan.vardiyam"))


@bp.route("/izin", methods=["GET", "POST"])
def izin():
    c, s, okunmamis = baglam()
    if request.method == "POST":
        f = request.form
        gunluk = f.get("tur") == "gunluk"
        if not tarih_mi(f.get("tarih")) or (not gunluk and not (saat_mi(f.get("baslangic")) and saat_mi(f.get("bitis")) and f["baslangic"] < f["bitis"])):
            flash("Tarih veya saat hatalı.")
            return redirect(url_for("calisan.izin"))
        elle_kullaniyor(c["id"])
        notu = (f.get("not") or "")[:200]
        if gunluk:
            r = ajanlar.IzinDegerlendirme.olustur(c["id"], f["tarih"], None, None, "gunluk", notu)
        else:
            r = ajanlar.IzinDegerlendirme.olustur(c["id"], f["tarih"], f["baslangic"], f["bitis"], "saatlik", notu)
        aciklama = r["oneri"]
        # Yerel LLM varsa kural motorunun kararını sade dille anlatır (karar değişmez, çelişki denetlenir)
        metin = ajanlar.llm_izin_aciklamasi(r, f["tarih"], f.get("baslangic"), f.get("bitis"))
        if metin:
            aciklama = metin
            db.calistir("UPDATE izin SET ajan_onerisi=?, gerekce_kaynagi='llm' WHERE id=?", (metin, r["id"]))
        mesaj = {"otomatik_onay": "İzin anında onaylandı! ", "beklemede": "Talebin yöneticine gönderildi. ", "reddedildi": "İzin alınamadı. "}[r["durum"]]
        flash(mesaj + aciklama)
        return redirect(url_for("calisan.izin", tarih=f["tarih"]))
    bugun = saatmod.simdi_dt().date()
    gunler = []
    for i in range(7):
        g = (bugun + timedelta(days=i)).isoformat()
        gunler.append({"tarih": g, "v": kayit.bugunku_vardiya(c["id"], g)})
    secili = request.args.get("tarih") if tarih_mi(request.args.get("tarih")) else None
    secili = secili or next((g["tarih"] for g in gunler if g["v"]), gunler[0]["tarih"])
    v = kayit.bugunku_vardiya(c["id"], secili)
    slotlar = []
    if v:
        b0, e0 = int(v["baslangic"][:2]), int(v["bitis"][:2])
        veri = yogunluk.gun_verisi(s["id"], secili)
        for h in range(b0, e0):
            gecmis = secili == bugun.isoformat() and h <= saatmod.simdi_dt().hour
            sk = yogunluk.saat_skoru(s, secili, h, haric=(c["id"],), veri=veri)
            slotlar.append({"saat": h, "seviye": sk["seviye"], "gecmis": gecmis, "personel": sk["personel"]})
    taleplerim = db.sorgu("SELECT * FROM izin WHERE calisan_id=? ORDER BY olusturma DESC LIMIT 6", (c["id"],))
    return render_template("calisan/izin.html", c=c, s=s, okunmamis=okunmamis, gunler=gunler, secili=secili, v=v, slotlar=slotlar,
                           bakiye=kayit.izin_bakiyesi(c["id"]), taleplerim=taleplerim, aktif="izin")


@bp.route("/asistan")
def asistan():
    c, s, okunmamis = baglam()
    return render_template("calisan/asistan.html", c=c, s=s, okunmamis=okunmamis, aktif="asistan")


@bp.route("/kayitlarim", methods=["GET", "POST"])
def kayitlarim():
    c, s, okunmamis = baglam()
    if request.method == "POST":
        konu, mesaj = (request.form.get("konu") or "").strip()[:100], (request.form.get("mesaj") or "").strip()[:500]
        if not konu or not mesaj:
            flash("Konu ve açıklama yaz.")
            return redirect(url_for("calisan.kayitlarim"))
        db.calistir("INSERT INTO itiraz(calisan_id,konu,mesaj,zaman) VALUES(?,?,?,?)", (c["id"], konu, mesaj, saatmod.simdi()))
        kayit.bildir("yonetici", f"{kayit.ad_kisa(c)} bir kayda itiraz etti: {konu}", "/yonetici/uyarilar")
        kayit.denetim(kayit.ad_kisa(c), "itiraz", konu)
        flash("İtirazın yöneticine iletildi.")
        return redirect(url_for("calisan.kayitlarim"))
    hareketler = db.sorgu("SELECT * FROM hareket WHERE calisan_id=? ORDER BY zaman DESC LIMIT 40", (c["id"],))
    molalar = db.sorgu("SELECT * FROM mola WHERE calisan_id=? ORDER BY baslangic DESC LIMIT 15", (c["id"],))
    itirazlar = db.sorgu("SELECT * FROM itiraz WHERE calisan_id=? ORDER BY zaman DESC LIMIT 5", (c["id"],))
    for m in molalar:
        if m["bitis"]:
            m["sure"] = round((saatmod.dt(m["bitis"]) - saatmod.dt(m["baslangic"])).total_seconds() / 60)
    return render_template("calisan/kayitlarim.html", c=c, s=s, okunmamis=okunmamis, hareketler=hareketler, molalar=molalar,
                           itirazlar=itirazlar, aktif="kayitlarim")


@bp.route("/bildirimler")
def bildirimler():
    c, s, okunmamis = baglam()
    bildirimler = db.sorgu("SELECT * FROM bildirim WHERE hedef=? ORDER BY id DESC LIMIT 25", (str(c["id"]),))
    if not onizleme_mi():
        db.calistir("UPDATE bildirim SET okundu=1 WHERE hedef=?", (str(c["id"]),))
    teklifler = db.sorgu("SELECT t.*, k.ad k_ad FROM vardiya_teklif t LEFT JOIN calisan k ON k.id=t.yerine_id WHERE t.sube_id=? AND t.durum='acik' AND t.yerine_id!=? "
                         "AND NOT EXISTS (SELECT 1 FROM vardiya v WHERE v.calisan_id=? AND v.tarih=t.tarih)", (c["sube_id"], c["id"], c["id"]))
    takaslar = db.sorgu("SELECT t.*, a.ad a_ad, a.soyad a_soyad FROM takas t JOIN calisan a ON a.id=t.isteyen_id WHERE t.hedef_id=? AND t.durum='bekliyor'", (c["id"],))
    return render_template("calisan/bildirimler.html", c=c, s=s, okunmamis=0, bildirimler=bildirimler, teklifler=teklifler,
                           takaslar=takaslar, aktif="bildirimler")


