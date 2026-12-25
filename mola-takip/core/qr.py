"""Dinamik QR kod.

Kiosk ekranındaki QR her 20 saniyede bir değişir. Kodun içinde şube numarası ve
o 20 saniyelik zaman dilimine ait imzalı bir anahtar (HMAC) vardır. Ekran görüntüsü
alınıp sonradan (ya da evden) okutulursa süresi dolmuş olur ve kayıt reddedilir.
"""
import base64
import hashlib
import hmac
import io
import math
import os
import re
import time

import qrcode
import qrcode.image.svg

from . import db

PENCERE_SN = 20


def _gizli():
    k = db.ayar_al("qr_gizli")
    if not k:
        k = base64.b32encode(os.urandom(10)).decode()
        db.ayar_yaz("qr_gizli", k)
    return k.encode()


def _pencere(t=None):
    return int((t or time.time()) // PENCERE_SN)


def anahtar(sube_id, pencere=None):
    p = _pencere() if pencere is None else pencere
    imza = hmac.new(_gizli(), f"{sube_id}:{p}".encode(), hashlib.sha256).digest()
    return base64.b32encode(imza[:5]).decode()  # 8 karakter


KOD_DESEN = re.compile(r"^[A-Z2-7]{8}$")
CEVRIMDISI_MAX_SN = 12 * 3600       # telefonda en çok 12 saat bekleyen kayıt kabul edilir
GECIKME_SINIR_SN = 120              # 2 dakikadan geç gelen (çevrimdışı) kayıt incelemeye düşer


def kod_gecerli_bicim(kod):
    return isinstance(kod, str) and bool(KOD_DESEN.match(kod.upper()))


def pencere_simdi():
    return _pencere()


def dogrula(sube_id, kod, pencere=None):
    """Canlı okutma: kod şimdiki veya bir önceki 20 saniyelik pencereye ait olmalı.

    pencere verilirse (QR içindeki numara) yalnızca o pencere kontrol edilir; o da
    şimdiki ya da bir önceki pencere olmalıdır.
    """
    if not kod_gecerli_bicim(kod):
        return False
    kod = kod.upper()
    p = _pencere()
    adaylar = (p, p - 1) if pencere is None else ((pencere,) if pencere in (p, p - 1) else ())
    return any(hmac.compare_digest(anahtar(sube_id, a), kod) for a in adaylar)


def dogrula_cevrimdisi(sube_id, kod, pencere):
    """Çevrimdışı kayıt: QR'daki pencere numarası ve imzası doğrulanır.

    İmza doğruysa kod gerçekten o 20 saniyelik aralıkta kiosk ekranında görülmüştür;
    okutma zamanı da istemcinin söylediği değil, bu pencerenin zamanıdır.
    Dönüş: (gecerli, okutma_unix_zamani, gecikme_sn)
    """
    try:
        pencere = int(pencere)
    except (TypeError, ValueError):
        return False, None, None
    if not kod_gecerli_bicim(kod):
        return False, None, None
    if not hmac.compare_digest(anahtar(sube_id, pencere), kod.upper()):
        return False, None, None
    okutma = pencere * PENCERE_SN
    gecikme = time.time() - okutma
    if gecikme < -PENCERE_SN or gecikme > CEVRIMDISI_MAX_SN:
        return False, None, None
    return True, okutma, max(0, gecikme)


def kalan_sn():
    return PENCERE_SN - int(time.time() % PENCERE_SN)


def svg(veri):
    img = qrcode.make(veri, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode()


def mesafe_m(lat1, lon1, lat2, lon2):
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
