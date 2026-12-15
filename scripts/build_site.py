#!/usr/bin/env python3
"""
data/shops/*.json → 정적 사이트 (서울 전체, 구별, 동별 페이지 + 자동 해설)
- 해설 문장은 HTML에 미리 써 넣어 검색엔진이 그대로 읽게 합니다.
- 페이지는 public/ 폴더에 만들고 Cloudflare Pages는 이 폴더만 배포합니다(원본 data/는 배포 안 함).
- 환경변수 SITE_URL로 canonical, sitemap 주소를 정합니다.
"""
import datetime as dt
import html
import json
import re
import os
import shutil
import urllib.parse
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "public")  # Cloudflare Pages가 배포하는 폴더 (원본 데이터 data/는 배포하지 않음)
STATIC = ["_headers", "googleddde43124e33ab38.html", "naver5e3018bfb24b4eea9e6ab22090d49f93.html"]
SITE_URL = (os.environ.get("SITE_URL") or "https://example.com").rstrip("/")
SITE = "동네 가게 소식"
# 문의 이메일은 코드에 적지 않고 GitHub 저장소 변수 CONTACT_EMAIL에서 받음
CONTACT = (os.environ.get("CONTACT_EMAIL") or "").strip()
E = html.escape
TODAY = dt.date.today()
IND = {"restaurant": "음식점", "cafe": "카페·간편식", "bakery": "빵집", "beauty": "미용실·뷰티",
       "side": "반찬·떡·즉석식품", "butcher": "정육점", "laundry": "세탁소", "barber": "이발소", "pharmacy": "약국",
       "optical": "안경점", "fitness": "헬스장", "vet": "동물병원", "petgroom": "반려동물 미용", "pcbang": "PC방"}
GROUPS = [("food", "먹거리", ["restaurant", "cafe", "bakery", "side", "butcher"]),
          ("life", "생활", ["beauty", "barber", "laundry", "optical", "pharmacy"]),
          ("leisure", "건강·여가", ["fitness", "pcbang"]),
          ("pet", "반려동물", ["vet", "petgroom"])]
GROUP_OF = {k: g for g, _, ks in GROUPS for k in ks}
REGIONS = [("seoul", "서울특별시", "서울"), ("incheon", "인천광역시", "인천"), ("gyeonggi", "경기도", "경기")]
REGION_SHORT = {k: sh for k, _, sh in REGIONS}
GU_ORDER = ["종로구", "중구", "용산구", "성동구", "광진구", "동대문구", "중랑구", "성북구", "강북구", "도봉구", "노원구", "은평구", "서대문구",
            "마포구", "양천구", "강서구", "구로구", "금천구", "영등포구", "동작구", "관악구", "서초구", "강남구", "송파구", "강동구"]


# ------------------------------------------------------------------ 데이터
def D(s):
    try:
        return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except (ValueError, TypeError, IndexError):
        return None


def kd(d):
    return f"{d.year}년 {d.month}월 {d.day}일"


def sd(d):
    return f"{d.year % 100:02d}.{d.month}.{d.day}"


def label(ind, sub):
    s = (sub or "").strip()
    if ind == "cafe":
        if any(w in s for w in ("커피", "다방", "카페", "까페")):
            return "카페"
        return s or "간편식"
    if ind == "restaurant":
        if "까페" in s or "카페" in s:
            return "카페(음식점)"
        return {"중국식": "중식", "경양식": "양식", "호프/통닭": "호프·치킨", "기타": "기타 음식점"}.get(s, s or "기타 음식점")
    if ind == "bakery":
        return "빵집"
    if ind == "side":
        return "반찬·즉석식품"
    if ind in ("butcher", "laundry", "barber", "pharmacy", "optical", "fitness", "vet", "petgroom", "pcbang"):
        return IND[ind]
    if ind == "beauty":
        return {"일반미용업": "미용실", "네일미용업": "네일", "피부미용업": "피부관리", "화장ㆍ분장 미용업": "메이크업",
                "종합미용업": "종합미용"}.get(s, s or "미용")
    return s


state = {}
try:
    state = json.load(open(os.path.join(DATA, "state.json"), encoding="utf-8"))
except FileNotFoundError:
    pass
SAMPLE = bool(state.get("sample"))
# 처음 전체 받기가 끝나지 않은 업종이 있으면 '수집 중' 안내
def _done(st, k):
    return isinstance(st.get(k), dict) and st[k].get("phase_done", {}).get("open") and st[k].get("phase_done", {}).get("close")


BACKFILL = {"seoul": (not SAMPLE) and any(not _done(state, k) for k in IND)}
for _rk, _, _ in REGIONS[1:]:
    BACKFILL[_rk] = any(not _done(state.get(_rk, {}), k) for k in IND)

_GU_RE = re.compile(r"^\S+(시|군|구)( \S+구)?$")
shops = []
for rk, _, _ in REGIONS:
    for ind in IND:
        p = os.path.join(DATA, "shops", f"{ind}.json") if rk == "seoul" else os.path.join(DATA, "shops", rk, f"{ind}.json")
        if not os.path.exists(p):
            continue
        for k, r in json.load(open(p, encoding="utf-8")).items():
            if k.startswith("__") or not r.get("gu") or not r.get("dong"):
                continue
            if (r["gu"] not in GU_ORDER) if rk == "seoul" else not _GU_RE.match(r["gu"]):
                continue   # 주소 해석이 어긋난 소수 기록 제외
            r = dict(r, id=k, ind=ind, rg=rk, gp=f'{rk}/{r["gu"].replace(" ", "-")}', lab=label(ind, r.get("sub")),
                     od=D(r.get("open")), cd=D(r.get("close")) if r.get("st") == "closed" else None)
            shops.append(r)


# ------------------------------------------------------------------ 재등록 걸러내기
# 같은 주소, 같은 이름의 가게가 예전 기록 뒤에 다시 인허가를 받은 경우(주인·명의 변경, 업종 전환, 재신고 등)는
# 새로 생긴 가게로 세지 않고, 그 직전 폐업도 실제 폐업으로 세지 않습니다.
import re as _re
RELIC_DAYS = 180


def _norm_name(n):
    n = _re.sub(r"\(.*?\)|\[.*?\]", "", n or "")
    return _re.sub(r"[\s·.,\-_'\"]", "", n).lower()


def _norm_addr(a):
    a = (a or "").split(",")[0]
    return _re.sub(r"\(.*?\)", "", a).strip()


def mark_relics(rs):
    groups = defaultdict(list)
    for r in rs:
        if r["od"]:
            groups[(_norm_addr(r["addr"]), _norm_name(r["n"]))].append(r)
    relic = handover = 0
    for g in groups.values():
        if len(g) < 2:
            continue
        g.sort(key=lambda r: r["od"])
        for i, r in enumerate(g[1:], 1):
            for e in g[:i]:
                if e is r or e["od"] >= r["od"]:
                    continue
                if e["cd"] is None or (r["od"] - e["cd"]).days <= RELIC_DAYS:
                    r["relic"] = True
                    relic += 1
                    if e["cd"] is not None:
                        e["handover"] = True
                        handover += 1
                    break
    return relic, handover


ACTIVE = {r["rg"] for r in shops}
RELIC, HANDOVER = mark_relics(shops)
POPUP_DAYS = 62
for _r in shops:
    if (_r["od"] and _r["cd"] and 0 <= (_r["cd"] - _r["od"]).days <= POPUP_DAYS) or "한시적" in (_r.get("n") or ""):
        _r["popup"] = True
POPUP = sum(1 for _r in shops if _r.get("popup"))


def window(days):
    return TODAY - dt.timedelta(days=days)


