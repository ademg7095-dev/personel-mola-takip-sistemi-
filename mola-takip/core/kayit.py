"""Giriş-çıkış, mola ve bakiye işlemleri (Workflow katmanı)."""
from datetime import datetime, timedelta, date

from . import db, kurallar, yogunluk, saat as saatmod


def calisan(cid):
    return db.sorgu("SELECT * FROM calisan WHERE id=?", (cid,), tek=True)


def sube(sid):
    return db.sorgu("SELECT * FROM sube WHERE id=?", (sid,), tek=True)


def ad_kisa(c):
    return f'{c["ad"]} {c["soyad"][0]}.'


def denetim(aktor, eylem, detay=""):
    db.calistir("INSERT INTO denetim(zaman, aktor, eylem, detay) VALUES(?,?,?,?)",
                (saatmod.simdi(), aktor, eylem, detay))


def bildir(hedef, mesaj, link=None):
    db.calistir("INSERT INTO bildirim(hedef, mesaj, link, zaman) VALUES(?,?,?,?)",
                (str(hedef), mesaj, link, saatmod.simdi()))


# ---------------------------------------------------------------- durum
def bugunku_vardiya(cid, tarih=None):
    tarih = tarih or saatmod.bugun()
    return db.sorgu("SELECT * FROM vardiya WHERE calisan_id=? AND tarih=? AND yayinlandi=1", (cid, tarih), tek=True)


def son_hareket(cid, tarih=None):
    tarih = tarih or saatmod.bugun()
    return db.sorgu("SELECT * FROM hareket WHERE calisan_id=? AND zaman LIKE ? AND durum!='reddedildi' "
                    "ORDER BY zaman DESC, id DESC LIMIT 1", (cid, tarih + "%"), tek=True)


def acik_mola(cid):
    return db.sorgu("SELECT * FROM mola WHERE calisan_id=? AND bitis IS NULL ORDER BY id DESC LIMIT 1", (cid,), tek=True)


def gunluk_mola(cid, tarih=None):
    """Bugünkü mola hakkı, kullanılan ve kalan (dk)."""
    tarih = tarih or saatmod.bugun()
    v = bugunku_vardiya(cid, tarih)
    if not v:
        return {"hak": 0, "kullanilan": 0, "kalan": 0, "tek": 15}
    sure = kurallar.saat_farki(v["baslangic"], v["bitis"])
    hak = kurallar.mola_hakki_dk(sure)
    simdi = saatmod.simdi_dt()
    kullanilan = 0
    for m in db.sorgu("SELECT * FROM mola WHERE calisan_id=? AND tarih=?", (cid, tarih)):
        bit = saatmod.dt(m["bitis"]) if m["bitis"] else simdi
        kullanilan += (bit - saatmod.dt(m["baslangic"])).total_seconds() / 60
    return {"hak": hak, "kullanilan": round(kullanilan), "kalan": max(0, round(hak - kullanilan)),
            "tek": kurallar.tek_mola_dk(sure)}


def izinli_mi(cid, tarih, simdi_saat=None):
    for i in db.sorgu("SELECT * FROM izin WHERE calisan_id=? AND tarih=? AND durum IN ('otomatik_onay','onaylandi')", (cid, tarih)):
        if i["tur"] in ("gunluk", "hastalik") or simdi_saat is None:
            return i
        if i["baslangic"] <= simdi_saat < i["bitis"]:
            return i
    return None


