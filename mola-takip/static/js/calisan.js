// Çalışan uygulaması ortak kodu: çevrimdışı kuyruk, service worker
// Cihaz kimliği artık burada üretilmiyor: sunucu girişte HttpOnly bir çerez veriyor (JavaScript okuyamaz, kopyalanamaz).
(function () {
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(function () {});

  function kuyruk() { try { return JSON.parse(localStorage.getItem('mt_kuyruk') || '[]'); } catch (e) { return []; } }
  function kaydet(k) { try { localStorage.setItem('mt_kuyruk', JSON.stringify(k)); } catch (e) {} }
  function uyari() {
    var el = document.getElementById('cevrimdisi');
    if (el) el.classList.toggle('gizli', navigator.onLine && kuyruk().length === 0);
  }

  // QR okutma: internet yoksa kuyruğa al, gelince gönder
  // Çevrimdışı kayıtta okutma zamanını telefon söylemez: sunucu, QR'daki imzalı 20 sn'lik pencere
  // numarasından hesaplar. 2 dakikadan geç gelen kayıt incelemeye düşer.
  window.mtOkut = async function (veri) {
    try {
      var r = await fetch('/api/okut', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(veri) });
      if (r.status >= 500) throw new Error('sunucu');
      return await r.json();
    } catch (e) {
      if (veri.pencere == null) {
        return { ok: false, durum: 'hata', mesaj: 'İnternet yok. Çevrimdışıyken kod elle girilemez; kiosktaki QR kodu kamerayla okut.' };
      }
      var k = kuyruk(); veri.kaynak = 'cevrimdisi'; k.push(veri); kaydet(k); uyari();
      return { ok: true, cevrimdisi: true, mesaj: 'İnternet yok: kaydın telefonda saklandı, bağlantı gelince gönderilecek. 2 dakikadan geç giderse yönetici onayına düşer.' };
    }
  };
  async function gonder() {
    var k = kuyruk(); if (!k.length || !navigator.onLine) return;
    var kalan = [];
    for (var i = 0; i < k.length; i++) {
      var v = k[i];
      try { var r = await fetch('/api/okut', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(v) }); if (r.status >= 500) kalan.push(v); }
      catch (e) { kalan.push(v); }
    }
    kaydet(kalan); uyari();
    if (!kalan.length && k.length) location.reload();
  }
  window.addEventListener('online', gonder);
  window.addEventListener('offline', uyari);
  uyari(); gonder();
})();

function mmss(s) { s = Math.max(0, Math.floor(s)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }
