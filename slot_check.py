"""수집 시간대 확인 — GitHub 예비 예약(schedule)이 늦게 깨어났을 때 겹치기 수집을 막는다.

수집 시간대는 한국시간 09:00, 15:00 두 번이다.
- 정시 수집은 사무실 PC 작업 스케줄러가 workflow_dispatch 로 깨운다. 이 경우는 언제나 수집한다.
- GitHub 자체 예약(daily.yml 의 cron)은 몇 시간씩 늦게 돌거나 빠지는 일이 잦아서 예비로만 쓴다.
  가장 최근 시간대(오늘 09:00 또는 15:00, 09시 전이면 어제 15:00) 이후에
  이미 수집한 기록(docs/data.json 의 generated_at)이 있으면 건너뛴다.
- 늦게 깨어난 실행은 오래된 커밋을 받았을 수 있어서, GitHub 에서 돌 때는 먼저 main 끝으로 맞춘다.

collect.py 가 맨 처음에 skip_if_done() 을 부른다. 건너뛰면 GITHUB_ENV 에 EDUNEWS_SKIP=1 을 남겨
summarize.py·to_notion.py 도 건너뛴다(바뀐 파일이 없으니 커밋도 생기지 않는다).
시험: python slot_check.py schedule
"""
import datetime as dt
import json
import os
import subprocess
import sys

KST = dt.timezone(dt.timedelta(hours=9))
SLOTS = (9, 15)   # 한국시간 수집 시각(시)
ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "docs", "data.json")


def latest_slot(now):
    """now 이전(같은 시각 포함)의 가장 최근 수집 시간대."""
    today = [now.replace(hour=h, minute=0, second=0, microsecond=0) for h in SLOTS]
    past = [s for s in today if s <= now]
    return past[-1] if past else today[-1] - dt.timedelta(days=1)


def last_collected():
    try:
        with open(DATA, encoding="utf-8") as f:
            s = json.load(f)["generated_at"]
        return dt.datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    except Exception:
        return None


def decide(event, now, last):
    """(수집할지, 까닭). event 는 GITHUB_EVENT_NAME."""
    if event != "schedule":
        return True, "정시(PC) 또는 수동 실행이라 수집합니다"
    slot = latest_slot(now)
    if last and last >= slot:
        return False, f"{slot:%m-%d %H:%M} 시간대는 이미 {last:%m-%d %H:%M}에 수집해서 건너뜁니다"
    seen = f"{last:%m-%d %H:%M}" if last else "없음"
    return True, f"{slot:%m-%d %H:%M} 시간대 수집이 아직 없어 예비로 수집합니다(마지막 수집 {seen})"


def sync_latest():
    """GitHub 에서 돌 때만: 받은 커밋이 오래됐으면 main 끝으로 맞춘다(앞 실행이 올린 data.json 반영)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    try:
        for cmd in (["git", "fetch", "--depth=1", "origin", "main"],
                    ["git", "reset", "--hard", "FETCH_HEAD"]):
            subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True, timeout=180)
    except Exception as e:
        print(f"[slot] main 최신화 실패(받은 그대로 진행): {e}", flush=True)


def skip_if_done():
    """이번 실행을 건너뛰어야 하면 True."""
    sync_latest()
    run, why = decide(os.environ.get("GITHUB_EVENT_NAME", ""), dt.datetime.now(KST), last_collected())
    print(f"[slot] {why}", flush=True)
    if not run and os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as f:
            f.write("EDUNEWS_SKIP=1\n")
    return not run


if __name__ == "__main__":
    ev = sys.argv[1] if len(sys.argv) > 1 else ""
    print(decide(ev, dt.datetime.now(KST), last_collected())[1])
