"""오늘의 릴스 만들기: 뉴스 수집 → 선정 → 대본 → 음성 → 영상 → 텔레그램 미리보기.

사용법:
  python -m reels.generate                      # 오늘의 경제
  python -m reels.generate --series history     # 그때 그 결정
  python -m reels.generate --offline            # 인터넷/키 없이 샘플로 렌더링만 테스트
"""
import argparse
import json
import datetime as dt
import shutil
import signal
import sys
import time
import traceback

from . import talk
from . import approval, config, factcheck, history, instagram, market, news, pending, tgchannels, produce, qc, render, script, storage, telegram, tts, youtube
from .utils import git_push_state, load_state, save_state

KST = dt.timezone(dt.timedelta(hours=9))

def _seg(text, kw="stock market", **k):
    return {"text": text, "keywords": kw, "show_chart": k.get("show_chart", False), "number": k.get("number")}


SAMPLE = {
    "tag": "금리",
    "hook_title": "미국 금리 [0.25%p 인하], 내 대출은?",
    "segments": [
        _seg("미국이 또 금리를 내렸어요. 이번엔 0.25%p예요.", "federal reserve",
             number={"value": "0.25%p", "label": "미국 기준금리 인하", "dir": "down"}),
        _seg("연준은 물가보다 일자리 둔화를 더 걱정하고 있다는 뜻이죠.", "office workers city"),
        _seg("발표 직후 S&P 500 지수는 1.2% 올랐어요.", "stock market screen", show_chart=True),
        _seg("금리가 내려가면 달러 가치가 약해지는 경우가 많아요.", "us dollar money"),
        _seg("그러면 원/달러 환율이 내려가 수입 물가 부담이 줄 수 있죠.", "shipping containers port"),
        _seg("이번 인하, 내 대출에 도움이 될까요? 여러분은 어떻게 생각하세요?", "family home"),
    ],
    "chart": {"ticker": "^GSPC", "label": "S&P 500 · 최근 1개월"},
    "key_facts": ["(샘플 데이터 - 실제 뉴스 아님)"],
    "caption": "테스트용 샘플 대본입니다.",
    "hashtags": ["#경제뉴스", "#테스트"],
}

SAMPLE_LONG = {
    "hook_title": "파산 직전 애플, [90일]의 기적", "thumb_title": "[90일] 남은 애플",
    "thumb_line1": "파산 90일 전", "thumb_line2": "돌아온 창업자",
    "youtube_title": "(샘플) 파산 90일 전 애플은 무엇을 버렸나", "description": "테스트용 샘플입니다.",
    "tags": ["애플", "스티브잡스"],
    "intro": [_seg("1997년 여름, 애플에는 90일을 버틸 돈밖에 없었습니다.", "empty office night"),
              _seg("이 회사는 어떻게 세계에서 가장 비싼 기업이 됐을까요?", "city skyline")],
    "chapters": [
        {"title": "무너지는 애플", "year": 1996, "summary": "제품만 늘고 손실은 커졌다", "segments": [
            _seg("1990년대 중반, 애플은 매년 큰 손실을 냈어요.", "old computer"),
            _seg("제품은 수십 종류로 늘었지만 팔리는 건 없었죠.", "warehouse boxes",
                 number={"value": "10억 달러", "label": "누적 손실(샘플)", "dir": "down"})]},
        {"title": "돌아온 창업자", "year": 1997, "summary": "제품 라인을 4개로 줄이다", "segments": [
            _seg("그리고 쫓겨났던 창업자가 회사로 돌아옵니다.", "man walking city"),
            _seg("첫 결정은 제품을 4개로 줄이는 것이었어요.", "minimal desk",
                 number={"value": "4개", "label": "남긴 제품 라인", "dir": "none"})]},
        {"title": "그 후", "year": 2001, "summary": "빼기가 만든 반전", "segments": [
            _seg("그 결정 이후 주가는 어떻게 됐을까요?", "stock market screen", show_chart=True),
            _seg("위기에서 필요한 건 더하기가 아니라 빼기였던 거죠.", "sunrise city")]},
    ],
    "chart": {"ticker": "AAPL", "label": "애플 주가 · 1994년~현재"},
    "key_facts": ["(샘플 데이터 - 검수 전)"],
    "company": {"name_ko": "애플", "country_ko": "미국", "industry_ko": "IT·전자"},
}


def build_caption(sc, sources, series="news"):
    tags = " ".join(sc["hashtags"])
    if series == "history":
        return (f"{sc['caption']}\n\n📚 참고: {', '.join(sources[:3])}\n🎞 영상: Pixabay\n"
                f"🤖 이 콘텐츠는 AI로 제작되었습니다.\n\n{tags}")
    return (f"{sc['caption']}\n\n📰 출처: {', '.join(sources[:3])}\n🎞 영상: Pixabay\n"
            f"🤖 이 콘텐츠는 AI로 제작되었으며 투자 권유가 아닙니다.\n\n{tags}")


def _custom_news():
    """jobs/news_custom.json 의 date(한국시간 YYYYMMDD)가 오늘이면 자동 선정 대신 그 주제·확정 사실로 원픽을 만듦.
    (예: 장중 기사로 만든 원고를 폐기하고 종가 확정 기사로 다시 만들 때)"""
    import json
    f = config.ROOT / "jobs" / "news_custom.json"
    if not f.exists():
        return None
    try:
        c = json.loads(f.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"  [지정 주제] 읽기 실패: {e}")
        return None
    if str(c.get("date")) != _today():
        return None
    return c


def _wanted_topic(focus):
    """jobs/news_pick.json {"date": "YYYYMMDD", "focus": "global", "keyword": "OpenAI|오픈AI"} → 오늘이면 그 단어가 든 후보로."""
    import json
    f = config.ROOT / "jobs" / "news_pick.json"
    try:
        c = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None
    if str(c.get("date")) != _today() or c.get("focus", "global") != focus:
        return None
    return c.get("keyword") or None


