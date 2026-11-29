"""오늘의 뉴스 고르기 + 릴스 대본 작성."""
import datetime as dt
import json
import re

from . import llm, news

TICKERS = """^GSPC(S&P500), ^IXIC(나스닥), ^DJI(다우), ^KS11(코스피), ^N225(닛케이), 000001.SS(상하이종합),
KRW=X(원/달러 환율), JPY=X(엔/달러), DX-Y.NYB(달러인덱스), ^TNX(미국 10년물 금리),
CL=F(WTI 유가), BZ=F(브렌트유), GC=F(금), SI=F(은), HG=F(구리), BTC-USD(비트코인),
개별 종목(예: NVDA, AAPL, TSLA, MSFT, 005930.KS 삼성전자, 000660.KS SK하이닉스)"""


KR_WORDS = ("코스피", "코스닥", "삼성", "하이닉스", "현대차", "원/달러", "원달러", "환율", "배당", "한국", "국내",
            "Korea", "KOSPI", "Samsung", "Hynix", "won")


def is_kr(text):
    """국내 투자자 주제(국내 종목·코스피·환율 등)인지 대략 판단."""
    return any(w.lower() in str(text or "").lower() for w in KR_WORDS)


FORMATS = {
    "us": """
[이번 영상 형식: 미국 증시 마감 브리핑 — 아침 7시, 출근길 시청자용. 아래 구성이 [규칙] 4번 구성보다 우선]
- 1번 문장: 간밤 미국 증시를 한 줄로 (가장 크게 움직인 지수와 등락률).
- 2~4번 문장: 3대 지수·반도체지수·10년물 금리·환율·유가 중 의미 있게 움직인 것만 골라 숫자로 짧게. 숫자를 나열만 하지 말고 '왜 중요한지'를 붙여.
- 그다음 '오늘의 원픽': 주 자료의 핵심 뉴스 하나를 원인·배경까지 깊게 (전체의 절반 정도).
- 마지막 질문 직전: 오늘 한국 증시에서 볼 것 (삼성전자·SK하이닉스·코스피·환율 중 근거 있는 연결만).
- 지수·금리·환율·종목 숫자는 [시세 데이터] 표의 값만 그대로 써. 기사 숫자와 다르면 시세 데이터를 따라.
- number 카드 2~3개는 가장 크게 움직인 지수·종목의 등락률로.
""",
    "re": """
[이번 영상 형식: 주간 부동산 정리 — 토요일 낮 12시. 아래 구성이 [규칙] 4번 구성보다 우선]
- 1번 문장: 이번 주 부동산을 한 줄로 (가장 큰 정책이나 흐름, 숫자가 있으면 숫자와 함께).
- 그다음 '이번 주 핵심': 주 자료의 이슈 하나(정책·대출 규제·공급 대책 등)를 배경과 영향까지 (전체의 절반 정도).
- 그다음 시세: 주간 아파트값 변동(서울·수도권·전세)이나 [부동산 공공데이터]의 실거래·청약 숫자를 짧게.
- 그다음 '그밖의 소식': 재건축·재개발 진행이나 분양·청약 일정 1~2개를 한 문장씩.
- 마지막 질문 직전: 내 집 마련을 준비하는 사람·전세 세입자에게 이번 주 소식이 뜻하는 것 한 문장.
- 특정 단지·지역을 사라/팔라고 하거나 "지금이 기회" 같은 말은 절대 하지 마. 단지 이름은 자료에 나온 사실(거래가·청약 일정)로만 말해.
- 숫자는 자료(특히 [부동산 공공데이터])에 있는 것만. 정책은 '발표'인지 '확정·시행'인지 자료대로 구분해서 써.
""",
    "kr": """
[이번 영상 형식: 국내 증시 마감 브리핑 + 뉴스 정리 — 오후 5시, 장 마감 직후·퇴근 전 시청자용. 아래 구성이 [규칙] 4번 구성보다 우선]
- 1번 문장: 오늘 코스피를 한 줄로 (등락률, 눈에 띄는 기록이 있으면 함께).
- 2~3번 문장: 코스닥·원/달러 환율·삼성전자·SK하이닉스 등 의미 있게 움직인 것만 숫자로 짧게.
- 그다음 '오늘의 핵심': 주 자료의 이슈 하나를 원인·영향까지 (전체의 절반 정도).
- 그다음 '그밖의 뉴스': [그밖의 뉴스] 자료 2개를 한 문장씩 (자료에 있는 사실만).
- [공시] 자료가 있으면 '오늘의 공시' 1~2개를 한 문장씩 (회사명·공시 종류·규모만, 주가 전망은 하지 마).
- 마지막 질문 직전: 다음 거래일에 볼 것 한 문장 (금요일이면 '다음 주'로).
- 지수·환율·종목 숫자는 [시세 데이터] 표의 값만 그대로 써. 기사 숫자와 다르면 시세 데이터를 따라.
- 개인 투자자 눈높이로, 한국 종목·코스피·환율 중심.
""",
}


