"""Simülasyon saati.

İki mod var:
- 'gercek': sistem saati kullanılır (gerçek işletmede böyle çalışır).
- 'demo' : saat 08:00-22:00 arasında, istenen hızda (1x / 5x / 20x) akar.
           Hoca uygulamayı gece açsa bile market açık ve canlı görünür.
"""
import time
from datetime import datetime, timedelta

from . import db

ACILIS, KAPANIS = 8, 22


def _gercek_simdi():
    return datetime.now().replace(microsecond=0)


def ayarla(mod=None, hiz=None, baslangic=None):
    """Saati yeniden çapalar: şu anki demo zamanı korunur, hız/mod değişir."""
    simdi = baslangic if baslangic is not None else simdi_dt()
    if mod:
        db.ayar_yaz("saat_mod", mod)
    if hiz:
        db.ayar_yaz("saat_hiz", float(hiz))
    if baslangic is not None:
        simdi = baslangic
    db.ayar_yaz("saat_capa_gercek", time.time())
    db.ayar_yaz("saat_capa_sim", simdi.strftime("%Y-%m-%d %H:%M:%S"))


def mod():
    return db.ayar_al("saat_mod", "demo")


def hiz():
    return float(db.ayar_al("saat_hiz", "1"))


SABIT = None   # geçmiş veriyi üretirken saati sabitlemek için (simülasyon)


def simdi_dt():
    if SABIT is not None:
        return SABIT
    if mod() == "gercek":
        return _gercek_simdi()
    capa_g = db.ayar_al("saat_capa_gercek")
    capa_s = db.ayar_al("saat_capa_sim")
    if not capa_g or not capa_s:
        return _gercek_simdi()
    gecen = (time.time() - float(capa_g)) * hiz()
    sim = datetime.strptime(capa_s, "%Y-%m-%d %H:%M:%S") + timedelta(seconds=gecen)
    # Kapanış saatini geçerse ertesi gün açılışa atla (demo hep "açık" kalsın)
    if sim.hour >= KAPANIS or sim.hour < ACILIS:
        if sim.hour >= KAPANIS:
            yeni = (sim + timedelta(days=1)).replace(hour=ACILIS, minute=0, second=0)
        else:
            yeni = sim.replace(hour=ACILIS, minute=0, second=0)
        ayarla(baslangic=yeni)
        return yeni
    return sim.replace(microsecond=0)


def simdi():
    return simdi_dt().strftime("%Y-%m-%d %H:%M:%S")


def bugun():
    return simdi_dt().strftime("%Y-%m-%d")


def dt(s):
    return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")


def d(s):
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def gecmis_an(gercek_gecikme_sn):
    """Gerçek dünyada X saniye önce olan bir olayın simülasyon saatindeki karşılığı."""
    from datetime import timedelta as _td
    katsayi = hiz() if mod() == "demo" else 1.0
    return (simdi_dt() - _td(seconds=gercek_gecikme_sn * katsayi)).strftime("%Y-%m-%d %H:%M:%S")
