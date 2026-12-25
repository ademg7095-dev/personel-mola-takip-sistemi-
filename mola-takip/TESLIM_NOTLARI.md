# Teslim notları — proje değerlendirmesinden sonra yapılanlar

Bu dosya, hocanın "Proje Değerlendirmesi" belgesindeki her maddenin projede nasıl karşılandığını ve **ekibin kendisinin yapması gerekenleri** listeler. Final raporu: `Final_Raporu.docx`. Rapor teslime hazırdır; LLM ölçümünü veya kör testi yaparsanız sonuçları Bölüm 6.2 ve 6.3'e ekleyin.

---

## 1. Önce yapılacaklar (sizin yapmanız gerekenler)

### 1.1 GitHub deposunu temizleyin
Değerlendirmede depoda `instance/mola.db`, `__pycache__` klasörleri ve kök README'de kişisel bilgiler (telefon, e-posta, öğrenci no) olduğu belirtildi. Veritabanında QR gizli anahtarı da vardı.

```bash
# depo klasöründe
git rm -r --cached instance __pycache__ core/__pycache__ 2>nul
git rm --cached -r "*.pyc" 2>nul
# .gitignore bu teslimde güncellendi (instance/, __pycache__/, *.pyc, *.db, *.key)
git add .gitignore
git commit -m "Veritabanı, önbellek ve gizli anahtarlar depodan çıkarıldı"
```
- Kök README'deki telefon / e-posta / öğrenci numarasını silin (ad-soyad yeterli).
- Bu dosyalar geçmiş commit'lerde hâlâ görünür. Depo herkese açıksa en kolay yol: yeni, temiz bir depo açıp bu sürümü oraya yüklemek (ya da `git filter-repo` ile geçmişi temizlemek). Yeni kurulumda QR anahtarı ve oturum anahtarı zaten yeniden üretilir; eski anahtarlar geçersizdir.

### 1.2 LLM ölçümünü kendi bilgisayarınızda çalıştırın
Bu sürümde LLM kodu ve testleri hazır, ama gerçek model ölçümü Ollama'nın kurulu olduğu bir bilgisayarda yapılmalı (model indirmek gerekiyor):
1. README › "Yerel yapay zekâ (Ollama)" adımlarıyla Ollama + `qwen2.5:3b` + `bge-m3` kurun.
2. `python degerlendir.py` çalıştırın (ya da Değerlendirme sayfasındaki "Politika testini çalıştır").
3. Çıkan tabloyu (TF-IDF / gömme / hibrit, LLM'li ve LLM'siz) final raporundaki **Tablo 2**'ye yazın.
   Şu an dosyadaki sonuç yalnız TF-IDF: **21/37 (%57)**; hocanın 4 sorusunda 0/4. Bu, LLM'siz yöntemin zayıf olduğunu gösteren dürüst başlangıç (baseline) değeridir, değiştirmeyin.

### 1.3 Hocanın diğer 6 sorusunu ekleyin
Değerlendirmede asistan 10 yeni soruyla denendi ama belgede 4'ü yazıyor. Diğer 6 soruyu hocadan isteyip `data/test/politika_test.json` dosyasına `"tur": "hoca"` ile ekleyin (doğru madde numarasıyla; politikada yoksa `"madde": null`). **Bu soruları eşik ayarlamada kullanmayın** (ayar seti ayrı dosyada).

### 1.4 Kör testi gerçek bir yöneticiyle yapın
Yönetici › Değerlendirme › **Kör test formu**: 24 izin senaryosu, sistemin önerisi gösterilmeden. Bir (tercihen 2–3) gerçek market yöneticisi / vardiya sorumlusu doldurmalı. Kendiniz doldurmayın; ölçüm anlamsız olur. İsterseniz `data/izin_senaryolari.json` dosyasına gerçek şube durumlarından senaryo ekleyin. Sonucu final raporundaki **Tablo 3**'e yazın.

### 1.5 Pilot uygulamayı hocayla konuşun
Değerlendirmede küçük bir pilot önerildi. Gerçek bir şubede denemek mümkün değilse, bunu final raporunda "Sınırlılıklar" bölümünde açıkça yazın (taslakta yazıyor). Mümkünse 1–2 gün, birkaç gönüllüyle telefon modunda deneyip gözlemlerinizi ekleyin.

### 1.6 Final raporundaki boşlukları doldurun
Görev dağılımı (kim hangi bölümü yaptı), tarih, LLM sonuçları, kör test sonuçları, pilot notu.

---

## 2. Değerlendirmedeki maddeler → yapılanlar