def _news_script(focus="global"):
    """focus: global = 12:00 오늘의 원픽, us = 07:00 미국 증시 마감, kr = 17:00 국내 마감 브리핑·뉴스 정리,
    re = 토요일 12:00 주간 부동산. 모든 시리즈는 '이미 다룬 주제' 기록을 함께 써서 같은 이슈가 겹치지 않음."""
    from . import realestate
    mk = market.material(focus) if focus in ("us", "kr") else realestate.material() if focus == "re" else None
    history_log = load_state("history", [])
    custom = _custom_news() if focus == "global" else None
    if custom:
        print(f"1~2) 지정 주제(jobs/news_custom.json): {custom['topic']}")
        main = {"title": custom["title"], "source": custom["source"], "link": custom["link"],
                "summary": custom.get("summary", ""), "related": []}
        pick = {"topic": custom["topic"]}
        mats = script.gather_materials([], main)
        mats.insert(0, {"title": custom["title"], "source": custom["source"], "link": custom["link"],
                        "summary": custom.get("summary", ""), "body": custom["facts"]})
        drop = set(custom.get("drop_history", []))   # 폐기한 영상은 '이미 다룬 영상'에서 뺌
        history_log = [h for h in history_log if h.get("date") not in drop]
    else:
        print("1) 뉴스 수집" + {"kr": " (국내 증시)", "re": " (부동산, 지난 7일)"}.get(focus, ""))
        items = news.fetch_all({"kr": news.KR_FEEDS, "re": news.RE_FEEDS}.get(focus, news.FEEDS))
        if focus == "re":
            items = news.drop_promo(items)
        tg_items, tg_signals, tg_ideas, filings = [], [], [], []
        if focus in ("global", "us", "kr"):   # 투자자 텔레그램 채널 9곳 (2026-11-24)
            try:
                tg_items, tg_signals, tg_ideas, filings = tgchannels.collect(focus)
            except Exception as e:
                print(f"  [텔레그램 채널] 건너뜀: {e}")
        opinions = [it for it in tg_items if it.get("opinion")]   # 증권사 의견은 후보가 아니라 보조 자료로만
        cands, pool = news.rank(items + [it for it in tg_items if not it.get("opinion")], history_log,
                                max_age_hours=24 * 7 if focus == "re" else 30)
        cands = tgchannels.boost(cands, tg_signals)
        if not cands:
            raise RuntimeError("후보 뉴스를 찾지 못했습니다 (RSS 수집 실패).")
        print("2) 오늘의 뉴스 선정")
        buzz = (tg_ideas + [c["title"] for c in cands if c.get("tg_signal")])[:15] or None
        idx, pick = script.pick_story(cands, history_log, focus=focus, market=mk["body"] if mk else "", buzz=buzz)
        opts = pick.get("options") or []
        want = _wanted_topic(focus)
        hit = None
        if want:   # 다시 만들 때 사용자가 고른 주제 (jobs/news_pick.json: 오늘 날짜 + 단어)
            import re as _re
            pat = _re.compile(want, _re.I)
            # 제목에 그 단어가 있는 후보만 (요약에만 언급된 다른 기사는 제외 — 11/30 '아마존 AI 칩'이 잡힘)
            hit = next((o for o in opts if pat.search(o.get("title_ko", "") + " " + cands[o["pick"]]["title"])), None)
            if hit is None:
                j = next((j for j, c in enumerate(cands[:60]) if pat.search(c["title"])), None)
                if j is not None:
                    hit = {"pick": j, "topic": cands[j]["title"], "reason": "사용자 지정 주제"}
            print(f"  [지정 주제] '{want}' → " + (cands[hit["pick"]]["title"] if hit else "후보에 없음 → 평소대로"))
        if hit:
            idx, pick = hit["pick"], hit
        elif config.TOPIC_PICK and len(opts) >= 2:   # 후보 2~3개를 텔레그램으로 → 고른 주제로 (2026-11-28)
            series = {"global": "news"}.get(focus, focus)
            c = approval.ask_topic(pending.LABEL.get(series, series), [
                {"title": o["title_ko"], "detail": " · ".join(x for x in (o.get("reason", ""), cands[o["pick"]]["source"]) if x)}
                for o in opts], config.TOPIC_WAIT.get(focus, 30))
            idx, pick = opts[c]["pick"], opts[c]
        main = cands[idx]
        print(f"   → {main['title']} ({main['source']}) / {pick.get('reason')}")
        mats = script.gather_materials(pool, main)
        if focus in ("kr", "re"):   # 뉴스 정리용: 주 이슈와 다른 화제 뉴스 2개 (제목·요약만, 그 안의 사실만 쓰게 함)
            others = [c for j, c in enumerate(cands) if j != idx and j not in main.get("related", [])][:2]
            for c in others:
                mats.append({"title": "[그밖의 뉴스] " + c["title"], "source": c["source"], "link": c["link"],
                             "summary": c.get("summary", ""), "body": c.get("summary", "")})
        if focus == "kr":
            mats += filings[:2]
        if focus in ("us", "global"):   # 같은 주제의 증권사 의견 1개 (출처 밝혀 인용)
            mt = news.tokens(main["title"] + " " + main.get("summary", "")[:200])
            ops = sorted(opinions,
                         key=lambda it: -news.jaccard(mt, news.tokens(it["title"] + " " + it["summary"])))
            if ops and news.jaccard(mt, news.tokens(ops[0]["title"] + " " + ops[0]["summary"])) >= 0.1:
                mats.append(ops[0])
    if mk:
        mats.insert(0, {**mk, "title": ("[부동산 공공데이터] " if focus == "re" else "[시세 데이터] ") + mk["title"]})
    print("3) 대본 작성")
    sc = script.write_script(mats, pick.get("topic") or main["title"], config.BRAND_NAME, recent=history_log, focus=focus)
    print("4) 팩트체크 (숫자 대조 + AI 검증)")
    try:
        n0 = len(sc["segments"])
        sc, sc["factcheck"] = factcheck.run(sc, mats, skip_last=1)   # 마지막 질문은 사실 확인 대상이 아님
        if len(sc["segments"]) < max(6, n0 * 0.65):
            # 11/30: 가벼운 모델 대본이 팩트체크에서 절반 넘게 빠져 앞부분 없는 영상이 나감 → 내보내지 않고 실패로
            raise RuntimeError(f"팩트체크로 문장이 너무 많이 빠졌어요 ({n0}→{len(sc['segments'])}문장). "
                               "대본 AI 한도가 부족한 때일 수 있어요. 잠시 뒤 다시 만들어 주세요.")
    except Exception as e:
        print(f"  [팩트체크] 건너뜀: {e}")
        sc["factcheck"] = None
    print("5) 원고 검수 (흐름·마지막 질문 연결)")
    outro = config.OUTROS.get(focus, config.OUTROS["news"])
    wd = dt.datetime.now(KST).weekday()
    if (focus == "kr" and wd == 4) or (focus == "us" and wd == 5):   # 다음 편이 다음 주 (11/27 금요일 '내일 또 만나요')
        outro = outro.replace("내일 또", "다음 주에 또")
    sc = script.polish_flow(sc, outro)
    sc = script.add_outro(sc, outro)
    print("6) 자막 맞춤법 검수")
    sc = script.proofread(sc)
    sc["headlines"] = script.headline_list([m for m in mats if not str(m.get("title", "")).startswith("[")])
    sources = list(dict.fromkeys(m["source"] for m in mats))
    meta = {"title_en": main["title"], "link": main["link"], "topic": pick.get("topic", ""),
            "links": [m["link"] for m in mats],
            "kr": bool(pick.get("kr")) or focus == "kr" or script.is_kr(sc.get("hook_title"))}
    return sc, sources, meta


