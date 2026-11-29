"""인스타 카드뉴스(캐러셀): 쇼츠 대본으로 1080×1350 카드 5~7장을 만듦 (2026-11-29 사용자 결정: 원픽·국내 마감만).
릴스와 같은 승인 버튼으로 승인하고, 카드뉴스는 시간을 두고 게시 (원픽 15:00, 국내 마감 20:00)."""
import datetime as dt
from pathlib import Path

from PIL import Image

from . import graphics as G
from .graphics import F, RED, WHITE, YELLOW, UP, DOWN

W, H = 1080, 1350
BG = (10, 16, 32)
PAD = 72
SERIES = {"news": ("오늘의 원픽", "매일 낮 12시"), "kr": ("국내 증시 마감", "평일 오후 5시")}


def _base(sc, series, page, total):
    img, d = G._canvas(W, H)
    d.rectangle([0, 0, W, H], fill=BG + (255,))
    d.rectangle([0, 0, W, 12], fill=YELLOW + (255,))
    name = SERIES.get(series, ("경제 원픽", ""))[0]
    d.text((PAD, 52), f"경제 원픽  ·  {name}", font=F("Bold", 32), fill=(170, 180, 200))
    pg = f"{page}/{total}"
    pf = F("SemiBold", 30)
    d.text((W - PAD - d.textlength(pg, font=pf), 54), pg, font=pf, fill=(120, 130, 150))
    return img, d


def _title(d, text, y, size=64):
    f, lines = G._headline_lines(d, G.safe_text(text), W - PAD * 2, tuple(range(size, 36, -4)))
    return G._draw_lines(d, lines, f, PAD, y, lh_ratio=1.28)


def cover(sc, series, date, out, total):
    img, d = _base(sc, series, 1, total)
    tag = f"{sc.get('tag', '')}  ·  {date}".strip(" ·")
    tf = F("Bold", 34)
    tw = d.textlength(tag, font=tf)
    d.rounded_rectangle([PAD, 300, PAD + tw + 48, 362], radius=31, fill=RED + (255,))
    d.text((PAD + 24, 308), tag, font=tf, fill=WHITE)
    f, lines = G._headline_lines(d, G.safe_text(sc["hook_title"]), W - PAD * 2, tuple(range(118, 56, -6)))
    y = G._draw_lines(d, lines, f, PAD, 420, lh_ratio=1.22)
    n = next((s["number"] for s in sc["segments"] if s.get("number")), None)
    if n:   # 대표 숫자 한 개를 크게
        col = UP if n.get("dir") == "up" else DOWN if n.get("dir") == "down" else YELLOW
        top = y + 70
        d.rounded_rectangle([PAD, top, W - PAD, top + 270], radius=30, fill=(18, 28, 52, 255))
        d.rectangle([PAD, top + 30, PAD + 12, top + 240], fill=col + (255,))
        d.text((PAD + 50, top + 34), G.safe_text(n.get("label", "")), font=F("SemiBold", 38), fill=(205, 212, 228))
        arrow = "▲ " if n.get("dir") == "up" else "▼ " if n.get("dir") == "down" else ""
        vt = arrow + G.safe_text(n["value"]) + (f"  {n['change']}" if n.get("change") else "")
        size = 110
        while size > 50 and d.textlength(vt, font=F("Black", size)) > W - PAD * 2 - 90:
            size -= 4
        d.text((PAD + 50, top + 100), vt, font=F("Black", size), fill=col)
    d.text((PAD, H - 170), "넘겨서 한눈에 정리  →", font=F("Bold", 42), fill=YELLOW)
    d.text((PAD, H - 108), "영상은 릴스에서 볼 수 있어요", font=F("Medium", 32), fill=(170, 180, 200))
    img.save(out)
    return out