def pick_story(candidates, history, focus="global", market="", buzz=None):
    """focus: global = 오늘의 원픽(그날 이슈 하나), us = 미국 증시 마감 브리핑, kr = 국내 증시 마감 브리핑.
    market: 시세 데이터 텍스트(브리핑일 때, 오늘 시장을 움직인 뉴스를 고르는 참고용)"""
    lines = []
    for i, c in enumerate(candidates):
        lines.append(f"[{i}] (score {c['score']}) {c['title']} — {c['source']}"
                     + (f"\n     {c['summary'][:180]}" if c["summary"] else ""))
    recent = "\n".join(f"- {h.get('title_ko', '')} / {h.get('topic', '')}" for h in history[-14:]) or "(없음)"
    kr_recent = sum(1 for h in history[-5:] if h.get("kr") or is_kr(h.get("title_ko", "")))
    if focus == "us":
        role = ("너는 미국 증시 마감 브리핑 에디터야.\n아래는 지난 24시간 동안의 세계 경제 뉴스 후보야. score는 여러 매체가 동시에 보도한 정도야.\n"
                "오늘 미국 증시 마감 브리핑의 '오늘의 원픽'으로 쓸 뉴스 1개를 골라: 간밤 미국 증시(지수·반도체·대형 기술주)를 가장 크게 움직인 원인 뉴스.\n"
                + (f"\n{market}\n" if market else ""))
        first = ("1. 시장을 움직였나: 위 시세에서 크게 움직인 지수·종목의 원인을 설명하는 뉴스인가.\n"
                 "2. 한국 연결: 오늘 한국 증시(삼성전자·SK하이닉스·코스피)나 환율에 이어지는가.")
    elif focus == "re":
        role = ("너는 부동산 뉴스 에디터야.\n아래는 지난 일주일 동안의 한국 부동산 뉴스 후보야. score는 여러 매체가 동시에 보도한 정도야.\n"
                "토요일 '주간 부동산 정리'의 핵심으로 쓸 뉴스 1개를 골라: 정부 부동산 정책·대출 규제·공급 대책, 서울·수도권 집값·전셋값 흐름, "
                "큰 재건축·재개발 진행처럼 많은 사람의 집과 돈에 영향을 주는 것.")
        first = ("1. 영향 범위: 특정 단지 하나가 아니라 많은 사람(무주택자·세입자·집주인)에게 영향을 주는가.\n"
                 "2. 확정된 사실: 발표·시행·인가처럼 확정된 내용이 있는가 (전망 칼럼, 분양 홍보 기사는 피해).")
    elif focus == "kr":
        role = ("너는 국내 증시 마감 브리핑 에디터야.\n아래는 오늘 한국 증시·경제 뉴스 후보야. score는 여러 매체가 동시에 보도한 정도야.\n"
                "한국의 20~40대 개인 투자자에게 오늘 가장 '핫한' 국내 증시 뉴스 1개를 골라 (코스피·코스닥, 삼성전자·SK하이닉스 같은 대형주, "
                "환율, 외국인·기관 매매, 배당, 공모주, 정책). 오늘 장을 가장 크게 움직인 이슈가 우선이야."
                + (f"\n\n{market}\n" if market else ""))
        first = ("1. 내 계좌 연결: 개인 투자자가 들고 있을 법한 종목·지수·환율과 바로 이어지는가. "
                 "\"그래서 내 계좌는?\"에 한 문장으로 답할 수 있어야 해.\n"
                 "2. 누구나 아는 큰 이름: 삼성전자·SK하이닉스·현대차·네이버·카카오, 코스피 지수, 원/달러 환율처럼 이미 아는 주제가 유리해.")
    else:
        role = ("너는 글로벌 경제 뉴스 에디터야.\n아래는 지난 24시간 동안의 세계 경제 뉴스 후보야. score는 여러 매체가 동시에 보도한 정도야.\n"
                "한국의 20~40대 인스타그램·유튜브 쇼츠 시청자에게 오늘 가장 '핫한' 글로벌 경제 뉴스 1개를 골라.")
        first = ("1. 내 지갑 연결: 한국 시청자의 주식(특히 삼성전자·SK하이닉스·코스피)·환율·기름값·대출 금리·물가·월급 중 하나와 바로 이어지는가. "
                 "한 문장으로 \"그래서 내 돈이 어떻게 되는데?\"에 답할 수 있어야 해. 한국 증시에 직접 영향을 주는 해외 뉴스(반도체, 환율, 미국 금리)가 가장 유리해.\n"
                 "2. 누구나 아는 큰 이름: 유가, 환율, 금리(연준), 엔비디아·애플·테슬라·삼성·AI 빅테크, 비트코인처럼 시청자가 이미 아는 주제가 유리해.")
        if kr_recent < 2:
            first += "\n※ 최근 영상이 미국·해외 기업 위주였어. 비슷한 화제성이면 한국 증시·환율과 이어지는 뉴스를 골라."
    if buzz:
        role += ("\n\n[참고: 오늘 투자자 텔레그램 채널에서 많이 다룬 이슈 (화제성 판단에만 쓰고, 사실 근거로 쓰지 마)]\n"
                 + "\n".join(f"- {b}" for b in buzz[:15]))
    prompt = f"""{role}

[선정 기준 — 위에서부터 중요]
{first}
3. 눈에 띄는 숫자: 급등·급락률, 사상 최고·최저, 금액 등 화면에 크게 띄울 숫자가 있는 뉴스가 유리해.
4. 여러 매체가 동시에 보도한 정도(score).
피해야 할 것: 시장 영향이 불분명한 해외 사건·사고(장애, 파업, 사고 소식만 있는 기사), 개별 기업 홍보성 기사, 칼럼·전망만 있는 기사.
최근에 이미 다룬 주제(중복 금지):
{recent}
[중복 판단 — 엄격하게]
- 제목·숫자가 달라도 같은 사건이나 같은 원인·같은 기업 이야기면 중복이야.
  예: 어제 "엔비디아 실적 앞두고 증시 급락"을 다뤘다면 오늘 "엔비디아 실적 앞두고 다우 폭락"도 중복.
- 최근 3일 안에 다룬 기업·인물(예: 엔비디아, 젠슨 황)이 중심인 뉴스는, 결정적인 새 사실(실적 발표 결과, 공식 발표, 확정된 결정)이 나온 경우에만 골라. 그 외에는 다른 주제를 골라.
- 후속으로 고를 때는 topic에 '무엇이 새로 나왔는지'를 분명히 적어.

후보:
{chr(10).join(lines)}

위 기준으로 1순위부터 3순위까지, 서로 다른 이슈 3개를 골라 (같은 사건을 다룬 후보는 하나만).
JSON으로만 답해: {{"picks": [{{"pick": 번호, "title_ko": "사장님이 고를 때 볼 한국어 한 줄 제목(30자 안팎)",
 "topic": "{'한국어' if focus in ('kr', 're') else '영어'}로 한 줄 주제 요약", "reason": "선정 이유 한 문장(한국어)",
 "kr": 한국 종목·코스피·환율과 직접 이어지면 true 아니면 false}}, ...]}}"""
    res = llm.ask_json(prompt, temperature=0.3)
    raw = res.get("picks") if isinstance(res.get("picks"), list) else [res]
    opts, seen = [], set()
    for o in raw:
        try:
            i = int(o.get("pick", -1))
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(candidates) and i not in seen:
            seen.add(i)
            opts.append({**o, "pick": i, "title_ko": str(o.get("title_ko") or candidates[i]["title"])[:60]})
    if not opts:
        opts = [{"pick": 0, "topic": candidates[0]["title"], "reason": "", "title_ko": candidates[0]["title"][:60]}]
    first = dict(opts[0])
    first["options"] = opts[:3]
    return first["pick"], first


