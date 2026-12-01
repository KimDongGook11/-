"""모션 그래픽 카드 (2026-11-25 사용자 결정, 국내 증시 마감 브리핑부터).
기존 A안 레이아웃(제목·카드·자막·음성)은 그대로 두고, 가운데 카드 안 배경 영상을 모션 그래픽으로 대체.
- 문장마다 장면 하나: counter / tiles / bars / gauge / headline / point (motionlab/src/Card.tsx)
- AI가 장면 종류와 값을 고르되, 숫자는 그 문장(또는 숫자 카드)에 실제로 있는 것만 허용 — 없으면 point로 바꿈
- Remotion으로 920×860 영상을 렌더 → 배경 영상의 카드 자리에 덮음. 실패하면 기존 방식 그대로."""
import json
import re
import shutil
from pathlib import Path

from . import config, llm
from .utils import run

ROOT = Path(__file__).resolve().parent.parent / "motionlab"
CARD = {"x": 80, "y": 600, "w": 920, "h": 860}
TYPES = ("counter", "tiles", "bars", "gauge", "headline", "point")


def enabled(series):
    on = [s.strip() for s in config.env("MOTION_SERIES", "kr").split(",") if s.strip()]
    return series in on and (ROOT / "node_modules").exists() and shutil.which("npx") is not None


def _digits(t):
    return re.sub(r"[^0-9]", "", str(t or ""))


def _num_ok(value, allowed):
    d = _digits(value)
    return not d or any(d in a for a in allowed)