def _term_script():
    """1분 경제 용어: 오늘 영상에 나온 용어 후보 3개 → 주제 고르기 → 위키백과 근거로 30~40초 대본."""
    from . import term
    import json as _json
    pf = config.ROOT / "jobs" / "term_pick.json"   # 지정 용어 (오늘 날짜면 후보 고르기 없이 그 용어로)
    want = None
    try:
        jp = _json.loads(pf.read_text(encoding="utf-8"))
        want = jp.get("term") if str(jp.get("date")) == _today() else None
    except Exception:
        pass
    w = term.wiki_summary(want) if want else None
    if want:
        print(f"  [지정 용어] {want} → " + ("위키백과 근거 있음" if w else "근거 없음 → 평소대로"))
    print("1) 오늘 영상에서 용어 후보 찾기 (위키백과 근거 확인)")
    cands = ([{"term": want, "why": jp.get("why", ""), "context": jp.get("context", ""), "wiki": w}] if w
             else term.candidates(3))
    if not cands:
        raise RuntimeError("오늘 영상에서 근거 있는 경제 용어 후보를 찾지 못했습니다.")
    c = 0
    if config.TOPIC_PICK and len(cands) >= 2:
        c = approval.ask_topic(term.SERIES_NAME, [{"title": x["term"], "detail": x["why"]} for x in cands],
                               config.TOPIC_WAIT.get("term", 40))
    pick = cands[c]
    title, extract, url = pick["wiki"]
    print(f"2) 대본 작성: {pick['term']} (위키백과 '{title}')")
    sc = term.write(pick, config.BRAND_NAME)
    mats = [{"title": f"위키백과: {title}", "source": "위키백과", "link": url, "summary": "", "body": extract}]
    print("3) 팩트체크")
    try:
        sc, sc["factcheck"] = factcheck.run(sc, mats, skip_last=1)
    except Exception as e:
        print(f"  [팩트체크] 건너뜀: {e}")
        sc["factcheck"] = None
    outro = config.OUTROS.get("term", "")
    sc = script.add_outro(sc, outro)
    print("4) 자막 맞춤법 검수")
    sc = script.proofread(sc)
    meta = {"title_en": pick["term"], "link": url, "topic": pick["term"], "links": [url], "term": pick["term"]}
    return sc, ["위키백과"], meta


def _custom_episode():
    """jobs/history_custom.json 의 date(한국시간 YYYYMMDD)가 오늘이면 자동 선정 대신 그 에피소드·자료를 씀.
    이미 같은 날 그 에피소드를 만들었으면(episodes 기록) 다시 쓰지 않음."""
    import json
    f = config.ROOT / "jobs" / "history_custom.json"
    if not f.exists():
        return None
    try:
        c = json.loads(f.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"  [지정 에피소드] 읽기 실패: {e}")
        return None
    if str(c.get("date")) != _today():
        return None
    ep = c["ep"]
    replaces = set(c.get("replaces", []))   # 지우고 다시 만드는 회차 id (그 회차는 '이미 만듦'으로 치지 않음)
    if any(e.get("date", "").startswith(f"h{c['date']}") and e.get("company") == ep.get("company")
           and e.get("date") not in replaces for e in load_state("episodes", [])):
        print("  [지정 에피소드] 오늘 이미 만들었어요 → 자동 선정으로")
        return None
    if c.get("material"):
        return ep, c["material"], c.get("links", [])
    material, links = history.gather(ep, limit=12000)   # 자료를 안 적었으면 위키백과에서 모음
    if not material:
        print("  [지정 에피소드] 위키백과 근거가 부족해요 → 자동 선정으로")
        return None
    return ep, material, links


