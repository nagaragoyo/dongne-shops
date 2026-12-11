const GRP = (() => { try { return JSON.parse(document.getElementById('groups').textContent); } catch (e) { return {}; } })();
/* 동네 찾기, 지도(Leaflet), 월별 막대 그래프 */
{
  const get = id => { const el = document.getElementById(id); try { return el ? JSON.parse(el.textContent) : null; } catch (e) { return null; } };
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const ROOT = document.body.dataset.root || '';
  const enc = s => encodeURIComponent(s);
  // gu 자리에는 '지역/시군구' 경로(seoul/마포구, gyeonggi/수원시-장안구)가 들어옴
  const gpath = gp => gp.split('/').map(enc).join('/');
  const dongUrl = (gp, dong) => `${ROOT}${gpath(gp)}/${enc(dong)}.html`;
  const guUrl = gp => `${ROOT}${gpath(gp)}/index.html`;
  const NAMES = window.PLACE_NAMES || {};
  const nm = gp => NAMES[gp] || gp.split('/').pop().replace(/-/g, ' ');

  // 동네 검색 (자동완성): 구·동 이름 일부만 입력해도 찾음
  const norm = t => (t || '').replace(/\s+/g, '').toLowerCase();
  const INDEX = [];
  for (const [gu, dongs] of Object.entries(window.PLACES || {})) {
    INDEX.push({ label: nm(gu), sub: '전체', url: () => guUrl(gu), key: norm(nm(gu)) });
    for (const d of dongs) INDEX.push({ label: d, sub: nm(gu), url: () => dongUrl(gu, d), key: norm(d + nm(gu)) });
  }
  document.querySelectorAll('.place-search').forEach(box => {
    const inp = box.querySelector('input'), ul = box.querySelector('.sugg');
    let items = [], cur = -1;
    const render = () => {
      const q = norm(inp.value);
      items = !q ? [] : INDEX.filter(e => e.key.includes(q))
        .sort((a, b) => (b.key.startsWith(q) - a.key.startsWith(q)) || (b.sub === '구 전체') - (a.sub === '구 전체') || a.label.length - b.label.length)
        .slice(0, 8);
      cur = items.length ? 0 : -1;
      ul.innerHTML = '';
      items.forEach((e, i) => {
        const li = document.createElement('li'); li.setAttribute('role', 'option');
        if (i === cur) li.className = 'on';
        const b = document.createElement('b'); b.textContent = e.label;
        const sm = document.createElement('span'); sm.textContent = e.sub;
        li.append(b, sm);
        li.addEventListener('mousedown', ev => { ev.preventDefault(); location.href = e.url(); });
        ul.appendChild(li);
      });
      if (q && !items.length) { const li = document.createElement('li'); li.className = 'none'; li.textContent = '찾는 동네가 없어요'; ul.appendChild(li); }
      ul.hidden = !q;
    };
    inp.addEventListener('input', render);
    inp.addEventListener('focus', render);
    inp.addEventListener('blur', () => setTimeout(() => { ul.hidden = true; }, 100));
    inp.addEventListener('keydown', e => {
      if (!items.length) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault(); cur = (cur + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
        [...ul.children].forEach((li, i) => li.classList.toggle('on', i === cur));
      } else if (e.key === 'Enter') { e.preventDefault(); location.href = items[Math.max(cur, 0)].url(); }
      else if (e.key === 'Escape') { ul.hidden = true; }
    });
  });

  // 가게 목록: 기본 10곳, 더 보기, 목록 안 검색
  document.querySelectorAll('.shoptabs').forEach(box => {
    const btns = box.querySelectorAll('[role=tab]');
    btns.forEach(b => b.addEventListener('click', () => {
      btns.forEach(x => x.setAttribute('aria-selected', x === b));
      box.querySelectorAll('[role=tabpanel]').forEach(p => { p.hidden = p.dataset.panel !== b.dataset.tab; });
    }));
  });
  document.querySelectorAll('.shoplist').forEach(box => {
    const show = +box.dataset.show || 10, inp = box.querySelector('.listq'), more = box.querySelector('.more'),
      lis = [...box.querySelectorAll('li')], none = box.querySelector('.nomatch');
    let limit = show;
    const apply = () => {
      const q = (inp.value || '').trim().toLowerCase();
      let n = 0, matched = 0;
      for (const li of lis) {
        const ok = !q || q.split(/\s+/).every(w => li.dataset.q.includes(w));
        if (ok) matched++;
        li.hidden = !(ok && n < limit); if (ok && n < limit) n++;
      }
      if (more) more.hidden = matched <= limit;
      none.hidden = matched > 0;
    };
    inp.addEventListener('input', () => { limit = inp.value.trim() ? 50 : show; apply(); });
    if (more) more.addEventListener('click', () => { limit += 20; apply(); });
  });

  // 동네 찾기
  const P = window.PLACES || {}, fGu = document.getElementById('f-gu'), fDong = document.getElementById('f-dong'), finder = document.getElementById('finder');
  if (fGu && fDong) {
    const opt = (v, t) => { const o = document.createElement('option'); o.value = v; o.textContent = t; return o; };
    for (const gu of Object.keys(P)) fGu.append(opt(gu, nm(gu)));
    const fillDong = () => {
      fDong.innerHTML = ''; fDong.append(opt('', fGu.value ? `${nm(fGu.value)} 전체` : '동 선택'));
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
  const mapEl = document.getElementById('map'), mdEl = document.getElementById('mapdata');
  const initMap = md => {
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
        const co = css('--o'), cc = css('--c'), ring = css('--bg') || '#fff';
        for (const [lat, lng, k, name, lab, d, ind, gu, dong] of pts) {
          if ((k === 'o' && fo && !fo.checked) || (k === 'c' && fc && !fc.checked)) continue;
          if (fi && fi.value && (fi.value.startsWith('g:') ? !((GRP[fi.value] || []).includes(ind)) : ind !== fi.value)) continue;
          const m = L.circleMarker([lat, lng], { radius: 7, weight: 2, color: ring, fillColor: k === 'o' ? co : cc, fillOpacity: .95 });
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

      // 구·동 묶음: 멀리서 보면 구/동 단위 숫자, 가까이 가면 가게 점
      const mkArea = (arr, cls) => {
        const g = L.layerGroup();
        for (const [lat, lng, name, path, o, c] of arr) {
          if (!o) continue;
          const html = `<span class="nm"></span> <i class="o">+${o}</i>`;
          const icon = L.divIcon({ className: 'area ' + cls, html, iconSize: null });
          const m = L.marker([lat, lng], { icon, title: name, keyboard: true });
          m.on('add', () => { const el = m.getElement(); if (el) el.querySelector('.nm').textContent = name; });
          m.on('click', () => { location.href = ROOT + path.split('/').map(enc).join('/'); });
          m._o = o; g.addLayer(m);
        }
        return g;
      };
      const guL = mkArea(md.gu || [], 'gu'), dongL = mkArea(md.dong || [], 'dong');
      const hasGu = (md.gu || []).length, hasDong = (md.dong || []).length;
      const zoomView = () => {
        const z = map.getZoom();
        const showGu = hasGu && z <= 11, showDong = hasDong && !showGu && z <= 14, showPts = !(showGu || showDong);
        showGu ? guL.addTo(map) : guL.remove();
        showDong ? dongL.addTo(map) : dongL.remove();
        showPts ? layer.addTo(map) : layer.remove();
        const note = document.getElementById('map-mode');
        if (note) note.textContent = showGu ? '구 이름 옆 숫자는 최근 90일 개업 수예요. 구를 누르면 구 페이지로, 확대하면 동네별로 보여요.' : showDong ? '동네를 누르면 동네 페이지로 가요. 더 확대하면 가게가 보여요.' : '점을 누르면 가게 정보가 보여요.';
      };
      const declutter = () => {
        const ms = [];
        [guL, dongL].forEach(g => map.hasLayer(g) && g.eachLayer(m => m.getElement() && ms.push(m)));
        ms.sort((a, b) => b._o - a._o);
        const kept = [];
        for (const m of ms) {
          const el = m.getElement(); el.style.visibility = '';
          const r = el.getBoundingClientRect();
          const hit = kept.some(k => !(r.right + 2 < k.left || r.left - 2 > k.right || r.bottom + 1 < k.top || r.top - 1 > k.bottom));
          if (hit) el.style.visibility = 'hidden'; else kept.push(r);
        }
      };
      map.on('zoomend', () => { zoomView(); requestAnimationFrame(declutter); });
      map.on('moveend', () => requestAnimationFrame(declutter));
      const bounds = pts.map(p => [p[0], p[1]]);
      if ((md.gu || []).length && md.center) map.setView([md.center[0], md.center[1]], md.center[2]);
      else if (bounds.length) map.fitBounds(bounds, { padding: [24, 24], maxZoom: 16 });
      else map.setView(md.center ? [md.center[0], md.center[1]] : [37.5665, 126.978], md.center ? md.center[2] : 12);
      mapEl.insertAdjacentHTML('afterend', '<p class="map-note" id="map-mode"></p>');
      zoomView(); requestAnimationFrame(declutter);
      if (!pts.length) mapEl.insertAdjacentHTML('afterend', '<p class="map-note">최근 90일 기록이 없습니다.</p>');
    }
  }
  };
  // 지도 점이 많은 페이지는 점 데이터를 따로 받아 첫 화면을 가볍게
  if (mdEl && mdEl.dataset.src) fetch(ROOT + mdEl.dataset.src).then(r => r.json()).then(initMap).catch(() => initMap(null));
  else initMap(get('mapdata'));

  // 월별 막대
  let se = get('series'); const fig = document.getElementById('chart');
  let redrawChart = () => {};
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
    redrawChart = (o, c) => { se = { m: se.m, o, c }; draw(); };
  }

  // 업종별 통계: 칩을 누르면 숫자·막대·표·지도가 그 업종으로 바뀜
  const IS = get('indstats'), chips = document.querySelector('.indchips');
  if (IS && chips) {
    const fmt = n => n.toLocaleString('ko-KR');
    const setInd = ind => {
      const d = IS[ind] || IS[''];
      const grp = ind.startsWith('g:') ? ind : (Object.keys(GRP).find(g => GRP[g].includes(ind)) || '');
      chips.querySelectorAll('.grp').forEach(b => b.setAttribute('aria-pressed', b.dataset.ind === grp));
      chips.querySelectorAll('.indsub').forEach(r => {
        r.hidden = r.dataset.g !== grp;
        r.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b.dataset.ind === ind));
      });
      const btn = ind && chips.querySelector(`button[data-ind="${ind}"]`);
      const name = btn ? btn.textContent : '';
      document.getElementById('f-o30').textContent = fmt(d.o30);
      document.getElementById('f-c30').textContent = fmt(d.c30);
      const fp = document.getElementById('f-pop'); if (fp) fp.textContent = fmt(d.p || 0);
      const net = d.o365 - d.c365;
      document.getElementById('f-net').textContent = (net > 0 ? '+' : '') + fmt(net);
      document.querySelectorAll('.figind').forEach(e => { e.textContent = name ? `· ${name}` : ''; });
      redrawChart(d.o, d.c);
      const ct = document.getElementById('chart-ind'); if (ct) ct.textContent = name ? ` · ${name}` : '';
      // 표: 업종 숫자로 바꾸고 1년 개업 많은 순으로
      document.querySelectorAll('tbody').forEach(tb => {
        const rows = [...tb.querySelectorAll('tr[data-k]')]; if (!rows.length) return;
        for (const tr of rows) {
          const k = JSON.parse(tr.dataset.k), v = k[ind] || [0, 0, 0, 0], td = tr.children;
          for (let i = 0; i < 4; i++) if (td[i + 1]) td[i + 1].textContent = fmt(v[i]);
          if (td[5]) { const n = v[2] - v[3]; td[5].innerHTML = ''; const b = document.createElement('b'); b.textContent = (n > 0 ? '+' : '') + fmt(n); td[5].appendChild(b); }
          tr._sort = v[2];
        }
        rows.sort((a, b) => b._sort - a._sort).forEach(tr => tb.appendChild(tr));
        paintBars(tb.closest('table'));
      });
      const mi = document.getElementById('m-ind');
      if (mi) { mi.value = ind; mi.dispatchEvent(new Event('change')); }
      try { sessionStorage.setItem('ind', ind); } catch (e) {}
    };
    chips.addEventListener('click', e => { const b = e.target.closest('button'); if (b) setInd(b.dataset.ind); });
    try { const saved = sessionStorage.getItem('ind'); if (saved && IS[saved]) setInd(saved); } catch (e) {}
  }
}