def _query(title):
    """기사 제목 → 같은 주제 기사를 찾을 검색어 (핵심 단어 5~6개)."""
    words = [w for w in re.findall(r"[A-Za-z0-9$%.\-]+|[가-힣]{2,}", title)
             if w.lower() not in news.STOP and len(w) > 1]
    return " ".join(words[:6])


def gather_materials(pool, main_item, limit=8, want=3):
    """선택된 뉴스와 같은 주제의 기사를 모으고 본문을 확보합니다 (팩트체크 근거).
    본문이 want개보다 적으면 가디언 API·구글 뉴스 검색으로 같은 주제 기사를 더 찾아 보강."""
    group = [main_item] + [pool[j] for j in main_item.get("related", [])]
    seen, mats = set(), []
    for it in group:
        if it["link"] in seen:
            continue
        seen.add(it["link"])
        mats.append(it)
        if len(mats) >= 6:
            break
    for m in mats:
        if not m.get("body"):   # 공시·증권사 리서치처럼 본문이 이미 있는 자료는 그대로
            m["body"] = news.fetch_article_text(m["link"])
    have = sum(1 for m in mats if m.get("body"))
    q = _query(main_item["title"])
    if have < want and q:
        extra = news.guardian_search(q) + news.gnews_search(q)
        for it in extra:
            if have >= want or len(mats) >= limit:
                break
            key = re.sub(r"\W+", "", it["title"].lower())[:60]
            if it["link"] in seen or key in {re.sub(r"\W+", "", m["title"].lower())[:60] for m in mats}:
                continue
            seen.add(it["link"])
            if not it.get("body"):
                it["body"] = news.fetch_article_text(it["link"])
            if it.get("body"):
                mats.append(it)
                have += 1
    mats.sort(key=lambda m: (m is not main_item, not m.get("body")))   # 주 기사 먼저, 본문 있는 자료 앞으로
    print(f"  [근거] 자료 {len(mats)}개 중 본문 확보 {have}개: "
          + ", ".join(f"{m['source']}{'✓' if m.get('body') else '✗'}" for m in mats))
    return mats