def _safe(t):
    """웹 글꼴에서 깨질 수 있는 기호를 보통 기호로."""
    return (str(t or "").replace("∼", "~").replace("〜", "~").replace("～", "~").replace("‧", "·")
            .replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'"))


def _short_key(text, n=20):
    """문장 → 핵심 문구 대신 쓸 짧은 앞부분 (AI가 못 골랐을 때). 같은 카드가 반복되지 않게 문장마다 다름."""
    t = re.split(r"[,.?!]", text.strip())[0].strip()
    if len(t) > n:
        cut = t[:n].rsplit(" ", 1)[0]
        t = (cut if len(cut) >= 8 else t[:n]) + "…"
    return t


def _check(sc_, seg, heads):
    """장면 값 검사: 숫자는 문장·숫자 카드에 있는 것만. 통과 못 하면 None."""
    allowed = [_digits(seg["text"])] + ([_digits(seg["number"].get("value")), _digits(seg["number"].get("change"))]
                                        if seg.get("number") else [])
    t = sc_.get("type")
    if t not in TYPES:
        return None
    if t == "counter":
        if not sc_.get("value") or not _num_ok(sc_["value"], allowed) or not _num_ok(sc_.get("change"), allowed):
            return None
    elif t in ("tiles", "bars"):
        items = [it for it in (sc_.get("items") or [])[:4]
                 if it.get("value") and _num_ok(it["value"], allowed) and _num_ok(it.get("change"), allowed)]
        if len(items) < (1 if t == "bars" else 2):
            return None
        sc_["items"] = items
    elif t == "gauge":
        if not _num_ok(sc_.get("text"), allowed) or not _num_ok(sc_.get("badge"), allowed):
            return None
    elif t == "headline":
        h = sc_.get("h")
        if not isinstance(h, int) or not (0 <= h < len(heads)):
            return None
        sc_.update({"source": heads[h].get("source", ""), "date": heads[h].get("date", ""),
                    "text": _safe((heads[h].get("ko") or heads[h].get("orig") or "").replace(" / ", " "))})
    elif t == "point":
        if not sc_.get("key") or not _num_ok(sc_["key"], allowed):
            return None
    return sc_


def _plan_llm(segs, heads, tag):
    lines = []
    for i, s in enumerate(segs):
        n = s.get("number")
        lines.append(f"{i}. {s['text']}" + (f"  (숫자 카드: {n.get('label')} {n.get('value')} {n.get('change', '')} {n.get('dir', '')})" if n else ""))
    hl = "\n".join(f"h={k}: [{h.get('source')}] {h.get('ko') or h.get('orig')}" for k, h in enumerate(heads)) or "(없음)"
    prompt = f"""경제 쇼츠 영상의 가운데 카드에 들어갈 모션 그래픽 장면을 문장마다 하나씩 골라 줘. 주제: {tag}

[장면 종류]
- counter: 큰 숫자 하나가 세어지며 등장 + 등락 배지 + 선 그래프. {{"type":"counter","label":"코스피 종가","value":"4,708.53","change":"-3.31%","dir":"down"}}
- tiles: 지표 2~3개를 타일로 차례로. {{"type":"tiles","title":"","items":[{{"label":"코스닥","value":"635.49","change":"-1.58%","dir":"down","icon":"Q"}},{{"label":"원/달러 환율","value":"1,343.7원","change":"+8.9원","dir":"up","icon":"₩"}}]}}
- bars: 종목·항목별 등락률 막대 1~4개. {{"type":"bars","title":"대형주 하락률","items":[{{"name":"삼성전자","value":"3.06%","dir":"down"}},{{"name":"SK하이닉스","value":"2.52%","dir":"down"}}]}}
- gauge: 충격·불안·과열을 보여 주는 계기판. {{"type":"gauge","label":"시장 충격","level":0.9,"text":"장중 -5% 이상","badge":"매도 사이드카 발동"}} (level 0~1, 1이 가장 위험)
- headline: 아래 기사 헤드라인 카드. {{"type":"headline","h":0}}
- point: 핵심 문구 크게. 강조할 말은 [대괄호]. {{"type":"point","key":"외국인 [매도 폭탄]","sub":"하락 이유"}} (key 18자 이내)

[규칙]
- 숫자는 그 문장(또는 그 문장의 숫자 카드)에 나온 숫자만 그대로 써. 계산하거나 새 숫자를 만들지 마.
- dir: 오르면 "up", 내리면 "down", 둘 다 아니면 "none". change는 부호 포함(예: "-3.31%", "+8.9원").
- 숫자가 2개 이상 나오는 문장은 tiles나 bars, 숫자 하나면 counter를 우선.
- 숫자가 없는 문장은 point(핵심 문구) 또는 gauge(충격·불안 이야기일 때만). headline은 그 기사 내용을 말하는 문장에만, 기사마다 한 번만.
- gauge의 text·badge는 문장에 나온 사실만 (예: "매도 사이드카 발동"). "매수 기회", "매수 고민 구간"처럼 투자 판단·권유로 읽히는 말은 절대 쓰지 마.
- point의 key도 문장 내용을 줄인 말만. 투자 권유·예측을 덧붙이지 마.
- 같은 종류를 세 번 연속 쓰지 마. icon은 글자 1개(₩ $ % Q K ▲ 등).
- 마지막 문장(인사·구독 멘트)은 point로, key는 "내일 [또 만나요]"처럼 짧게.

[문장]
{chr(10).join(lines)}

[기사 헤드라인]
{hl}

JSON으로만: {{"scenes": [{{"i": 문장번호, ...장면}}]}}"""
    data = llm.ask_json(prompt, temperature=0.3)
    return {int(x["i"]): x for x in data.get("scenes", []) if str(x.get("i", "")).isdigit()}


def plan(sc, starts, durs, words, hook, end, number_word_time):
    """문장별 장면 목록 (모션 영상 기준 시간, 초)."""
    segs, heads = sc["segments"], sc.get("headlines") or []
    tag = sc.get("tag") or "오늘의 원픽"
    try:
        picks = _plan_llm(segs, heads, sc.get("hook_title", "").replace("[", "").replace("]", ""))
    except Exception as e:
        print(f"  [모션] 장면 고르기 실패 → 기본 장면: {e}")
        picks = {}
    scenes, used_h, bad = [], set(), 0
    for i, s in enumerate(segs):
        a0 = max(starts[i], hook)
        a1 = min(starts[i] + durs[i], end) if i < len(segs) - 1 else end
        if a1 - a0 < 0.5:
            continue
        p = dict(picks.get(i) or {})
        p.pop("i", None)
        if p.get("type") == "headline" and p.get("h") in used_h:
            p = {}
        chk = _check(p, s, heads) if p else None
        if chk is None:
            if p:
                bad += 1
            n = s.get("number")
            chk = ({"type": "counter", "label": n.get("label", ""), "value": n["value"], "change": n.get("change", ""),
                    "dir": n.get("dir", "none")} if n and n.get("value") and _digits(n["value"])[:3] in _digits(s["text"])
                   else {"type": "point", "key": _short_key(s["text"]), "sub": tag})
        if chk["type"] == "headline":
            used_h.add(chk["h"])
        for it in chk.get("items") or []:   # 그 값을 말하는 순간에 등장
            at = number_word_time(it.get("value", ""), s["text"], words, i)
            it["at"] = round(max(0.2, (at - a0)) if at is not None else 0.2, 2)
            v = re.findall(r"\d+(?:\.\d+)?", (it.get("value") or "").replace(",", ""))
            it["pct"] = float(v[0]) if v else 0
        for k in ("key", "text", "label", "title", "badge", "sub", "value", "change"):
            if isinstance(chk.get(k), str):
                chk[k] = _safe(chk[k])
        for it in chk.get("items") or []:
            for k in ("label", "name", "value", "change"):
                if isinstance(it.get(k), str):
                    it[k] = _safe(it[k])
        chk.update({"from": round(a0 - hook, 3), "to": round(a1 - hook, 3), "seg": i})
        scenes.append(chk)
    print(f"  [모션] 장면 {len(scenes)}개: " + ", ".join(x["type"] for x in scenes)
          + (f" (규칙 위반으로 바꾼 장면 {bad}개)" if bad else ""))
    return scenes


def render(scenes, length, tag, workdir):
    """Remotion으로 카드 영상 렌더. 실패하면 None."""
    workdir.mkdir(parents=True, exist_ok=True)
    props = workdir / "motion_props.json"
    props.write_text(json.dumps({"scenes": scenes, "tag": tag, "total": round(length, 3)}, ensure_ascii=False), "utf-8")
    out = workdir / "motion.mp4"
    try:
        run(["npx", "remotion", "render", "src/index.ts", "Card", str(out.resolve()), f"--props={props.resolve()}",
             "--codec=h264", "--crf=16", "--concurrency=4", "--log=error"],
            timeout=max(900, int(length * 12)), cwd=ROOT)
    except Exception as e:
        print(f"  [모션] 렌더 실패 → 기존 배경 영상 그대로: {e}")
        return None
    return out if out.exists() and out.stat().st_size > 10000 else None


def apply(bg, motion, start, ranges, workdir):
    """배경 영상(카드 레이아웃)의 카드 자리에 모션 영상을 덮음 (둥근 모서리). ranges: 덮을 구간 [(시작, 끝)] (영상 기준 초)."""
    from PIL import Image, ImageDraw
    mask = workdir / "motion_mask.png"
    m = Image.new("L", (CARD["w"], CARD["h"]), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, CARD["w"] - 1, CARD["h"] - 1], radius=36, fill=255)
    m.save(mask)
    out = workdir / "bg_motion.mp4"
    en = "+".join(f"between(t,{a:.3f},{b - 0.02:.3f})" for a, b in ranges)
    fc = (f"[1:v]setpts=PTS+{start:.3f}/TB,format=rgba[m];[2:v]format=gray[k];[m][k]alphamerge[mk];"
          f"[0:v][mk]overlay={CARD['x']}:{CARD['y']}:enable='{en}':eof_action=pass[v]")
    run(["ffmpeg", "-nostdin", "-y", "-i", bg, "-i", motion, "-loop", "1", "-i", mask, "-filter_complex", fc,
         "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", out],
        timeout=900)
    return out