// 표: 열 제목을 누르면 정렬, 숫자 칸에 얇은 막대
function cellNum(td) { return +((td && td.textContent) || '').replace(/[^\d.-]/g, '') || 0; }
function paintBars(table) {
  if (!table) return;
  const rows = [...table.querySelectorAll('tbody tr')]; if (!rows.length) return;
  const cols = rows[0].children.length;
  for (let i = 1; i < cols; i++) {
    const vals = rows.map(r => Math.abs(cellNum(r.children[i]))), max = Math.max(...vals, 1);
    rows.forEach((r, j) => { const td = r.children[i]; td.classList.add('bar'); td.style.setProperty('--w', (vals[j] / max * 100).toFixed(1) + '%'); });
  }
}
document.querySelectorAll('.scroll table').forEach(table => {
  const ths = table.querySelectorAll('thead th');
  ths.forEach((th, i) => {
    th.classList.add('sortable'); th.tabIndex = 0; th.setAttribute('role', 'button');
    const go = () => {
      const tb = table.querySelector('tbody'), rows = [...tb.children];
      const dir = th.dataset.dir === 'desc' ? 'asc' : 'desc';
      ths.forEach(x => { delete x.dataset.dir; x.removeAttribute('aria-sort'); });
      th.dataset.dir = dir; th.setAttribute('aria-sort', dir === 'desc' ? 'descending' : 'ascending');
      const key = r => i === 0 ? r.children[0].textContent : cellNum(r.children[i]);
      rows.sort((a, b) => { const x = key(a), y = key(b); const c = typeof x === 'string' ? x.localeCompare(y, 'ko') : x - y; return dir === 'desc' ? -c : c; });
      rows.forEach(r => tb.appendChild(r));
    };
    th.addEventListener('click', go);
    th.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
  });
  paintBars(table);
});

// 가게마다 지도 검색 링크 (네이버·카카오)
document.querySelectorAll('.shops.o li, .shops.p li').forEach(li => {
  const q = li.dataset.m; if (!q) return;
  const box = li.querySelector('div'), s = document.createElement('span'); s.className = 'maplinks';
  const e = encodeURIComponent(q);
  s.innerHTML = `<a href="https://map.naver.com/p/search/${e}" target="_blank" rel="noopener">네이버 지도</a><a href="https://map.kakao.com/?q=${e}" target="_blank" rel="noopener">카카오맵</a>`;
  box.appendChild(s);
});
