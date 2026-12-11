/* 동네 찾기, 지도(Leaflet), 월별 막대 그래프 */
{
  const get = id => { const el = document.getElementById(id); try { return el ? JSON.parse(el.textContent) : null; } catch (e) { return null; } };
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const ROOT = document.body.dataset.root || '';
  const enc = s => encodeURIComponent(s);
  const dongUrl = (gu, dong) => `${ROOT}seoul/${enc(gu)}/${enc(dong)}.html`;
  const guUrl = gu => `${ROOT}seoul/${enc(gu)}/index.html`;

  // 동네 찾기
  const P = window.PLACES || {}, fGu = document.getElementById('f-gu'), fDong = document.getElementById('f-dong'), finder = document.getElementById('finder');
  if (fGu && fDong) {
    const opt = (v, t) => { const o = document.createElement('option'); o.value = v; o.textContent = t; return o; };
    for (const gu of Object.keys(P)) fGu.append(opt(gu, gu));
    const fillDong = () => {
      fDong.innerHTML = ''; fDong.append(opt('', fGu.value ? `${fGu.value} 전체` : '동 선택'));
      for (const d of P[fGu.value] || []) fDong.append(opt(d, d));
      fDong.disabled = !fGu.value;
    };
    fGu.value = document.body.dataset.gu || ''; fillDong();
    fDong.value = document.body.dataset.dong || '';
    fGu.addEventListener('change', fillDong);
    fDong.addEventListener('change', () => { if (fDong.value) location.href = dongUrl(fGu.value, fDong.value); });
    finder.addEventListener('submit', e => {
      e.preventDefault();
      if (fGu.value && fDong.value) location.href = dongUrl(fGu.value, fDong.value);
      else if (fGu.value) location.href = guUrl(fGu.value);
    });
  }

  // 지도
  const md = get('mapdata'), mapEl = document.getElementById('map');
  if (md && mapEl) {
    if (!window.L) {
      mapEl.innerHTML = '<p class="map-note" style="padding:16px">지도를 불러오지 못했습니다.</p>';
    } else {
      const map = L.map(mapEl, { scrollWheelZoom: false });
      // 페이지 스크롤과 겹치지 않게: 지도를 클릭하면 휠 확대 켜기, 지도 밖으로 나가면 끄기
      const hint = document.createElement('div');
      hint.className = 'map-hint'; hint.textContent = '지도를 클릭하면 마우스 휠로 확대·축소할 수 있어요';
      mapEl.appendChild(hint);
      map.on('click focus', () => { map.scrollWheelZoom.enable(); hint.style.display = 'none'; });
      mapEl.addEventListener('mouseleave', () => { map.scrollWheelZoom.disable(); hint.style.display = ''; });
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'
      }).addTo(map);
      const here = document.body.dataset.dong;
      const pts = md.pts.filter(p => p[0] && p[1]);
      const layer = L.layerGroup().addTo(map);
      const fo = document.getElementById('m-o'), fc = document.getElementById('m-c'), fi = document.getElementById('m-ind');
      const draw = () => {
        layer.clearLayers();
        const co = css('--o'), cc = css('--c');
        for (const [lat, lng, k, name, lab, d, ind, gu, dong] of pts) {
          if ((k === 'o' && fo && !fo.checked) || (k === 'c' && fc && !fc.checked)) continue;
          if (fi && fi.value && ind !== fi.value) continue;
          const m = L.circleMarker([lat, lng], { radius: 6, weight: 1.5, color: '#fff', fillColor: k === 'o' ? co : cc, fillOpacity: .9 });
          const div = document.createElement('div');
          const b = document.createElement('b'); b.textContent = name;
          const s = document.createElement('div'); s.textContent = `${lab} · ${d} ${k === 'o' ? '개업' : '폐업'}`;
          div.append(b, s);
          if (gu && dong && dong !== here) {
            const a = document.createElement('a'); a.href = dongUrl(gu, dong); a.textContent = `${dong} 소식 보기 →`;
            div.append(a);
          }
          m.bindPopup(div); m.addTo(layer);
        }
      };
      draw();
      [fo, fc, fi].forEach(el => el && el.addEventListener('change', draw));
      const bounds = pts.map(p => [p[0], p[1]]);
      if (bounds.length) map.fitBounds(bounds, { padding: [24, 24], maxZoom: 16 });
      else map.setView(md.center ? [md.center[0], md.center[1]] : [37.5665, 126.978], md.center ? md.center[2] : 12);
      if (!pts.length) mapEl.insertAdjacentHTML('afterend', '<p class="map-note">최근 90일 기록이 없습니다.</p>');
    }
  }

  // 월별 막대
  const se = get('series'), fig = document.getElementById('chart');
  if (se && fig) {
    const svg = fig.querySelector('svg');
    const draw = () => {
      const W = svg.clientWidth, H = svg.clientHeight; if (!W || !H) return;
      const L0 = 34, R = 4, T = 8, B = 24, n = se.m.length;
      const mx = Math.max(1, ...se.o, ...se.c);
      const mag = Math.pow(10, Math.floor(Math.log10(mx)));
      const step = mx <= 5 ? 1 : mx <= 20 ? 5 : mag * (mx / mag > 5 ? 2 : mx / mag > 2 ? 1 : .5);
      const top = Math.ceil(mx / step) * step;
      const Y = v => T + (1 - v / top) * (H - T - B), bw = (W - L0 - R) / n, w = Math.max(2, bw * .36);
      let g = '';
      for (let v = 0; v <= top + 1e-9; v += step) g += `<line class="grid" x1="${L0}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text class="axis" x="${L0 - 5}" y="${Y(v) + 4}" text-anchor="end">${+v.toFixed(1)}</text>`;
      se.m.forEach((m, i) => {
        const x = L0 + i * bw + bw / 2;
        g += `<rect x="${x - w - 1}" y="${Y(se.o[i])}" width="${w}" height="${Y(0) - Y(se.o[i])}" style="fill:${css('--o')}"><title>${m} 개업 ${se.o[i]}</title></rect>`;
        g += `<rect x="${x + 1}" y="${Y(se.c[i])}" width="${w}" height="${Y(0) - Y(se.c[i])}" style="fill:${css('--c')}"><title>${m} 폐업 ${se.c[i]}</title></rect>`;
        const mo = +m.slice(5);
        if (W > 420 || i % 2 === 0) g += `<text class="axis" x="${x}" y="${H - 6}" text-anchor="middle">${mo === 1 ? m.slice(2, 4) + '.1' : mo}</text>`;
      });
      svg.innerHTML = g;
    };
    const ro = new ResizeObserver(draw); ro.observe(svg);
  }
}
