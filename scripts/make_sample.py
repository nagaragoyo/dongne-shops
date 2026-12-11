#!/usr/bin/env python3
"""미리보기용 샘플 데이터 (실제 가게가 아님). 가게 이름은 모두 '샘플'로 시작합니다.
fetch_shops.py를 실행하면 실제 데이터로 바뀝니다."""
import datetime as dt
import json
import os
import random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
random.seed(11)

AREAS = {  # 구: (중심 위도, 경도, [동])
    "마포구": (37.556, 126.914, ["망원동", "합정동", "연남동", "서교동", "상수동"]),
    "성동구": (37.545, 127.050, ["성수동1가", "성수동2가", "왕십리동", "행당동"]),
    "강남구": (37.508, 127.040, ["역삼동", "논현동", "신사동", "삼성동", "청담동"]),
    "용산구": (37.536, 126.993, ["이태원동", "한남동", "용산동2가"]),
    "송파구": (37.507, 127.105, ["잠실동", "방이동", "석촌동", "문정동"]),
    "종로구": (37.580, 126.985, ["익선동", "삼청동", "부암동", "혜화동"]),
}
SUBS = {
    "restaurant": ["한식", "중국식", "일식", "경양식", "호프/통닭", "분식", "기타"],
    "cafe": ["커피숍", "커피숍", "커피숍", "편의점", "패스트푸드", "아이스크림"],
    "bakery": ["제과점영업"],
    "beauty": ["일반미용업", "네일미용업", "피부미용업"],
}
WEIGHT = {"restaurant": 5, "cafe": 4, "bakery": 1, "beauty": 3}
today = dt.date.today()


def rand_date(days_back):
    return (today - dt.timedelta(days=random.randint(2, days_back))).strftime("%Y%m%d")


n = 0
for ind, subs in SUBS.items():
    store = {"__sample__": True}
    for gu, (lat, lng, dongs) in AREAS.items():
        for di, dong in enumerate(dongs):
            dlat, dlng = lat + (di - 2) * 0.004, lng + ((di % 3) - 1) * 0.005
            for _ in range(WEIGHT[ind] * random.randint(6, 14)):
                n += 1
                opened = rand_date(700)
                closed = ""
                st = "open"
                if random.random() < .28:
                    c = dt.datetime.strptime(opened, "%Y%m%d").date() + dt.timedelta(days=random.randint(40, 600))
                    if c < today - dt.timedelta(days=2):
                        closed, st = c.strftime("%Y%m%d"), "closed"
                if random.random() < .15:  # 예전에 열었다가 최근 닫은 곳
                    opened = (today - dt.timedelta(days=random.randint(800, 3000))).strftime("%Y%m%d")
                    closed, st = rand_date(500), "closed"
                store[f"S{n:06d}"] = {
                    "n": f"샘플{'식당' if ind == 'restaurant' else '가게'} {n:04d}", "gu": gu, "dong": dong,
                    "addr": f"서울특별시 {gu} 샘플로 {random.randint(1, 200)} ({dong})",
                    "open": opened, "close": closed, "st": st, "sub": random.choice(subs),
                    "lat": round(dlat + random.gauss(0, .0022), 6), "lng": round(dlng + random.gauss(0, .0028), 6),
                    "upd": "",
                }
    os.makedirs(os.path.join(ROOT, "data", "shops"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "shops", f"{ind}.json"), "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, separators=(",", ":"))
with open(os.path.join(ROOT, "data", "state.json"), "w", encoding="utf-8") as f:
    json.dump({"sample": True, "updatedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}, f)
print(f"샘플 {n}곳 생성")
