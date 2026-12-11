/* 지도(Leaflet)와 월별 막대 그래프 */
{
  const get = id => { const el = document.getElementById(id); try { return el ? JSON.parse(el.textContent) : null; } catch (e) { return null; } };
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();

  // 지도
  const md = get('mapdata'), mapEl = document.getElementById('map');
  if (md && mapEl) {
    if (!window.L) {
      mapEl.innerHTML = '<p class="map-note" style="padding:16px">지도를 불러오지 못했습니다.</p>';
    } else {
      const map = L.map(mapEl, { scrollWheelZoom: false });
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'
      }).addTo(map);
      const pts = md.pts.filter(p => p[0] && p[1]);
      const bounds = [];
      const draw = () => {
        const co = css('--o'), cc = css('--c');
        for (const [lat, lng, k, name, lab, d] of pts) {
          const m = L.circleMarker([lat, lng], { radius: 6, weight: 1.5, color: '#fff', fillColor: k === 'o' ? co : cc, fillOpacity: .9 });
          const div = document.createElement('div');
          const b = document.createElement('b'); b.textContent = name;
          const s = document.createElement('div'); s.textContent = `${lab} · ${d} ${k === 'o' ? '개업' : '폐업'}`;
          div.append(b, s); m.bindPopup(div); m.addTo(map); bounds.push([lat, lng]);
        }
      };
      draw();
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
      const L0 = 30, R = 4, T = 8, B = 24, n = se.m.length;
      const mx = Math.max(1, ...se.o, ...se.c);
      const step = mx <= 5 ? 1 : mx <= 20 ? 5 : Math.pow(10, Math.floor(Math.log10(mx))) * (mx / Math.pow(10, Math.floor(Math.log10(mx))) > 5 ? 2 : 1);
      const top = Math.ceil(mx / step) * step;
      const Y = v => T + (1 - v / top) * (H - T - B), bw = (W - L0 - R) / n, w = Math.max(2, bw * .36);
      let g = '';
      for (let v = 0; v <= top; v += step) g += `<line class="grid" x1="${L0}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text class="axis" x="${L0 - 5}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`;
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