def _history_scripts():
    """반환: (장편 대본, 60초 대본, 에피소드, 근거 링크)"""
    used = load_state("episodes", [])
    custom = _custom_episode()
    if custom:
        ep, material, links = custom
        print(f"1) 지정 에피소드(jobs/history_custom.json): {ep.get('company_ko')} {ep.get('year')}년 — {ep.get('episode_ko')}")
        print("2) 장편 대본(약 5분)")
        lsc = history.write_long(ep, material, config.BRAND_NAME)
        if lsc.get("chart") is None and ep.get("ticker"):
            lsc["chart"] = {"ticker": ep["ticker"], "label": f"{ep.get('company_ko', '')} 주가 · {ep['year']}년~현재"}
        ssc = None
        if _need_short():
            print("3) 60초 요약 대본")
            ssc = history.condense_short(lsc, ep, has_long=config.HISTORY_LONG,
                                         what_if=market.what_if(ep.get("ticker"), ep.get("year")))
        print("4) 자막 맞춤법 검수")
        if config.HISTORY_LONG:
            lsc = script.proofread(lsc)
        if ssc:
            ssc = script.proofread(ssc)
        return lsc, ssc, ep, links
    tried = []
    print("1) 에피소드 선정(지금 화제인 기업 우선) + 위키백과 근거 수집")
    heads = history.hot_headlines()
    print(f"  [화제] 최근 뉴스 제목 {len(heads)}개 참고")
    ready = []   # 위키백과 근거가 확보된 후보 (주제 고르기 켜져 있으면 3개까지 모아서 고르게 함)
    want = 3 if config.TOPIC_PICK else 1
    for _ in range(want + 2):
        ep = history.pick_episode(used + tried, heads)
        tried.append(ep)
        print(f"   → {ep.get('company_ko')} {ep.get('year')}년: {ep.get('episode_ko')}"
              + (f"  (요즘 화제: {ep['hot_reason']})" if ep.get("hot_reason") else ""))
        material, links = history.gather(ep, limit=12000)
        if material:
            ready.append((ep, material, links))
            if len(ready) >= want:
                break
    if not ready:
        raise RuntimeError("위키백과에서 충분한 근거 자료를 찾지 못했습니다.")
    c = 0
    if len(ready) >= 2:
        c = approval.ask_topic(history.SERIES_NAME, [
            {"title": f"{e.get('company_ko', '')} {e.get('year', '')}년 — {e.get('episode_ko', '')}"[:70],
             "detail": (f"요즘 화제: {e['hot_reason']}" if e.get("hot_reason") else "")} for e, _, _ in ready],
            config.TOPIC_WAIT["history"])
    ep, material, links = ready[c]
    print("2) 장편 대본(약 5분)" + ("" if config.HISTORY_LONG else " — 쇼츠 압축용 원고로만 사용"))
    lsc = history.write_long(ep, material, config.BRAND_NAME)
    if lsc.get("chart") is None and ep.get("ticker"):
        lsc["chart"] = {"ticker": ep["ticker"], "label": f"{ep.get('company_ko', '')} 주가 · {ep['year']}년~현재"}
    ssc = None
    if _need_short():
        print("3) 60초 요약 대본")
        ssc = history.condense_short(lsc, ep, has_long=config.HISTORY_LONG,
                                         what_if=market.what_if(ep.get("ticker"), ep.get("year")))
    print("4) 자막 맞춤법 검수")
    if config.HISTORY_LONG:
        lsc = script.proofread(lsc)
    if ssc:
        ssc = script.proofread(ssc)
    return lsc, ssc, ep, links


def _need_short():
    """장편을 안 만들면 쇼츠는 꼭 만듦 (둘 다 꺼져 있어도 쇼츠는 만듦)."""
    return config.HISTORY_SHORT or not config.HISTORY_LONG


def _motion(series):
    """모션 그래픽 카드 사용 여부 (Variables MOTION_SERIES, 기본 kr = 국내 증시 마감 브리핑)."""
    try:
        from . import motion
        return motion.enabled(series)
    except Exception:
        return False


RERENDER = None   # --rerender: {"series", "script", "sources", "meta"} — 같은 대본으로 영상만 다시