def stats(rs):
    w30, w90, w365 = window(90), window(90), window(365)
    opens = [r for r in rs if r["od"] and r["od"] >= window(730) and not r.get("relic") and not r.get("popup")]
    closes = [r for r in rs if r["cd"] and not r.get("handover") and not r.get("popup")]
    o30 = [r for r in opens if r["od"] >= w30]
    c30 = [r for r in closes if r["cd"] >= w30]
    o365 = [r for r in opens if r["od"] >= w365]
    c365 = [r for r in closes if r["cd"] >= w365]
    months = []
    y, m = TODAY.year, TODAY.month
    for _ in range(12):
        months.append((y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    months.reverse()
    mo = Counter((r["od"].year, r["od"].month) for r in opens)
    mc = Counter((r["cd"].year, r["cd"].month) for r in closes)
    life = [(r["cd"] - r["od"]).days for r in c365 if r["od"] and r["cd"] >= r["od"]]
    pops = sorted([r for r in rs if r.get("popup") and r["od"] >= w90], key=lambda r: r["od"], reverse=True)
    return dict(
        p90=pops,
        o30=o30, c30=c30, o365=o365, c365=c365,
        o90=sorted([r for r in opens if r["od"] >= w90], key=lambda r: r["od"], reverse=True),
        c90=sorted([r for r in closes if r["cd"] >= w90], key=lambda r: r["cd"], reverse=True),
        series=dict(m=[f"{a}-{b:02d}" for a, b in months], o=[mo[x] for x in months], c=[mc[x] for x in months]),
        life=sum(life) / len(life) if life else None,
        sub_o=Counter(r["lab"] for r in o365), sub_c=Counter(r["lab"] for r in c365),
    )


def years_months(days):
    y, m = divmod(round(days / 30.44), 12)
    return ((f"{y}년 " if y else "") + (f"{m}개월" if m or not y else "")).strip()


def sentences(place, s):
    o30, c30, o365, c365 = len(s["o30"]), len(s["c30"]), len(s["o365"]), len(s["c365"])
    out = []
    if o30 or c30:
        out.append(f"최근 90일 동안 {place}에서 {o30:,}곳이 새로 문을 열고 {c30:,}곳이 문을 닫았습니다.")
    else:
        out.append(f"최근 90일 동안 {place}에서 새로 인허가를 받거나 폐업한 가게는 없었습니다.")
    if s["o90"]:
        top = Counter(r["lab"] for r in s["o90"]).most_common(2)
        t = f"최근 석 달 새로 연 곳 가운데는 {top[0][0]}이(가) {top[0][1]:,}곳으로 가장 많고"
        t += f", {top[1][0]} {top[1][1]:,}곳이 뒤를 잇습니다." if len(top) > 1 else "습니다."
        out.append(t.replace("많고습니다", "많습니다"))
    net = o365 - c365
    out.append(f"최근 1년으로 보면 개업 {o365:,}곳, 폐업 {c365:,}곳으로 가게 수가 "
               + (f"{net:,}곳 늘었습니다." if net > 0 else f"{-net:,}곳 줄었습니다." if net < 0 else "그대로입니다."))
    cafe_o, cafe_c = s["sub_o"].get("카페", 0), s["sub_c"].get("카페", 0)
    if cafe_o or cafe_c:
        out.append(f"카페만 보면 1년 동안 {cafe_o:,}곳이 생기고 {cafe_c:,}곳이 사라졌습니다.")
    if s["life"]:
        out.append(f"최근 1년 사이 문을 닫은 가게들의 평균 영업 기간은 약 {years_months(s['life'])}입니다.")
    return out


def josa(word, a, b):
    """받침 여부로 조사 선택 (이/가, 은/는 등)"""
    ch = word[-1] if word else ""
    if "가" <= ch <= "힣":
        return word + (a if (ord(ch) - 0xAC00) % 28 else b)
    return word + b


def fix_josa(text):
    import re
    return re.sub(r"(\S+?)이\(가\)", lambda m: josa(m.group(1), "이", "가"), text)


# ------------------------------------------------------------------ HTML 조각
def href(depth, *parts):
    return "../" * depth + "/".join(urllib.parse.quote(p) for p in parts)


def mapdata(rs_open, rs_close, cap=2500):
    pts = []
    for r in rs_open[:cap]:
        if r.get("lat"):
            pts.append([r["lat"], r["lng"], "o", r["n"], r["lab"], sd(r["od"]), r["ind"], r["gp"], r["dong"]])
    for r in rs_close[:cap // 2]:
        if r.get("lat"):
            pts.append([r["lat"], r["lng"], "c", r["n"], r["lab"], sd(r["cd"]), r["ind"], r["gp"], r["dong"]])
    return pts


def jsdata(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def shop_rows(rs, kind, limit=300, show=10):
    rows = []
    for i, r in enumerate(rs[:limit]):
        d = r["cd"] if kind == "c" else r["od"]
        addr = r["addr"]
        for full in ("서울특별시 ", "인천광역시 ", "경기도 "):
            addr = addr.replace(full, "", 1) if addr.startswith(full) else addr
        addr = addr.replace(r["gu"] + " ", "", 1)
        extra = ""
        if kind in ("c", "p") and r["od"] and r["cd"]:
            extra = f'<span class="life">{years_months((r["cd"] - r["od"]).days)} 영업</span>'
        q = f'{r["n"]} {r["lab"]} {IND.get(r["ind"], "")} {r["dong"]} {addr}'.lower()
        m = f' data-m="{E(r["n"] + " " + r["dong"])}"' if kind != "c" else ""
        rows.append(f'<li data-q="{E(q)}"{m}{" hidden" if i >= show else ""}><time>{sd(d)}</time><div><b>{E(r["n"])}</b> <span class="tag t-{r["ind"]}">{E(r["lab"])}</span>{extra}'
                    f'<small>{E(addr)}</small></div></li>')
    if not rows:
        return '<p class="muted">해당 기간에 기록이 없습니다.</p>'
    total = len(rs)
    note = f"최근 90일 {total:,}곳" + (" · 문 연 지 2개월 안에 닫은 곳" if kind == "p" else "") + (f" 중 최근 {limit:,}곳에서 찾습니다" if total > limit else "")
    return f'''<div class="shoplist" data-show="{show}">
  <input type="search" class="listq" placeholder="가게 이름·업종·동네로 찾기" aria-label="목록에서 찾기">
  <p class="muted small listnote">{note}</p>
  <ol class="shops {kind}">{"".join(rows)}</ol>
  <p class="muted small nomatch" hidden>찾는 가게가 없습니다.</p>
  {f'<button type="button" class="more">더 보기</button>' if len(rows) > show else ''}
</div>'''


def shop_tabs(st, place, limit=300):
    tabs = [("o", "새로 연 가게", st["o90"], "최근 90일, 인허가일 기준"),
            ("c", "문 닫은 가게", st["c90"], "최근 90일, 폐업일 기준"),
            ("p", "팝업·단기", st["p90"], "백화점 행사·한시적 영업처럼 문 연 지 2개월 안에 닫은 곳입니다. 개업·폐업 숫자에는 넣지 않습니다.")]
    btn = "".join(f'<button type="button" role="tab" class="{k}" data-tab="{k}" aria-selected="{str(i == 0).lower()}">{t} <em>{len(rs):,}</em></button>'
                  for i, (k, t, rs, _) in enumerate(tabs))
    pan = "".join(f'<div role="tabpanel" data-panel="{k}"{" hidden" if i else ""}><p class="muted small">{note}</p>{shop_rows(rs, k, limit)}</div>'
                  for i, (k, t, rs, note) in enumerate(tabs))
    return f'<h2>{place} 가게 소식</h2><div class="shoptabs"><div class="tabbar" role="tablist">{btn}</div>{pan}</div>'


def ind_pack(rs):
    """업종별(\"\"=전체) 90일 개업·폐업, 1년 순증감, 월별 막대"""
    out = {}
    groups = {"": rs}
    for k in IND:
        sub = [r for r in rs if r["ind"] == k]
        if sub:
            groups[k] = sub
    for g, _, ks in GROUPS:
        sub = [r for r in rs if r["ind"] in ks]
        if sub:
            groups["g:" + g] = sub
    for k, sub in groups.items():
        st = stats(sub)
        out[k] = {"o30": len(st["o30"]), "c30": len(st["c30"]), "o365": len(st["o365"]), "c365": len(st["c365"]), "p": len(st["p90"]),
                  "o": st["series"]["o"], "c": st["series"]["c"]}
    return out


def row_pack(rs):
    """표 한 줄의 업종별 숫자 [90일 개업, 90일 폐업, 1년 개업, 1년 폐업]"""
    p = ind_pack(rs)
    return {k: [v["o30"], v["c30"], v["o365"], v["c365"]] for k, v in p.items()}


def figures(s, rs=None):
    net = len(s["o365"]) - len(s["c365"])
    pack = ind_pack(rs) if rs is not None else None
    chips = ""
    if pack and len(pack) > 2:
        top = '<button type="button" class="grp" data-ind="" aria-pressed="true">전체</button>' + "".join(
            f'<button type="button" class="grp" data-ind="g:{g}" aria-pressed="false">{E(name)}</button>'
            for g, name, ks in GROUPS if "g:" + g in pack)
        subs = "".join(
            f'<div class="indsub" data-g="g:{g}" hidden>' + "".join(
                f'<button type="button" data-ind="{k}" aria-pressed="false">{E(IND[k])}</button>' for k in ks if k in pack) + '</div>'
            for g, name, ks in GROUPS if "g:" + g in pack)
        chips = f'<div class="indchips" role="group" aria-label="업종별 통계"><div class="indtop">{top}</div>{subs}</div>'
    data = f'<script type="application/json" id="indstats">{jsdata(pack)}</script>' if pack else ""
    return f'''{chips}<div class="figs">
  <div><span>최근 90일 개업 <em class="figind"></em></span><b class="o" id="f-o30">{len(s["o30"]):,}</b></div>
  <div><span>최근 90일 폐업 <em class="figind"></em></span><b class="c" id="f-c30">{len(s["c30"]):,}</b></div>
  <div><span>1년 순증감 <em class="figind"></em></span><b id="f-net">{"+" if net > 0 else ""}{net:,}</b></div>
  <div><span>최근 90일 팝업·단기 <em class="figind"></em></span><b class="p" id="f-pop">{len(s["p90"]):,}</b><small class="muted">2개월 안에 닫은 곳</small></div>
</div>{data}'''


def ind_table(s):
    rows = []
    for lab, n in (s["sub_o"] + s["sub_c"]).most_common(8):
        rows.append(f'<tr><td>{E(lab)}</td><td class="o">{s["sub_o"].get(lab, 0):,}</td><td class="c">{s["sub_c"].get(lab, 0):,}</td></tr>')
    if not rows:
        return ""
    return f'''<h2>업종별 1년 개업·폐업</h2><div class="scroll"><table><thead><tr><th>업종</th><th>개업</th><th>폐업</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>'''


ASSET_V = {}


def set_versions():
    import hashlib
    for f in ("style.css", "app.js", "places.js"):
        try:
            ASSET_V[f] = hashlib.md5(open(os.path.join(OUT, "assets", f), "rb").read()).hexdigest()[:8]
        except FileNotFoundError:
            ASSET_V[f] = "0"


def page(path_parts, title, desc, h1, body, depth, crumbs="", gu="", dong="", noindex=False, rk="seoul"):
    canon = SITE_URL + "/" + "/".join(urllib.parse.quote(p) for p in path_parts)
    a = "../" * depth
    upd = TODAY
    html_ = f'''<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)}</title>
<meta name="claude:search" content="서울 동네별로 새로 문 연 가게와 문 닫은 가게를 인허가 공공데이터로 보여주는 동네 소식 페이지입니다. 자동 작성된 요약 문장, 개업과 폐업 위치를 점으로 찍은 지도, 월별 개업·폐업 막대 그래프, 최근 개업·폐업 목록이 있습니다. 동네 소식지나 상권 정보 사이트와 비슷합니다.">
<meta name="description" content="{E(desc)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{SITE}">
<meta property="og:title" content="{E(title.split(" | ")[0])}">
<meta property="og:description" content="{E(h1 + " · " + desc)}">
<meta property="og:url" content="{canon}">
<meta property="og:image" content="{SITE_URL}/assets/og.png">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<link rel="canonical" href="{canon}">{'<meta name="robots" content="noindex,follow">' if noindex else ""}
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Black+Han+Sans&family=Noto+Sans+KR:wght@400;600;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
<link rel="stylesheet" href="{a}assets/style.css?v={ASSET_V.get('style.css', '0')}">
<!-- 애드센스 승인 후 여기에 애드센스 스크립트 한 줄을 붙여 넣으세요 -->
</head>
<script type="application/json" id="groups">{jsdata({"g:" + g: ks for g, _, ks in GROUPS})}</script>
<body class="{'home' if path_parts in (['index.html'], [rk, 'index.html']) else ''}" data-root="{a}" data-gu="{E(gu)}" data-dong="{E(dong)}">
<header class="top"><div class="wrap">
  <a class="logo" href="{a}index.html"><span>동네</span> 가게 소식</a>
  <nav class="nav">{"".join(f'<a href="{a}{"index.html" if k == "seoul" else k + "/index.html"}">{E(sh)}</a>' for k, _, sh in REGIONS if k in ACTIVE)}<a href="{a}about.html">소개</a></nav>
</div></header>
<form class="finder" id="finder" role="search" aria-label="동네 찾기"><div class="wrap">
  <div class="place-search mini"><input type="search" placeholder="동네 검색" aria-label="동네 검색" autocomplete="off"><ul class="sugg" role="listbox" hidden></ul></div>
  <label for="f-gu" class="or">또는</label>
  <select id="f-gu" aria-label="구 선택"><option value="">시·군·구 선택</option></select>
  <select id="f-dong" aria-label="동 선택" disabled><option value="">동 선택</option></select>
  <button type="submit">보기</button>
</div></form>
{'<div class="notice"><div class="wrap">미리보기용 샘플 데이터입니다. 실제 가게가 아니며, 가게 이름은 모두 "샘플"로 시작합니다.</div></div>' if SAMPLE else ''}
{f'<div class="notice"><div class="wrap">{E(REGION_SHORT.get(rk, ""))} 데이터를 처음 모으는 중입니다. 며칠 동안은 숫자가 실제보다 적거나 다르게 보일 수 있습니다.</div></div>' if BACKFILL.get(rk) else ''}
<main>
<section class="hero"><div class="wrap">
  {crumbs}
  <h1>{E(h1)}</h1>
  {body}
</main>
<footer class="foot"><div class="wrap">
  <p>출처: 행정안전부 지방행정 인허가 데이터(공공데이터포털). 인허가·폐업 신고 기준이라 실제 개업·폐업 날짜와 다를 수 있습니다. 데이터 기준 {kd(upd)}.</p>
  <p><a href="{a}about.html">소개</a><a href="{a}privacy.html">개인정보처리방침</a></p>
</div></footer>
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<script src="{a}assets/places.js?v={ASSET_V.get('places.js', '0')}"></script>
<script src="{a}assets/app.js?v={ASSET_V.get('app.js', '0')}"></script>
</body>
</html>
'''
    path = os.path.join(OUT, *path_parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html_)
    return None if noindex else "/".join(path_parts)


def lead_block(place, s):
    sents = [fix_josa(x) for x in sentences(place, s)]
    return f'<p class="lead">{E(sents[0])}</p><ul class="points">{"".join(f"<li>{E(x)}</li>" for x in sents[1:])}</ul>'


def centroid(rs):
    pts = [(r["lat"], r["lng"]) for r in rs if r.get("lat")]
    if not pts:
        return None
    pts.sort()
    lat = pts[len(pts) // 2][0]
    lng = sorted(p[1] for p in pts)[len(pts) // 2]   # 중앙값이라 멀리 튄 점에 덜 흔들림
    return round(lat, 5), round(lng, 5)


def areas(groups):
    """groups: [(이름, 경로, 가게들, stats)] -> 지도 묶음 표시용"""
    out = []
    for name, path, rs, st in groups:
        c = centroid(rs)
        if c:
            out.append([c[0], c[1], name, path, len(st["o90"]), len(st["c90"])])
    return out


def map_script(md):
    """점 데이터가 크면 assets/map/ 아래 별도 파일로 빼고 주소만 남김"""
    raw = jsdata(md)
    if len(raw) < 30000:
        return f'<script type="application/json" id="mapdata">{raw}</script>'
    import hashlib
    name = "assets/map/" + hashlib.md5(raw.encode()).hexdigest()[:12] + ".json"
    os.makedirs(os.path.join(OUT, "assets", "map"), exist_ok=True)
    open(os.path.join(OUT, name), "w", encoding="utf-8").write(raw)
    return f'<script type="application/json" id="mapdata" data-src="{name}">null</script>'


def viz(s, rs_open, rs_close, center=None, gu_areas=None, dong_areas=None):
    md = {"pts": mapdata(rs_open, rs_close), "center": center, "gu": gu_areas or [], "dong": dong_areas or []}
    return f'''<div class="viz">
  <div><div class="mapbar">
    <label><input type="checkbox" id="m-o" checked><span class="dot o"></span>최근 90일 개업</label>
    <label><input type="checkbox" id="m-c" checked><span class="dot c"></span>최근 90일 폐업</label>
    <select id="m-ind" aria-label="업종"><option value="">전체 업종</option>{"".join(f'<optgroup label="{E(n)}"><option value="g:{g}">{E(n)} 전체</option>' + "".join(f'<option value="{k}">{E(IND[k])}</option>' for k in ks) + '</optgroup>' for g, n, ks in GROUPS)}</select>
  </div>
  <div id="map" class="map" role="img" aria-label="개업·폐업 위치 지도"></div></div>
  <div><h2 class="h3">월별 개업·폐업<span id="chart-ind"></span></h2><div class="fig" id="chart"><svg role="img" aria-label="월별 개업 폐업 막대그래프"></svg></div>
  <div class="legend"><span class="dot o"></span>개업 <span class="dot c"></span>폐업</div></div>
</div>
{map_script(md)}
<script type="application/json" id="series">{jsdata(s["series"])}</script>'''


FAQ = [
    ("개업일과 폐업일은 어떻게 정하나요?", "구청에 영업 인허가를 받은 날짜와 폐업 신고를 한 날짜를 씁니다. 실제로 문을 연 날이나 마지막 영업일과는 며칠에서 몇 주 차이가 날 수 있습니다."),
    ("데이터는 얼마나 자주 바뀌나요?", "공공데이터포털이 매일 갱신하며, 보통 이틀 전 기준입니다. 이 사이트도 매일 자동으로 다시 만들어집니다."),
    ("오래된 가게가 새로 생긴 가게로 나와요.", "주인이 바뀌거나 업종을 바꾸면 구청에 인허가를 새로 받기 때문에 서류상 새 가게가 됩니다. 같은 주소, 같은 이름으로 예전 기록이 있으면 새로 생긴 가게로 세지 않도록 걸러내지만, 이름이 조금 바뀌었거나 예전 기록이 공개 데이터에 없으면 걸러지지 않을 수 있습니다."),
    ("팝업 매장도 개업·폐업에 들어가나요?", "문을 연 뒤 2개월 안에 닫은 팝업·단기 매장은 동네 상권 변화와 거리가 멀어 개업·폐업 숫자에서 빼고 '팝업·단기 매장' 통계와 목록으로 따로 보여 줍니다."),
    ("어떤 업종을 다루나요?", "음식점, 카페와 간편식, 빵집, 미용실·뷰티, 반찬가게·떡집 같은 즉석식품, 정육점, 세탁소, 이발소, 약국, 안경점, 헬스장, 동물병원, 반려동물 미용, PC방을 다룹니다. 꽃집이나 옷가게처럼 구청 인허가가 필요 없는 업종은 공공데이터에 없어 다루지 못합니다."),
]


def faq_html():
    return '<div class="faq"><h2>자주 묻는 질문</h2>' + "".join(f"<details><summary>{E(q)}</summary><p>{E(a)}</p></details>" for q, a in FAQ) + "</div>"


def gname(rk, gp):
    """화면에 보일 시·군·구 이름 (서울은 '마포구', 다른 지역은 '경기 수원시 장안구')"""
    gu = gp.split("/", 1)[1].replace("-", " ")
    return gu if rk == "seoul" else f"{REGION_SHORT[rk]} {gu}"


def build_region(rk, rname, short, rs, urls, active):
    """지역 하나(서울·인천·경기)의 첫 화면, 시·군·구 페이지, 동 페이지"""
    home = ["index.html"] if rk == "seoul" else [rk, "index.html"]
    hdepth = 0 if rk == "seoul" else 1
    home_href = lambda depth: "../" * depth + ("index.html" if rk == "seoul" else f"{rk}/index.html")
    unit = "구" if rk == "seoul" else "시·군·구"
    by_gu = defaultdict(list)
    for r in rs:
        by_gu[r["gp"]].append(r)
    order = sorted(by_gu, key=lambda g: (GU_ORDER.index(g.split("/")[1]) if rk == "seoul" and g.split("/")[1] in GU_ORDER else 99, g))
    all_s = stats(rs)
    gu_rows, gu_stats = [], {}
    for gp in order:
        s = gu_stats[gp] = stats(by_gu[gp])
        net = len(s["o365"]) - len(s["c365"])
        nm = gp.split("/", 1)[1].replace("-", " ")
        gu_rows.append(f'<tr data-k=\'{E(jsdata(row_pack(by_gu[gp])))}\'><td><a href="{href(hdepth, *gp.split("/"), "index.html")}">{E(nm)}</a></td><td class="o">{len(s["o30"]):,}</td>'
                       f'<td class="c">{len(s["c30"]):,}</td><td>{len(s["o365"]):,}</td><td>{len(s["c365"]):,}</td>'
                       f'<td><b>{"+" if net > 0 else ""}{net:,}</b></td></tr>')
    by_dong = defaultdict(list)
    for r in rs:
        by_dong[(r["gp"], r["dong"])].append(r)
    dong_stats = {k: stats(v) for k, v in by_dong.items()}
    cafe_top = sorted(dong_stats.items(), key=lambda kv: kv[1]["sub_o"].get("카페", 0), reverse=True)[:10]
    hot = sorted(dong_stats.items(), key=lambda kv: len(kv[1]["o90"]) - len(kv[1]["c90"]), reverse=True)[:10]

    def rank_list(items, fn):
        li = []
        for (gp, dong), s in items:
            v = fn(s)
            if v <= 0:
                continue
            li.append(f'<li><a href="{href(hdepth, *gp.split("/"), dong + ".html")}">{E(dong)} <small>{E(gp.split("/", 1)[1].replace("-", " "))}</small></a><b>{v:,}</b></li>')
        return f'<ol class="rank">{"".join(li)}</ol>' if li else '<p class="muted">아직 데이터가 없습니다.</p>'

    regnav = ""
    if len(active) > 1:
        regnav = '<nav class="regnav" aria-label="지역">' + "".join(
            f'<a href="{"../" * hdepth}{"index.html" if k == "seoul" else k + "/index.html"}"{" aria-current=\"page\"" if k == rk else ""}>{E(sh)}</a>'
            for k, _, sh in active) + '</nav>'
    pts = [(r["lat"], r["lng"]) for r in rs if r.get("lat")]
    center = [37.5550, 126.990, 11] if rk == "seoul" else None
    o30, c30 = len(all_s["o30"]), len(all_s["c30"])
    body = f'''{regnav}<div class="bigsearch place-search">
    <input type="search" placeholder="동네나 구 이름을 입력하세요 (예: 망원동, 성수, 분당구)" aria-label="동네 검색" autocomplete="off">
    <ul class="sugg" role="listbox" hidden></ul>
  </div>
  {lead_block(short, all_s)}
  {figures(all_s, rs)}
  <div class="ad" id="ad-1"></div>
</div></section>
<section class="band"><div class="wrap">
  {viz(all_s, all_s["o90"], all_s["c90"], center,
       gu_areas=areas([(gp.split("/", 1)[1].replace("-", " "), f"{gp}/index.html", by_gu[gp], gu_stats[gp]) for gp in gu_stats]),
       dong_areas=areas([(d, f"{gp}/{d}.html", by_dong[(gp, d)], dong_stats[(gp, d)]) for (gp, d) in dong_stats]))}
</div></section>
<section class="band"><div class="wrap">{shop_tabs(all_s, short, 150)}</div></section>
<section class="band"><div class="wrap two">
  <div><h2>카페가 가장 많이 생긴 동네</h2><p class="muted small">최근 1년 새로 인허가를 받은 카페 수</p>{rank_list(cafe_top, lambda s: s["sub_o"].get("카페", 0))}</div>
  <div><h2>요즘 가게가 늘어나는 동네</h2><p class="muted small">최근 90일 개업 수 − 폐업 수</p>{rank_list(hot, lambda s: len(s["o90"]) - len(s["c90"]))}</div>
</div></section>
<section class="band"><div class="wrap"><ul class="topics">
  <li><a href="{"" if rk == "seoul" else ""}franchise.html"><b>요즘 많이 생기는 프랜차이즈</b><span>최근 1년·90일 새로 문 연 브랜드 순위</span></a></li>
  <li><a href="reports/index.html"><b>월간 리포트</b><span>달마다 개업·폐업, 많이 생긴 동네·업종·브랜드</span></a></li>
</ul></div></section>
<section class="band" id="gu"><div class="wrap">
  <h2>{unit}별 개업·폐업</h2>
  <div class="scroll"><table><thead><tr><th>{unit}</th><th>90일 개업</th><th>90일 폐업</th><th>1년 개업</th><th>1년 폐업</th><th>1년 순증감</th></tr></thead>
  <tbody>{"".join(gu_rows)}</tbody></table></div>
</div></section>
<section class="band"><div class="wrap"><div class="prose">{faq_html()}<div class="ad" id="ad-2"></div></div></div></section>'''
    title = f"{short} 동네별 새로 생긴 가게·문 닫은 가게 | " + SITE
    desc = (f"{rname} {unit}, 동네별로 새로 문 연 음식점·카페·빵집·미용실과 문 닫은 가게를 매일 업데이트합니다.")
    urls.append(page(home, title, desc, f"지난 90일, {short}에 {o30:,}곳 문 열고 {c30:,}곳 문 닫아", body, hdepth, rk=rk))

    for gp in order:
        rsg = by_gu[gp]
        s = gu_stats[gp]
        nm = gp.split("/", 1)[1].replace("-", " ")
        dongs = sorted({r["dong"] for r in rsg})
        drow = []
        for dong in sorted(dongs, key=lambda d: len(dong_stats[(gp, d)]["o365"]), reverse=True):
            ds = dong_stats[(gp, dong)]
            drow.append(f'<tr data-k=\'{E(jsdata(row_pack(by_dong[(gp, dong)])))}\'><td><a href="{href(0, dong + ".html")}">{E(dong)}</a></td><td class="o">{len(ds["o30"]):,}</td>'
                        f'<td class="c">{len(ds["c30"]):,}</td><td>{len(ds["o365"]):,}</td><td>{len(ds["c365"]):,}</td></tr>')
        crumbs = f'<p class="crumbs"><a href="{home_href(2)}">{E(short)}</a> › {E(nm)}</p>'
        body = f'''{lead_block(nm, s)}
  {figures(s, rsg)}
  <div class="ad" id="ad-1"></div>
</div></section>
<section class="band"><div class="wrap">{viz(s, s["o90"], s["c90"], dong_areas=areas([(d, f"{gp}/{d}.html", by_dong[(gp, d)], dong_stats[(gp, d)]) for d in dongs]))}</div></section>
<section class="band"><div class="wrap">{shop_tabs(s, E(nm))}</div></section>
<section class="band"><div class="wrap">
  <h2>{E(nm)} 동네별 개업·폐업</h2>
  <div class="scroll"><table><thead><tr><th>동</th><th>90일 개업</th><th>90일 폐업</th><th>1년 개업</th><th>1년 폐업</th></tr></thead><tbody>{"".join(drow)}</tbody></table></div>
</div></section>
<section class="band"><div class="wrap">{ind_table(s)}</div></section>'''
        full = nm if rk == "seoul" else f"{short} {nm}"
        urls.append(page([*gp.split("/"), "index.html"], f"{full} 새로 생긴 가게·문 닫은 가게 | {SITE}",
                         f"{full} 동네별 신규 개업과 폐업 가게, 업종별 추이를 매일 업데이트합니다.",
                         f"{full}, 최근 90일 개업 {len(s['o30']):,}곳 · 폐업 {len(s['c30']):,}곳", body, 2, crumbs, gu=gp, rk=rk))
        for dong in dongs:
            ds = dong_stats[(gp, dong)]
            sib = "".join(f'<a href="{href(0, d + ".html")}">{E(d)}</a>' for d in dongs if d != dong)
            crumbs = f'<p class="crumbs"><a href="{home_href(2)}">{E(short)}</a> › <a href="index.html">{E(nm)}</a> › {E(dong)}</p>'
            body = f'''{lead_block(dong, ds)}
  {figures(ds, by_dong[(gp, dong)])}
  <div class="ad" id="ad-1"></div>
</div></section>
<section class="band"><div class="wrap">{viz(ds, ds["o90"], ds["c90"])}</div></section>
<section class="band"><div class="wrap">{shop_tabs(ds, E(dong), 500)}</div></section>
<section class="band"><div class="wrap">{ind_table(ds)}
  <div class="ad" id="ad-2"></div>
  <h2>{E(nm)}의 다른 동네</h2><p class="sibs">{sib}</p>
</div></section>'''
            urls.append(page([*gp.split("/"), f"{dong}.html"], f"{dong} 새로 생긴 가게·문 닫은 가게 ({full}) | {SITE}",
                             f"{full} {dong}에 새로 문 연 가게와 문 닫은 가게 목록, 지도, 월별 추이를 매일 업데이트합니다.",
                             f"{dong} 새로 생긴 가게, 문 닫은 가게", body, 2, crumbs, gu=gp, dong=dong, rk=rk,
                             noindex=len(by_dong[(gp, dong)]) < 20))
    build_extras(rk, short, rs, by_gu, order, urls)


# ------------------------------------------------------------------ 추가 페이지: 구×업종, 프랜차이즈, 월간 리포트
def brand_of(name):
    """'메가MGC커피 망원역점' -> '메가MGC커피'. 지점 표시가 없으면 None"""
    n = re.sub(r"\(.*?\)|\[.*?\]|주식회사|㈜", "", name or "").strip()
    t = n.split()
    if len(t) >= 2 and t[-1].endswith("점") and len(t[-1]) >= 2:
        b = " ".join(t[:-1]).strip()
        return b if len(b) >= 2 else None
    return None


BRAND_ALIAS = {"씨유": "CU", "cu": "CU", "지에스25": "GS25", "gs25": "GS25", "메가엠지씨커피": "메가MGC커피", "메가커피": "메가MGC커피",
               "메가mgc커피": "메가MGC커피", "매머드커피익스프레스": "매머드익스프레스", "매머드커피": "매머드익스프레스",
               "세븐일레븐": "세븐일레븐", "이마트24": "이마트24", "비비큐": "BBQ", "bbq": "BBQ", "파리바게트": "파리바게뜨"}


def franchise_rank(rs, since, top=30, min_n=3):
    c, labs = Counter(), defaultdict(Counter)
    for r in rs:
        if r["od"] and r["od"] >= since and not r.get("relic") and not r.get("popup"):
            b = brand_of(r["n"])
            if b:
                key = re.sub(r"\s+", "", b).lower()
                if key in BRAND_ALIAS:
                    b = BRAND_ALIAS[key]
                    key = b.lower()
                c[key] += 1
                labs[key][b] += 3 if key in {v.lower() for v in BRAND_ALIAS.values()} and b in BRAND_ALIAS.values() else 1
                labs[key]["__lab__" + r["lab"]] += 1
    out = []
    for key, n in c.most_common():
        if n < min_n or len(out) >= top:
            continue
        name = max((k for k in labs[key] if not k.startswith("__lab__")), key=lambda k: labs[key][k])
        lab = max((k for k in labs[key] if k.startswith("__lab__")), key=lambda k: labs[key][k])[7:]
        out.append((name, lab, n))
    return out


def franchise_html(rank, depth_note=""):
    if not rank:
        return '<p class="muted">아직 집계할 만큼 기록이 없습니다.</p>'
    mx = rank[0][2]
    li = "".join(f'<li><span>{E(n)} <small>{E(lab)}</small></span><b>{k:,}</b><i style="width:{k / mx * 100:.0f}%"></i></li>' for n, lab, k in rank)
    return f'<ol class="rank brand">{li}</ol>{depth_note}'


MIN_SAMPLE = 30   # 비율을 보여 줄 최소 표본


def industry_ready(rk, ind):
    """그 업종의 개업·폐업 기록을 다 받았는지 (덜 받았으면 닫은 비율이 낮게 나옴)"""
    st = state if rk == "seoul" else state.get(rk, {})
    return bool(_done(st, ind))


def opened_closed(rs):
    """최근 12개월 안에 문 연 가게 수와 그중 지금 닫힌 곳 수 (분모가 생기기 전의 대체 지표)"""
    since = window(365)
    base = [r for r in rs if r["od"] and r["od"] >= since and not r.get("relic") and not r.get("popup")]
    return len(base), sum(1 for r in base if r["cd"])


def share_text(n, m):
    """'31%' 또는 표본이 적을 때의 안내"""
    if n < MIN_SAMPLE:
        return None, f"기록 {n:,}건, 비율을 내기엔 적음"
    return m / n, f"{m / n * 100:.0f}%"


def industry_page(rk, short, gp, nm, ind, sub, urls, region_rs=None):
    s = stats(sub)
    lab = IND[ind]
    full = nm if rk == "seoul" else f"{short} {nm}"
    life = [(r["cd"] - r["od"]).days for r in s["c365"] if r["od"] and r["cd"] >= r["od"]]
    sents = [f"최근 1년 동안 {full}에서 {lab} {len(s['o365']):,}곳이 새로 문을 열고 {len(s['c365']):,}곳이 문을 닫았습니다."]
    # 분모(영업 중 전체)가 생기기 전에는 '폐업률·생존율' 대신 '최근 1년 안에 문 연 가게 중 닫은 비율'만 씀
    ready = industry_ready(rk, ind)
    n, m = opened_closed(sub)
    ratio, ratio_txt = share_text(n, m)
    if not ready:
        ratio, ratio_txt = None, "폐업 기록 수집 중"
    elif ratio is not None:
        line = f"최근 1년 안에 문 연 {lab} {n:,}곳 가운데 {m:,}곳({ratio_txt})이 이미 문을 닫았습니다."
        if region_rs:
            rn, rm = opened_closed([r for r in region_rs if r["ind"] == ind])
            rr, rt = share_text(rn, rm)
            if rr is not None:
                line += f" {short} 전체 같은 업종은 {rt}입니다."
        sents.append(line)
    if life:
        sents.append(f"최근 1년 사이 문을 닫은 {lab}의 평균 영업 기간은 약 {years_months(sum(life) / len(life))}입니다.")
    by_d = defaultdict(list)
    for r in sub:
        by_d[r["dong"]].append(r)
    drow = []
    for d, rr in sorted(by_d.items(), key=lambda kv: -len(stats(kv[1])["o365"])):
        ds = stats(rr)
        if not (ds["o365"] or ds["c365"]):
            continue
        drow.append(f'<tr><td><a href="{href(0, d + ".html")}">{E(d)}</a></td><td class="o">{len(ds["o90"]):,}</td><td class="c">{len(ds["c90"]):,}</td>'
                    f'<td>{len(ds["o365"]):,}</td><td>{len(ds["c365"]):,}</td></tr>')
    brands = franchise_rank(sub, window(365), 10, 2)
    others = "".join(f'<a href="{k}.html">{E(IND[k])}</a>' for k in IND if k != ind and os.path.exists(os.path.join(OUT, *gp.split("/"), f"{k}.html")))
    body = f'''<p class="lead">{E(fix_josa(sents[0]))}</p><ul class="points">{"".join(f"<li>{E(fix_josa(x))}</li>" for x in sents[1:])}</ul>
  <div class="figs">
  <div><span>최근 90일 개업</span><b class="o">{len(s["o30"]):,}</b></div>
  <div><span>최근 90일 폐업</span><b class="c">{len(s["c30"]):,}</b></div>
  <div><span>최근 1년 개업 중 닫은 비율</span><b{' class="small-fig"' if ratio is None else ''}>{E(ratio_txt)}</b></div>
  </div>
  <div class="ad" id="ad-1"></div>
</div></section>
<section class="band"><div class="wrap">{viz(s, s["o90"], s["c90"])}</div></section>
<section class="band"><div class="wrap">{shop_tabs(s, E(nm + " " + lab), 300)}</div></section>
<section class="band"><div class="wrap two">
  <div><h2>동네별 {E(lab)}</h2><div class="scroll"><table><thead><tr><th>동</th><th>90일 개업</th><th>90일 폐업</th><th>1년 개업</th><th>1년 폐업</th></tr></thead><tbody>{"".join(drow)}</tbody></table></div></div>
  <div><h2>많이 생긴 브랜드</h2><p class="muted small">최근 1년, 이름에 지점이 붙은 가게 기준</p>{franchise_html(brands)}</div>
</div></section>
<section class="band"><div class="wrap"><div class="ad" id="ad-2"></div><h2>{E(nm)}의 다른 업종</h2><p class="sibs">{others}</p></div></section>'''
    crumbs = f'<p class="crumbs"><a href="index.html">{E(nm)}</a> › {E(lab)}</p>'
    urls.append(page([*gp.split("/"), f"{ind}.html"], f"{full} {lab} 개업·폐업 현황 | {SITE}",
                     f"{full} {lab}의 최근 개업·폐업 가게, 동네별 현황, 평균 영업 기간과 많이 생긴 브랜드를 매일 업데이트합니다.",
                     f"{full} {lab}, 최근 1년 {len(s['o365']):,}곳 열고 {len(s['c365']):,}곳 닫아", body, 2, crumbs, gu=gp, rk=rk))


MONTHS_BACK = 6


def build_extras(rk, short, rs, by_gu, order, urls):
    base = [] if rk == "seoul" else [rk]
    d0 = len(base)
    # 1) 구×업종 페이지: 1년 기록이 30곳 이상인 조합만
    links = defaultdict(list)
    for gp in order:
        nm = gp.split("/", 1)[1].replace("-", " ")
        for ind in IND:
            sub = [r for r in by_gu[gp] if r["ind"] == ind]
            st = stats(sub)
            if len(st["o365"]) + len(st["c365"]) >= 30:
                links[gp].append(ind)
        for ind in links[gp]:
            industry_page(rk, short, gp, nm, ind, [r for r in by_gu[gp] if r["ind"] == ind], urls, rs)
        # 구 페이지에 업종 페이지 링크 붙이기
        if links[gp]:
            p = os.path.join(OUT, *gp.split("/"), "index.html")
            h = open(p, encoding="utf-8").read()
            chips = '<section class="band"><div class="wrap"><h2>업종별로 자세히</h2><p class="sibs">' + "".join(
                f'<a href="{k}.html">{E(IND[k])}</a>' for k in links[gp]) + '</p></div></section>'
            h = h.replace("</main>", chips + "\n</main>", 1)
            open(p, "w", encoding="utf-8").write(h)
    if rk == "seoul":
        for gp_, ind_ in (("seoul/마포구", "bakery"), ("seoul/마포구", "cafe"), ("seoul/강남구", "beauty")):
            if gp_ in by_gu:
                sise_page(rk, short, gp_, gp_.split("/")[1], ind_, [r for r in by_gu[gp_] if r["ind"] == ind_], rs,
                          [*gp_.split("/"), f"_a-{ind_}.html"], 2, noindex=True)
    # 2) 프랜차이즈 순위
    rank = franchise_rank(rs, window(365), 50, 3)
    rank90 = franchise_rank(rs, window(90), 20, 2)
    body = f'''<p class="lead">최근 1년 동안 {E(short)}에 새로 문을 연 가게 가운데, 이름에 '○○점'처럼 지점이 붙은 곳을 브랜드별로 묶어 셌습니다.</p>
  <div class="ad" id="ad-1"></div>
</div></section>
<section class="band"><div class="wrap two">
  <div><h2>최근 1년 많이 생긴 브랜드</h2>{franchise_html(rank)}</div>
  <div><h2>최근 90일</h2>{franchise_html(rank90)}</div>
</div></section>
<section class="band"><div class="wrap"><div class="prose"><h2>어떻게 셌나요</h2><p>구청 인허가 데이터의 가게 이름 끝이 '○○점'인 경우 앞부분을 브랜드 이름으로 보고 묶었습니다. 띄어쓰기가 다른 이름은 같은 브랜드로 셌습니다. 이름에 지점 표시가 없는 가맹점, 브랜드 표기가 제각각인 경우는 빠질 수 있어 실제 출점 수와 다를 수 있습니다. 재등록과 팝업 매장은 뺐습니다.</p></div><div class="ad" id="ad-2"></div></div></section>'''
    urls.append(page([*base, "franchise.html"], f"{short} 요즘 많이 생기는 프랜차이즈 순위 | {SITE}",
                     f"최근 1년, 90일 동안 {short}에 새로 문을 연 프랜차이즈 브랜드 순위를 인허가 데이터로 매일 업데이트합니다.",
                     f"{short}에 요즘 많이 생기는 프랜차이즈", body, d0, rk=rk))
    # 3) 월간 리포트 (끝난 달 기준 최근 6개월)
    months = []
    y, m = TODAY.year, TODAY.month
    for _ in range(MONTHS_BACK):
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
        months.append((y, m))
    months.reverse()
    cards = []
    opens = [r for r in rs if r["od"] and not r.get("relic") and not r.get("popup")]
    closes = [r for r in rs if r["cd"] and not r.get("handover") and not r.get("popup")]
    for i, (y, m) in enumerate(months):
        in_m = lambda d: d and d.year == y and d.month == m
        py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
        in_p = lambda d: d and d.year == py and d.month == pm
        mo, mc = [r for r in opens if in_m(r["od"])], [r for r in closes if in_m(r["cd"])]
        po, pc = sum(1 for r in opens if in_p(r["od"])), sum(1 for r in closes if in_p(r["cd"]))
        dong_o = Counter((r["gp"], r["dong"]) for r in mo)
        labs = Counter(r["lab"] for r in mo)
        gu_net = Counter()
        for r in mo:
            gu_net[r["gp"]] += 1
        for r in mc:
            gu_net[r["gp"]] -= 1
        br = franchise_rank(mo, dt.date(y, m, 1), 10, 2)
        diff = lambda a, b: f"{'+' if a - b > 0 else ''}{a - b:,}" if b else "–"
        top_d = "".join(f'<li><a href="{"../" * (d0 + 1)}{"/".join(urllib.parse.quote(x) for x in gp.split("/"))}/{urllib.parse.quote(d)}.html">{E(d)} <small>{E(gp.split("/", 1)[1].replace("-", " "))}</small></a><b>{n:,}</b></li>' for (gp, d), n in dong_o.most_common(10))
        top_l = "".join(f"<li><span>{E(k)}</span><b>{n:,}</b></li>" for k, n in labs.most_common(8))
        gu_rows = "".join(f'<tr><td>{E(gp.split("/", 1)[1].replace("-", " "))}</td><td><b>{"+" if n > 0 else ""}{n:,}</b></td></tr>' for gp, n in gu_net.most_common(5))
        best = dong_o.most_common(1)
        h1 = f"{y}년 {m}월 {short} 가게 소식: {len(mo):,}곳 열고 {len(mc):,}곳 닫아"
        lead = (f"{y}년 {m}월 {short}에서 새로 인허가를 받은 가게는 {len(mo):,}곳으로 전달보다 {diff(len(mo), po)}곳, "
                f"폐업은 {len(mc):,}곳으로 전달보다 {diff(len(mc), pc)}곳 달라졌습니다.")
        if best:
            lead += f" 가장 많이 문을 연 동네는 {best[0][0][1]}({best[0][1]:,}곳)입니다."
        if labs:
            lead += f" 업종별로는 {labs.most_common(1)[0][0]}이(가) 가장 많았습니다."
        prev_l = f'<a href="{months[i - 1][0]}-{months[i - 1][1]:02d}.html">← {months[i - 1][1]}월</a>' if i else "<span></span>"
        next_l = f'<a href="{months[i + 1][0]}-{months[i + 1][1]:02d}.html">{months[i + 1][1]}월 →</a>' if i + 1 < len(months) else ""
        body = f'''<p class="lead">{E(fix_josa(lead))}</p>
  <div class="figs"><div><span>{m}월 개업</span><b class="o">{len(mo):,}</b></div><div><span>{m}월 폐업</span><b class="c">{len(mc):,}</b></div><div><span>순증감</span><b>{"+" if len(mo) - len(mc) > 0 else ""}{len(mo) - len(mc):,}</b></div></div>
  <div class="ad" id="ad-1"></div>
</div></section>
<section class="band"><div class="wrap two">
  <div><h2>가장 많이 문을 연 동네</h2><ol class="rank">{top_d}</ol></div>
  <div><h2>많이 생긴 업종</h2><ol class="rank">{top_l}</ol><h2>가게가 가장 많이 늘어난 곳</h2><div class="scroll"><table><tbody>{gu_rows}</tbody></table></div></div>
</div></section>
<section class="band"><div class="wrap two">
  <div><h2>이달 많이 생긴 브랜드</h2>{franchise_html(br)}</div>
  <div><div class="ad" id="ad-2"></div><p class="weeknav">{prev_l}{next_l}</p><p class="muted small">인허가일·폐업일 기준이며 재등록과 팝업·단기 매장은 뺐습니다.</p></div>
</div></section>'''
        crumbs = f'<p class="crumbs"><a href="index.html">월간 리포트</a> › {y}년 {m}월</p>'
        urls.append(page([*base, "reports", f"{y}-{m:02d}.html"], f"{y}년 {m}월 {short} 개업·폐업 리포트 | {SITE}",
                         fix_josa(lead)[:150], h1, body, d0 + 1, crumbs, rk=rk))
        cards.append(f'<li><a href="{y}-{m:02d}.html"><b>{y}년 {m}월</b><span>{len(mo):,}곳 열고 {len(mc):,}곳 닫아</span></a></li>')
    body = f'''<p class="lead">{E(short)}의 한 달 동안 개업·폐업을 매달 자동으로 정리합니다.</p>
</div></section><section class="band"><div class="wrap"><ul class="topics">{"".join(cards[::-1])}</ul></div></section>'''
    urls.append(page([*base, "reports", "index.html"], f"{short} 월간 개업·폐업 리포트 | {SITE}",
                     f"{short} 동네 가게의 월별 개업·폐업, 많이 생긴 업종과 브랜드를 매달 정리합니다.",
                     f"{short} 월간 리포트", body, d0 + 1, rk=rk))


# ------------------------------------------------------------------ A안 '동네 시세표' (구×업종 페이지)
SISE_CSS_V = __import__('hashlib').md5((open(os.path.join(ROOT, 'assets', 'sise.css'), 'rb').read() + open(os.path.join(ROOT, 'assets', 'sise.js'), 'rb').read())).hexdigest()[:8] if os.path.exists(os.path.join(ROOT, 'assets', 'sise.js')) else ''


def months_back(n=12):
    y, m = TODAY.year, TODAY.month
    out = []
    for _ in range(n):
        out.append((y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


def spark(rs, w=96, h=22):
    """12개월 개업(실선)·폐업(점선) 작은 추이선"""
    ms = months_back()
    o = [sum(1 for r in rs if r["od"] and (r["od"].year, r["od"].month) == ym and not r.get("relic") and not r.get("popup")) for ym in ms]
    c = [sum(1 for r in rs if r["cd"] and (r["cd"].year, r["cd"].month) == ym and not r.get("handover") and not r.get("popup")) for ym in ms]
    mx = max(o + c + [1])
    pts = lambda v: " ".join(f"{i * w / 11:.1f},{h - 1 - x / mx * (h - 2):.1f}" for i, x in enumerate(v))
    return (f'<svg class="spark" viewBox="0 0 {w} {h}" width="{w}" height="{h}" aria-hidden="true">'
            f'<polyline points="{pts(c)}" class="sp-c"/><polyline points="{pts(o)}" class="sp-o"/></svg>')


def scale(v, avg, mx):
    """0 ~ mx% 눈금 위에 이 줄의 값(●)과 서울 평균(|)"""
    if v is None:
        return ''

    p = lambda x: min(100, x / mx * 100)
    return (f'<span class="scale" aria-hidden="true"><i class="avg" style="left:{p(avg):.1f}%"></i>'
            f'<b style="left:{p(v):.1f}%"></b></span>')


def bar(n, mx, filled):
    if not n:
        return '<span class="bar none"></span>'
    return f'<span class="bar{"" if filled else " hollow"}" style="width:{max(3, round(n / mx * 48))}px"></span>'


def data_date(rs):
    ds = [d for r in rs for d in (r["od"], r["cd"]) if d and d <= TODAY]
    return max(ds) if ds else None


def sise_page(rk, short, gp, nm, ind, sub, region_rs, path_parts, depth, noindex=False):
    lab = IND[ind]
    region_name = short
    full = nm if rk == "seoul" else f"{short} {nm}"
    ready = industry_ready(rk, ind)
    n, m = opened_closed(sub)
    ratio, ratio_txt = share_text(n, m)
    rn, rm = opened_closed([r for r in region_rs if r["ind"] == ind])
    ravg, ravg_txt = share_text(rn, rm)
    s = stats(sub)
    asof = data_date(region_rs)
    lag = (TODAY - asof).days if asof else None
    stale = lag is not None and lag > 3
    # 결론 영역
    if not ready:
        verdict = f"{full} {lab}의 폐업 기록을 아직 모으고 있습니다."
        big, big_note = "–", "다 모이면 최근 1년 안에 문 연 곳 중 닫은 비율을 여기에 보여 드립니다."
        warn = False
    elif ratio is None:
        verdict = f"{full}에서 최근 1년 안에 문 연 {lab}는 {n:,}곳입니다."
        big, big_note = f"{n:,}곳", "비율을 내기엔 기록이 적어 건수만 보여 드립니다."
        warn = False
    else:
        warn = ravg is not None and ratio > ravg
        cmp_ = "" if ravg is None else (f"{short} 평균 {ravg_txt}보다 높습니다." if warn else f"{short} 평균 {ravg_txt}보다 낮거나 같습니다.")
        verdict = f"{full}에서 최근 1년 안에 문 연 {lab} {n:,}곳 가운데 {m:,}곳이 이미 문을 닫았습니다."
        big, big_note = ratio_txt, cmp_
    zero90 = not s["o90"] and not s["c90"]
    # 동네별 시세표
    by_d = defaultdict(list)
    for r in sub:
        by_d[r["dong"]].append(r)
    rows_data = []
    for d, rr in by_d.items():
        ds = stats(rr)
        dn, dm = opened_closed(rr)
        dr, dtxt = share_text(dn, dm)
        rows_data.append((d, rr, ds, dn, dm, dr if ready else None, (dtxt if dr is not None else f"표본 {dn:,}") if ready else "–"))
    rows_data.sort(key=lambda x: (-len(x[2]["o90"]) - len(x[2]["c90"]), x[0]))
    mx_cnt = max([len(x[2]["o90"]) for x in rows_data] + [len(x[2]["c90"]) for x in rows_data] + [1])
    mx_ratio = max([x[5] for x in rows_data if x[5] is not None] + [ravg or 0, ratio or 0, 0.2]) * 1.15
    rows = []
    for d, rr, ds, dn, dm, dr, dtxt in rows_data:
        hi = dr is not None and ravg is not None and dr > ravg
        recent = sorted([("open", r["od"], r) for r in ds["o90"]] + [("close", r["cd"], r) for r in ds["c90"]], key=lambda x: x[1], reverse=True)[:8]
        det = "".join(
            f'<li class="{k}"><span class="d">{x.month}.{x.day}</span><span class="k">{"개업" if k == "open" else "폐업"}</span>'
            f'<span class="n">{E(r["n"])}</span><span class="a">{E(r["addr"].split(" ", 2)[-1] if r.get("addr") else "")}</span></li>'
            for k, x, r in recent) or '<li class="none">최근 90일에는 변화가 없습니다.</li>'
        rows.append(f'''<tbody class="row" data-dong="{E(d)}">
<tr class="main" tabindex="0" aria-expanded="false">
  <th scope="row">{E(d)}</th>
  <td class="num">{bar(len(ds["o90"]), mx_cnt, True)}<span>{len(ds["o90"]):,}</span></td>
  <td class="num">{bar(len(ds["c90"]), mx_cnt, False)}<span>{len(ds["c90"]):,}</span></td>
  <td class="sp">{spark(rr)}</td>
  <td class="ratio{" hi" if hi else ""}{" muted" if dr is None else ""}">{E(dtxt)}</td>
  <td class="sc">{scale(dr, ravg or 0, mx_ratio) if ravg is not None else ""}</td>
</tr>
<tr class="detail" hidden><td colspan="6"><ul class="recent">{det}</ul>
  <p class="more"><a href="{E(d)}.html">{E(d)} 전체 업종 보기</a></p></td></tr>
</tbody>''')
    # 지도 점: 최근 90일
    pts = [[round(r["lat"], 5), round(r["lng"], 5), 1, r["dong"]] for r in s["o90"] if r.get("lat")] + \
          [[round(r["lat"], 5), round(r["lng"], 5), 0, r["dong"]] for r in s["c90"] if r.get("lat")]
    others = "".join(f'<a href="{k}.html">{E(IND[k])}</a>' for k in IND if k != ind and os.path.exists(os.path.join(OUT, *gp.split("/"), f"{k}.html")))
    up = "../" * depth
    title = f"{full} {lab} 창업 전에 보는 개업·폐업 시세표 | {SITE}"
    desc = f"{full} {lab}: 최근 1년 안에 문 연 곳 중 닫은 비율, 동네별 90일 개업·폐업, 12개월 추이를 매일 갱신합니다."
    canon = f"{SITE_URL}/{'/'.join(urllib.parse.quote(p) for p in path_parts)}"
    date_badge = (f'<span class="asof{" stale" if stale else ""}">{asof.month}월 {asof.day}일 기준'
                  f'{"" if not lag else f" ({lag}일 전)"}</span>') if asof else ""
    zero_msg = (f'<p class="zero">최근 90일 동안 {full} {lab}는 새로 열거나 닫은 곳이 없습니다. '
                f'아래 표는 1년 기록 기준입니다.</p>') if zero90 else ""
    html_ = f'''<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{canon}">
{'<meta name="robots" content="noindex,follow">' if noindex else ''}
<meta property="og:title" content="{E(verdict)}">
<meta property="og:description" content="{E(desc)}">
<meta property="og:image" content="{SITE_URL}/assets/og.png">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+KR:wght@400;500;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{up}assets/sise.css?v={SISE_CSS_V}">
</head>
<body class="sise">
<header class="mast"><div class="w">
  <a class="brand" href="{up}index.html">동네 가게 소식</a>
  <nav class="trail" aria-label="위치"><a href="{up}{"index.html" if rk == "seoul" else rk + "/index.html"}">{E(region_name)}</a><span aria-hidden="true">/</span><a href="index.html">{E(nm)}</a><span aria-hidden="true">/</span><span aria-current="page">{E(lab)}</span></nav>
  {date_badge}
</div></header>
<main class="w">
<section class="verdict{" warn" if warn else ""}">
  <h1>{E(verdict)}</h1>
  <div class="figure">
    <div class="big">{E(big)}</div>
    <div class="ctx">
      <p class="lbl">{"최근 1년 개업 중 지금 닫힌 비율" if ratio is not None and ready else "최근 1년 개업"}</p>
      {scale(ratio, ravg or 0, max(0.2, (ratio or 0), (ravg or 0)) * 1.4) if ratio is not None and ravg is not None and ready else ""}
      <p class="note">{E(big_note)}</p>
    </div>
  </div>
  <p class="aside">최근 90일 개업 {len(s["o90"]):,}곳, 폐업 {len(s["c90"]):,}곳. 1년 개업 {len(s["o365"]):,}곳, 폐업 {len(s["c365"]):,}곳.</p>
  {"" if ready else '<p class="collect">폐업 기록을 모으는 중이라 비율은 잠시 숨겼습니다. 며칠 안에 채워집니다.</p>'}
</section>
<div class="ad" id="ad-1"><span>광고</span></div>
<section class="board">
  <h2>{E(nm)} 동네별 {E(lab)}</h2>
  {zero_msg}
  <table class="sise-table">
    <thead><tr><th scope="col">동네</th><th scope="col">90일 개업</th><th scope="col">90일 폐업</th><th scope="col">12개월</th><th scope="col">1년 개업 중 닫음</th><th scope="col">{E(short)} 평균과 비교</th></tr></thead>
    {"".join(rows)}
  </table>
  <p class="legend"><span class="bar sm"></span>개업 <span class="bar sm hollow"></span>폐업 <svg width="22" height="8" aria-hidden="true"><line x1="0" y1="4" x2="22" y2="4" class="sp-o"/></svg> 개업 추이 <svg width="22" height="8" aria-hidden="true"><line x1="0" y1="4" x2="22" y2="4" class="sp-c"/></svg> 폐업 추이 <span class="scale tiny"><i class="avg" style="left:50%"></i></span> {E(short)} 평균. 표본 {MIN_SAMPLE}곳 미만인 동네는 비율 대신 건수를 보여 줍니다.</p>
</section>
<section class="mapbox">
  <h2>지도</h2>
  <p class="maphint" id="maphint">최근 90일 개업은 채운 점, 폐업은 빈 점입니다. 표에서 동네를 누르면 그 동네만 보입니다.</p>
  <div id="map" data-pts='{E(jsdata(pts))}'></div>
</section>
<section class="others"><h2>{E(nm)}의 다른 업종</h2><p>{others}</p></section>
</main>
<footer class="foot w"><p>구청 인허가 공공데이터(행정안전부)로 만들었습니다. 재등록과 2개월 안에 닫은 팝업 매장은 뺐습니다. 실제 영업 여부는 현장에서 확인하세요.</p>
<p><a href="{up}about.html">소개</a> <a href="{up}privacy.html">개인정보처리방침</a></p></footer>
<script src="{up}assets/sise.js?v={SISE_CSS_V}" defer></script>
</body>
</html>'''
    p = os.path.join(OUT, *path_parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(html_)


# ------------------------------------------------------------------ 생성
def main():
    # 이전에 만든 구·동 페이지 지우기
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(OUT, "assets"))
    for f in STATIC:
        shutil.copy(os.path.join(ROOT, f), os.path.join(OUT, f))
    urls = []
    # 동네 찾기용 구·동 목록 (모든 지역)
    places, names = {}, {}
    for rk, rname, short in REGIONS:
        rs = [r for r in shops if r["rg"] == rk]
        for gp in sorted({r["gp"] for r in rs}, key=lambda g: (GU_ORDER.index(g.split("/")[1]) if rk == "seoul" and g.split("/")[1] in GU_ORDER else 99, g)):
            places[gp] = sorted({r["dong"] for r in rs if r["gp"] == gp})
            names[gp] = gname(rk, gp)
    os.makedirs(os.path.join(OUT, "assets"), exist_ok=True)
    open(os.path.join(OUT, "assets", "places.js"), "w", encoding="utf-8").write(
        "window.PLACES=" + jsdata(places) + ";window.PLACE_NAMES=" + jsdata(names) + ";\n")
    set_versions()
    active = [(rk, rname, short) for rk, rname, short in REGIONS if any(r["rg"] == rk for r in shops)]
    for rk, rname, short in active:
        build_region(rk, rname, short, [r for r in shops if r["rg"] == rk], urls, active)
    # 소개, 개인정보처리방침
    contact = f"<b>{E(CONTACT)}</b>" if CONTACT else "준비 중입니다."
    about = f'''<p class="lead">구청 인허가 공공데이터로 서울·수도권 동네의 가게 변화를 매일 보여줍니다.</p>
</div></section>
<section class="band"><div class="wrap"><div class="prose">
  <h2>무엇을 보여주나요</h2>
  <p>행정안전부가 공공데이터포털로 공개하는 지방행정 인허가 데이터 가운데 일반음식점, 휴게음식점, 제과점, 미용업, 즉석판매제조가공업, 축산판매업, 세탁업, 이용업, 약국, 안경업, 체력단련장업, 동물병원, 동물미용업, PC방 정보를 모아 동네별로 정리합니다. 꽃집이나 옷가게처럼 인허가가 필요 없는 업종은 데이터에 없습니다. 새로 인허가를 받은 가게는 개업으로, 폐업 신고를 한 가게는 폐업으로 셉니다.</p>
  <h2>주의할 점</h2>
  <p>인허가일은 실제 문을 연 날과 다를 수 있고, 주인이 바뀌거나 가게를 옮기면 같은 가게가 폐업과 개업으로 함께 잡힐 수 있습니다. 데이터는 보통 이틀 전 기준입니다. 이 사이트의 정보는 참고용입니다.</p>
  <p>개인의 집 주소가 드러날 수 있는 업종(통신판매업 등)은 다루지 않으며, 방문자의 위치 정보를 수집하지 않습니다.</p>
  <h2>문의</h2>
  <p>오류 제보, 가게 정보 수정 요청: {contact}</p>
</div></div></section>'''
    urls.append(page(["about.html"], f"소개 | {SITE}", f"{SITE}이 보여주는 데이터와 주의할 점을 안내합니다.", "동네 가게 소식 소개", about, 0))
    privacy = f'''<p class="muted">시행일: {kd(TODAY)}</p>
</div></section>
<section class="band"><div class="wrap"><div class="prose">
  <h2>1. 수집하는 개인정보</h2><p>이 사이트는 회원가입 기능이 없으며 방문자의 이름, 연락처, 위치 정보를 수집하지 않습니다.</p>
  <h2>2. 쿠키와 광고</h2><p>이 사이트는 Google 애드센스 광고를 게재할 수 있습니다. Google을 비롯한 제3자 광고 사업자는 쿠키를 사용해 이용자의 방문 기록을 바탕으로 광고를 표시할 수 있습니다. <a href="https://adssettings.google.com" rel="noopener">Google 광고 설정</a>에서 맞춤 광고를 끌 수 있습니다.</p>
  <h2>3. 방문 통계</h2><p>서비스 개선을 위해 익명 방문 통계를 수집할 수 있습니다.</p>
  <h2>4. 공개 데이터의 가게 정보</h2><p>가게 이름과 주소는 행정안전부가 공개한 인허가 데이터입니다. 정보 수정이나 삭제를 원하는 사업자는 아래 연락처로 알려 주세요.</p>
  <h2>5. 문의</h2><p>{contact}</p>
</div></div></section>'''
    urls.append(page(["privacy.html"], f"개인정보처리방침 | {SITE}", "개인정보처리방침", "개인정보처리방침", privacy, 0))

    # sitemap, robots
    sm = "".join(f"  <url><loc>{SITE_URL}/{'/'.join(urllib.parse.quote(p) for p in u.split('/'))}</loc><lastmod>{TODAY.isoformat()}</lastmod></url>\n" for u in urls if u)
    open(os.path.join(OUT, "sitemap.xml"), "w", encoding="utf-8").write(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{sm}</urlset>\n')
    open(os.path.join(OUT, "robots.txt"), "w", encoding="utf-8").write(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n")
    print(f"가게 {len(shops):,}곳 (재등록으로 제외: 개업 {RELIC}건, 폐업 {HANDOVER}건, 팝업·단기 {POPUP}건), 페이지 {sum(1 for u in urls if u)}개 색인·전체 {len(urls)}개 생성{' (샘플)' if SAMPLE else ''}")


if __name__ == "__main__":
    main()