def write_script(mats, topic, brand, recent=None, focus="global"):
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    wk = "월화수목금토일"[now.weekday()]
    today = now.strftime("%Y년 %m월 %d일") + f" {wk}요일"
    # 다음 거래일 표현 (11/27 금요일 국내 마감에 '내일 장'이라고 한 문제)
    if focus == "us":
        nxt = "다음 주 월요일 밤(한국시간) 미국 장" if now.weekday() >= 5 else "오늘 밤(한국시간) 미국 장"
    else:
        nxt = "다음 주 월요일" if now.weekday() >= 4 else "내일"
    blocks = []
    for i, m in enumerate(mats):
        b = f"[자료 {i+1}] 매체: {m['source']}\n제목: {m['title']}\n요약: {m['summary'] or '-'}"
        if m.get("body"):
            b += f"\n본문 일부: {m['body'][:3500]}"
        blocks.append(b)
    rec = "\n".join(f"- {h.get('title_ko', '')} / {h.get('topic', '')}" for h in (recent or [])[-5:])
    rec_rule = (f"\n최근 며칠 동안 이미 다룬 영상(시청자가 이미 봤음):\n{rec}\n"
                "→ 위 영상에서 이미 말한 배경·설명·숫자를 되풀이하지 마. 겹치는 기업이 나오면 오늘 새로 나온 사실 중심으로 써.\n") if rec else ""
    kr_rule = FORMATS.get(focus, "")
    prompt = f"""너는 '{brand}'라는 인스타그램 경제 릴스 채널의 작가야. 오늘은 {today}이야.
다음 거래일은 '{nxt}'이야. 앞으로 볼 것을 말할 때는 이 표현을 써 (금요일·주말에 '내일 장'이라고 하지 마).
표현 주의: 지수가 자기 자신의 상승·하락을 이끌 수는 없어. "코스피가 지수 상승을 견인했다"처럼 같은 대상을 원인과 결과로 쓰지 마.
지수를 끌어올리거나 끌어내린 건 종목·업종·수급(외국인·기관·개인)으로 말해 (예: "삼성전자와 SK하이닉스가 지수 상승을 이끌었다").
주제: {topic}
{rec_rule}{kr_rule}
아래 자료만 근거로 약 1분 20초(80초 안팎)짜리 한국어 릴스 대본을 써.

[규칙]
0. 제목이 [증권사 의견]인 자료는 증권사의 의견·전망이야. 쓸 때는 반드시 "키움증권은 ~로 봤어요"처럼 출처를 밝히고 사실처럼 단정하지 마.
   [공시] 자료는 회사가 낸 공시라 사실로 써도 돼. 텔레그램 채널 이름은 대본에 절대 쓰지 마. '잠정' 수급 숫자는 확정처럼 쓰지 마.
1. 숫자·날짜·인명·기관명은 자료에 나온 것만 써. 자료에 없는 수치는 절대 지어내지 마.
2. 자료 문장을 번역해서 그대로 옮기지 말고, 쉬운 말로 새로 풀어서 써.
3. 말투는 친근한 존댓말(~요, ~죠). 경제 용어는 한 번 쉽게 풀어줘.
4. 구성: 1번 문장은 3초 안에 멈추게 하는 후킹 → 무슨 일이 있었나 → 왜 이런 일이 생겼나(배경) → 한국/내 지갑에 미치는 영향 → 앞으로 볼 것 → 마지막은 시청자에게 던지는 질문.
   - 길어진 만큼 중간에 지루하지 않게, 3~4문장마다 새 정보(숫자·비교·반전)를 하나씩 넣어.
   - '내 지갑' 부분에는 "그래서 삼성전자·SK하이닉스·코스피·환율·내 계좌는?"에 답하는 문장을 1~2개 꼭 넣어. 자료에 근거가 있는 연결만 숫자와 함께 쓰고, 근거가 없으면 숫자 없이 일반적인 원리로만 말해 (지어내기 금지).
   - 1번 문장에는 자료에 있는 가장 강한 숫자(등락률·금액·최고/최저 기록)를 꼭 넣어. 숫자가 자료에 없을 때만 숫자 없이 써.
   - 1번 문장에는 1번 segment의 number 카드도 함께 넣어서, 영상 첫 화면부터 큰 숫자가 보이게 해.
   - 마지막 질문은 댓글로 답하기 쉬운 양자택일이나 한 단어 답 질문으로. "여러분은", "오늘도 여러분은"으로 시작하지 말고 한국어 어순대로 "주제 + 질문"으로 끝내. 시청자를 부르고 싶으면 끝에 "여러분은 어떻게 생각하세요?"를 붙여 (좋은 예: "앤트로픽 주가, 오를까요 내릴까요?", "달러, 지금 사실 건가요 기다리실 건가요? 여러분은 어떻게 생각하세요?" / 나쁜 예: "오늘도 여러분은 앤트로픽의 주가가 오를까요? 내릴까요?").
5. segments는 12~15개, 각 문장은 25~45자. 전체 합계 500~580자. 같은 내용 반복으로 길이를 채우지 마.
6. 투자 권유(사라/팔아라)는 하지 마.
7. 각 segment의 keywords는 배경 스톡 영상 검색어야. 그 문장 내용을 **눈으로 보이는 구체적인 장면**으로 바꾼 영어 2~3단어.
   좋은 예: "stock exchange screen", "oil refinery", "shipping containers port", "semiconductor factory", "tokyo street night", "bank building", "gas station price", "supermarket shopping".
   나쁜 예(금지): 감정·추상어("tension", "shock", "betrayal", "crisis drama", "success"), 특정 인물 이름, 로고·브랜드명. 담배·흡연, 약물·알약·주사기 등 약품, 술 취한 모습, 선정적·폭력적 장면, 도박처럼 사회 통념에서 벗어나는 장면도 금지(이야기가 담배·제약 회사여도 공장·건물·사무실 같은 장면으로).
8. chart는 이 뉴스와 가장 관련 있는 시세 1개. 아래 목록 중에서 고르고, 맞는 게 없으면 null:
{TICKERS}
9. show_chart는 차트를 보여주기 좋은 segment 1개에만 true.
10. 핵심 숫자가 나오는 segment 2~3개에는 number를 넣어 화면에 큰 숫자 카드로 띄워. value는 자료에 있는 숫자 그대로(예: "4.34%", "1,200억 달러"), 가격과 등락폭이 함께면 value에는 가격만 넣고 change에 등락폭(예: value "4,869.96", change "-7.95%"), label은 10자 내외 설명, dir은 up/down/none. 차트를 보여주는 segment에는 넣지 마.

[자료]
{chr(10).join(blocks)}

JSON으로만 답해:
{{
 "tag": "제목 위 빨간 꼬리표 2~4자 (예: 금리, 환율, 증시, 유가, 반도체, 코인). '속보'라는 말은 절대 쓰지 마",
 "yt_title": "유튜브 쇼츠 제목, 25~40자. 말하듯 쓴 결론형·질문형·경고형 (좋은 예: 앤트로픽 상장 첫날 34%, 지금 사도 될까? / 환율 1,400원 넘으면 내 해외주식은? / 반도체 규제에 20% 폭락, 삼전닉스는 괜찮을까?). [증시]·[반도체] 같은 분류 꼬리표로 시작하지 말고 [ ] 기호는 쓰지 마. 자료에 숫자가 있으면 가장 강한 숫자 1개를 넣어. '속보', '충격', '??' 같은 과장 금지",
 "title_tags": ["제목 끝에 붙일 해시태그 정확히 3개: 핵심 기업·종목명 또는 지표 1~2개 + 분야 1개 (예: #삼성전자, #미국주식, #경제뉴스)"],
 "hook_title": "화면 위에 고정할 제목, 18자 이내. 오늘 주제 키워드(핵심 기업·제품·나라 이름 등)를 꼭 넣고, 가장 중요한 단어 하나를 [ ]로 감싸 강조. 자료에 숫자가 있으면 숫자를 넣고, 내 돈과의 연결이 보이게 (좋은 예: 유가 [8% 급락], 기름값 내려가나 / 엔비디아 [4% 급락]). '??', '먹통', '마비'처럼 자료보다 과장된 표현은 금지",
 "segments": [{{"text": "내레이션 문장", "keywords": "english keywords", "show_chart": false,
               "number": null 또는 {{"value": "4.34%", "label": "엔비디아 주가 하락", "dir": "down"}}}}],
 "chart": {{"ticker": "^GSPC", "label": "S&P 500 · 최근 1개월"}},
 "key_facts": ["대본에 쓴 숫자와 그 출처 매체 (검수용)"],
 "caption": "인스타 캡션 본문 3~5줄 (이모지 약간)",
 "hashtags": ["#경제뉴스", "#글로벌경제"]
}}"""
    data = llm.ask_json(prompt, temperature=0.7)
    return normalize(data, max_segs=16)


