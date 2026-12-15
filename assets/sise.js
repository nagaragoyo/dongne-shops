// A안: 동네 줄을 누르면 펼치고, 지도는 화면에 들어올 때 불러옴
(() => {
  const mapEl = document.getElementById('map');
  let map = null, layer = null, pts = [], focus = null;
  const draw = () => {
    if (!map) return;
    layer.clearLayers();
    const sel = focus ? pts.filter(p => p[3] === focus) : pts;
    sel.forEach(([lat, lng, open]) => L.circleMarker([lat, lng], open
      ? { radius: 5, weight: 0, fillColor: '#17202a', fillOpacity: .9 }
      : { radius: 5, weight: 1.8, color: '#17202a', fill: false }).addTo(layer));
    if (sel.length) map.fitBounds(L.latLngBounds(sel.map(p => [p[0], p[1]])).pad(.15), { maxZoom: 16 });
    const hint = document.getElementById('maphint');
    if (hint) hint.textContent = focus ? `${focus}만 보는 중입니다. 같은 줄을 다시 누르면 전체로 돌아갑니다.` : '최근 90일 개업은 채운 점, 폐업은 빈 점입니다. 표에서 동네를 누르면 그 동네만 보입니다.';
  };
  const loadMap = () => {
    if (map || !mapEl) return;
    try { pts = JSON.parse(mapEl.dataset.pts || '[]'); } catch (e) { pts = []; }
    const css = document.createElement('link'); css.rel = 'stylesheet';
    css.href = 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css'; document.head.appendChild(css);
    const js = document.createElement('script'); js.src = 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js';
    js.onload = () => {
      map = L.map(mapEl, { scrollWheelZoom: false, attributionControl: true });
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '&copy; OpenStreetMap' }).addTo(map);
      layer = L.layerGroup().addTo(map);
      map.setView([37.55, 126.98], 12);
      map.on('click', () => map.scrollWheelZoom.enable());
      draw();
    };
    document.head.appendChild(js);
  };
  if (mapEl) {
    if ('IntersectionObserver' in window) {
      const io = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) { io.disconnect(); loadMap(); } }, { rootMargin: '300px' });
      io.observe(mapEl);
    } else loadMap();
  }
  document.querySelectorAll('.sise-table .row').forEach(row => {
    const main = row.querySelector('tr.main'), det = row.querySelector('tr.detail');
    const toggle = () => {
      const open = !row.classList.contains('open');
      document.querySelectorAll('.sise-table .row.open').forEach(r => { r.classList.remove('open'); r.querySelector('tr.detail').hidden = true; r.querySelector('tr.main').setAttribute('aria-expanded', 'false'); });
      if (open) { row.classList.add('open'); det.hidden = false; main.setAttribute('aria-expanded', 'true'); }
      focus = open ? row.dataset.dong : null; draw();
    };
    main.addEventListener('click', toggle);
    main.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
  });
})();