def make_reel(series="news", offline=False):
    """반환: 결과 dict. history면 res["long"]에 장편 정보가 들어감."""
    now = dt.datetime.now(KST)
    rid = {"history": "h", "kr": "k", "us": "u", "talk": "t", "re": "r", "term": "w"}.get(series, "n") + now.strftime("%Y%m%d-%H%M%S")
    tts.set_series(series)   # 목소리: 원픽 서현, 그때 그 결정 필재
    work = config.WORK_DIR / rid
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out = config.OUTPUT_DIR / f"reel_{rid}.mp4"

    if series in ("news", "kr", "us", "re") and RERENDER:
        job = RERENDER
        sc, sources, meta = job["script"], job.get("sources", []), job.get("meta", {})
        print(f"같은 대본으로 영상만 다시 제작: {sc.get('hook_title')} (문장 {len(sc['segments'])}개)")
        dur, info = produce.short(sc, work / "short", out, sources, offline=offline, series=series,
                                  motion_on=_motion(series))
        info["range"] = (70, 110)
        return {"id": rid, "series": series, "created_at": now.isoformat(), "video": str(out), "script": sc,
                "sources": sources, "caption": build_caption(sc, sources, series), "duration": round(dur, 1),
                "qc": qc.check(out, info, sc, offline=offline), **{k: v for k, v in meta.items() if v is not None}}
    if series in ("news", "kr", "us", "re"):
        if offline:
            sc, sources, meta = SAMPLE, ["Sample News"], {"title_en": "sample", "link": "", "topic": "sample"}
        else:
            sc, sources, meta = _news_script(focus=series if series in ("kr", "us", "re") else "global")
        print("영상 제작 (세로 릴스)")
        dur, info = produce.short(sc, work / "short", out, sources, offline=offline, motion_on=_motion(series), series=series)
        info["range"] = (70, 110)   # 오늘의 원픽 = 약 1분 30초 (2026-11-17 사용자 결정)
        return {"id": rid, "series": series, "created_at": now.isoformat(), "video": str(out), "script": sc,
                "sources": sources, "caption": build_caption(sc, sources, series), "duration": round(dur, 1),
                "qc": qc.check(out, info, sc, offline=offline), **meta}

    if series == "term":   # ---- 1분 경제 용어: 세로 30~40초 ----
        sc, sources, meta = (SAMPLE, ["위키백과"], {"title_en": "sample", "topic": "sample", "term": "샘플"}) if offline \
            else _term_script()
        print("영상 제작 (세로 쇼츠, 30~40초)")
        dur, info = produce.short(sc, work / "short", out, sources, offline=offline, series=series)
        info["range"] = (25, 60)
        return {"id": rid, "series": series, "created_at": now.isoformat(), "video": str(out), "script": sc,
                "sources": sources, "caption": build_caption(sc, sources, "history"), "duration": round(dur, 1),
                "qc": qc.check(out, info, sc, offline=offline), **meta}

    if series == "talk":   # ---- 대담 특집: 진행 서현 + 패널 필재, 가로 약 5분 (유튜브 장편만) ----
        lsc, ep, links, sources = talk.build()
        print("영상 제작: 대담 장편 (가로 약 5분)")
        long_out = config.OUTPUT_DIR / f"long_{rid}.mp4"
        ldur, chapters, thumb, linfo = produce.long(lsc, work / "long", long_out, sources, offline=offline,
                                                    chart_opts={})   # 일간 최근 1개월 (전일 대비 숫자와 맞게, 11/29)
        return {"id": rid, "series": series, "created_at": now.isoformat(), "sources": sources,
                "title_en": ep["company"], "topic": ep["episode_ko"], "links": links, "episode": ep,
                "video": None, "script": lsc, "long_only": True, "talk": True,
                "slot": config.env("YT_TALK_TIME", "20:00") if config.env("TALK_TOPIC", "file") == "weekly" else None,
                "long": {"video": str(long_out), "thumb": str(thumb), "duration": round(ldur, 1),
                         "chapters": chapters, "script": lsc, "qc": qc.check(long_out, linfo, lsc, offline=offline)}}

    # ---- 그때 그 결정: 장편(가로 5분) + 60초 릴스 ----
    if offline:
        lsc = dict(SAMPLE_LONG)
        ssc = script.normalize({"hook_title": lsc["hook_title"], "segments": lsc["intro"] + lsc["chapters"][1]["segments"]
                                + lsc["chapters"][2]["segments"], "caption": "테스트용 샘플입니다.",
                                "hashtags": ["#그때그결정"], "chart": lsc["chart"]})
        ep = {"company": "Apple", "company_ko": "애플", "year": 1997, "episode_ko": "샘플"}
        links = []
    else:
        lsc, ssc, ep, links = _history_scripts()
    lsc.update({"ep": "", "year": ep["year"],   # 회차 번호(EP.n)는 쓰지 않음
                "wiki_titles": [ep.get("company", "")] + list(ep.get("wiki_titles") or [])})
    if ssc:
        ssc.update({"tag": history.SERIES_NAME, "pill": f"{ep['year']}년", "brand": ep.get('company_ko', '')})
    copt = {"start_year": ep["year"] - 3, "mark_year": ep["year"]}
    sources = ["Wikipedia"]

    long_res = None
    if config.HISTORY_LONG:
        print("영상 제작 ① 장편 (가로 약 5분)")
        long_out = config.OUTPUT_DIR / f"long_{rid}.mp4"
        ldur, chapters, thumb, linfo = produce.long(lsc, work / "long", long_out, sources, offline=offline, chart_opts=copt)
        long_res = {"video": str(long_out), "thumb": str(thumb), "duration": round(ldur, 1), "chapters": chapters,
                    "script": lsc, "qc": qc.check(long_out, linfo, lsc, offline=offline)}
    else:
        print("영상 제작 ① 장편: 건너뜀 (HISTORY_LONG=false, 쇼츠 집중)")
    base = {"id": rid, "series": series, "created_at": now.isoformat(), "sources": sources,
            "title_en": ep.get("company", ""), "topic": ep.get("episode_ko", ""), "links": links, "episode": ep,
            "long": long_res}
    if not ssc:   # 장편만 (유튜브 전용)
        return {**base, "video": None, "script": lsc, "long_only": True}
    print("영상 제작 ② 60초 릴스 (세로)")
    sdur, sinfo = produce.short(ssc, work / "short", out, sources, offline=offline, chart_opts=copt, series=series)
    sinfo["range"] = (80, 140)   # 그때 그 결정 쇼츠 = 약 1분 40초~2분 (11/29 사용자 결정: 풍성한 설명)
    return {**base, "video": str(out), "script": ssc, "caption": build_caption(ssc, sources, series),
            "duration": round(sdur, 1), "qc": qc.check(out, sinfo, ssc, offline=offline)}


def _mmss(t):
    t = int(round(t))
    return f"{t // 60:02d}:{t % 60:02d}"


def deliver_long(res, offline=False):
    """장편: GitHub Release에 원본·썸네일 보관 → 텔레그램에 썸네일, 미리보기, 유튜브 업로드용 문구."""
    lg, ep = res["long"], res.get("episode", {})
    lsc = lg["script"]
    is_talk = bool(res.get("talk"))
    label = talk.SERIES_NAME if is_talk else "그때 그 결정"
    url = None
    if not offline and storage.enabled():
        tag = f"long-{res['id']}"
        storage.upload(lg["video"], tag, lsc.get("youtube_title") or lsc["hook_title"])
        storage.add_asset(tag, lg["thumb"], "thumbnail.jpg")
        url = storage.public_url(tag, f"{tag}.mp4")
        storage.prune("long-", keep=6)
    if not telegram.enabled():
        return
    chap = "\n".join(f"{_mmss(t)} {name}" for t, name in lg["chapters"])
    desc = (f"{lsc.get('description', '')}\n\n⏱ 챕터\n{chap}\n\n📚 참고: "
            + (", ".join(res.get("sources", [])[:6]) if is_talk else "Wikipedia") + "\n"
            + "\n".join(res.get("links", [])[:3]) + "\n🎞 영상: Pixabay"
            + (f"\n🖼 썸네일 사진: {lsc['thumb_credit']}" if lsc.get("thumb_credit") else "")
            + "\n🤖 이 콘텐츠는 AI로 제작되었습니다.")
    telegram.send_photo(lg["thumb"], f"🖼 [{label}] 유튜브 썸네일 · {ep.get('company_ko', '')}"
                        + (f" {ep['year']}년" if ep.get("year") else ""))
    pv = str(lg["video"]).replace(".mp4", "_preview.mp4")
    render.preview(lg["video"], pv)
    telegram.send_video(pv, f"🎬 [유튜브 장편 미리보기 · 저화질] {_mmss(lg['duration'])}\n{qc.summary(lg.get('qc'))}")
    yt_on = youtube.enabled() and not offline and url
    yt_title = (lsc.get('youtube_title') or lsc['hook_title'].replace('[', '').replace(']', ''))[:100]
    yrid = f"yt{res['id']}"
    msg_id = telegram.send_message(
        ("📺 유튜브 장편 — 아래 버튼을 누르면 경제원픽 채널에 바로 공개 게시돼요 (제목·설명·태그·썸네일 포함)\n\n"
         if yt_on else "📺 유튜브 업로드용 (직접 올리기)\n\n")
        + (f"■ 원본 영상 다운로드 (1080p)\n{url}\n\n" if url else "")
        + f"■ 제목\n{yt_title}\n\n"
        + f"■ 설명\n{desc}\n\n■ 태그\n{', '.join(lsc.get('tags', []))}\n\n"
        + (factcheck.summary(lsc["factcheck"]) + "\n\n" if lsc.get("factcheck") else "")
        + "■ 사실 검수용\n" + "\n".join(f"- {k}" for k in lsc.get("key_facts", [])[:8])
        + (f"\n\n{script.proofread_summary(lsc)}" if script.proofread_summary(lsc) else ""),
        buttons=([("✅ 유튜브 게시 (공개)", f"approve:{yrid}")]
                 + ([("🔁 다른 에피소드로 다시 만들기", f"redo:{yrid}")] if res.get("long_only") and not is_talk else [])
                 + [("❌ 유튜브에는 안 올림", f"reject:{yrid}")])
        if yt_on else None)
    if yt_on:
        expire_pending("youtube")
        pending.save("youtube", {"id": yrid, "series": "youtube", "created_at": res.get("created_at"),
                                 "release_tag": f"long-{res['id']}", "keep_release": True,
                                 "video_name": f"long-{res['id']}.mp4", "thumb_name": "thumbnail.jpg",
                                 "hook_title": yt_title, "yt_title": yt_title, "yt_description": desc,
                                 "yt_tags": lsc.get("tags", []), "tg_message_id": msg_id,
                                 "playlist": talk.SERIES_NAME if is_talk else None,
                                 "slot": res.get("slot") if is_talk else None})


def expire_pending(series):
    old = pending.load(series)
    if not old:
        return
    if old.get("release_tag") and storage.enabled() and not old.get("keep_release"):
        storage.delete(old["release_tag"])
    if telegram.enabled() and old.get("tg_message_id"):
        telegram.remove_buttons(old["tg_message_id"])
    pending.save(series, None)


def deliver(res, offline=False):
    """보관(GitHub Release) + 텔레그램 미리보기 + 대기 상태 저장."""
    series = res["series"]
    if res.get("talk"):   # 대담 특집: 유튜브 장편 승인만 (다른 시리즈의 대기 영상은 건드리지 않음)
        deliver_long(res, offline=offline)
        return
    expire_pending(series)
    if res.get("long_only"):
        eps = load_state("episodes", [])
        ep = res.get("episode", {})
        eps.append({"date": res["id"], "company": ep.get("company", ""), "year": ep.get("year"),
                    "episode_ko": ep.get("episode_ko", res.get("topic", ""))})
        save_state("episodes", eps[-200:])
        deliver_long(res, offline=offline)
        return
    if not offline and storage.enabled():
        res["release_tag"] = storage.upload(res["video"], f"reel-{res['id']}", res["script"]["hook_title"])
        try:   # 대본도 함께 보관 → 나중에 '같은 내용으로 영상만 다시' 가능 (jobs/rerender: --rerender)
            sj = config.WORK_DIR / f"script_{res['id']}.json"
            sj.write_text(json.dumps({"series": series, "script": res["script"], "sources": res.get("sources", []),
                                      "meta": {k: res.get(k) for k in ("title_en", "link", "topic", "links", "kr")}},
                                     ensure_ascii=False, default=str), encoding="utf-8")
            storage.add_asset(res["release_tag"], str(sj), "script.json")
        except Exception as e:
            print("  [보관] 대본 저장 실패(무시):", e)
        cov = instagram.cover_frame(res["video"], str(res["video"]).replace(".mp4", "_cover.jpg"))
        if cov:   # 유튜브 쇼츠 썸네일 = 인스타 커버 (승인 처리 쪽엔 ffmpeg가 없을 수 있어 미리 보관)
            storage.add_asset(res["release_tag"], cov, "cover.jpg")
            res["cover_name"] = "cover.jpg"
    if series == "history":
        eps = load_state("episodes", [])
        ep = res.get("episode", {})
        eps.append({"date": res["id"], "company": ep.get("company", ""), "year": ep.get("year"),
                    "country_ko": ep.get("country_ko", ""), "episode_ko": ep.get("episode_ko", res.get("topic", ""))})
        save_state("episodes", eps[-200:])
    elif series == "term":   # 다룬 용어는 따로 기록 (뉴스 중복 판단 기록에는 넣지 않음)
        terms = load_state("terms", [])
        terms.append({"date": res["id"], "term": res.get("term", res.get("topic", ""))})
        save_state("terms", terms[-300:])
    else:
        log = load_state("history", [])
        log.append({"date": res["id"], "series": series, "kr": bool(res.get("kr")), "title_ko": res["script"]["hook_title"],
                    "title_en": res.get("title_en", ""), "topic": res.get("topic", ""), "link": res.get("link", "")})
        save_state("history", log[-60:])

    if res.get("long"):
        deliver_long(res, offline=offline)
    if telegram.enabled():
        sc, rid, label = res["script"], res["id"], pending.LABEL[series]
        telegram.send_message(
            f"🎬 [{label}] 릴스(세로) 초안 ({res['duration']}초)\n{qc.summary(res.get('qc'))}\n"
            + (factcheck.summary(sc.get("factcheck")) + "\n" if sc.get("factcheck") else "")
            + (script.proofread_summary(sc) + "\n" if script.proofread_summary(sc) else "") + "\n"
            f"■ 화면 제목: [{sc.get('tag', '')}] {sc['hook_title']}\n"
            f"■ 유튜브 제목: {script.youtube_title(sc, sc['hook_title'])}\n\n■ 대본\n" +
            "\n".join(f"{i+1}. {s['text']}" for i, s in enumerate(sc["segments"])) +
            "\n\n■ 사실 검수용 (근거와 대조)\n" + "\n".join(f"- {k}" for k in sc.get("key_facts", [])) +
            "\n\n■ 근거 링크\n" + "\n".join(res.get("links", [])[:4]) +
            "\n\n■ 캡션\n" + res["caption"])
        yt_note = " + 유튜브 쇼츠" if youtube.enabled() else ""
        buttons = [(f"✅ 승인 → 인스타{yt_note} 게시", f"approve:{rid}"),
                     ("🔁 다른 " + ("에피소드로" if series == "history" else "뉴스로") + " 다시 만들기", f"redo:{rid}"),
                     ("❌ 폐기", f"reject:{rid}")]
        cap = f"[{label}] {sc['hook_title']}\n\n아래 버튼을 눌러 주세요. 2시간 안에 누르면 바로 처리돼요."
        try:
            res["tg_message_id"] = telegram.send_video(res["video"], cap, buttons=buttons)
        except Exception as e:   # 영상 전송이 끝내 안 되면 다운로드 링크 + 버튼으로 대신 보냄
            print("  [텔레그램] 릴스 영상 전송 실패 → 링크로 대체:", e)
            link = storage.public_url(res["release_tag"], f"{res['release_tag']}.mp4") if res.get("release_tag") else ""
            res["tg_message_id"] = telegram.send_message(
                f"⚠️ 영상 파일 전송이 실패해서 링크로 보내요.\n{link}\n\n" + cap, buttons=buttons)
    pending.save(series, {k: v for k, v in res.items() if k not in ("script", "episode", "long")}
                 | {"sent_at": dt.datetime.now(dt.timezone.utc).isoformat(), "hook_title": res["script"]["hook_title"], "tag": res["script"].get("tag", ""),
                    "hashtags": res["script"].get("hashtags", []), "brand": res["script"].get("brand", ""),
                    "yt_title": res["script"].get("yt_title", ""), "title_tags": res["script"].get("title_tags", []),
                    "question": res["script"].get("question") or res["script"]["segments"][-1]["text"]})