def durum(cid):
    """Çalışanın anlık durumu: disarida / calisiyor / molada / izinde / vardiya_yok."""
    simdi = saatmod.simdi_dt()
    tarih = simdi.strftime("%Y-%m-%d")
    v = bugunku_vardiya(cid, tarih)
    iz = izinli_mi(cid, tarih, simdi.strftime("%H:%M"))
    m = acik_mola(cid)
    sh = son_hareket(cid, tarih)
    sonuc = {"vardiya": v, "mola": None, "izin": iz}
    if m and m["tarih"] == tarih:
        gecen = (simdi - saatmod.dt(m["baslangic"])).total_seconds()
        sonuc.update(durum="molada", gecen_sn=int(gecen), hak_dk=m["hak_dk"],
                     renk=kurallar.mola_durumu(gecen, m["hak_dk"]), mola=m)
    elif sh and sh["tur"] in ("giris", "mola_bitir"):
        sonuc.update(durum="calisiyor", giris=sh["zaman"])
        g = db.sorgu("SELECT zaman FROM hareket WHERE calisan_id=? AND tur='giris' AND zaman LIKE ? AND durum!='reddedildi' ORDER BY zaman LIMIT 1",
                     (cid, tarih + "%"), tek=True)
        if g:
            sonuc["giris"] = g["zaman"]
    elif iz:
        sonuc.update(durum="izinde")
    elif v:
        sonuc.update(durum="disarida")
    else:
        sonuc.update(durum="vardiya_yok")
    return sonuc


def canli(sube_id):
    """Şubedeki herkesin anlık durumu (yönetici paneli ve harita)."""
    liste = []
    for c in db.sorgu("SELECT * FROM calisan WHERE sube_id=? AND aktif=1 ORDER BY rol, ad", (sube_id,)):
        d = durum(c["id"])
        gm = gunluk_mola(c["id"])
        liste.append({
            "id": c["id"], "ad": c["ad"], "soyad": c["soyad"], "kisa": ad_kisa(c), "rol": c["rol"],
            "durum": d["durum"], "gecen_sn": d.get("gecen_sn"), "hak_dk": d.get("hak_dk"),
            "renk": d.get("renk"), "giris": d.get("giris"),
            "vardiya": f'{d["vardiya"]["baslangic"]}–{d["vardiya"]["bitis"]}' if d["vardiya"] else None,
            "mola_kalan": gm["kalan"], "mola_hak": gm["hak"],
        })
    return liste


# ---------------------------------------------------------------- mola sırası
def mola_sirasi(cid):
    """Çalışan şimdi molaya çıkabilir mi? Kasa ve minimum personel kuralına bakar."""
    c = calisan(cid)
    s = sube(c["sube_id"])
    herkes = canli(c["sube_id"])
    ben = next(x for x in herkes if x["id"] == cid)
    if ben["durum"] == "molada":
        return {"izin": False, "mesaj": "Zaten moladasın. Dönünce QR okutmayı unutma."}
    if ben["durum"] != "calisiyor":
        return {"izin": False, "mesaj": "Molaya çıkmak için önce işe giriş yapmalısın."}
    gm = gunluk_mola(cid)
    if gm["kalan"] <= 0:
        return {"izin": False, "mesaj": "Bugünkü mola hakkını kullandın."}
    calisan_ = [x for x in herkes if x["durum"] == "calisiyor"]
    molada = [x for x in herkes if x["durum"] == "molada"]
    ayni_rol = [x for x in calisan_ if x["rol"] == c["rol"]]
    sebep = None
    if len(calisan_) - 1 < s["min_personel"]:
        sebep = f"İçeride {len(calisan_)} kişi var, en az {s['min_personel']} kişi kalmalı."
    elif c["rol"] == "Kasa" and len(ayni_rol) - 1 < s["kasa_min"]:
        sebep = f"Kasada {len(ayni_rol)} kişi var, en az {s['kasa_min']} kişi kalmalı."
    elif c["rol"] != "Kasa" and len([x for x in molada if x["rol"] == c["rol"]]) >= 2:
        sebep = f"{c['rol']} bölümünden zaten 2 kişi molada."
    if sebep:
        # Sıradaki: en erken dönecek moladaki kişi
        donus = None
        for x in molada:
            kalan = x["hak_dk"] * 60 - (x["gecen_sn"] or 0)
            if donus is None or kalan < donus[1]:
                donus = (x, kalan)
        ek = ""
        if donus:
            dk = max(1, round(donus[1] / 60))
            ek = f" {donus[0]['kisa']} dönünce çıkabilirsin (yaklaşık {dk} dk)."
        return {"izin": False, "mesaj": "Şu an molaya çıkamazsın. " + sebep + ek, "bekle": True}
    kasa_kalan = len([x for x in calisan_ if x["rol"] == "Kasa"]) - (1 if c["rol"] == "Kasa" else 0)
    return {"izin": True, "mesaj": f"Şu an molaya çıkabilirsin. Kasada {kasa_kalan} kişi kalıyor.",
            "sure_dk": min(gm["tek"], gm["kalan"])}


