"""서비스 키와 개발용 키의 사용량을 따로 보여 준다 (Gateway의 /usage/는 키별로 집계된다, 응답의 scope=key). 잔액(/credits/)도 키마다 따로다(11/25 확인: 두 키의 한도가 각각 25,000).
사용: python -X utf8 -m tools.usage_report [시작일 YYYY-MM-DD] [끝일]   (기본: 이달 1일부터 오늘까지)
서비스 키는 .env의 GATEWAY_API_KEY, 개발용 키는 DEV_GATEWAY_API_KEY. 키 값은 화면에 나오지 않는다."""
import datetime
import sys

import httpx

from server import config


def get(key, path, **params):
    r = httpx.get(config.BASE_URL + path, headers={"Authorization": f"Bearer {key}"}, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def show(name, key, start, end):
    if not key:
        print(f"[{name}] 키가 없어요")
        return
    u = get(key, "/usage/", start_date=start, end_date=end, group_by="model")
    t = u["total"]
    print(f"[{name}] 호출 {t['call_count']}회, 크레딧 {t['credits']:.0f} (마스킹 {t.get('masking_credits', 0):.0f} 포함)")
    for r in sorted(u["rows"], key=lambda r: -r["credits"])[:8]:
        print(f"    {r['key']:28s} {r['credits']:8.0f}  ({r['call_count']}회)")


if __name__ == "__main__":
    today = datetime.date.today()
    start = sys.argv[1] if len(sys.argv) > 1 else today.replace(day=1).isoformat()
    end = sys.argv[2] if len(sys.argv) > 2 else today.isoformat()
    for name, key in (("서비스 키", config.API_KEY), ("개발용 키", config.DEV_API_KEY)):
        if key:
            bal = get(key, "/credits/")["total"]
            print(f"[{name}] 잔액: 사용 {bal['used']:.0f} / {bal['quota']:.0f}, 남음 {bal['remaining']:.0f}")
    show("서비스 키", config.API_KEY, start, end)
    if config.DEV_API_KEY and config.DEV_API_KEY != config.API_KEY:
        show("개발용 키", config.DEV_API_KEY, start, end)
    else:
        print("[개발용 키] DEV_GATEWAY_API_KEY가 없거나 서비스 키와 같아요. 같으면 위 서비스 키 줄에 개발 사용량이 섞여 있어요")
