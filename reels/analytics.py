"""유튜브 분석 데이터 수집 (YouTube Analytics API, 2026-12-02 사용자 결정).
영상별 시청 지속률·평균 시청 시간·참여 조회·공유·구독 증가와 채널 유입 경로(쇼츠 피드 비중 등)를 매일 기록
→ state/channel_analytics.json (노출 감소 원인 분석용).
- 토큰: 분석 전용 Secrets YT_ANALYTICS_REFRESH_TOKEN (범위 yt-analytics.readonly). 업로드용 YT_REFRESH_TOKEN은 건드리지 않음.
  분석 전용 토큰이 없으면 업로드용 토큰으로 시도(그 토큰에 분석 범위가 있을 때만 성공).
- 유튜브 분석 숫자는 보통 1~3일 늦게 확정됨."""
import datetime as dt

import requests

from . import config
from .utils import load_state, save_state

API = "https://youtubeanalytics.googleapis.com/v2/reports"
# 앞에서부터 시도. 계정·채널에 따라 지원 안 되는 지표가 있으면 빼고 다시 요청
VIDEO_METRICS = ["views", "engagedViews", "estimatedMinutesWatched", "averageViewDuration", "averageViewPercentage",
                 "likes", "comments", "shares", "subscribersGained"]
BASIC = ["views", "estimatedMinutesWatched", "averageViewDuration", "averageViewPercentage", "likes", "subscribersGained"]


def _diag():
    """진단용 (비밀값은 출력하지 않음): 어떤 클라이언트·토큰을 쓰는지."""
    own = bool(config.env("YT_ANALYTICS_CLIENT_ID"))
    cid = (config.env("YT_ANALYTICS_CLIENT_ID") or config.env("YT_CLIENT_ID") or "").strip()
    sec = bool(config.env("YT_ANALYTICS_CLIENT_SECRET"))
    rt = (config.env("YT_ANALYTICS_REFRESH_TOKEN") or "").strip()
    print(f"  [분석 진단] Client ID: {'분석 전용(YT_ANALYTICS_CLIENT_ID)' if own else '업로드용(YT_CLIENT_ID)'} "
          f"{cid.split('-')[0] if cid else '(없음)'}-… / Secret: {'분석 전용' if sec else '업로드용'} / "
          f"분석 토큰: {'있음(' + str(len(rt)) + '자)' if rt else '없음 → 업로드 토큰으로 시도'}")


def _token():
    _diag()
    rt = (config.env("YT_ANALYTICS_REFRESH_TOKEN") or config.env("YT_REFRESH_TOKEN") or "").strip()
    r = requests.post("https://oauth2.googleapis.com/token", timeout=30, data={
        # 분석 토큰을 받은 OAuth 클라이언트가 업로드용과 다르면 YT_ANALYTICS_CLIENT_ID/SECRET로 따로 (없으면 업로드용)
        "client_id": (config.env("YT_ANALYTICS_CLIENT_ID") or config.env("YT_CLIENT_ID") or "").strip(),
        "client_secret": (config.env("YT_ANALYTICS_CLIENT_SECRET") or config.env("YT_CLIENT_SECRET") or "").strip(),
        "refresh_token": rt, "grant_type": "refresh_token"})
    if r.status_code != 200:
        hint = (" → 토큰을 받은 OAuth 클라이언트와 Client ID/Secret이 다름. YT_ANALYTICS_CLIENT_ID·YT_ANALYTICS_CLIENT_SECRET에 "
                "OAuth Playground에서 쓴 값을 넣어 주세요" if "unauthorized_client" in r.text or "invalid_client" in r.text else "")
        raise RuntimeError(f"분석 토큰 갱신 실패: {r.text[:200]}{hint}")
    return r.json()["access_token"]


def _report(tok, **params):
    r = requests.get(API, params={"ids": "channel==MINE", **params}, headers={"Authorization": f"Bearer {tok}"}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:400]}")
    d = r.json()
    cols = [c["name"] for c in d.get("columnHeaders", [])]
    return [dict(zip(cols, row)) for row in d.get("rows", []) or []]


def _videos(tok, start, end):
    """영상별 지표. 지원 안 되는 지표가 섞여 있으면 기본 지표로 다시."""
    for metrics in (VIDEO_METRICS, BASIC):
        try:
            return _report(tok, startDate=start, endDate=end, metrics=",".join(metrics), dimensions="video",
                           sort="-views", maxResults=200), metrics
        except RuntimeError as e:
            if "400" not in str(e) or metrics is BASIC:
                raise
            print(f"  [분석] 일부 지표 미지원 → 기본 지표로: {str(e)[:160]}")
    return [], []


OUR_CHANNEL = "UCJIaiq4twUVe61Tof8NT3aQ"   # 경제원픽 (@econonepick)


def _check_channel(tok):
    """토큰이 어느 채널 것인지 확인 (토큰에 youtube.readonly 범위도 있을 때만 가능). 다른 채널이면 중단."""
    r = requests.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"},
                     headers={"Authorization": f"Bearer {tok}"}, timeout=30)
    if r.status_code != 200:
        print("  [분석 진단] 채널 확인 건너뜀 (토큰에 youtube.readonly 범위 없음)")
        return
    items = r.json().get("items", [])
    if not items:
        raise RuntimeError("이 토큰에 연결된 유튜브 채널이 없음 → Playground에서 채널(브랜드 계정)을 다시 고르세요")
    ch = items[0]
    print(f"  [분석 진단] 토큰의 채널: {ch['snippet']['title']} ({ch['id']})")
    if ch["id"] != OUR_CHANNEL:
        raise RuntimeError(f"다른 채널의 토큰이에요({ch['snippet']['title']}). Playground에서 경제원픽 채널을 골라 다시 받아 주세요")


def collect(days=28):
    tok = _token()
    _check_channel(tok)
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    s, e = start.isoformat(), end.isoformat()
    videos, used = _videos(tok, s, e)
    out = {"collected_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "range": [s, e],
           "metrics": used, "videos": videos}
    try:   # 채널 전체 유입 경로 (쇼츠 피드·검색·채널 페이지 등)
        out["traffic"] = _report(tok, startDate=s, endDate=e, metrics="views,estimatedMinutesWatched",
                                 dimensions="insightTrafficSourceType", sort="-views")
    except RuntimeError as err:
        print(f"  [분석] 유입 경로 건너뜀: {str(err)[:160]}")
    try:   # 날짜별 채널 합계 (노출 감소 시점 확인용)
        out["daily"] = _report(tok, startDate=s, endDate=e, metrics="views,subscribersGained,subscribersLost",
                               dimensions="day", sort="day")
    except RuntimeError as err:
        print(f"  [분석] 날짜별 합계 건너뜀: {str(err)[:160]}")
    return out


def main():
    snap = collect()
    save_state("channel_analytics", snap)
    titles = {v["id"]: v["title"] for v in load_state("channel_stats", {}).get("videos", [])}
    print(f"분석 {snap['range'][0]}~{snap['range'][1]}, 영상 {len(snap['videos'])}개, 지표: {', '.join(snap['metrics'])}")
    for v in snap["videos"][:15]:
        print(f"  {v.get('views', 0):>6}회 지속률 {v.get('averageViewPercentage', 0):>5.1f}% "
              f"평균 {v.get('averageViewDuration', 0):>3}초 구독+{v.get('subscribersGained', 0)}  {titles.get(v['video'], v['video'])[:40]}")
    for t in snap.get("traffic", [])[:6]:
        print(f"  유입 {t['insightTrafficSourceType']}: {t['views']}회")


if __name__ == "__main__":
    main()
