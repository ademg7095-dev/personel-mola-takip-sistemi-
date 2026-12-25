// Canlı market haritası: izometrik sahne üzerinde personel, müşteri ve arabaları canlandırır.
(function () {
  const S = 28, OX = 642, OY = 190, K = S * 0.866;
  const P = (x, y) => [OX + (x - y) * K, OY + (x + y) * S * 0.5];
  const lerp = (a, b, f) => a + (b - a) * f;
  const plen = p => { let t = 0; for (let i = 0; i < p.length - 1; i++) t += Math.hypot(p[i + 1][0] - p[i][0], p[i + 1][1] - p[i][1]); return t; };
  const walk = (p, d) => {
    for (let i = 0; i < p.length - 1; i++) {
      const a = p[i], b = p[i + 1], l = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (d <= l) { const f = l ? d / l : 0; return [lerp(a[0], b[0], f), lerp(a[1], b[1], f)]; }
      d -= l;
    }
    return p[p.length - 1];
  };
  const loop = (p, sp, t) => { const c = p.concat([p[0]]); return walk(c, (t * sp) % plen(c)); };
  const mmss = s => { s = Math.max(0, Math.floor(s)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
  const ROL = { Kasa: '#2563EB', Reyon: '#7C3AED', Depo: '#B45309' };
  const RENK = { yesil: '#15803D', turuncu: '#C2410C', kirmizi: '#B91C1C' };
  const SOHBET = ['Bugün çok yoğun', 'Çay tazelendi', 'Akşam maç var', 'Kasa uzadı yine', 'Bir çay daha?', 'Hafta sonu izindeyim'];
  const KOLTUK = [[25.2, 0.6], [28.0, 3.4], [25.2, 4.2], [28.0, 7.0], [25.2, 3.2], [27.8, 0.6], [25.2, 6.8], [27.8, 4.2]];
  const KASA_YER = [[4.6, 9.85], [4.6, 12.25]];
  const ROTA = {
    Reyon: [[[7.4, 8.0], [21.6, 8.0], [21.6, 10.8], [7.4, 10.8]], [[7.4, 5.2], [21.6, 5.2], [21.6, 8.0], [7.4, 8.0]], [[9.5, 13.1], [19.5, 13.1], [19.5, 15.9], [9.5, 15.9]]],
    Depo: [[[2.4, 4.6], [5.0, 4.6], [5.2, 3.8], [6.8, 3.8], [7.4, 5.2], [13, 5.2], [7.4, 5.2], [6.8, 3.8], [5.2, 3.8], [5.0, 4.6]], [[1.6, 2.2], [4.6, 2.2], [4.6, 4.4], [1.6, 4.4]]],
    Kasa: [[[7.4, 13.1], [7.4, 15.9], [21.6, 15.9], [21.6, 13.1]]]
  };
  const KAPI_IC = [23.0, 11.2], KAPI_DIS = [25.2, 11.2], AVLU = [28.6, 9.6];
  const on = document.getElementById('on'), arka = document.getElementById('arka');
  // Sahneyi ekran genişliğine sığdır
  const kap = document.getElementById('sahne-kap'), sahne = document.getElementById('sahne');
  function sigdir() {
    const k = Math.min(1, (kap.clientWidth - 16) / 1600);
    sahne.style.transform = 'scale(' + k + ')';
    kap.style.height = (1020 * k + 16) + 'px';
  }
  window.addEventListener('resize', sigdir); sigdir();
  let veri = null, alindi = 0, mod = 'canli', araba = null;
  const t0 = performance.now();
  const ajan = {};   // kalıcı DOM düğümleri ve konumlar

  fetch('/static/img/araba.json').then(r => r.json()).then(a => { araba = a; arabalariKur(); });

  function dugum(id, kap) {
    if (ajan[id]) return ajan[id];
    const el = document.createElement('div');
    el.style.cssText = 'position:absolute;left:0;top:0;transform:translate(-50%,-100%);display:flex;flex-direction:column;align-items:center;pointer-events:none;transition:opacity .6s';
    el.innerHTML = '<div class="bl" style="display:none;background:#fff;border:1px solid #CBD5E1;border-radius:10px;padding:3px 8px;font-size:12px;color:#111827;white-space:nowrap;margin-bottom:3px"></div>' +
      '<div class="tg" style="white-space:nowrap;margin-bottom:3px"></div><div style="display:flex;align-items:flex-end;gap:2px"><div style="display:flex;flex-direction:column;align-items:center">' +
      '<div class="hd" style="border-radius:50%;background:#E8B98A;border:1.5px solid #fff;margin-bottom:1px"></div><div class="bd" style="border:1.5px solid #fff"></div></div>' +
      '<div class="ek"></div></div><div style="width:26px;height:8px;border-radius:50%;background:rgba(15,23,42,.2);margin-top:-4px"></div>';
    (kap || on).appendChild(el);
    ajan[id] = { el, x: null, y: null, yol: [], tg: el.querySelector('.tg'), bl: el.querySelector('.bl'), hd: el.querySelector('.hd'), bd: el.querySelector('.bd'), ek: el.querySelector('.ek'), son: '' };
    return ajan[id];
  }
  function yerlestir(a, x, y, hareket, t, i) {
    const [sx, sy] = P(x, y);
    const bob = hareket ? Math.abs(Math.sin(t * 7 + i)) * 2.5 : 0;
    a.el.style.left = sx.toFixed(1) + 'px'; a.el.style.top = (sy - bob).toFixed(1) + 'px';
    a.el.style.zIndex = Math.round((x + y) * 10 + 500);
  }
  function gorunum(a, opt) {
    const key = JSON.stringify(opt);
    if (a.son === key) return; a.son = key;
    const k = opt.musteri;
    a.hd.style.width = a.hd.style.height = (k ? 12 : 14) + 'px';
    a.bd.style.width = (k ? 17 : 20) + 'px'; a.bd.style.height = (opt.oturuyor ? 14 : k ? 21 : 24) + 'px';
    a.bd.style.borderRadius = opt.oturuyor ? '9px 9px 8px 8px' : '9px 9px 5px 5px';
    a.bd.style.background = opt.renk;
    a.ek.innerHTML = opt.oturuyor ? '<svg width="9" height="12" viewBox="0 0 9 12"><path d="M0.5,0.5 L8.5,0.5 L6.6,5.5 L7.6,11.5 L1.4,11.5 L2.4,5.5 Z" fill="#B45309" stroke="#fff"/></svg>' :
      (opt.sepet ? '<div style="width:9px;height:7px;border-radius:2px;background:#DC2626;border:1px solid #fff;margin-bottom:6px"></div>' : '');
  }
  function etiket(a, metin, stil) {
    if (a.tg.textContent !== metin) a.tg.textContent = metin;
    if (a.tg.dataset.s !== stil) { a.tg.style.cssText = 'white-space:nowrap;margin-bottom:3px;' + stil; a.tg.dataset.s = stil; }
  }

  // ---- arabalar
  const COLS = [['#DC2626', '#B91C1C', '#991B1B'], ['#2563EB', '#1D4ED8', '#1E40AF'], ['#F8FAFC', '#CBD5E1', '#94A3B8'], ['#16A34A', '#15803D', '#166534']];
  const arabalar = [];
  function arabalariKur() {
    [['y', 33.6, 1, 3.2, 0, on], ['x', 19.7, -1, 3.0, 25, on], ['x', -2.1, -1, 2.9, 30, arka]].forEach(([eksen, sabit, yon, hiz, off, kap], i) => {
      const el = document.createElement('div');
      el.style.cssText = 'position:absolute;left:0;top:0;pointer-events:none';
      const [t, f, s] = COLS[i % COLS.length];
      el.innerHTML = '<svg width="120" height="100" viewBox="0 0 120 100">' + araba[eksen].replace(/COLT/g, t).replace(/COLF/g, f).replace(/COLS/g, s) + '</svg>';
      kap.appendChild(el);
      arabalar.push({ el, eksen, sabit, yon, hiz, off });
    });
  }

  // ---- canlı veri
  async function cek() {
    try { veri = await (await fetch('/api/canli?sube=' + SUBE)).json(); alindi = performance.now(); listeler(); } catch (e) {}
  }
  cek(); setInterval(cek, 3000);
  document.querySelectorAll('[data-mod]').forEach(b => b.onclick = () => { mod = b.dataset.mod; document.querySelectorAll('[data-mod]').forEach(x => x.classList.toggle('aktif', x === b)); });

  function moladaSn(p) { return p.gecen_sn + (performance.now() - alindi) / 1000 * (veri.mod === 'demo' ? veri.hiz : 1); }
  function renk(p) { const g = moladaSn(p), h = p.hak_dk * 60; return g > h ? 'kirmizi' : g >= h - 180 ? 'turuncu' : 'yesil'; }

  function listeler() {
    const mol = veri.personel.filter(p => p.durum === 'molada');
    document.getElementById('mola-baslik').textContent = 'Molada · ' + mol.length + ' kişi';
    document.getElementById('mola-liste').innerHTML = mol.map(p => {
      const g = moladaSn(p), h = p.hak_dk * 60, r = renk(p);
      const ad = { yesil: 'Süre içinde', turuncu: 'Süre doluyor', kirmizi: 'Süre aşıldı' }[r];
      return `<div style="padding:9px 0;border-top:1px solid var(--cizgi2)"><div style="display:flex;justify-content:space-between;align-items:center;font-size:14px"><b>${p.kisa}</b><span class="cip" style="background:${RENK[r]};color:#fff">${ad}</span></div>
        <div style="display:flex;justify-content:space-between;font-size:13px;color:var(--soluk);margin-top:4px"><span>${mmss(g)} / ${p.hak_dk}:00</span><span>${g > h ? '+' + mmss(g - h) + ' aşım' : mmss(h - g) + ' kaldı'}</span></div>
        <div class="cubuk" style="margin-top:6px"><i style="width:${Math.min(100, g / h * 100)}%;background:${RENK[r]}"></i></div></div>`;
    }).join('') || '<div class="alt-yazi">Şu an molada kimse yok.</div>';
    document.getElementById('calisan-liste').innerHTML = veri.personel.filter(p => p.durum === 'calisiyor').map(p =>
      `<div style="display:flex;justify-content:space-between;font-size:14px;padding:7px 0;border-top:1px solid var(--cizgi2)"><span><b>${p.kisa}</b> <span class="alt-yazi">· ${p.rol}</span></span><span>${p.mola_kalan} dk kaldı</span></div>`).join('');
    const y = veri.yogunluk;
    document.getElementById('h-yog').textContent = y.seviye_ad;
    document.getElementById('h-yog').style.color = { yesil: 'var(--yesil)', sari: 'var(--sari)', kirmizi: 'var(--kirmizi)' }[y.seviye];
    document.getElementById('h-per').textContent = veri.icerde + ' / ' + veri.molada;
  }

  // ---- personel hedef konumu
  function hedef(p, i, t, kasaSira, rolSira) {
    if (p.durum === 'molada') return { x: KOLTUK[i % KOLTUK.length][0], y: KOLTUK[i % KOLTUK.length][1], dis: true, oturuyor: true };
    if (p.rol === 'Kasa' && kasaSira < 2) return { x: KASA_YER[kasaSira][0], y: KASA_YER[kasaSira][1] };
    const rotalar = ROTA[p.rol] || ROTA.Reyon;
    const r = rotalar[rolSira % rotalar.length];
    const q = loop(r, 0.9 + (rolSira % 3) * 0.15, t + rolSira * 7);
    return { x: q[0], y: q[1], hareket: true };
  }

  function kare() {
    const t = (performance.now() - t0) / 1000;
    if (veri) {
      const goster = new Set();
      let kasaSira = 0, molaSira = 0; const rolSay = {};
      const faz = Math.floor(t / 3);
      const molada = veri.personel.filter(p => p.durum === 'molada');
      veri.personel.forEach(p => {
        if (p.durum !== 'calisiyor' && p.durum !== 'molada') return;
        const id = 'p' + p.id; goster.add(id);
        const a = dugum(id);
        let h;
        if (p.durum === 'molada') h = hedef(p, molaSira++, t);
        else { const rs = rolSay[p.rol] = (rolSay[p.rol] || 0) + 1; h = hedef(p, 0, t, p.rol === 'Kasa' ? kasaSira++ : 9, rs - 1); }
        // içeri-dışarı geçişte kapıdan yürü
        const disarida = a.x !== null && a.x > 24.2;
        if (a.x === null) { a.x = h.x; a.y = h.y; }
        else if (!!h.dis !== disarida && a.yol.length === 0) a.yol = h.dis ? [KAPI_IC, KAPI_DIS, AVLU] : [AVLU, KAPI_DIS, KAPI_IC];
        let hedefNokta = a.yol.length ? a.yol[0] : [h.x, h.y];
        const dx = hedefNokta[0] - a.x, dy = hedefNokta[1] - a.y, d = Math.hypot(dx, dy);
        const adim = (a.yol.length || d > 1.5 ? 3.2 : 12) / 60;
        if (d <= adim) { a.x = hedefNokta[0]; a.y = hedefNokta[1]; if (a.yol.length) a.yol.shift(); }
        else { a.x += dx / d * adim; a.y += dy / d * adim; }
        const yuruyor = d > 0.05;
        yerlestir(a, a.x, a.y, yuruyor || h.hareket, t, p.id);
        const otur = h.oturuyor && !yuruyor;
        gorunum(a, { renk: ROL[p.rol], oturuyor: otur });
        a.el.style.opacity = 1;
        if (p.durum === 'molada') {
          const g = moladaSn(p), r = renk(p);
          etiket(a, p.ad + ' · ' + mmss(g) + (g > p.hak_dk * 60 ? ' (+' + mmss(g - p.hak_dk * 60) + ')' : ''),
            `font-size:12px;font-weight:700;color:#fff;background:${RENK[r]};padding:2px 7px;border-radius:999px;box-shadow:0 0 0 2px #fff`);
          const idx = molada.indexOf(p);
          const konus = otur && molada.length > 1 && (idx % 2 === faz % 2) && idx < 4;
          a.bl.style.display = konus ? 'block' : 'none';
          if (konus) a.bl.textContent = SOHBET[(faz + idx) % SOHBET.length];
        } else {
          etiket(a, p.ad + ' · mola ' + p.mola_kalan + ' dk', 'font-size:12px;font-weight:600;color:#1F2937;background:#fff;border:1px solid #94A3B8;padding:1px 6px;border-radius:999px');
          a.bl.style.display = 'none';
        }
      });
      // müşteriler
      const sabit = { sakin: 12, normal: 45, yogun: 100 };
      const musteri = mod === 'canli' ? veri.yogunluk.musteri : sabit[mod];
      const hedefSayi = Math.min(28, Math.round(2 + musteri / 3.8));
      document.getElementById('h-mus').textContent = musteri + '/saat';
      const ic = [[[21.6, 10.6], [21.6, 5.2], [7.4, 5.2]], [[21.6, 8.0], [7.4, 8.0]], [[21.6, 13.1], [7.4, 13.1]], [[21.6, 10.8], [7.4, 10.8]]];
      const CC = ['#9CA3AF', '#64748B', '#0D9488', '#65A30D', '#DB2777', '#78716C', '#0EA5E9'];
      for (let i = 0; i < 28; i++) {
        const ent = i % 3, lane = i % 3 === 0 ? 14.0 : 11.6;
        const bas = ent === 0 ? [[31.4, -12], [31.4, 10.6]] : ent === 1 ? [[31.4, 30], [31.4, 10.6]] : [[-12, 17.9], [27.2, 17.9], [27.2, 10.6]];
        const son = ent === 0 ? [[31.4, 11.9], [31.4, 30]] : ent === 1 ? [[31.4, 11.9], [31.4, -12]] : [[27.8, 11.9], [27.8, 17.9], [44, 17.9]];
        const yol = bas.concat([[24.8, 10.6], [23.2, 10.6]], ic[i % 4], [[7.4, lane], [1.2, lane], [1.2, 15.9], [22.8, 15.9], [22.8, 11.9], [24.8, 11.9]], son);
        const L = plen(yol), sp = 1.3 + (i % 5) * 0.12;
        const q = walk(yol, (t * sp + i * (L / 28) * 1.7) % L);
        const a = dugum('m' + i);
        yerlestir(a, q[0], q[1], true, t, i);
        gorunum(a, { renk: CC[i % CC.length], musteri: true, sepet: i % 3 !== 1 });
        etiket(a, 'Müşteri', 'font-size:11px;font-weight:600;color:#374151;background:#F3F4F6;border:1px solid #D1D5DB;padding:0 6px;border-radius:999px');
        a.el.style.opacity = i < hedefSayi ? 1 : 0;
      }
      // yayalar
      [[[30.9, -12], [30.9, 30], 1.0, 0, on], [[44, 18.2], [-14, 18.2], 1.1, 20, on], [[-0.6, -14], [-0.6, 30], 1.1, 7, arka]].forEach(([s, e, sp, off, kap], i) => {
        const L = Math.hypot(e[0] - s[0], e[1] - s[1]), f = ((t * sp + off) % L) / L;
        const a = dugum('y' + i, kap);
        yerlestir(a, lerp(s[0], e[0], f), lerp(s[1], e[1], f), true, t, i);
        gorunum(a, { renk: CC[(i + 2) % CC.length], musteri: true });
        etiket(a, 'Müşteri', 'font-size:11px;font-weight:600;color:#374151;background:#F3F4F6;border:1px solid #D1D5DB;padding:0 6px;border-radius:999px');
      });
      // görünmeyen personeli gizle
      Object.keys(ajan).forEach(id => { if (id[0] === 'p' && !goster.has(id)) ajan[id].el.style.opacity = 0; });
      arabalar.forEach(c => {
        const span = c.eksen === 'y' ? 48 : 62, a0 = -16, d = (t * c.hiz + c.off) % span;
        const v = c.yon > 0 ? a0 + d : a0 + span - d;
        const x = c.eksen === 'y' ? c.sabit : v, y = c.eksen === 'y' ? v : c.sabit;
        const [sx, sy] = P(x, y);
        c.el.style.left = (sx - 60).toFixed(1) + 'px'; c.el.style.top = (sy - 50).toFixed(1) + 'px';
        c.el.style.zIndex = Math.round((x + y) * 10 + 500);
      });
    }
    requestAnimationFrame(kare);
  }
  requestAnimationFrame(kare);
  setInterval(() => { if (veri) listeler(); }, 1000);
})();
