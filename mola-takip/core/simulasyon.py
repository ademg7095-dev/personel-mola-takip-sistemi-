"""Hazır veri ve canlı simülasyon.

- `kur()` veritabanını baştan oluşturur: 2 şube, çalışanlar, 3 haftalık geçmiş
  (vardiya, giriş-çıkış, mola, izin, şüpheli kayıtlar) + bu hafta + gelecek hafta taslağı.
  Böylece hoca uygulamayı ilk açtığında sistem sanki haftalardır çalışıyormuş gibi dolu olur.
- `tick()` her birkaç saniyede bir çağrılır; günün planındaki olayları (giriş, mola,
  dönüş, çıkış, izin talebi, hile denemesi) zamanı gelince gerçek kayda dönüştürür.
"""
import json
import random
import threading
from datetime import datetime, timedelta, date

from . import db, kayit, kurallar, yogunluk, ajanlar, guvenlik, saat as saatmod

_kilit = threading.RLock()

SUBELER = [
    # id, ad, adres, enlem, boylam, min_personel, kasa_min, müşteri çarpanı
    (1, "Çarşı", "Çarşı Caddesi No: 12", 40.8566, 26.6322, 4, 2, 1.0),
    (2, "İstasyon", "İstasyon Sokak No: 3", 40.8610, 26.6405, 3, 1, 0.7),
]
CALISANLAR = {
    1: [("Ayşe", "Yılmaz", "Kasa", "2019-04-01"), ("Can", "Şahin", "Kasa", "2023-02-15"), ("Elif", "Kaya", "Kasa", "2021-09-01"),
        ("Emine", "Arslan", "Kasa", "2010-05-10"), ("Kerem", "Aslan", "Kasa", "2024-01-08"), ("Nur", "Polat", "Kasa", "2022-06-20"),
        ("Burak", "Tekin", "Reyon", "2020-03-02"), ("Zeynep", "Koç", "Reyon", "2022-11-14"), ("Selin", "Aydın", "Reyon", "2024-03-18"),
        ("Okan", "Çelik", "Reyon", "2018-07-23"), ("Deniz", "Yıldız", "Reyon", "2025-06-02"),
        ("Murat", "Demir", "Depo", "2008-01-15"), ("Mert", "Öztürk", "Depo", "2022-04-04"), ("Hakan", "Kurt", "Depo", "2016-10-10")],
    2: [("Gül", "Erdem", "Kasa", "2017-02-01"), ("Ali", "Şen", "Kasa", "2021-05-05"), ("Hande", "Uçar", "Kasa", "2023-08-21"),
        ("Serkan", "Bulut", "Kasa", "2020-12-01"), ("Ece", "Tan", "Reyon", "2022-01-17"), ("Yusuf", "Kılıç", "Reyon", "2019-09-09"),
        ("Merve", "Acar", "Reyon", "2024-05-13"), ("Tolga", "Kaplan", "Depo", "2015-03-03")],
}
VARDIYALAR = {"S": ("08:00", "16:00"), "A": ("10:00", "18:00"), "K": ("14:00", "22:00")}
SOHBET = ["Bugün çok yoğun", "Çay tazelendi", "Akşam maç var", "Kasa uzadı yine", "Bir çay daha?", "Hafta sonu izindeyim"]


# ------------------------------------------------------------------ vardiya üretimi
def hafta_vardiyasi(sube_id, pzt, hafta_no, yayinlandi=1):
    cal = db.sorgu("SELECT * FROM calisan WHERE sube_id=? ORDER BY id", (sube_id,))
    satirlar = []
    onceki = {}
    for v in db.sorgu("SELECT v.* FROM vardiya v JOIN calisan c ON c.id=v.calisan_id WHERE c.sube_id=? AND v.tarih=?",
                      (sube_id, (pzt - timedelta(days=1)).isoformat())):
        onceki[v["calisan_id"]] = "K" if v["baslangic"] >= "13:00" else "S"
    for gun in range(7):
        t = pzt + timedelta(days=gun)
        calisanlar = []
        for i, c in enumerate(cal):
            # Her çalışan haftada 2 gün izinli; izin günleri hafta hafta kayar (adil dağılım)
            izin_gunleri = {d for d in range(7) if (i + hafta_no * 3 + d) % 7 in (0, 1)}
            if c["rol"] == "Kasa" and c["ad"] != "Ayşe":
                # Kasiyerler hafta sonu yoğun olduğu için izinlerini hafta içi, dengeli dağıtılmış kullanır
                j = [x for x in cal if x["rol"] == "Kasa" and x["ad"] != "Ayşe"].index(c)
                izin_gunleri = {(j + hafta_no) % 5, (j + hafta_no + 2) % 5}
            izinli = gun in izin_gunleri
            # Ayşe: hafta içi sabahçı, hafta sonu izinli (tasarımdaki örnek)
            if c["ad"] == "Ayşe":
                izinli = gun >= 5
            # Can: bu hafta 6 gün (45 saat uyarısını göstermek için)
            if c["ad"] == "Can" and hafta_no == 0:
                izinli = gun == 6
            # Murat: son 4 haftanın hafta sonlarında hep çalışıyor (adalet göstergesi için)
            if c["ad"] == "Murat":
                izinli = gun in (0, 1)
            if not izinli:
                calisanlar.append(c)
        kasa = [c for c in calisanlar if c["rol"] == "Kasa"]
        diger = [c for c in calisanlar if c["rol"] != "Kasa"]
        rnd = random.Random(f"{sube_id}-{t}")
        rnd.shuffle(kasa)
        rnd.shuffle(diger)
        sabit = [c for c in kasa if c["ad"] == "Ayşe"]
        kasa = [c for c in kasa if c["ad"] != "Ayşe"]
        say = {"S": 0, "K": 0, "A": 0}
        for c in sabit:
            satirlar.append((c, t, "S")); say["S"] += 1
        kasa_say = {"S": len(sabit), "K": 0}
        for c in kasa:
            if kasa_say["S"] >= 2 and kasa_say["K"] >= 2:
                k = "S" if say["S"] <= say["K"] else "K"
            else:
                k = "K" if kasa_say["K"] <= kasa_say["S"] else "S"
            if k == "S" and onceki.get(c["id"]) == "K":
                k = "K"   # akşamdan sonra sabaha 11 saat dinlenme kalmaz, akşamda devam
            kasa_say[k] = kasa_say.get(k, 0) + 1
            say[k] += 1
            satirlar.append((c, t, k))
        for c in diger:
            k = "S" if say["S"] <= say["K"] else "K"
            if say["S"] >= 5 and say["K"] >= 5:
                k = "A"
            if k == "S" and onceki.get(c["id"]) == "K":
                k = "K"
            say[k] += 1
            satirlar.append((c, t, k))
        # Denge: sabah ve akşam kasada en az 2 kişi olsun
        gun_kasa = [idx for idx, (c, tt, k) in enumerate(satirlar) if tt == t and c["rol"] == "Kasa"]
        for hedef, kaynaklar in (("S", ("A", "K")), ("K", ("A", "S"))):
            while sum(1 for i in gun_kasa if satirlar[i][2] == hedef) < 2:
                aday = [i for i in gun_kasa if satirlar[i][2] in kaynaklar and satirlar[i][0]["ad"] != "Ayşe"
                        and not (hedef == "S" and onceki.get(satirlar[i][0]["id"]) == "K")
                        and sum(1 for j in gun_kasa if satirlar[j][2] == satirlar[i][2]) > (0 if satirlar[i][2] == "A" else 2)]
                if not aday:
                    break
                c0, t0, _ = satirlar[aday[0]]
                satirlar[aday[0]] = (c0, t0, hedef)
        onceki = {c["id"]: k for c, tt, k in satirlar if tt == t}
    out = []
    for c, t, k in satirlar:
        b, e = VARDIYALAR[k]
        if c["ad"] == "Can" and hafta_no == 0 and t.weekday() == 1:
            b, e = "10:00", "19:00"
        out.append((c["id"], t.isoformat(), b, e, yayinlandi))
    db.coklu("INSERT OR REPLACE INTO vardiya(calisan_id,tarih,baslangic,bitis,yayinlandi) VALUES(?,?,?,?,?)", out)


# ------------------------------------------------------------------ günlük plan
def _hm(t, hm):
    return datetime.strptime(f"{t} {hm}", "%Y-%m-%d %H:%M")


