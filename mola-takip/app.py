"""Mola Takip Sistemi — başlatıcı.

    python app.py              # yalnızca bu bilgisayardan: http://localhost:5000
    python app.py --telefon    # aynı Wi-Fi'deki telefonlardan da erişim (HTTPS, kendinden imzalı sertifika)

İlk açılışta yönetici kullanıcı adı ve şifresi kurulum ekranından belirlenir.
Çalışanlar çalışan numarası + ilk giriş koduyla girer (kodlar yönetici panelinde
Personel sayfasında) ve ilk girişte kendi PIN'lerini belirler.
Kodun yapısı: core/ (iş kuralları, ajanlar) ve web/ (Flask blueprint'leri).
"""
import os
import socket
import sys

from core import db, simulasyon
from web import uygulama


def yerel_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main():
    telefon = "--telefon" in sys.argv
    app = uygulama(https=telefon)
    if not os.path.exists(db.DB_YOLU):
        print("İlk çalıştırma: demo verisi hazırlanıyor (birkaç saniye)...")
        with app.app_context():
            simulasyon.kur()
    simulasyon.baslat_arka_plan()
    port = int(os.environ.get("MOLA_PORT", "5000"))
    if telefon:
        try:
            import cryptography  # noqa: F401  (adhoc sertifika için gerekli)
        except ImportError:
            print("HTTPS için 'cryptography' paketi gerekli:  pip install -r requirements.txt")
            sys.exit(1)
        adres = f"https://{yerel_ip()}:{port}"
        print("\n  UYARI: Uygulama şu an aynı ağdaki herkese açık. Yalnızca güvendiğin bir ağda (ev / okul")
        print("  laboratuvarı) kullan; kafe gibi ortak Wi-Fi'de --telefon ile açma.")
        print("  Telefon tarayıcısı sertifika uyarısı verir (sertifika kendinden imzalı): 'Gelişmiş > Devam et'.")
        print("\n  Telefondan aç:  " + adres)
        print("  Bilgisayardan:  " + f"https://localhost:{port}")
        host, ssl = "0.0.0.0", "adhoc"
    else:
        adres = f"http://localhost:{port}"
        print("\n  Mola Takip Sistemi çalışıyor:  " + adres)
        print("  (Yalnızca bu bilgisayardan erişilebilir. Telefonla denemek için baslat_telefon dosyasını kullan.)")
        host, ssl = "127.0.0.1", None
    print("  Kapatmak için bu pencereyi kapat (veya Ctrl+C).\n")
    if os.environ.get("MOLA_TARAYICI", "1") != "0":
        import threading
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(adres.replace(yerel_ip(), "localhost"))).start()
    app.run(host=host, port=port, debug=False, threaded=True, ssl_context=ssl)


if __name__ == "__main__":
    main()