# ---------------- 화면 전체 모션 그래픽 (2026-12-01 사용자 결정: 배경 영상 대신 화면 전체를 모션으로) ----------------
SLOGAN = {"us": "평일 아침 7시 미국 증시 정리", "kr": "평일 오후 5시 국내 증시 정리", "news": "오늘의 경제 이슈 딱 하나",
          "history": "주말 저녁 6시 그때 그 결정", "re": "토요일 주간 부동산", "term": "1분 경제 용어"}


def full_enabled(series):
    """화면 전체 모션 사용 여부 (Variables MOTION_FULL_SERIES, 기본: 세로 쇼츠 전부). Remotion 준비 안 됐으면 False."""
    on = [x.strip() for x in config.env("MOTION_FULL_SERIES", "us,kr,news,re,term,history").split(",") if x.strip()]
    return series in on and (ROOT / "node_modules").exists() and shutil.which("npx") is not None


def _kdate():
    import datetime as dt
    d = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    return f"{d.month}월 {d.day}일 ({'월화수목금토일'[d.weekday()]})"


def _title_fallback(hook_title):
    """제목 문장 → 키워드 카드 (AI 실패 시). "미국 금리 [0.25%p 인하], 내 대출은?" → 미국 금리 / 0.25%p 인하 / 내 대출은?"""
    t = _safe(hook_title or "")
    m = re.search(r"\[([^\]]+)\]", t)
    if m:
        kw, hit, sub = t[:m.start()], m.group(1), t[m.end():]
    else:
        parts = re.split(r"[,·|]", t, maxsplit=1)
        kw, hit, sub = parts[0], "", parts[1] if len(parts) > 1 else ""
    clean = lambda x: re.sub(r"\s+", " ", x).strip(" ,.·|!")
    kw, hit, sub = clean(re.split(r"[,·|]", kw)[0]), clean(hit), clean(sub)
    sub = clean(re.sub(r"^(으로|로|이|가|은|는|을|를|의|에|와|과)(?=\s|$)", "", sub))   # 강조 뒤에 붙은 조사
    if len(sub) < 3:
        sub = ""
    if not kw:   # "[사이드카]가 뭐길래" → 사이드카 / 뭐길래
        kw, hit = hit, ""
    if len(kw.split()) > 3:
        kw = " ".join(kw.split()[:3])
    return {"kw": kw[:10], "hit": hit[:12], "sub": sub[:10] if len(sub) <= 10 else ""}