def polish_flow(sc, outro=""):
    """팩트체크 뒤 원고 흐름 검수: 고치거나 뺀 문장 때문에 끊긴 연결, 특히 마지막 질문과 마무리 멘트로
    넘어가는 부분을 자연스럽게 다듬음. 사실·숫자는 바꾸지 않고, 바뀌면 원래 문장을 그대로 둠."""
    from .factcheck import ko_numbers
    segs = sc["segments"]
    if len(segs) < 3:
        return sc
    lines = json.dumps([x["text"] for x in segs], ensure_ascii=False, indent=0)
    prompt = f"""너는 경제 릴스 원고 편집자야. 아래 [원고]는 내레이션 문장 목록이고, 끝에 마무리 멘트 "{outro}"가 붙어.
일부 문장은 팩트체크로 고쳐지거나 빠져서 흐름이 끊겼을 수 있어. 소리 내어 읽었을 때 자연스럽게 이어지도록 다듬어.

[규칙]
- 문장 수와 순서는 그대로. 입력 배열과 같은 길이·같은 순서의 배열로 돌려줘.
- 문장 앞에 번호(1. 2. 등)나 기호를 붙이지 마.
- 사실·숫자·인명·기관명은 절대 바꾸거나 더하거나 빼지 마. 바꿀 수 있는 건 접속어, 문장 끝맺음, 앞뒤 연결 표현, 어순뿐이야.
- 같은 말 반복이나 앞 문장과 어색하게 부딪치는 부분을 고쳐.
- 마지막 문장은 시청자에게 던지는 질문이어야 해. 바로 앞 문장 내용에서 자연스럽게 이어지고, 이 뉴스와 직접 관련 있고,
  댓글로 답하기 쉬운 양자택일이나 한 단어 답 질문으로, 물음표로 끝내. 질문 뒤에 마무리 멘트가 바로 이어져도 어색하지 않게.
  "여러분은", "오늘도 여러분은"으로 시작하지 말고 한국어 어순대로 "주제 + 질문"으로 끝내. 시청자를 부르고 싶으면 끝에 "여러분은 어떻게 생각하세요?"를 붙여 (좋은 예: "앤트로픽 주가, 오를까요 내릴까요?", "달러, 지금 사실 건가요 기다리실 건가요? 여러분은 어떻게 생각하세요?" / 나쁜 예: "오늘도 여러분은 앤트로픽의 주가가 오를까요? 내릴까요?").
- 투자 권유(사라/팔아라)는 하지 마. 말투는 친근한 존댓말(~요, ~죠). 각 문장 45자 이내.
- 고칠 게 없으면 그대로 돌려줘.

[원고 (JSON 배열)]
{lines}

JSON으로만: {{"segments": ["첫 문장", "둘째 문장", ...], "changed": [바꾼 문장 순서(0부터)]}}"""
    try:
        data = llm.ask_json(prompt, temperature=0.3)
        out = [str(t).strip() for t in data.get("segments", [])]
    except Exception as e:
        print(f"  [원고 검수] 건너뜀: {e}")
        return sc
    if len(out) != len(segs):
        print(f"  [원고 검수] 문장 수가 달라 적용 안 함 ({len(segs)}→{len(out)})")
        return sc
    nums = lambda t: sorted(round(v, 2) for v, _, _ in ko_numbers(t))
    digits = lambda t: re.findall(r"\d+", t)
    changed = []
    for i, t in enumerate(out):
        if not re.match(r"\s*\d{1,3}\s*[.)]\s", segs[i]["text"]):
            t = re.sub(r"^\s*\d{1,3}\s*[.)]\s*", "", t)   # 검수 AI가 붙인 줄 번호 제거
        if not t or t == segs[i]["text"]:
            continue
        if nums(t) != nums(segs[i]["text"]) or digits(t) != digits(segs[i]["text"]) or len(t) > 60:
            print(f"  [원고 검수] {i}번 문장은 숫자·길이가 달라져 원래대로 둠")
            continue
        segs[i]["text"] = t
        changed.append(i)
    if not segs[-1]["text"].rstrip().endswith("?"):
        print("  [원고 검수] ⚠️ 마지막 문장이 질문이 아니에요")
    print(f"  [원고 검수] 다듬은 문장 {len(changed)}개: {changed}")
    return sc