def numbers(sc, series, out, page, total):
    nums = [s["number"] for s in sc["segments"] if s.get("number")][:4]
    if not nums:
        return None
    img, d = _base(sc, series, page, total)
    y = _title(d, "숫자로 보면", 170)
    rh = min(260, (H - y - 120) // len(nums))
    y0 = y + max(40, (H - y - 120 - rh * len(nums)) // 2)
    for k, n in enumerate(nums):
        top = y0 + k * rh
        col = UP if n.get("dir") == "up" else DOWN if n.get("dir") == "down" else YELLOW
        d.rounded_rectangle([PAD, top, W - PAD, top + rh - 28], radius=26, fill=(18, 28, 52, 255))
        d.rectangle([PAD, top + 20, PAD + 10, top + rh - 48], fill=col + (255,))
        d.text((PAD + 44, top + 30), G.safe_text(n.get("label", "")), font=F("SemiBold", 34), fill=(205, 212, 228))
        arrow = "▲ " if n.get("dir") == "up" else "▼ " if n.get("dir") == "down" else ""
        vf = F("Black", min(96, int((rh - 28) * 0.45)))
        vt = arrow + G.safe_text(n["value"])
        d.text((PAD + 44, top + 80), vt, font=vf, fill=col)
        if n.get("change"):
            cx = PAD + 44 + d.textlength(vt, font=vf) + 28
            d.text((cx, top + 80 + vf.size * 0.35), n["change"], font=F("Bold", int(vf.size * 0.55)), fill=col)
    img.save(out)
    return out


def chart_card(sc, series, out, page, total, workdir):
    if not sc.get("chart"):
        return None
    from . import chart
    try:
        dates, closes = chart.get_series(sc["chart"]["ticker"])
    except Exception as e:
        print(f"  [카드뉴스] 차트 생략: {e}")
        return None
    png = Path(workdir) / "tmp_chart.png"
    chart.draw(dates, closes, sc["chart"].get("label") or sc["chart"]["ticker"], png, w=W - PAD * 2, h=760)
    img, d = _base(sc, series, page, total)
    y = _title(d, "흐름 한눈에", 170)
    ch = Image.open(png).convert("RGBA")
    img.alpha_composite(ch, (PAD, y + 60))
    img.save(out)
    return out


def headline(sc, series, out, page, total, workdir):
    hs = sc.get("headlines") or []
    if not hs:
        return None
    img, d = _base(sc, series, page, total)
    y = _title(d, "무슨 일이 있었나", 170)
    hc = G.headline_card(hs[0], Path(workdir) / "tmp_headline.png", w=W - PAD * 2, hgt=560)
    img.alpha_composite(Image.open(hc).convert("RGBA"), (PAD, y + 50))
    yy = y + 50 + 600
    import difflib
    seen = [hs[0].get("ko") or ""]
    for h in hs[1:]:   # 다른 매체 헤드라인 한 줄씩 (비슷한 제목은 빼고 최대 2개)
        t = G.safe_text((h.get("ko") or h.get("orig") or "").replace(" / ", " ").replace("[", "").replace("]", ""))
        if any(difflib.SequenceMatcher(None, t, x).ratio() > 0.6 for x in seen) or len(seen) > 2:
            continue
        seen.append(t)
        f = F("SemiBold", 34)
        line = "· " + t
        while d.textlength(line, font=f) > W - PAD * 2 and len(line) > 10:
            line = line[:-2] + "…"
        d.text((PAD, yy), line, font=f, fill=(215, 222, 236))
        yy += 48
        d.text((PAD + 24, yy), h.get("source", ""), font=F("Medium", 26), fill=(130, 140, 160))
        yy += 56
    img.save(out)
    return out


def points(sc, series, out, page, total, pts):
    pts = [p for p in (pts or []) if p.get("key")][:3]
    if len(pts) < 2:
        return None
    img, d = _base(sc, series, page, total)
    y = _title(d, "핵심 정리", 170)
    rh = (H - y - 120) // len(pts)
    for k, p in enumerate(pts):
        top = y + 40 + k * rh
        d.rounded_rectangle([PAD, top, W - PAD, top + rh - 28], radius=26, fill=(18, 28, 52, 255),
                            outline=YELLOW + (90,), width=2)
        x0 = PAD + 40
        em = G._emoji_img(p.get("emoji", ""), int((rh - 28) * 0.5)) if p.get("emoji") else None
        if em:
            img.alpha_composite(em, (x0, top + (rh - 28 - em.height) // 2))
            x0 += em.width + 36
        kf, kl = G._headline_lines(d, G.safe_text(p["key"]), W - PAD - 40 - x0, tuple(range(58, 30, -4)))
        sl = []
        if p.get("sub"):
            sf, sl = G._fit(d, G.safe_text(p["sub"]), W - PAD - 40 - x0, (32, 28, 26), 2, weight="SemiBold")
        block = int(kf.size * 1.22) * len(kl) + (int(sf.size * 1.3) * len(sl) + 12 if sl else 0)
        yy = top + (rh - 28 - block) // 2
        yy = G._draw_lines(d, kl, kf, x0, yy, lh_ratio=1.22)
        if sl:
            G._draw_lines(d, sl, sf, x0, yy + 12, fg=(200, 208, 224), lh_ratio=1.3)
    img.save(out)
    return out


def question(sc, series, out, page, total):
    img, d = _base(sc, series, page, total)
    q = sc.get("question") or (sc["segments"][-2]["text"] if len(sc["segments"]) > 1 else "")
    d.text((PAD, 300), "여러분 생각은?", font=F("Bold", 44), fill=YELLOW)
    f, lines = G._headline_lines(d, G.safe_text(q), W - PAD * 2, tuple(range(84, 44, -4)))
    G._draw_lines(d, lines, f, PAD, 390, lh_ratio=1.25)
    d.text((PAD, H - 300), "댓글로 알려 주세요", font=F("Bold", 44), fill=WHITE)
    when = SERIES.get(series, ("", ""))[1]
    d.text((PAD, H - 220), f"{when} · 경제 원픽", font=F("SemiBold", 36), fill=(170, 180, 200))
    d.text((PAD, H - 160), "저장해 두고 다시 보기 · 팔로우하고 매일 받아 보기", font=F("Medium", 30), fill=(130, 140, 160))
    img.save(out)
    return out


def sources(sc, series, out, page, total, srcs):
    img, d = _base(sc, series, page, total)
    y = _title(d, "참고한 자료", 170, size=56)
    for s in [x for x in (srcs or []) if x][:8]:
        d.text((PAD, y + 30), f"· {G.safe_text(s)}", font=F("SemiBold", 36), fill=(215, 222, 236))
        y += 64
    d.text((PAD, H - 220), "투자 권유가 아니에요. 판단은 신중하게.", font=F("Medium", 32), fill=(150, 160, 180))
    d.text((PAD, H - 160), "이 콘텐츠는 AI로 제작되었습니다.", font=F("Medium", 32), fill=(150, 160, 180))
    img.save(out)
    return out


def make(sc, series, workdir, sources_list=None, pts=None, date=None):
    """반환: 카드 PNG 경로 목록 (5~7장). pts: script.keypoints 결과(없으면 여기서 만듦)."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    kst = dt.timezone(dt.timedelta(hours=9))
    now = dt.datetime.now(kst)
    date = date or f"{now.month}월 {now.day}일 ({G.WEEK[now.weekday()]})"
    if pts is None:
        from . import script
        body = [s["text"] for s in sc["segments"][3:-2] if not s.get("number")][:3]
        pts = script.keypoints(body, sc.get("hook_title", ""))
    made = []
    # 페이지 수를 먼저 알 수 없어서 일단 만들고 번호를 다시 매김
    tmp = []
    tmp.append(lambda p, t: cover(sc, series, date, workdir / "card_01.png", t))
    tmp.append(lambda p, t: numbers(sc, series, workdir / f"card_{p:02d}.png", p, t))
    tmp.append(lambda p, t: chart_card(sc, series, workdir / f"card_{p:02d}.png", p, t, workdir))
    tmp.append(lambda p, t: headline(sc, series, workdir / f"card_{p:02d}.png", p, t, workdir))
    tmp.append(lambda p, t: points(sc, series, workdir / f"card_{p:02d}.png", p, t, pts))
    tmp.append(lambda p, t: question(sc, series, workdir / f"card_{p:02d}.png", p, t))
    tmp.append(lambda p, t: sources(sc, series, workdir / f"card_{p:02d}.png", p, t, sources_list))
    # 1차: 어떤 카드가 만들어지는지 확인 (빈 카드 제외)
    probe = [k for k, fn in enumerate(tmp) if fn(99, 99) is not None]
    total = len(probe)
    for i in sorted(workdir.glob("card_*.png")):
        i.unlink()
    for page, k in enumerate(probe, start=1):
        made.append(tmp[k](page, total))
    print(f"  [카드뉴스] {total}장")
    return [str(m) for m in made]