def title_card(sc):
    """화면 제목 = 키워드 카드 (2026-12-02 사용자: 문장 나열이 아니라 핵심 키워드로).
    kw 주제어 / hit 핵심 숫자·변화(가장 크게) / sub 보조. 숫자는 제목·대본에 실제로 있는 것만."""
    hook = sc.get("hook_title", "")
    body = " ".join(s["text"] for s in sc.get("segments", [])[:6])
    prompt = f"""경제 쇼츠 영상 화면 맨 위에 띄울 '키워드 제목 카드'를 만들어. 문장이 아니라 키워드로.
- kw: 주제어 2~6자 (기업·지수·제도 이름, 예: "코스피", "엔비디아", "미국 금리", "전세")
- hit: 핵심 숫자나 변화 2~9자, 가장 크게 보일 부분 (예: "+6% 폭등", "0.25%p 인하", "20.8배", "6억 돌파"). 숫자가 없으면 핵심 단어 (예: "공급 과잉")
- sub: 보조 키워드 0~8자 (예: "5,221 마감", "내 대출은?", "1998년"). 없으면 빈 문자열
- 숫자는 아래 제목·대본에 있는 숫자만 그대로. 조사·어미로 끝나는 문장 금지.
제목: {hook}
대본: {body[:600]}
JSON으로만: {{"kw": "...", "hit": "...", "sub": "..."}}"""
    try:
        d = llm.ask_json(prompt, temperature=0.2)
        card = {k: _safe(str(d.get(k) or "")).strip() for k in ("kw", "hit", "sub")}
        allowed = _digits(hook) + _digits(body)
        if not card["kw"] or any(_digits(card[k]) and _digits(card[k]) not in allowed for k in ("hit", "sub")) \
                or len(card["kw"]) > 10 or len(card["hit"]) > 12 or len(card["sub"]) > 12:
            raise ValueError(f"규칙 위반: {card}")
        return card
    except Exception as e:
        print(f"  [모션] 키워드 제목 만들기 실패 → 제목에서 뽑음: {e}")
        return _title_fallback(hook)


def render_full(sc, scenes, words, total, hook, outro, narration, sfx, sources, out, series="news", bgm=None):
    """세로 1080×1920 전체를 Remotion으로 렌더 (내레이션·효과음 포함). 실패하면 None."""
    run_dir = ROOT / "public" / "run"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    def put(src, name):
        if not src:
            return None
        dst = run_dir / (name + Path(str(src)).suffix)
        shutil.copy(src, dst)
        return f"run/{dst.name}"
    from . import pending
    props = {
        "total": round(total, 3), "hook": hook, "outro": outro,
        "title": _safe(sc.get("hook_title", "")), "card": title_card(sc), "tag": _safe(sc.get("tag") or pending.LABEL.get(series, "경제원픽")),
        "series": pending.LABEL.get(series, "경제원픽"), "date": _kdate(), "brand": config.BRAND_NAME,
        "scenes": scenes, "words": [[round(a, 3), round(b, 3), _safe(w), int(g)] for a, b, w, g in words],
        "sources": [_safe(x) for x in sources][:3], "slogan": SLOGAN.get(series, ""),
        "audio": put(narration, "narration"), "sfx": put(sfx, "sfx"), "bgm": put(bgm, "bgm"),
    }
    pf = run_dir / "props.json"
    pf.write_text(json.dumps(props, ensure_ascii=False), "utf-8")
    raw = Path(out).with_name(Path(out).stem + "_raw.mp4")
    try:
        run(["npx", "remotion", "render", "src/index.ts", "Short", str(raw.resolve()), f"--props={pf.resolve()}",
             "--codec=h264", "--crf=18", "--concurrency=4", "--log=error"],
            timeout=max(1200, int(total * 25)), cwd=ROOT)
        # 소리 크기를 기존 영상과 같게 (-14 LUFS, 유튜브 기준). 영상은 다시 인코딩하지 않음
        run(["ffmpeg", "-nostdin", "-y", "-i", str(raw), "-c:v", "copy",
             "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000", "-c:a", "aac", "-b:a", "192k",
             "-movflags", "+faststart", str(out)], timeout=600)
    except Exception as e:
        print(f"  [모션] 전체 화면 렌더 실패 → 기존 방식으로: {e}")
        return None
    finally:
        raw.unlink(missing_ok=True)
    return out if Path(out).exists() and Path(out).stat().st_size > 50000 else None