# ---------------------------------------------------------------- hareket
def hareket_kaydet(cid, tur=None, zaman=None, qr_ok=True, konum_ok=True, cihaz_ok=True,
                   kaynak="qr", hile_gercek=0, zorla=False, ek_sorunlar=(), qr_kod=None, qr_sorun=None):
    """QR okutma sonrası durumu ilerletir. tur verilmezse bir sonraki adım seçilir.

    Dönüş: {ok, tur, durum, mesaj}
    """
    zaman = zaman or saatmod.simdi()
    tarih = zaman[:10]
    c = calisan(cid)
    d = durum(cid) if zaman[:10] == saatmod.bugun() else {"durum": "disarida"}
    if tur is None:
        tur = {"disarida": "giris", "vardiya_yok": "giris", "izinde": "giris",
               "calisiyor": "mola_basla", "molada": "mola_bitir"}[d["durum"]]

    # Doğrulama: QR süresi, konum, cihaz
    sorunlar = []
    if not qr_ok:
        sorunlar.append(qr_sorun or "QR kodunun süresi dolmuş veya geçersiz")
    if not konum_ok:
        sorunlar.append("konum şube dışında")
    if not cihaz_ok:
        sorunlar.append("kayıtlı cihaz dışında bir telefon")
    sorunlar += list(ek_sorunlar)
    durum_ = "normal"
    if sorunlar:
        durum_ = "reddedildi" if not qr_ok else "inceleme"

    if durum_ == "reddedildi":
        db.calistir("INSERT INTO hareket(calisan_id,tur,zaman,durum,konum_ok,cihaz_ok,qr_ok,kaynak,hile_gercek,notlar,qr_kod) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (cid, tur, zaman, durum_, int(konum_ok), int(cihaz_ok), int(qr_ok), kaynak, hile_gercek, "; ".join(sorunlar), qr_kod))
        return {"ok": False, "tur": tur, "durum": durum_, "mesaj": "Kayıt reddedildi: " + ", ".join(sorunlar) + "."}

    if tur == "mola_basla" and not zorla:
        sira = mola_sirasi(cid)
        if not sira["izin"]:
            return {"ok": False, "tur": tur, "durum": "bekle" if sira.get("bekle") else "olmaz", "mesaj": sira["mesaj"]}

    db.calistir("INSERT INTO hareket(calisan_id,tur,zaman,durum,konum_ok,cihaz_ok,qr_ok,kaynak,hile_gercek,notlar,qr_kod) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (cid, tur, zaman, durum_, int(konum_ok), int(cihaz_ok), int(qr_ok), kaynak, hile_gercek, "; ".join(sorunlar) or None, qr_kod))
    mesaj = ""
    if tur == "giris":
        mesaj = "İşe giriş kaydedildi. İyi çalışmalar!"
    elif tur == "mola_basla":
        gm = gunluk_mola(cid, tarih)
        hak = max(5, min(gm["tek"], gm["kalan"] or gm["tek"]))
        db.calistir("INSERT INTO mola(calisan_id,tarih,baslangic,hak_dk,durum) VALUES(?,?,?,?,?)",
                    (cid, tarih, zaman, hak, durum_))
        mesaj = f"Molan başladı. Süren {hak} dakika."
    elif tur == "mola_bitir":
        m = acik_mola(cid)
        if m:
            gecen = (saatmod.dt(zaman) - saatmod.dt(m["baslangic"])).total_seconds()
            mdurum = "uyari" if gecen > m["hak_dk"] * 60 else m["durum"]
            db.calistir("UPDATE mola SET bitis=?, durum=? WHERE id=?", (zaman, mdurum, m["id"]))
            dk = round(gecen / 60)
            mesaj = f"Moladan döndün. Molan {dk} dakika sürdü." + (" Süreyi aştın, yöneticine bildirildi." if mdurum == "uyari" else "")
    elif tur == "cikis":
        m = acik_mola(cid)
        if m:
            db.calistir("UPDATE mola SET bitis=? WHERE id=?", (zaman, m["id"]))
        mesaj = "Çıkış kaydedildi. Görüşmek üzere!"
    if durum_ == "inceleme":
        mesaj += " Kayıt incelemeye alındı: " + ", ".join(sorunlar) + "."
    return {"ok": True, "tur": tur, "durum": durum_, "mesaj": mesaj.strip()}


# ---------------------------------------------------------------- saatler ve bakiye
def calisma_saati(cid, bas, bit):
    """[bas, bit] tarihleri arasında fiilen çalışılan saat (molalar düşülür)."""
    toplam = 0.0
    h = db.sorgu("SELECT * FROM hareket WHERE calisan_id=? AND zaman>=? AND zaman<? AND durum!='reddedildi' AND tur IN ('giris','cikis') ORDER BY zaman",
                 (cid, bas, bit + " 23:59:59"))
    acik = None
    for x in h:
        if x["tur"] == "giris":
            acik = saatmod.dt(x["zaman"])
        elif x["tur"] == "cikis" and acik:
            toplam += (saatmod.dt(x["zaman"]) - acik).total_seconds() / 3600
            acik = None
    if acik and saatmod.bugun() <= bit:
        toplam += (saatmod.simdi_dt() - acik).total_seconds() / 3600
    molalar = db.sorgu("SELECT * FROM mola WHERE calisan_id=? AND tarih>=? AND tarih<=? AND bitis IS NOT NULL", (cid, bas, bit))
    for m in molalar:
        toplam -= (saatmod.dt(m["bitis"]) - saatmod.dt(m["baslangic"])).total_seconds() / 3600
    return max(0.0, toplam)


def planli_saat(cid, bas, bit):
    vs = db.sorgu("SELECT * FROM vardiya WHERE calisan_id=? AND tarih>=? AND tarih<=?", (cid, bas, bit))
    return sum(kurallar.saat_farki(v["baslangic"], v["bitis"]) for v in vs)


def izin_bakiyesi(cid):
    c = calisan(cid)
    bugun = saatmod.simdi_dt().date()
    yil_bas = f"{bugun.year}-01-01"
    hak = kurallar.yillik_izin_gun(c["ise_giris"], bugun)
    kullanilan_gun = len(db.sorgu("SELECT id FROM izin WHERE calisan_id=? AND tur='gunluk' AND durum IN ('otomatik_onay','onaylandi') AND tarih>=?",
                                  (cid, yil_bas)))
    # İzin bankası: başlangıç bakiyesi + fazla çalışma - kullanılan saatlik izin
    banka = float(db.ayar_al(f"banka_{cid}", "4"))
    for i in db.sorgu("SELECT * FROM izin WHERE calisan_id=? AND tur='saatlik' AND durum IN ('otomatik_onay','onaylandi') AND tarih>=?", (cid, yil_bas)):
        banka -= kurallar.saat_farki(i["baslangic"], i["bitis"])
    pzt = bugun - timedelta(days=bugun.weekday())
    for hafta in range(1, 4):
        hb = (pzt - timedelta(days=7 * hafta)).isoformat()
        he = (pzt - timedelta(days=7 * hafta - 6)).isoformat()
        fazla = calisma_saati(cid, hb, he) - planli_saat(cid, hb, he)
        if fazla > 0.5:
            banka += round(fazla, 1)
    return {"yillik_hak": hak, "yillik_kalan": max(0, hak - kullanilan_gun), "banka_saat": round(max(0, banka), 1),
            "kidem_yil": round(kurallar.kidem_yil(c["ise_giris"], bugun), 1)}


def bakiye_metni(cid):
    b = izin_bakiyesi(cid)
    return f'{b["yillik_kalan"]} gün {b["banka_saat"]:.0f} sa'.replace(".0 sa", " sa")