def _seg_lists(sc):
    """대본 안의 모든 내레이션 문장 목록 (릴스: segments / 장편: intro + 챕터별 segments)."""
    lists = [sc.get("segments"), sc.get("intro"), sc.get("outro")]
    lists += [c.get("segments") for c in sc.get("chapters") or []]
    return [l for l in lists if isinstance(l, list) and l and isinstance(l[0], dict)]


def proofread(sc):
    """자막 맞춤법·오타 검수: 철자, 띄어쓰기, 조사, 오타만 고침. 숫자·사실·표현은 그대로.
    고친 내역은 sc['proofread'] = [(전, 후), ...] 로 남겨 텔레그램에 함께 보냄."""
    import difflib
    from .factcheck import ko_numbers
    segs = [s for l in _seg_lists(sc) for s in l]
    sc["proofread"] = []
    if not segs:
        return sc
    lines = json.dumps([s["text"] for s in segs], ensure_ascii=False, indent=0)
    prompt = f"""너는 한국어 방송 자막 교정 담당이야. 아래 문장들은 영상 자막으로 그대로 화면에 나가.
맞춤법·띄어쓰기·오타·잘못된 조사·어색하게 깨진 글자만 고쳐.

[규칙]
- 문장 수와 순서는 그대로. 입력 배열과 같은 길이·같은 순서의 배열로 돌려줘.
- 문장 앞에 번호(1. 2. 등)나 기호를 붙이지 마.
- 내용·표현·말투·어순은 바꾸지 마. 더 좋은 표현으로 바꾸는 것도 금지. 틀린 것만 고쳐.
- 숫자·단위·날짜·인명·기업명·기관명은 절대 바꾸지 마. 단, 같은 회사·사람 이름을 문장마다 다르게 쓴 경우(예: 엔비디아/앤비디아)는 흔히 쓰는 한국어 표기 하나로 맞춰.
- 영어 약어(AI, CEO 등)는 그대로.
- 고칠 게 없으면 그대로 돌려줘.

[자막 (JSON 배열)]
{lines}

JSON으로만: {{"segments": ["첫 문장", "둘째 문장", ...]}}"""
    try:
        out = [str(t).strip() for t in llm.ask_json(prompt, temperature=0.1).get("segments", [])]
    except Exception as e:
        print(f"  [맞춤법] 건너뜀: {e}")
        return sc
    if len(out) != len(segs):
        print(f"  [맞춤법] 문장 수가 달라 적용 안 함 ({len(segs)}→{len(out)})")
        return sc
    nums = lambda t: sorted(round(v, 2) for v, _, _ in ko_numbers(t))
    digits = lambda t: re.findall(r"\d+", t)     # 연도·작은 숫자까지 글자 그대로 비교 (1993→3993 방지)
    for s, t in zip(segs, out):
        old = s["text"]
        if not re.match(r"\s*\d{1,3}\s*[.)]\s", old):
            t = re.sub(r"^\s*\d{1,3}\s*[.)]\s*", "", t)   # 교정 AI가 붙인 줄 번호 제거
        if not t or t == old:
            continue
        if digits(t) != digits(old):
            print(f"  [맞춤법] 숫자가 달라져 원래대로 둠: {old} → {t}")
            continue
        ratio = difflib.SequenceMatcher(None, old.replace(" ", ""), t.replace(" ", "")).ratio()
        if nums(t) != nums(old) or ratio < 0.8 or abs(len(t) - len(old)) > 6:
            print(f"  [맞춤법] 바뀐 폭이 커서 원래대로 둠: {old} → {t}")
            continue
        s["text"] = t
        sc["proofread"].append((old, t))
    print(f"  [맞춤법] 고친 문장 {len(sc['proofread'])}개")
    for a, b in sc["proofread"]:
        print(f"    {a} → {b}")
    return sc


def proofread_summary(sc):
    fixes = sc.get("proofread")
    if fixes is None:
        return ""
    if not fixes:
        return "✏️ 맞춤법 검수: 고칠 곳 없음"
    return "✏️ 맞춤법 검수 " + f"{len(fixes)}곳 고침\n" + "\n".join(f"- {a} → {b}" for a, b in fixes[:12])


def fix_question(t):
    """마지막 질문 어순 다듬기 (사용자 요청): 앞머리 '(오늘도) 여러분은'을 빼고,
    '오를까요? 내릴까요?'처럼 둘로 끊긴 양자택일은 한 물음으로 합침."""
    t0 = t
    t = re.sub(r"^\s*(오늘도\s*)?여러분(은|도|께서는)\s*,?\s*", "", t)
    t = re.sub(r"\?\s+(?=\S+요\?$)", " ", t)          # "오를까요? 내릴까요?" → "오를까요 내릴까요?"
    if t != t0:
        print(f"  [마지막 질문] 어순 다듬음: {t0} → {t}")
    return t or t0