### Madde 1 — Hile (QR, çevrimdışı, konum, cihaz, PIN, anahtar)
| Sorun | Bu sürümde |
|---|---|
| `/api/demo-kod` ucu geçerli QR kodunu veriyordu | Uç kaldırıldı; "Hile dene" demo butonları da kaldırıldı |
| `/api/kiosk` herkese açıktı | Kiosk yetkilendirme: yalnızca yöneticinin yetkilendirdiği cihaz (HttpOnly çerez) QR alabilir |
| Çevrimdışı kayıtta her kod ("1" dahil) kabul ediliyordu; harfli şube 500 hatası veriyordu | QR adresinde imzalı pencere numarası var (`/q/şube/pencere/kod`); çevrimdışı kayıt imzayla doğrulanır. Bütün girdiler güvenle okunur (bozuk veri → red, sunucu hatası yok) |
| İstemci `gecikme` alanıyla kaydı geçmişe atabiliyordu | Alan kaldırıldı; okutma zamanı imzalı pencereden hesaplanır; 2 dk'dan geç gelen kayıt incelemeye düşer; 12 saatten eski kod reddedilir |
| Konum / cihaz bilgisi yoksa "geçti" sayılıyordu | Konum yoksa inceleme (ayarla kapatılabilir, varsayılan açık). Cihaz kimliği artık sunucunun ürettiği HttpOnly çerez; localStorage'daki uydurulabilir kimlik kaldırıldı |
| Herkesin PIN'i 1234 | Çalışan no + kişisel PIN; ilk girişte tek kullanımlık kod, zayıf PIN yasak, 5 hatada 10 dk kilit; yönetici panelinde PIN/cihaz sıfırlama |
| Oturum anahtarı kodda sabit; QR anahtarı commit'li veritabanında | Oturum anahtarı ilk çalıştırmada rastgele (`instance/oturum.key`), `instance/` git dışında |
| — (ek) | `/api/canli` yalnız yönetici; yönetici önizlemesi salt okunur; varsayılan olarak yalnız bu bilgisayara açık (127.0.0.1), telefon modu HTTPS + uyarı; çerezler SameSite=Lax; aynı QR kodu ikinci kez kullanılamaz |

Kanıt: `tests/test_saldiri.py` — 29 senaryo, hepsi geçiyor (Değerlendirme sayfasında tablo).

### Madde 2 — LLM / RAG
| İstenen | Bu sürümde |
|---|---|
| Politika asistanına LLM (Ollama), yalnız getirilen maddeye dayanarak, madde numarasıyla | `core/llm.py` + `PolitikaAsistani.llm_cevap`: ilk 3 madde modele verilir, JSON `{madde, cevap}` istenir, verilmeyen madde numarası / bozuk cevap atılır. LLM yoksa eski yöntem yedek |
| İzin ajanında LLM yalnız gerekçe yazsın | `llm_izin_aciklamasi`: karar kural motorunda; metin kararla çelişirse veya uydurma sayı içerirse atılır |
| Rapor özeti + sayı kontrolü | `llm_rapor_ozeti`: özetteki her sayı raporda olmalı, yoksa "tutarsız" uyarısı (Raporlar sayfasındaki buton) |
| Gömme modeli / hibrit, eşik altında "bulamadım" | `bge-m3` gömme + TF-IDF hibrit; eşik yalnız ayar setiyle seçilir (`data/test/esikler.json`) |
| ≥30 soruluk ayrık test seti, 3 yöntemi karşılaştır | `data/test/politika_test.json` 37 soru (hocanın 4 sorusu, günlük dil, yazım hatası, politikada olmayan); `degerlendir.py` karşılaştırma yapar |

### Madde 3 — Döngüsel ölçüm, otomatik onay
| Sorun | Bu sürümde |
|---|---|
| Hile yakalama %100 simülasyon bayraklarından | Kaldırıldı → saldırı testleri gerçek HTTP uçlarına |
| Ajan–yönetici uyumu %76,9 rastgele üretilmişti | Rastgele yönetici kararları kaldırıldı. Geçmiş demo talepleri `karar_kaynagi='simulasyon'` ile işaretli ve hiçbir ölçümde kullanılmıyor → yerine kör test |
| Politika doğruluğu başlık kelimeleriyle yazılmış soru setinden | Ayar / test setleri ayrıldı; test seti günlük dilde |
| Otomatik onay "nihai karar insanda" ile çelişiyor | Ayarlar'da açılıp kapatılabilir; "Otomatik onaylananlar" listesinde gerekçesiyle görünür ve **Geri al** butonu var (çalışana bildirim gider). Final raporunda öneriden sapma olarak gerekçelendirildi |
| Yoğunluk motoru varsayımları belirsiz | Ayarlar › Varsayımlar tablosu (değer, dayanak, nasıl kalibre edilir); raporda sınırlılık |

### Madde 4 — Depo ve küçük notlar
- Depo temizliği: yukarıdaki 1.1 (sizin yapmanız gerekiyor).
- Kural motoru yorumlarında İş Kanunu madde numaraları; yorgunluk uyarısının **işletme kuralı** olduğu belirtildi (kodda, Ayarlar'da, README'de).
- `app.py` 900 satırdan blueprint'lere bölündü (`web/`).
- Çalışan girişi isim listesinden değil çalışan numarasıyla.
- README: ağ uyarısı, test edilen Python sürümü, Ollama kurulumu, testler.

---

## 3. Sunumda gösterilebilecek akış (5 dk)
1. Değerlendirme sayfası → "Saldırı testlerini çalıştır" → 29/29 tablo.
2. Kiosk yetkisiz cihazda açılmıyor; yöneticiyle yetkilendir.
3. Çalışan ilk giriş → PIN belirle → QR'ı okut / kodu elle gir.
4. Ayarlar → otomatik onayı kapat; İzinler → otomatik onaylananı geri al.
5. Asistan (Ollama açıkken) hocanın sorularını sor ("Ücretsiz izin alabilir miyim?", "Rahatsızlandım, işe gidemeyeceğim…") ve hangi maddeyi gösterdiğini göster. Sonuçları önceden kendi bilgisayarınızda deneyin.
6. Değerlendirme → politika yöntem tablosu (TF-IDF vs. LLM) ve kör test sonucu.