def gun_plani(tarih):
    """O gün için herkesin giriş / mola / çıkış olaylarını planlar."""
    if db.sorgu("SELECT id FROM sim_plan WHERE zaman LIKE ? AND tur IN ('giris','cikis','izin_talebi') LIMIT 1", (tarih + "%",)):
        return
    rnd = random.Random(f"plan-{tarih}")
    plan = []
    for v in db.sorgu("SELECT v.*, c.ad, c.sube_id FROM vardiya v JOIN calisan c ON c.id=v.calisan_id WHERE v.tarih=? AND v.yayinlandi=1", (tarih,)):
        cid = v["calisan_id"]
        iz = db.sorgu("SELECT * FROM izin WHERE calisan_id=? AND tarih=? AND durum IN ('otomatik_onay','onaylandi') AND tur IN ('gunluk','hastalik')", (cid, tarih))
        if iz:
            continue
        bas, bit = _hm(tarih, v["baslangic"]), _hm(tarih, v["bitis"])
        giris = bas - timedelta(minutes=rnd.randint(2, 11))
        if rnd.random() < 0.08:
            giris = bas + timedelta(minutes=rnd.randint(3, 14))
        g_veri = {}
        x = rnd.random()
        if x < 0.025:
            g_veri = {"konum_ok": 0, "hile": 1}          # arkadaşı evden okuttu
        elif x < 0.035:
            g_veri = {"cihaz_ok": 0, "hile": 1}          # başkasının telefonu
        elif x < 0.045:
            g_veri = {"konum_ok": 0, "hile": 0}          # GPS hatası (yanlış alarm)
        plan.append((cid, giris, "giris", g_veri))
        if rnd.random() < 0.03:
            plan.append((cid, giris - timedelta(minutes=25), "hile_qr", {}))  # evden ekran görüntüsüyle deneme
        sure_saat = (bit - bas).total_seconds() / 3600
        hak = kurallar.mola_hakki_dk(sure_saat)
        tek = kurallar.tek_mola_dk(sure_saat)
        adet = max(1, hak // tek)
        for k in range(adet):
            oran = (k + 1) / (adet + 1)
            zaman = bas + timedelta(seconds=(bit - bas).total_seconds() * oran) + timedelta(minutes=rnd.randint(-25, 25))
            y = rnd.random()
            if y < 0.12:
                sure = tek * 60 + rnd.randint(60, 600)        # süre aşımı
            elif y < 0.22:
                sure = tek * 60 - rnd.randint(0, 50)          # sınırda (turuncu)
            else:
                sure = rnd.randint(int(tek * 60 * 0.6), tek * 60 - 60)
            plan.append((cid, zaman, "mola_basla", {"sure_sn": sure}))
        cikis = bit + timedelta(minutes=rnd.randint(-2, 9))
        if rnd.random() < 0.08:
            cikis = bit + timedelta(minutes=rnd.randint(30, 90))   # fazla çalışma (izin bankasına)
        plan.append((cid, cikis, "cikis", {}))
    # Gün içinde birkaç çalışan uygulamadan izin talebi oluşturur
    for sube_id in (1, 2):
        cal = [c["id"] for c in db.sorgu("SELECT id FROM calisan WHERE sube_id=?", (sube_id,))]
        for _ in range(rnd.randint(1, 3)):
            cid = rnd.choice(cal)
            plan.append((cid, _hm(tarih, f"{rnd.randint(8, 20):02d}:{rnd.randint(0, 59):02d}"), "izin_talebi",
                         {"gun_ek": rnd.randint(0, 3), "sure": rnd.choice([1, 2, 2, 3]), "saat": rnd.choice([9, 10, 11, 13, 14, 14, 15, 15, 17, 19])}))
    db.coklu("INSERT INTO sim_plan(calisan_id, zaman, tur, veri) VALUES(?,?,?,?)",
             [(c, z.strftime("%Y-%m-%d %H:%M:%S"), t, json.dumps(v)) for c, z, t, v in plan])


def _isle(p, gecmis=False):
    veri = json.loads(p["veri"] or "{}")
    cid, tur, zaman = p["calisan_id"], p["tur"], p["zaman"]
    if db.ayar_al(f"elle_{cid}_{zaman[:10]}"):
        return  # bu çalışanı bugün gerçek kullanıcı kullanıyor, simülasyon karışmaz
    if tur == "giris":
        kayit.hareket_kaydet(cid, "giris", zaman, konum_ok=not veri.get("konum_ok") == 0,
                             cihaz_ok=not veri.get("cihaz_ok") == 0, kaynak="simulasyon", hile_gercek=veri.get("hile", 0))
    elif tur == "hile_qr":
        kayit.hareket_kaydet(cid, "giris", zaman, qr_ok=False, konum_ok=False, kaynak="simulasyon", hile_gercek=1)
    elif tur == "mola_basla":
        r = kayit.hareket_kaydet(cid, "mola_basla", zaman, kaynak="simulasyon", zorla=gecmis)
        if r["ok"]:
            bitis = saatmod.dt(zaman) + timedelta(seconds=veri["sure_sn"])
            db.calistir("INSERT INTO sim_plan(calisan_id, zaman, tur, veri) VALUES(?,?,?,?)",
                        (cid, bitis.strftime("%Y-%m-%d %H:%M:%S"), "mola_bitir", "{}"))
        elif r["durum"] == "bekle":
            # Mola sırası: 5-10 dk sonra tekrar dene (vardiya bitimine 30 dk kalana kadar)
            yeni = saatmod.dt(zaman) + timedelta(minutes=random.randint(5, 10))
            v = kayit.bugunku_vardiya(cid, zaman[:10])
            if not v or yeni.strftime("%H:%M") > (datetime.strptime(v["bitis"], "%H:%M") - timedelta(minutes=30)).strftime("%H:%M"):
                return
            db.calistir("INSERT INTO sim_plan(calisan_id, zaman, tur, veri) VALUES(?,?,?,?)",
                        (cid, yeni.strftime("%Y-%m-%d %H:%M:%S"), "mola_basla", p["veri"]))
    elif tur == "mola_bitir":
        if kayit.acik_mola(cid):
            kayit.hareket_kaydet(cid, "mola_bitir", zaman, kaynak="simulasyon")
    elif tur == "cikis":
        if kayit.acik_mola(cid):
            kayit.hareket_kaydet(cid, "mola_bitir", zaman, kaynak="simulasyon")
        kayit.hareket_kaydet(cid, "cikis", zaman, kaynak="simulasyon")
    elif tur == "izin_talebi":
        t = (saatmod.dt(zaman).date() + timedelta(days=veri["gun_ek"])).isoformat()
        v = kayit.bugunku_vardiya(cid, t)
        if not v:
            return
        b0, e0 = int(v["baslangic"][:2]), int(v["bitis"][:2])
        h = min(max(veri["saat"], b0), e0 - veri["sure"])
        if t == zaman[:10] and h <= saatmod.dt(zaman).hour:
            return
        sonuc = ajanlar.IzinDegerlendirme.olustur(cid, t, f"{h:02d}:00", f"{h + veri['sure']:02d}:00", "saatlik",
                                                   random.choice(["Doktor randevusu", "Okul toplantısı", "Banka işi", "Kişisel", "Resmi işlem"]), zaman)
        if gecmis and sonuc["durum"] == "beklemede":
            # Geçmiş günlerde bekleyen talepler kapanmış görünsün diye ajan önerisi uygulanır.
            # Bu bir YÖNETİCİ KARARI DEĞİLDİR: karar_kaynagi='simulasyon', yonetici_karari boş kalır
            # ve bu kayıtlar hiçbir başarı ölçümünde kullanılmaz (bkz. Değerlendirme > Kör test).
            ajan = db.sorgu("SELECT ajan_karari FROM izin WHERE id=?", (sonuc["id"],), tek=True)["ajan_karari"]
            db.calistir("UPDATE izin SET durum=?, karar_kaynagi='simulasyon' WHERE id=?",
                        ("onaylandi" if ajan == "onay" else "reddedildi", sonuc["id"]))


def isle_kadar(son_zaman, gecmis=False):
    while True:
        p = db.sorgu("SELECT * FROM sim_plan WHERE islendi=0 AND zaman<=? ORDER BY zaman, id LIMIT 1", (son_zaman,), tek=True)
        if not p:
            break
        db.calistir("UPDATE sim_plan SET islendi=1 WHERE id=?", (p["id"],))
        if gecmis:
            saatmod.SABIT = saatmod.dt(p["zaman"])
        try:
            _isle(p, gecmis)
        except Exception as e:  # bir olay hata verirse simülasyon durmasın
            print("simülasyon olayı atlandı:", p["tur"], e)
    if gecmis:
        saatmod.SABIT = None


# ------------------------------------------------------------------ kurulum
def kur(baslangic_saat="14:10", gecmis_hafta=3):
    with _kilit:
        db.sifirla()
        random.seed(42)
        bugun = date.today()
        # Demo saati: gerçek saat açık saatlerdeyse gerçek saatten, değilse 14:10'dan başlar
        simdi = datetime.now()
        if 9 <= simdi.hour < 20:
            demo = simdi.replace(microsecond=0)
        else:
            demo = datetime.strptime(f"{bugun} {baslangic_saat}", "%Y-%m-%d %H:%M")
        db.ayar_yaz("saat_mod", "demo")
        db.ayar_yaz("saat_hiz", 1)
        db.ayar_yaz("saatlik_ucret", 150)
        db.ayar_yaz("tema", "acik")
        for s in SUBELER:
            db.calistir("INSERT INTO sube(id,ad,adres,enlem,boylam,min_personel,kasa_min,musteri_carpani) VALUES(?,?,?,?,?,?,?,?)", s)
        for sid, liste in CALISANLAR.items():
            for ad, soyad, rol, giris in liste:
                cid = db.calistir("INSERT INTO calisan(sube_id,ad,soyad,rol,ise_giris,ilk_kod) VALUES(?,?,?,?,?,?)",
                                  (sid, ad, soyad, rol, giris, guvenlik.yeni_ilk_kod()))
                db.calistir("UPDATE calisan SET no=? WHERE id=?", (str(1000 + cid), cid))
                db.ayar_yaz(f"banka_{cid}", random.choice([2, 3, 4, 5, 6]))
        pzt = bugun - timedelta(days=bugun.weekday())
        for sid in (1, 2):
            for k in range(-4, 1):
                hafta_vardiyasi(sid, pzt + timedelta(weeks=k), k)
            hafta_vardiyasi(sid, pzt + timedelta(weeks=1), 1, yayinlandi=0)  # gelecek hafta taslak
        # 3 haftalık geçmişi oynat
        gun = pzt - timedelta(weeks=gecmis_hafta)
        while gun < bugun:
            t = gun.isoformat()
            saatmod.SABIT = datetime.combine(gun, datetime.min.time()).replace(hour=7)
            gun_plani(t)
            isle_kadar(t + " 23:59:59", gecmis=True)
            saatmod.SABIT = datetime.combine(gun, datetime.min.time()).replace(hour=22)
            for sid in (1, 2):
                ajanlar.MolaDenetci.calistir(sid, t)
            # geçmiş uyarıları çözülmüş say
            db.calistir("UPDATE uyari SET cozuldu=1 WHERE zaman LIKE ?", (t + "%",))
            saatmod.SABIT = None
            gun += timedelta(days=1)
        # Bugün: demo saatine kadar oynat
        saatmod.SABIT = datetime.combine(bugun, datetime.min.time()).replace(hour=7)
        gun_plani(bugun.isoformat())
        saatmod.SABIT = None
        isle_kadar((demo - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S"), gecmis=True)
        saatmod.ayarla(mod="demo", hiz=1, baslangic=demo)
        # Tasarımdaki gibi: birkaç bekleyen izin talebi, molada 3 kişi
        _ornek_durum(demo)
        for sid in (1, 2):
            ajanlar.MolaDenetci.calistir(sid)
        # Geçmişte üretilen bildirimler okunmuş sayılsın; açılışta sadece güncel olanlar görünsün
        db.calistir("UPDATE bildirim SET okundu=1 WHERE zaman < ?", ((demo - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"),))
        db.ayar_yaz("son_plan_gunu", bugun.isoformat())
        db.ayar_yaz("kurulum", demo.strftime("%Y-%m-%d %H:%M:%S"))


def _ornek_durum(demo):
    """Açılışta ekranda görülecek örnek durumlar (tasarımdaki gibi)."""
    t = demo.strftime("%Y-%m-%d")
    calisanlar = [x for x in kayit.canli(1) if x["durum"] in ("calisiyor", "molada")]
    kasa_disi = [x for x in calisanlar if x["rol"] != "Kasa"]
    kasa = [x for x in calisanlar if x["rol"] == "Kasa"]
    secilen = (kasa_disi[:2] + kasa[2:3] + kasa_disi[2:] + kasa)[:3]
    hedef = list(zip([x["ad"] for x in secilen], [22 * 60, 6 * 60, 12 * 60 + 20]))
    donusler = {}
    for (ad, gecen), sure in zip(hedef, [120, 9 * 60, 4 * 60]):
        donusler[ad] = sure
    for ad, gecen in hedef:
        c = db.sorgu("SELECT * FROM calisan WHERE ad=? AND sube_id=1", (ad,), tek=True)
        d = kayit.durum(c["id"])
        bas = (demo - timedelta(seconds=gecen)).strftime("%Y-%m-%d %H:%M:%S")
        saatmod.SABIT = demo - timedelta(seconds=gecen + 60)
        if d["durum"] in ("disarida", "vardiya_yok", "izinde"):
            kayit.hareket_kaydet(c["id"], "giris", (demo - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"), kaynak="simulasyon")
        if d["durum"] == "molada":
            m = kayit.acik_mola(c["id"])
            db.calistir("UPDATE mola SET baslangic=?, hak_dk=15 WHERE id=?", (bas, m["id"]))
        else:
            kayit.hareket_kaydet(c["id"], "mola_basla", bas, kaynak="simulasyon", zorla=True)
            m = kayit.acik_mola(c["id"])
            db.calistir("UPDATE mola SET hak_dk=15 WHERE id=?", (m["id"],))
        saatmod.SABIT = None
        # bu kişilerin bugünkü planlı mola dönüşlerini kaldır, kendi dönüşlerini planla
        db.calistir("DELETE FROM sim_plan WHERE calisan_id=? AND islendi=0 AND tur IN ('mola_bitir','mola_basla') AND zaman<?",
                    (c["id"], (demo + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")))
        donus = donusler[ad]
        db.calistir("INSERT INTO sim_plan(calisan_id,zaman,tur,veri) VALUES(?,?,?,?)",
                    (c["id"], (demo + timedelta(seconds=donus)).strftime("%Y-%m-%d %H:%M:%S"), "mola_bitir", "{}"))
    # Bekleyen bir izin talebi (tasarımdaki Zeynep örneği)
    z = db.sorgu("SELECT * FROM calisan WHERE ad='Zeynep'", tek=True)
    for ek in range(1, 6):
        g = (demo.date() + timedelta(days=ek)).isoformat()
        v = kayit.bugunku_vardiya(z["id"], g)
        if v:
            b = int(v["bitis"][:2]) - 2
            ajanlar.IzinDegerlendirme.olustur(z["id"], g, f"{b:02d}:00", f"{b + 2:02d}:00", "saatlik", "Okul toplantısı")
            break
    db.calistir("UPDATE izin SET durum='beklemede' WHERE id=(SELECT MAX(id) FROM izin) AND durum='reddedildi'")


# ------------------------------------------------------------------ canlı
_son_denetim = {"t": None}


def tick():
    with _kilit:
        simdi = saatmod.simdi_dt()
        bugun = simdi.strftime("%Y-%m-%d")
        son = db.ayar_al("son_plan_gunu")
        if son != bugun:
            # Gün değişti (demo saati ertesi güne geçti): önceki günü kapat, yeni günü planla
            if son:
                isle_kadar(son + " 23:59:59")
            gun_plani(bugun)
            db.ayar_yaz("son_plan_gunu", bugun)
        isle_kadar(simdi.strftime("%Y-%m-%d %H:%M:%S"))
        if _son_denetim["t"] is None or (simdi - _son_denetim["t"]).total_seconds() > 60:
            for sid in (1, 2):
                ajanlar.MolaDenetci.calistir(sid)
            _son_denetim["t"] = simdi


def baslat_arka_plan(aralik=2.0):
    def dongu():
        import time
        while True:
            try:
                tick()
            except Exception as e:
                print("tick hatası:", e)
            time.sleep(aralik)
    th = threading.Thread(target=dongu, daemon=True)
    th.start()
    return th
