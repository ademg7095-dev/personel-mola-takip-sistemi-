# Mola Takip Sistemi

**QR tabanlı mola, izin ve vardiya yönetimi**: yapay zekâ ajanları destekli, Python (Flask) ile yazılmış bir web uygulaması.

Hazırlayanlar: **Emre Aksarı**, **Adem Güneş**

Zincir marketler gibi vardiyalı çalışılan iş yerlerinde yöneticinin çalışanların işe giriş-çıkış, mola, izin ve vardiyalarını takip etmesini sağlar. Sistemin ana fikri şudur: iş yerinin o anki **yoğunluğu uygunsa** çalışan **yöneticiye sormadan** izin alabilir. Yoğun saatlerde karar yöneticiye düşer.

---

## Kurulum ve çalıştırma

Bilgisayarda **Python 3.10 veya üzeri** kurulu olmalı (Windows'ta kurarken "Add Python to PATH" kutusunu işaretle).

### En kolay yol: çift tıkla
1. Zip dosyasını bir klasöre çıkar.
2. **Windows:** `baslat.bat` dosyasına çift tıkla.
   **macOS:** `baslat.command`, **Linux:** `baslat.sh` dosyasını çalıştır.
3. Bilgisayarda Python yoksa `baslat.bat` onu otomatik kurmayı dener (Windows 10/11'deki winget ile). Ardından gerekli kütüphaneler kurulur ve tarayıcı kendiliğinden açılır.

### Komut satırından
```bash
pip install -r requirements.txt
python app.py
```
Tarayıcı açılmazsa **http://localhost:5000** adresine git.

### İlk açılış
İlk açılışta **kurulum ekranı** gelir: yönetici kullanıcı adını ve şifresini burada siz belirlersiniz. Şifre hash'lenerek saklanır ve sonradan **Ayarlar** sayfasından değiştirilebilir.

Sistem aynı anda birkaç saniyede **demo verisi** üretir: 2 şube, 22 çalışan, 3 haftalık geçmiş (vardiya, giriş-çıkış, mola, izin, şüpheli kayıtlar). Böylece uygulama açıldığında sanki haftalardır kullanılıyormuş gibi dolu görünür.

| Hesap | Bilgi |
|---|---|
| Yönetici | İlk açılışta kurulum ekranından siz belirlersiniz (en az 8 karakter, harf + rakam) |
| Çalışan | **Çalışan numarası + PIN.** İlk girişte yöneticinin verdiği tek kullanımlık **ilk giriş kodu** yazılır, çalışan kendi PIN'ini belirler. Numaralar ve kodlar: **Yönetici › Personel** |
| Kiosk (QR ekranı) | http://localhost:5000/kiosk — kiosk olacak cihazda yönetici olarak girip **"Bu cihazı kiosk yap"** denir. Yetkisiz cihaz QR alamaz. |

**Tema:** Ayarlar → Görünüm kartından **açık** veya **koyu** tema seçilir; yönetici paneline, çalışan telefonuna ve haritaya uygulanır.

**Ağ güvenliği:** `baslat.bat` / `python app.py` uygulamayı **yalnızca bu bilgisayara** açar (127.0.0.1).

**Telefondan denemek için:** `baslat_telefon.bat` (macOS: `baslat_telefon.command`) ya da `python app.py --telefon`. Bu modda uygulama aynı Wi-Fi'deki cihazlara **HTTPS** ile açılır (telefon kamerası ve konum izni HTTPS ister). Sertifika kendinden imzalı olduğu için telefon uyarı verir: "Gelişmiş › Devam et". Konsolda yazan `https://192.168.x.x:5000` adresini telefonda aç. **Uyarı:** bu modda aynı ağdaki herkes giriş sayfasını görebilir; yalnızca ev / okul laboratuvarı gibi güvendiğin bir ağda kullan, kafe gibi ortak Wi-Fi'de açma. Çalışan olarak giriş yaptıktan sonra tarayıcı menüsünden **Ana ekrana ekle** dersen uygulama gibi açılır (PWA).

**Bilgisayarda tek başına deneme:** Bir pencerede yönetici olarak `/kiosk` aç ve yetkilendir. Başka bir tarayıcıda (ya da gizli pencerede) çalışan olarak gir, **QR okut › Kodu elle gir** ile kiosktaki 8 haneli kodu yaz. Tarayıcı konum izni sorarsa izin ver; vermezsen kayıt "inceleme"ye düşer (Ayarlar › "QR okutmada konum zorunlu" kapatılarak denenebilir). Şube konumu, Ayarlar › "Şube konumunu bu cihazın konumu yap" ile bulunduğun yere taşınabilir.

**Test edilen ortam:** Python 3.13 (Linux), 3.11 ile derleme kontrolü; Python 3.10+ gerekir. Flask 3.1, qrcode 8, cryptography (yalnızca telefon modu için).

---

## 5 dakikalık tanıtım turu

1. **Yönetici olarak giriş yap** (ilk açılışta hesabı oluştur). Ana ekranda kimin içeride, kimin molada olduğunu, şu anki yoğunluğu ve onay bekleyen izinleri görürsün.
2. Üstteki **1x / 5x / 20x** butonlarıyla simülasyonu hızlandır. Demo çalışanları kendiliğinden gelir, molaya çıkar, izin ister.
3. **Canlı market haritası:** moladakiler kapının önündeki mola alanında; etiket **yeşil** (süre içinde), **turuncu** (son 3 dakika), **kırmızı** (süre aşıldı).
4. **Personel** sayfasından bir çalışanın numarasını ve ilk giriş kodunu al, başka tarayıcıda çalışan olarak gir, PIN belirle. **İzin al** ekranında yeşil saat seçilirse izin anında onaylanır (Ayarlar'dan kapatılabilir).
5. **Kiosk:** `/kiosk` sayfasını yetkilendir, çalışan ekranından QR'ı okut ya da kodu elle gir.
6. **Asistan:** "İzin bankası nedir?" ya da "Yarın 2 saat izin alabilir miyim?" diye sor.
7. **Değerlendirme** sayfası: saldırı testleri, politika asistanı ölçümü, kör test.

---

## Yerel yapay zekâ (Ollama) — isteğe bağlı

Politika asistanı, izin açıklama metni ve haftalık rapor özeti yerel bir dil modeliyle (LLM) çalışabilir. API anahtarı ve internet gerekmez; model bilgisayarda çalışır. Ollama kurulu değilse uygulama kural tabanlı + TF-IDF yöntemiyle çalışmaya devam eder.

1. https://ollama.com adresinden Ollama'yı kur (Windows / macOS / Linux).
2. Komut isteminde modelleri indir:
   ```bash
   ollama pull qwen2.5:3b     # ~2 GB, Türkçe destekli, 8 GB RAM'li bilgisayarda çalışır
   ollama pull bge-m3         # ~1,2 GB, çok dilli gömme (embedding) modeli
   ```
   Bilgisayar güçlüyse (16 GB+ RAM) `qwen2.5:7b` daha iyi sonuç verir; Ayarlar › Yerel yapay zekâ'dan model adı değiştirilir.
3. Uygulamayı aç; Ayarlar sayfası "Ollama hazır" demeli.

**LLM ne yapar, ne yapmaz**
- **Politika asistanı:** soru için en yakın 3 madde getirilir (TF-IDF + gömme hibrit). Model yalnızca bu maddelere dayanarak cevap yazar ve madde numarasını verir. Verilmeyen bir madde numarası yazarsa ya da JSON bozuksa cevap atılır, kural tabanlı cevaba düşülür. Cevap yoksa "politikada bulamadım, yöneticine sor" der.
- **İzin değerlendirme:** **karar kural motorunda kalır.** Model yalnızca kararın gerekçesini sade dille yazar. Metin kararla çelişirse (ör. red kararına "onaylandı" yazarsa) ya da girdide olmayan bir sayı geçerse atılır.
- **Rapor özeti:** özetteki her sayı raporda bulunmak zorunda; yoksa özet "tutarsız" diye kırmızı işaretlenir.

## Testler ve değerlendirme

```bash
python -m unittest discover tests -v      # bütün testler (geçici veritabanında, gerçek veriye dokunmaz)
python degerlendir.py                     # politika asistanı: TF-IDF / gömme / LLM karşılaştırması
```
- `tests/test_saldiri.py` — 29 hile/saldırı senaryosu gerçek HTTP uç noktalarına gönderilir (süresi dolmuş QR, uydurma kod, çevrimdışı sahte kayıt, geriye tarih atma, başka telefon, konumsuz okutma, kiosk/canlı API'ye yetkisiz erişim, ortak PIN, kaba kuvvet, ...). Sonuç `data/test/saldiri_sonuc.json`.
- `tests/test_llm.py` — LLM denetimlerini sahte bir Ollama sunucusuyla test eder (uydurma madde, sayı denetimi, çelişki denetimi).
- `tests/test_sayfalar.py` — bütün sayfalar ve temel akışlar.
- `degerlendir.py` — "bulamadım" eşiği **yalnızca** `data/test/politika_ayar.json` (15 soru) ile seçilir; ölçüm, ayarlamada kullanılmayan `data/test/politika_test.json` (37 soru: proje değerlendirmesindeki sorular, günlük dil, yazım hatası, politikada olmayan sorular) ile yapılır.
- **Kör test** (Yönetici › Değerlendirme › Kör test formu): gerçek bir market yöneticisi 24 izin senaryosuna, sistemin önerisini görmeden karar verir; kararlar kural motoruyla karşılaştırılır.

Testler ve ölçümler Değerlendirme sayfasındaki butonlarla da çalıştırılabilir.

---

## Mimari (5 katman)

| Katman | Bu projede |
|---|---|
| **Giriş kanalları** | Çalışan telefonu (PWA, QR okuma), yönetici paneli (web), kiosk ekranı (dinamik QR) |
| **1 · Agent katmanı** | `core/ajanlar.py`: Mola Denetçisi, Politika Asistanı (RAG), İzin Değerlendirme, Rapor ajanı |
| **2 · Workflow katmanı** | `web/okutma.py` + `core/kayit.py`: QR okutma → doğrulama → mola kaydı → kural kontrolü → izin akışı |
| **3 · İnsan katmanı** | Yönetici onaylar/reddeder, kaydı elle düzeltir; çalışan itiraz eder. **Son karar insandadır.** |
| **4 · Araç / model katmanı** | Flask, dinamik QR (`core/qr.py`), konum kontrolü, SQLite, TF-IDF + gömme ile bilgi getirme (RAG), yerel LLM (`core/llm.py`, Ollama) |
| **5 · Veri katmanı** | `core/db.py`: şube, çalışan, vardiya, hareket, mola, izin, uyarı, itiraz, takas, bildirim, denetim günlüğü |

### Yoğunluk motoru (projenin kalbi): `core/yogunluk.py`
Her saat için şu skoru hesaplar: **beklenen müşteri ÷ (o saatte çalışan personel × kişi başı kapasite)**.
Beklenen müşteri; saat profili, haftanın günü, maaş günü (ayın 1'i ve 15'i) ve ay sonuna göre değişir. Personel ise vardiya planından ve onaylı izinlerden gelir. Sonuç üç renge çevrilir:

- 🟩 **Rahat:** izin ve mola otomatik onaylanır (otomatik onay Ayarlar'dan kapatılabilir; otomatik onaylar listelenir ve geri alınabilir)
- 🟨 **Normal:** karar yöneticiye düşer
- 🟥 **Yoğun:** otomatik izin kapalıdır, sistem en yakın rahat saati önerir

Motorun varsayımları (saatlik müşteri profili, kişi başı kapasite, eşikler) gerçek şube verisinden ölçülmedi; **Ayarlar › Yoğunluk motorunun varsayımları** tablosunda her birinin nasıl kalibre edileceği yazılıdır.

Aynı motor şunları da besler: **mola sırası** (kasada en az 2 kişi kalmalı), **"Ne olursa?" simülatörü**, **gelecek hafta personel ihtiyaç tahmini** ve **yoğunluk takvimi**.

### İş Kanunu kural motoru: `core/kurallar.py`
- Ara dinlenme (Md. 68): 4 saate kadar 15 dk, 4–7,5 saat 30 dk, 7,5 saatten fazla 1 saat
- Haftalık en çok 45 saat (Md. 63), fazla mesai %50 zamlı (Md. 41)
- Yıllık izin (Md. 53): 1–5 yıl 14 gün, 5–15 yıl 20 gün, 15+ yıl 26 gün
- Vardiyalar arası en az 11 saat dinlenme (Çalışma Süreleri Yönetmeliği)
- 4,5 saat molasız çalışma uyarısı **işletme kuralıdır**, kanun maddesi değildir

> Değerler proje amaçlıdır; gerçek kullanımda güncel mevzuattan kontrol edilmelidir.

---

## Özellikler

**Yönetici paneli**
- Canlı durum, onay bekleyen izinler (ajan önerisiyle), uyarılar, bugünün yoğunluk şeridi
- Canlı market haritası (izometrik, animasyonlu)
- Vardiya planı: haftalık tablo, ekle/düzenle, geçen haftayı kopyala, yayınla (çalışana bildirim gider), otomatik kural kontrolleri, takas onayı
- Yoğunluk takvimi, "Ne olursa?" simülatörü, gelecek hafta ihtiyaç tahmini
- Uyarılar: şüpheli kayıtları elle düzeltme, itirazlar, bildirimler, **denetim günlüğü**
- Raporlar: rapor ajanının haftalık özeti, adalet göstergesi (hafta sonu dağılımı), fazla mesai ve ücret özeti, şube karşılaştırması, **Excel uyumlu puantaj (CSV)**
- Değerlendirme: saldırı testleri, politika asistanı yöntem karşılaştırması, kör test
- Personel: çalışan ekleme, ilk giriş kodları, PIN sıfırlama, cihaz sıfırlama, kilit açma
- Ayarlar: minimum personel, kasa sayısı, QR konum yarıçapı, saatlik ücret, otomatik onay, konum zorunluluğu, kiosk cihazları, Ollama, açık/koyu tema, yönetici hesabı, varsayımlar tablosu

**Çalışan uygulaması (PWA)**
- Ana sayfa: durum, molada geri sayım, mola sırası ("şu an çıkabilirsin" / "Ayşe dönünce")
- QR okutma: kamera ile, elle kod girerek; **çevrimdışı mod** (internet yokken kayıt telefonda bekler, bağlantı gelince gönderilir)
- Vardiyam: haftalık plan, yeni vardiya bildirimi, **vardiya takası**
- İzin al: renkli saat seçimi, anında karar, tüm gün izin, izin bankası
- Asistan: politika soruları ve kişisel sorular ("kaç gün iznim kaldı", "yarın 2 saat izin")
- Kayıtlarım: kendi kayıtları ve **itiraz**
- "Bugün gelemiyorum": hastalık bildirimi, boşalan vardiya uygun arkadaşlara teklif edilir

**Hileye dayanıklılık ve güvenlik**
- QR kod her 20 saniyede değişir (HMAC imzalı); ekran görüntüsü reddedilir, aynı kod ikinci kez kullanılamaz
- QR yalnızca yöneticinin yetkilendirdiği kiosk cihazına verilir
- Çevrimdışı kayıt: okutma zamanı telefonun söylediği değil, QR'daki imzalı pencerenin zamanıdır; 2 dakikadan geç gelen kayıt incelemeye düşer
- Konum yoksa veya şube dışındaysa inceleme; telefon hesaba bağlıdır (HttpOnly çerez), başka telefondan okutma incelemeye düşer
- Kişisel PIN (ilk girişte belirlenir, zayıf PIN kabul edilmez), 5 hatalı denemede 10 dk kilit
- Oturum anahtarı ilk çalıştırmada rastgele üretilir (`instance/oturum.key`, git'e girmez); çerezler HttpOnly + SameSite
- Canlı durum API'si yalnızca yöneticiye açık; yönetici önizlemesi salt okunur

**KVKK ve şeffaflık**
- Konum yalnızca QR okutulduğu anda kontrol edilir, sürekli takip yoktur
- Çalışan kendi kayıtlarını görür ve itiraz edebilir
- Tüm kararlar denetim günlüğüne yazılır; ajanlar yalnızca öneri verir

---

## Proje yapısı

```
mola-takip/
├── baslat.bat / baslat_telefon.bat          # Windows: çift tıkla
├── baslat.command / baslat_telefon.command   # macOS
├── baslat.sh                                 # Linux
├── app.py                 # başlatıcı (--telefon: ağdaki telefonlara HTTPS ile aç)
├── degerlendir.py         # politika asistanı ölçümü
├── requirements.txt
├── core/                  # iş kuralları (Flask'tan bağımsız)
│   ├── db.py              # SQLite şeması
│   ├── saat.py            # demo / gerçek saat
│   ├── kurallar.py        # İş Kanunu kural motoru
│   ├── yogunluk.py        # yoğunluk motoru + varsayımlar tablosu
│   ├── kayit.py           # giriş-çıkış, mola, mola sırası, bakiye
│   ├── ajanlar.py         # 4 ajan, LLM metin denetimleri, değerlendirme
│   ├── llm.py             # Ollama istemcisi (yalnız standart kütüphane)
│   ├── guvenlik.py        # PIN, kilit, cihaz bağlama, kiosk yetkisi
│   ├── qr.py              # dinamik QR, imzalı pencere doğrulama
│   └── simulasyon.py      # demo verisi ve canlı simülasyon
├── web/                   # Flask blueprint'leri
│   ├── __init__.py        # uygulama kurulumu, çerez ayarları
│   ├── giris.py           # kurulum, giriş, PIN belirleme
│   ├── yonetici.py        # yönetici paneli
│   ├── calisan.py         # çalışan uygulaması (PWA)
│   ├── api.py             # JSON uçları, kiosk, QR bağlantısı
│   ├── okutma.py          # QR okutma doğrulaması
│   └── ortak.py           # yetki kontrolleri, güvenli girdi okuma
├── data/
│   ├── politika.md                 # mola ve izin politikası (asistanın bilgi kaynağı)
│   ├── izin_senaryolari.json       # kör test senaryoları
│   └── test/                       # ayar ve test soru setleri, ölçüm sonuçları
├── tests/                 # saldırı, LLM ve sayfa testleri
├── templates/  static/
```

Veritabanı ilk çalıştırmada `instance/mola.db` olarak oluşur. Sıfırlamak için Ayarlar'daki **Demo verisini baştan oluştur** butonunu kullan (yönetici hesabı, ayarlar, kiosk yetkileri ve kör test kararları korunur; çalışanların ilk giriş kodları yenilenir). `instance` klasörü tamamen silinirse kurulum ekranı yeniden gelir. **`instance/` klasörü git'e eklenmemelidir** (veritabanı, QR gizli anahtarı ve oturum anahtarı içerir).

---

## Notlar

- Yapay zekâ bileşenleri **API anahtarı gerektirmez**: kararlar kural motorunda, metinler yerel LLM'de (Ollama). Ollama yoksa uygulama internetsiz ve LLM'siz çalışmaya devam eder.
- Uygulama Flask'ın geliştirme sunucusuyla çalışır; ders projesi ve demo içindir, gerçek bir şubede kullanılmadan önce bir üretim sunucusu (ör. waitress/gunicorn + gerçek sertifika) gerekir.
- Kullanılan açık kaynak kütüphaneler: Flask, qrcode, html5-qrcode (`static/vendor`, Apache 2.0 lisanslı).