def add_outro(sc, text):
    """매일 같은 마무리 멘트를 붙여 '내일도 오는 채널'이라는 인상을 만듭니다."""
    text = (text or "").strip()
    last = sc["segments"][-1] if sc["segments"] else None
    if last and last["text"].rstrip().endswith("?") and last["text"] != text:
        last["text"] = fix_question(last["text"])
    if text and not any(s["text"] == text for s in sc["segments"]):
        sc["question"] = sc["segments"][-1]["text"]
        sc["segments"].append({"text": text, "keywords": "city sunrise skyline", "show_chart": False, "number": None})
    return sc


CHANGE_RE = re.compile(r"^(.*?\S)\s*[\(\[,/]?\s*([+\-−▲▼]\s*\d[\d,]*\.?\d*\s*(?:%p|%|bp|원|달러|포인트|p)?)\s*[\)\]]?\s*$")


def _number(n):
    """숫자 카드: value(가격·수치)와 change(등락폭)를 나눠 둠 → 카드에서 두 줄로 표시 (뒷자리 잘림 방지)."""
    if not isinstance(n, dict) or not str(n.get("value", "")).strip():
        return None
    d = str(n.get("dir", "none")).lower()
    value, change = str(n["value"]).strip(), str(n.get("change") or "").strip()
    m = CHANGE_RE.match(value)
    if not change and m and re.search(r"\d", m.group(1)):
        value, change = m.group(1).strip(" ,/("), m.group(2).replace(" ", "")
    if change and change.lstrip("+-−▲▼ ") == value.lstrip("+-−▲▼ "):   # 같은 숫자를 두 번 쓰지 않음 (11/29 '▼5.21% / -5.21%')
        change = ""
    return {"value": value[:18], "change": change[:12], "label": str(n.get("label", "")).strip()[:18],
            "dir": d if d in ("up", "down") else "none"}


def kw_text(kw):
    """배경 검색어를 문자열 하나로: AI가 ['a b', 'c d'] 목록으로 주면 첫 번째 (11/24 국내 마감: 목록째 검색돼 6문장이 영상 없음)."""
    if isinstance(kw, (list, tuple)):
        kw = next((str(k) for k in kw if str(k).strip()), "")
    kw = str(kw or "").strip()
    if kw.startswith("[") and kw.endswith("]"):
        import ast
        try:
            v = ast.literal_eval(kw)
            if isinstance(v, (list, tuple)) and v:
                kw = str(v[0])
        except Exception:
            kw = kw.strip("[]").split(",")[0].strip(" '\"")
    return (kw or "stock market")[:60]


def norm_segments(items):
    segs = []
    for s in items or []:
        if isinstance(s, str):   # 가벼운 모델이 문장만 문자열로 돌려줄 때
            s = {"text": s}
        if not isinstance(s, dict):
            continue
        text = re.sub(r"^\s*\d{1,2}\s*[.)]\s+", "", str(s.get("text", ""))).strip()   # AI가 붙인 줄 번호 제거
        if text:
            segs.append({"text": text,
                         "keywords": kw_text(s.get("keywords")),
                         "show_chart": bool(s.get("show_chart")),
                         "number": _number(s.get("number"))})
    return segs


def _no_sokbo(text):
    """제목·꼬리표에서 '속보' 문구를 뺀다 (사용자 요청)."""
    t = re.sub(r"[\[\(【]?\s*속보\s*[\]\)】]?\s*[:：·|]?", "", str(text or ""))
    return re.sub(r"\s{2,}", " ", t).strip()


def normalize(data, max_segs=9):
    segs = norm_segments(data.get("segments", []))
    if len(segs) < 3:
        raise ValueError("대본 문장이 너무 적습니다: " + str(data)[:300])
    chart = data.get("chart") or {}
    if not isinstance(chart, dict) or not chart.get("ticker"):
        chart = None
    tags = [t if str(t).startswith("#") else "#" + str(t) for t in data.get("hashtags", [])][:10]
    return {
        "yt_title": clean_yt_title(data.get("yt_title")),
        "title_tags": clean_title_tags(data.get("title_tags")),
        "tag": _no_sokbo(data.get("tag"))[:6],
        "hook_title": (_no_sokbo(data.get("hook_title")) or segs[0]["text"])[:30],
        "segments": segs[:max_segs],
        "chart": chart,
        "key_facts": data.get("key_facts", []),
        "caption": str(data.get("caption", "")).strip(),
        "hashtags": tags or ["#경제뉴스", "#글로벌경제"],
    }


def clean_yt_title(t):
    """유튜브 제목 정리: 앞머리 분류 꼬리표([증시] 등)와 [ ] 기호, '속보'를 뺌 (2026-11-21 채널 진단: 라벨형 제목 → 말하듯 쓴 제목)."""
    t = _no_sokbo(t)
    t = re.sub(r"^\s*\[[^\]]{1,6}\]\s*", "", t)
    t = re.sub(r"[\[\]]", "", t)
    t = re.sub(r"\s+#\S+", "", t)            # 제목 안 해시태그는 title_tags로 따로 붙임
    return re.sub(r"\s{2,}", " ", t).strip()[:60]


def clean_title_tags(tags):
    out = []
    for x in tags or []:
        x = re.sub(r"[^\w가-힣]", "", str(x))
        if x and ("#" + x) not in out:
            out.append("#" + x[:12])
    return out[:3]


def youtube_title(sc_like, fallback, extra_tags=()):
    """유튜브 쇼츠 제목 = 말하듯 쓴 제목 + 해시태그 3개 (100자 이내)."""
    base = clean_yt_title(sc_like.get("yt_title")) or clean_yt_title(fallback)
    tags = list(dict.fromkeys(list(sc_like.get("title_tags") or []) + list(extra_tags)))[:3]
    title = base
    for tg in tags:
        if len(title) + 1 + len(tg) > 100:
            break
        title += " " + tg
    return title[:100]