def _wait_us_close(max_min=40):   # 작업 시간 제한(180분) 안에 버튼 대기까지 끝나도록
    """미국 증시 마감 브리핑은 미국 장 마감(뉴욕 16:00) + 10분 뒤에만 제작. 장중이면 마감까지 기다림.
    너무 오래 기다려야 하면 False (이번 실행은 건너뜀)."""
    from zoneinfo import ZoneInfo
    ny = dt.datetime.now(ZoneInfo("America/New_York"))
    open_t = ny.replace(hour=9, minute=30, second=0, microsecond=0)
    ready = ny.replace(hour=16, minute=10, second=0, microsecond=0)
    if ny.weekday() >= 5 or not (open_t <= ny < ready):
        return True
    mins = (ready - ny).total_seconds() / 60
    if mins > max_min:
        print(f"미국 장이 열려 있어요(마감까지 {mins:.0f}분). 장 마감 뒤에 다시 실행해 주세요. 건너뜁니다.")
        return False
    print(f"미국 장 마감 전이에요. 종가 확정까지 {mins:.0f}분 기다린 뒤 만들어요.")
    time.sleep(mins * 60)
    return True


def _kr_ready():
    """국내 마감 브리핑은 평일 코스피 마감(15:30) 뒤에만, 오늘 장이 열렸을 때만 제작."""
    now = dt.datetime.now(KST)
    if now.weekday() >= 5:
        print("주말이라 국내 마감 브리핑은 쉬어요. 건너뜁니다.")
        return False
    if now.hour * 60 + now.minute < 15 * 60 + 40:
        print("코스피 마감(15:30) 전이에요. 15:40 이후에 다시 실행해 주세요. 건너뜁니다.")
        return False
    last = market.last_session("^KS11")
    if last and last != now.date():
        print(f"오늘은 국내 증시 휴장이에요(마지막 거래일 {last}). 건너뜁니다.")
        return False
    return True


def _us_session_today():
    """미국 증시 마감 브리핑: 방금 끝난 뉴욕 거래일이 있을 때만 (주말·미국 휴장이면 건너뜀). 시세를 못 받으면 그대로 진행."""
    from zoneinfo import ZoneInfo
    ny = dt.datetime.now(ZoneInfo("America/New_York"))
    if ny.weekday() >= 5:
        print("미국 증시가 쉬는 날이에요(주말). 건너뜁니다.")
        return False
    last = market.last_session("^GSPC")
    if last and last != ny.date():
        print(f"오늘(뉴욕 {ny.date()}) 미국 증시는 휴장이에요(마지막 거래일 {last}). 건너뜁니다.")
        return False
    return True


# 예약(자동) 실행이 만들어도 되는 한국시간 범위 (시작 시, 끝 시 미만). 예약이 몇 시간씩 밀리거나
# 자정을 넘겨 다시 실행되면 새벽에 만들어 주제 후보를 보내는 일이 생겨서(2026-11-29 01:21·03:22) 막음.
# 텔레그램 명령(/new 등)이나 직접 실행은 --once-per-day가 없어 언제든 됨.
RUN_WINDOW = {"us": (5, 9), "news": (9, 14), "re": (9, 14), "kr": (15, 19), "history": (9, 20), "term": (18, 24)}


