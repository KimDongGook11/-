// 시험 렌더용 예시 (실제 제작에서는 파이썬이 props 파일을 넘김)
import { ShortProps } from "./Short";

const W = (t: number, s: string, seg: number): [number, number, string, number][] => {
  let x = t;
  return s.split(" ").map((w) => { const a = x; x += 0.32 + w.length * 0.06; return [a, x - 0.04, w, seg]; });
};
export const shortSample: ShortProps = {
  total: 16, hook: 1.3, outro: 1.6,
  title: "코스피 [6% 폭등] 5,221 마감", card: { kw: "코스피", hit: "+6% 폭등", sub: "5,221 마감" }, tag: "국내 증시", series: "국내 증시 마감", date: "12월 1일 (월)", brand: "경제원픽",
  sources: ["Yahoo Finance", "연합뉴스", "DART 공시"], slogan: "평일 오후 5시 국내 증시 정리",
  scenes: [
    { type: "counter", from: 0, to: 4.2, label: "코스피 종가", value: "5,221.40", change: "+6.02%", dir: "up" },
    { type: "bars", from: 4.2, to: 8.4, title: "대형주 상승률", items: [
      { name: "SK하이닉스", value: "9.81%", dir: "up", pct: 9.81, at: 0.3 }, { name: "삼성전자", value: "7.12%", dir: "up", pct: 7.12, at: 0.9 },
      { name: "현대차", value: "3.40%", dir: "up", pct: 3.4, at: 1.5 }] },
    { type: "point", from: 8.4, to: 13.1, key: "증안펀드 [10조] 투입", sub: "오늘의 핵심" },
  ],
  words: [
    ...W(1.4, "코스피가 오늘 6% 넘게 뛰며 5,221에 마감했어요.", 0),
    ...W(5.6, "SK하이닉스는 9.8%, 삼성전자는 7.1% 올랐죠.", 1),
    ...W(9.8, "정부가 증안펀드 10조 원을 넣기로 한 게 컸어요.", 2),
  ],
};