def headline_list(mats, n=4):
    """근거 기사 헤드라인 카드용: [{"ko", "orig", "source", "date"}]. 영어 제목은 한국어로 짧게 옮김."""
    items, seen = [], set()
    for m in mats:
        t = (m.get("title") or "").strip()
        if not t or t.startswith("[") or t.lower() in seen:
            continue
        seen.add(t.lower())
        pub = m.get("published")
        items.append({"orig": t[:160], "source": (m.get("source") or "").strip(),
                      "date": pub.strftime("%Y-%m-%d") if hasattr(pub, "strftime") else ""})
        if len(items) >= n:
            break
    if not items:
        return []
    prompt = ("아래 뉴스 헤드라인을 영상 화면용 한국어 신문 헤드라인으로 만들어. 영어면 짧게(40자 이내) 옮기고, "
              "한국어면 그대로 써(필요하면 40자 이내로만 다듬기). 뜻을 더하거나 빼지 마. 가장 중요한 단어 하나를 [ ]로 감싸.\n"
              "화면에서 두 줄로 나눌 자리에 ' / '를 한 번 넣어. 의미가 끊기지 않는 자리(쉼표 뒤, 주어부와 서술부 사이 등)로, "
              "두 줄 길이가 비슷하게. 짧아서 한 줄이면 넣지 마. "
              "한 덩어리 말(예: '원격접속 통제', 'AI 칩 수출', '역대 최대')은 절대 가르지 마. 각 줄은 6자 이상.\n"
              "나쁜 예: 'SK하이닉스, HBM4 양산 / 앞당긴다' (서술어만 혼자 떨어짐), '미국, AI 기술 원격접속 / 통제 강화' (한 덩어리를 가름)\n"
              "좋은 예: 'SK하이닉스, / HBM4 [양산] 앞당긴다', '미국, / AI 칩 원격접속 [통제] 강화'\n"
              + "\n".join(f"{i}. {h['orig']}" for i, h in enumerate(items))
              + '\nJSON으로만: {"ko": {"번호": "헤드라인"}}')
    ko = {}
    try:
        ko = {int(k): str(v).strip() for k, v in (llm.ask_json(prompt, temperature=0.2).get("ko") or {}).items()}
    except Exception as e:
        print(f"  [헤드라인] 다듬기 건너뜀: {e}")
    for i, h in enumerate(items):
        h["ko"] = ko.get(i) or h["orig"]
        if re.search(r"[가-힣]", h["orig"]) or h["ko"] == h["orig"]:
            h["orig"] = ""     # 한국어 기사(또는 번역 실패)는 원문을 두 번 쓰지 않음
    print("  [헤드라인] " + " / ".join(f"{h['source']}: {h['ko']}" for h in items))
    return items


# 📅(달력)·🗓은 그림 안에 "July 17"이 찍혀 있어 제외 (11/29 이슈 뒷담화)
POINT_EMOJI = "📈📉💵💰🏦🏭🚗🔋🚢🛢️⛽🌏🇺🇸🇨🇳🇰🇷📦⏰🔍💡⚖️🤝🏛️💻📱🧠⚠️🔥❄️🎯🛒🏠✈️⚡"


def keypoints(texts, topic=""):
    """관련 영상이 없는 문장 → 화면 카드용 요약 [{"key", "sub", "emoji"}] (문장을 그대로 옮기지 않음, 사용자 요청 11/24)."""
    if not texts:
        return []
    prompt = (f"아래는 경제 영상 내레이션 문장들이야(주제: {topic}). 자막으로 이미 나가니까, 화면 가운데 카드에는 "
              "문장을 그대로 쓰지 말고 핵심만 요약해.\n"
              "- key: 핵심 키워드나 요약 12자 이내. 가장 중요한 단어 하나를 [ ]로 감싸. 예: '[관세] 25% 부과', '반도체 [수출] 회복'\n"
              "- sub: 보조 설명 22자 이내 (문장의 다른 표현으로, 그대로 복사 금지). 없으면 \"\"\n"
              f"- emoji: 내용에 맞는 아이콘 하나, 이 중에서만: {POINT_EMOJI}\n"
              "- 숫자는 그 문장에 있는 것만. 새 사실 추가 금지.\n"
              + "\n".join(f"{i}. {t}" for i, t in enumerate(texts))
              + '\nJSON으로만: {"cards": [{"i": 0, "key": "...", "sub": "...", "emoji": "..."}]}')
    out = [{"key": "", "sub": "", "emoji": ""} for _ in texts]
    try:
        data = llm.ask_json(prompt, temperature=0.3)
        for c in (data.get("cards") if isinstance(data, dict) else data) or []:
            i = int(c.get("i", -1))
            if 0 <= i < len(texts):
                digits = lambda t: set(re.findall(r"\d+", t))
                key, sub = str(c.get("key", "")).strip()[:24], str(c.get("sub", "")).strip()[:36]
                if not digits(key + sub) <= digits(texts[i]):     # 문장에 없는 숫자가 끼면 숫자 없는 요약으로
                    key, sub = re.sub(r"[\d.,%]+", "", key).strip(), ""
                em = str(c.get("emoji", "")).strip()
                out[i] = {"key": key, "sub": sub, "emoji": em if em and em in POINT_EMOJI else ""}
    except Exception as e:
        print(f"  [요약 카드] AI 요약 실패: {e}")
    return out
