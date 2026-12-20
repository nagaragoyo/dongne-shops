#!/usr/bin/env python3
"""
서울 동네 가게 개업·폐업 데이터 수집 (공공데이터포털, 행정안전부 인허가 데이터)

- 환경변수 DATA_GO_KR_KEY: 공공데이터포털 일반 인증키 (Decoding 키 권장, Encoding 키도 자동 처리)
- 결과: data/shops/<업종>.json (가게별 누적 저장), data/state.json (진행 상태)
- 개발계정은 API마다 하루 500회 제한 → 실행 1회당 업종별 MAX_CALLS회만 호출하고, 못 끝낸 건 다음 실행에서 이어서 받음

단계
  1) open   : SINCE 이후 인허가(개업)된 서울 가게 전부
  2) close  : SINCE 이후 갱신된 서울 폐업 가게 전부
  3) active : 서울에서 지금 영업 중인 가게 전부 (폐업률·생존율 분모). data/shops/active/<업종>.json에 [구, 동, 세부업종, 인허가일]만 저장
  4) 증분   : 마지막 동기화 이후 갱신된 서울 가게만 (매일). active 단계 중에는 먼저 최대 40회
  경기·인천은 서울에서 active까지 끝난 업종부터 같은 단계로 받음 (업종·지역마다 최대 REGION_SECS초, PAUSE_REGIONS=1이면 멈춤)
  상태코드 가정: 영업 중 01, 폐업 03. 받은 기록의 코드·상태명 분포를 state.json의 codes와 로그 [상태코드 확인]에 남김
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
SINCE = "20250101"                       # 이 날짜 이후의 개업·폐업만 다룸
MAX_CALLS = int(os.environ.get("MAX_CALLS", "200"))   # 업종별 1회 실행 호출 한도 (하루 2회 실행 → 400 < 500)
TIME_BUDGET = int(os.environ.get("TIME_BUDGET", "2700"))   # 실행 1회 최대 시간(초). 넘으면 저장하고 다음 실행에서 이어받음
_DEADLINE = [time.time() + TIME_BUDGET]   # 업종마다 main()에서 다시 정함


def out_of_time():
    return time.time() > _DEADLINE[0]
ROWS = 100                               # API 최대값
BASE = "https://apis.data.go.kr/1741000"

# 지역: 서울을 먼저 다 받은 업종부터 인천·경기를 이어서 받음
REGIONS = [("seoul", "서울특별시"), ("incheon", "인천광역시"), ("gyeonggi", "경기도")]

INDUSTRIES = {
    "restaurant": ("general_restaurants", "음식점"),
    "cafe": ("rest_cafes", "카페·간편식"),
    "bakery": ("bakeries", "빵집"),
    "beauty": ("beauty_salons", "미용실·뷰티"),
    "side": ("instant_food_processors", "반찬·떡·즉석식품"),
    "butcher": ("livestock_retail", "정육점"),
    "laundry": ("laundries", "세탁소"),
    "barber": ("barber_shops", "이발소"),
    "pharmacy": ("pharmacies", "약국"),
    "optical": ("optical_shops", "안경점"),
    "fitness": ("fitness_centers", "헬스장"),
    "vet": ("animal_hospitals", "동물병원"),
    "petgroom": ("pet_grooming", "반려동물 미용"),
    "pcbang": ("pc_bangs", "PC방"),
}

try:
    from pyproj import Transformer
    _TF = Transformer.from_crs("EPSG:5174", "EPSG:4326", always_xy=True)
except Exception:  # pyproj가 없으면 좌표 없이 진행
    _TF = None


# ------------------------------------------------------------------ API
def api_key():
    k = os.environ.get("DATA_GO_KR_KEY", "").strip()
    if not k:
        sys.exit("DATA_GO_KR_KEY 환경변수가 없습니다")
    return urllib.parse.unquote(k) if "%" in k else k


def call(path, params, key):
    q = {"serviceKey": key, "returnType": "json", "numOfRows": ROWS}
    q.update(params)
    url = f"{BASE}/{path}/info?" + urllib.parse.urlencode(q)
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "dongne-shops-bot/1.0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                raw = r.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            break
        except json.JSONDecodeError:
            raise RuntimeError(f"JSON이 아닌 응답: {raw[:200]}")
        except Exception as e:
            print(f"    재시도 {attempt + 1}: {type(e).__name__}: {e}", flush=True)
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))
    resp = data.get("response", data)
    head = resp.get("header", {})
    if str(head.get("resultCode", "00")) not in ("00", "0", "000"):
        raise RuntimeError(f"API 오류 {head.get('resultCode')}: {head.get('resultMsg')}")
    body = resp.get("body", {})
    items = (body.get("items") or {})
    items = items.get("item", []) if isinstance(items, dict) else items
    if isinstance(items, dict):
        items = [items]
    return items or [], int(body.get("totalCount") or 0)


# ------------------------------------------------------------------ 가공
def split_region(addr, prefix):
    """'경기도 수원시 장안구 ...' -> ('수원시 장안구', 남은 토큰 시작 위치)"""
    t = addr.split()
    if len(t) < 2 or t[0] != prefix:
        return "", 0
    if t[1].endswith("시") and len(t) > 2 and t[2].endswith("구") and prefix != "서울특별시":
        return t[1] + " " + t[2], 3
    return t[1], 2


def parse_dong(jibun, road, prefix="서울특별시"):
    t = (jibun or "").split()
    _, i = split_region(jibun or "", prefix)
    if i and len(t) > i and t[i][-1] in "동가리로읍면" and not t[i][0].isdigit():
        return t[i]
    if road and "(" in road:
        inside = road[road.rfind("(") + 1:].rstrip(")")
        first = inside.split(",")[0].strip()
        if first and first[-1] in "동가":
            return first
    return ""


def to_latlng(x, y):
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        return None, None
    if not _TF or x == 0 or y == 0:
        return None, None
    lng, lat = _TF.transform(x, y)
    if not (33 < lat < 39 and 124 < lng < 132):
        return None, None
    return round(lat, 6), round(lng, 6)


def status_of(it):
    s = (it.get("SALS_STTS_NM") or "") + (it.get("DTL_SALS_STTS_NM") or "")
    if "폐업" in s:
        return "closed"
    if "휴업" in s:
        return "paused"
    if any(w in s for w in ("취소", "말소", "만료", "정지", "중지", "제외", "삭제", "전출")):
        return "gone"
    return "open"


def record(it, prefix="서울특별시"):
    road, jibun = it.get("ROAD_NM_ADDR") or "", it.get("LOTNO_ADDR") or ""
    addr = road or jibun
    if not addr.startswith(prefix):
        return None
    gu, _ = split_region(addr, prefix)
    lat, lng = to_latlng(it.get("CRD_INFO_X"), it.get("CRD_INFO_Y"))
    sub = (it.get("SNTTN_BZSTAT_NM") or it.get("BZSTAT_SE_NM") or "").strip()
    return {
        "n": (it.get("BPLC_NM") or "").strip(),
        "gu": gu,
        "dong": parse_dong(jibun, road, prefix),
        "addr": road or jibun,
        "open": (it.get("LCPMT_YMD") or "").replace("-", "")[:8],
        "close": (it.get("CLSBIZ_YMD") or "").replace("-", "")[:8],
        "st": status_of(it),
        "sub": sub,
        "lat": lat, "lng": lng,
        "upd": (it.get("DAT_UPDT_PNT") or it.get("LAST_MDFCN_PNT") or "")[:14],
    }


# ------------------------------------------------------------------ 저장
def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


REGION_SECS = int(os.environ.get("REGION_SECS", "150"))   # 업종 하나의 경기·인천 수집 시간 상한(초, 지역마다)
CLOSE_SINCE = "20240101"   # 폐업 단계에서 받을 폐업일 하한 (1년 폐업 통계 + 2025년 이후 개업한 곳의 폐업을 덮음)
ACTIVE_CODE = "01"   # 영업 중 상태코드 (가정, 아래 로그로 확인)
CLOSED_CODE = "03"   # 폐업 상태코드 (가정, 아래 로그로 확인)


def key_of(it, rec):
    """관리번호. PC방(CDFF…)·헬스장(CDFH…)은 번호가 자치단체마다 따로 매겨져 서울 안에서 겹치므로 자치단체코드(없으면 구)를 붙임"""
    m = it.get("MNG_NO") or ""
    if m[:4] in ("CDFF", "CDFH"):
        return f'{m}|{it.get("OPN_ATMY_GRP_CD") or rec["gu"]}'
    return m


def note_codes(st, phase, items):
    """받은 기록의 상태코드·상태명 분포를 state에 쌓아 둔다 (코드 가정 확인용)"""
    if items and "fields" not in st:
        st["fields"] = sorted(items[0].keys())   # API가 주는 항목 이름 (자치단체코드 유무 확인용)
    c = st.setdefault("codes", {}).setdefault(phase, {})
    for it in items:
        k = f'{it.get("SALS_STTS_CD")}|{it.get("SALS_STTS_NM") or ""}|{it.get("DTL_SALS_STTS_NM") or ""}'
        c[k] = c.get(k, 0) + 1


def print_codes(key_name, st, phase):
    c = st.get("codes", {}).get(phase)
    if c:
        top = sorted(c.items(), key=lambda kv: -kv[1])[:6]
        print(f"    [상태코드 확인] {key_name}/{phase}: " + ", ".join(f"{k.replace('|', ' ').strip()}={n}건" for k, n in top), flush=True)


def compact(rec):
    """분모용 영업 중 기록은 꼭 필요한 값만: [구, 동, 세부업종, 인허가일]"""
    return [rec["gu"], rec["dong"], rec.get("sub") or "", rec.get("open") or ""]


def run_industry(key_name, path, store, st, key, prefix="서울특별시", max_calls=None, active_store=None):
    calls = 0
    MAX_CALLS = max_calls if max_calls is not None else globals()["MAX_CALLS"]
    seoul = {"cond[ROAD_NM_ADDR::LIKE]": prefix}
    phases = [
        ("open", {**seoul, "cond[LCPMT_YMD::GTE]": SINCE}),
        ("close", {**seoul, "cond[DAT_UPDT_PNT::GTE]": SINCE + "000000", "cond[SALS_STTS_CD::EQ]": CLOSED_CODE}),
    ]
    if active_store is not None:
        # 3단계(서울만): 지금 영업 중인 가게 전체 = 폐업률·생존율의 분모. 개업일 제한 없이 한 번 다 받음
        phases.append(("active", {**seoul, "cond[SALS_STTS_CD::EQ]": ACTIVE_CODE}))
    added = 0
    updated = [False]

    def do_update(budget):
        """매일 바뀐 것만 받기. 남은 호출 수를 넘지 않음"""
        nonlocal added
        updated[0] = True
        used = 0
        since = st.get("last_sync")
        if not since:
            since = (dt.datetime.now() - dt.timedelta(days=5)).strftime("%Y%m%d000000")
        started = dt.datetime.now().strftime("%Y%m%d%H%M%S")
        page = 1
        while used < budget and not out_of_time():
            items, total = call(path, {**seoul, "cond[DAT_UPDT_PNT::GTE]": since, "pageNo": page}, key)
            used += 1
            note_codes(st, "update", items)
            for it in items:
                rec = record(it, prefix)
                if rec and it.get("MNG_NO"):
                    k = key_of(it, rec)
                    if rec["open"] >= SINCE or rec["st"] != "open" or k in store:
                        store[k] = rec
                        added += 1
                    if active_store is not None:
                        # 분모 목록도 상태 변화에 맞춰 고침 (닫으면 빼고, 영업 중이면 넣음)
                        if rec["st"] == "open":
                            active_store[k] = compact(rec)
                        else:
                            active_store.pop(k, None)
            if not items or page * ROWS >= total:
                # 데이터가 '이틀 전 기준'이라 3일 겹치게 다음 시작점을 잡음
                st["last_sync"] = (dt.datetime.strptime(started, "%Y%m%d%H%M%S") - dt.timedelta(days=3)).strftime("%Y%m%d%H%M%S")
                break
            page += 1
        return used

    # 1~2단계: 처음 한 번 전체 받기 (여러 날에 나눠서)
    for name, params in phases:
        if st.get("phase_done", {}).get(name):
            continue
        if name == "close" and st.get("close_q") is None:
            # '2025년 이후 갱신된 폐업'은 오래전 폐업까지 섞여 음식점은 17만 건이 넘음.
            # 폐업일 조건(2024년 이후)이 API에서 통하는지 한 번 시험해서, 통하면 그 조건으로 바꿈
            try:
                _, t_old = call(path, {**params, "pageNo": 1, "numOfRows": 1}, key)
                _, t_new = call(path, {**seoul, "cond[SALS_STTS_CD::EQ]": CLOSED_CODE, "cond[CLSBIZ_YMD::GTE]": CLOSE_SINCE, "pageNo": 1, "numOfRows": 1}, key)
                calls += 2
                ok = 0 < t_new < t_old
                st["close_q"] = "clsbiz" if ok else "updt"
                print(f"    {key_name}/close: 폐업일 조건 시험 — 기존 {t_old}건, 폐업일 {CLOSE_SINCE} 이후 {t_new}건 → {'폐업일 조건 사용' if ok else '기존 조건 유지'}", flush=True)
                if ok:
                    st.setdefault("page", {})["close"] = 1   # 조건이 바뀌었으니 처음부터
            except Exception as e:
                print(f"    {key_name}/close: 폐업일 조건 시험 실패 {type(e).__name__}", flush=True)
        if name == "close" and st.get("close_q") == "clsbiz":
            params = {**seoul, "cond[SALS_STTS_CD::EQ]": CLOSED_CODE, "cond[CLSBIZ_YMD::GTE]": CLOSE_SINCE}
        if name == "active" and not updated[0]:
            # 분모를 받는 1~2주 동안에도 매일 개업·폐업은 갱신되도록 증분을 먼저
            calls += do_update(min(40, MAX_CALLS - calls))
        page = st.setdefault("page", {}).get(name, 1)
        while calls < MAX_CALLS and not out_of_time():
            t0 = time.time()
            items, total = call(path, {**params, "pageNo": page}, key)
            calls += 1
            note_codes(st, name, items)
            if calls == 1 or calls % 25 == 0:
                print(f"    {key_name}/{name}: {page}쪽 / 전체 {total}건, 응답 {time.time() - t0:.1f}초", flush=True)
            if page == 1 and name == "active" and not total:
                # 코드 가정이 틀렸을 수 있음: 끝난 것으로 표시하지 않고 다음 실행에서 다시 확인
                print(f"    ⚠ {key_name}/active: 상태코드 {ACTIVE_CODE} 조건 결과 0건. 영업 중 코드 가정을 확인하세요", flush=True)
                st["active_warning"] = f"상태코드 {ACTIVE_CODE} 결과 0건"
                break
            for it in items:
                rec = record(it, prefix)
                if rec and it.get("MNG_NO"):
                    k = key_of(it, rec)
                    if name == "active":
                        active_store[k] = compact(rec)
                    else:
                        store[k] = rec
                    added += 1
            if not items or page * ROWS >= total:
                st.setdefault("phase_done", {})[name] = True
                st["page"].pop(name, None)
                break
            page += 1
            st["page"][name] = page
        print_codes(key_name, st, name)
        if calls >= MAX_CALLS or out_of_time():
            print(f"  {key_name}: 호출·시간 한도 도달, '{name}' 단계 {page}쪽부터 다음 실행에서 이어받음")
            return calls, added
    if not updated[0]:
        calls += do_update(MAX_CALLS - calls)
    return calls, added


def main():
    key = api_key()
    state = load(os.path.join(DATA, "state.json"), {})
    if state.get("sample"):
        state = {}
    errors = []
    def _all_done(k):
        pd_ = state.get(k, {}).get("phase_done", {}) if isinstance(state.get(k), dict) else {}
        return bool(pd_.get("open") and pd_.get("close") and pd_.get("active"))
    order = sorted(INDUSTRIES, key=lambda k: (not _all_done(k),))   # 다 받은 업종 먼저
    end_at = time.time() + TIME_BUDGET
    for i, k in enumerate(order):
        path, label = INDUSTRIES[k]
        sp = os.path.join(DATA, "shops", f"{k}.json")
        store = load(sp, {})
        if isinstance(store, dict) and store.get("__sample__"):
            store = {}
        st = state.setdefault(k, {})
        # 남은 시간을 남은 업종 수로 나눔: 앞 업종이 일찍 끝내면 그 시간이 뒤 업종으로 넘어감
        _DEADLINE[0] = time.time() + max(30, (end_at - time.time()) / (len(order) - i))
        used = 0
        ap = os.path.join(DATA, "shops", "active", f"{k}.json")
        active = load(ap, {})
        try:
            used, added = run_industry(k, path, store, st, key, active_store=active)
            print(f"  ✓ {label}: 호출 {used}회, 갱신 {added}건, 누적 {len(store)}곳, 영업 중(분모) {len(active)}곳", flush=True)
        except Exception as e:
            msg = f"{label}: {type(e).__name__}: {e}"
            print(f"  ✗ {msg}", flush=True)
            errors.append(msg)
        save(sp, store)
        if active:
            save(ap, active)
        # 경기·인천은 일시 정지: 서울 분모(영업 중 전체)까지 다 받은 업종만, 그리고 PAUSE_REGIONS=0일 때만 재개
        pd_ = st.get("phase_done", {})
        # 경기·인천: 서울에서 개업·폐업·영업 중 전체를 다 받은 업종부터 이어서 받음 (PAUSE_REGIONS=1이면 멈춤)
        seoul_done = pd_.get("open") and pd_.get("close") and pd_.get("active") and os.environ.get("PAUSE_REGIONS", "0") != "1"
        if not seoul_done:
            print(f"  · {label}: 서울을 다 받은 뒤 경기·인천 수집", flush=True)
        seoul_deadline = _DEADLINE[0]
        for rk, prefix in REGIONS[1:]:
            if not seoul_done or used >= MAX_CALLS or out_of_time():
                break
            # 지역마다 시간 상한: 서울에서 덜 받은 업종(음식점 등)이 쓸 시간을 남겨 둠
            _DEADLINE[0] = min(seoul_deadline, time.time() + REGION_SECS)
            rp = os.path.join(DATA, "shops", rk, f"{k}.json")
            rap = os.path.join(DATA, "shops", rk, "active", f"{k}.json")
            rst = state.setdefault(rk, {}).setdefault(k, {})
            if k in ("pcbang", "fitness") and rst.get("key_v") != 2:
                # 관리번호 충돌 수정(12/15) 전에 받은 기록은 지우고 다시 받음
                state[rk][k] = rst = {"key_v": 2}
                save(rp, {})
                save(rap, {})
            rstore, ractive = load(rp, {}), load(rap, {})
            try:
                c, added = run_industry(k, path, rstore, rst, key, prefix, MAX_CALLS - used, active_store=ractive)
                used += c
                print(f"  ✓ {label}({prefix}): 호출 {c}회, 갱신 {added}건, 누적 {len(rstore)}곳, 영업 중(분모) {len(ractive)}곳", flush=True)
            except Exception as e:
                msg = f"{label}({prefix}): {type(e).__name__}: {e}"
                print(f"  ✗ {msg}", flush=True)
                errors.append(msg)
            save(rp, rstore)
            if ractive:
                save(rap, ractive)
        _DEADLINE[0] = seoul_deadline
    state["errors"] = errors
    state["updatedAt"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    state.pop("sample", None)
    save(os.path.join(DATA, "state.json"), state)
    if len(errors) == len(INDUSTRIES):
        sys.exit("모든 업종 수집 실패")


if __name__ == "__main__":
    main()