def _in_window(series, slot=None):
    lo, hi = RUN_WINDOW.get(series, (0, 24))
    if slot:   # 주말 12:00 자리(그때 그 결정·부동산)는 낮 시간대
        lo, hi = 9, 14
    h = dt.datetime.now(KST).hour
    if lo <= h < hi:
        return True
    print(f"예약 실행 시간대(한국시간 {lo}시~{hi}시)가 아니라 건너뜁니다. 지금 {h}시. "
          f"직접 만들려면 텔레그램으로 명령을 보내 주세요.")
    return False


def _today():
    return dt.datetime.now(KST).strftime("%Y%m%d")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", choices=["news", "us", "kr", "re", "term", "history", "talk"], default="news",
                    help="us=07:00 미국 증시 마감, news=12:00 오늘의 원픽, kr=17:00 국내 마감 브리핑, history=그때 그 결정")
    ap.add_argument("--offline", action="store_true", help="샘플 데이터로 렌더링만 테스트")
    ap.add_argument("--no-deliver", action="store_true", help="텔레그램 전송·상태 저장 생략")
    ap.add_argument("--wait", type=int, default=0, help="영상 전송 후 버튼을 실시간으로 기다릴 시간(분)")
    ap.add_argument("--once-per-day", action="store_true", help="오늘 자동 제작을 이미 했으면 건너뜀")
    ap.add_argument("--rerender", default="", help="같은 대본으로 영상만 다시: 보관 태그(reel-…) 또는 jobs/*.json")
    a = ap.parse_args()
    if a.rerender:
        global RERENDER
        src = a.rerender
        if src.startswith("reel-"):
            p = config.WORK_DIR / "rerender_script.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            storage.download(src, str(p), name="script.json")
            src = str(p)
        RERENDER = json.loads(open(src, encoding="utf-8").read())
        a.series = RERENDER.get("series", a.series)
        a.once_per_day = False
    if a.offline:
        config.TTS_ENGINE = "dummy" if config.TTS_ENGINE == "edge" and not _has("edge_tts") else config.TTS_ENGINE
    series = a.series
    slot = None
    if a.once_per_day and not a.offline and series not in config.AUTO_SERIES:
        print(f"'{series}'는 자동 제작을 멈춘 시리즈예요(AUTO_SERIES: {','.join(config.AUTO_SERIES)}). 건너뜁니다. "
              "직접 만들려면 텔레그램 명령을 보내 주세요.")
        return
    if (series == "news" and a.once_per_day and not a.offline and config.WEEKEND_HISTORY
            and dt.datetime.now(KST).weekday() >= 5):   # 예약 자동 실행만 (주말에 /new로 직접 부르면 원픽)
        # 주말 12:00 자리는 원픽 대신 그때 그 결정 (주말엔 하루 2편: 12:00 + 18:00)
        if dt.datetime.now(KST).weekday() == 5:   # 토요일 12:00 = 주간 부동산 (2026-11-24 사용자 결정)
            print("토요일이라 12:00 자리는 '주간 부동산'으로 만들어요.")
            series, slot = "re", config.YT_SLOTS["re"]
        else:
            print("일요일이라 12:00 자리는 '그때 그 결정'으로 만들어요.")
            series, slot = "history", config.YT_SLOTS["news"]
    if series == "us" and not a.offline and not RERENDER and (not _wait_us_close() or not _us_session_today()):
        return
    if series == "kr" and not a.offline and not RERENDER and not _kr_ready():
        return
    def _on_cancel(signum, frame):   # Actions 취소·시간 초과 때도 아래 except로 가서 '오늘 했음' 표시를 되돌림
        raise RuntimeError(f"작업이 중단됨(신호 {signum}: 취소 또는 시간 초과)")
    signal.signal(signal.SIGTERM, _on_cancel)
    signal.signal(signal.SIGINT, _on_cancel)
    if a.once_per_day and not a.offline and not _in_window(series, slot):
        return
    if a.once_per_day:
        key = ("last_daily" if series == "news" else "last_daily_history_noon" if (slot and series == "history")
               else f"last_daily_{series}")
        prev_mark = load_state(key, {})
        if prev_mark.get("date") == _today():
            print("오늘 자동 제작은 이미 했어요. 건너뜁니다.")
            return
        save_state(key, {"date": _today()})
        git_push_state("state: daily start")   # 다른 예약 실행과 중복 방지
    deadline = dt.datetime.now(KST) + dt.timedelta(minutes=a.wait)   # 다시 만들기가 있어도 전체 대기는 a.wait 안에서
    delivered = False
    try:
        while True:
            res = make_reel(series, offline=a.offline)
            if slot:
                res["slot"] = slot      # 유튜브 공개 시각을 시리즈 기본값 대신 이 시각으로
            if a.no_deliver:
                break
            deliver(res, offline=a.offline)
            delivered = True
            print("완료:", res.get("video") or res.get("long", {}).get("video"))
            left = int((deadline - dt.datetime.now(KST)).total_seconds() // 60)
            if not a.wait or not telegram.enabled() or left < 5:
                break
            kind, nxt = approval.wait_for_decision(res["id"], left)
            if kind != "redo":
                break
            series = nxt
            slot = slot if nxt in ("history", "re") else None
    except Exception as e:
        traceback.print_exc()
        if a.once_per_day and not delivered:   # 전송 전에 실패하면 '오늘 했음' 표시를 되돌려 다시 시도할 수 있게
            try:
                save_state(key, prev_mark)
                git_push_state("state: daily reset (실패)")
            except Exception as e2:
                print("  [상태] 되돌리기 실패:", e2)
        if telegram.enabled() and not a.offline:
            try:
                telegram.send_message(f"❌ [{pending.LABEL[series]}] 릴스 생성 실패\n{type(e).__name__}: {str(e)[:600]}\n\n"
                                      "/new 또는 /history 로 다시 시도하거나, 이 메시지를 Claude에게 보여주세요.")
            except Exception:
                pass
        sys.exit(1)


def _has(mod):
    try:
        __import__(mod)
        return True
    except ImportError:
        return False


if __name__ == "__main__":
    main()
