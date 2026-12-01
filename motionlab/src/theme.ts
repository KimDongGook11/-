// 경제원픽 모션 그래픽 테마 — 색·글꼴·움직임의 기준은 전부 여기서만 (컴포넌트에 직접 쓰지 않음)
import { Easing } from "remotion";

export const theme = {
  colors: {
    bg: "#0A0E18", // 남색 바탕 (기존 카드와 같은 색)
    bgAlt: "#121A2B",
    hero: "#FFD60A", // 노랑 — 한 화면에 강조 하나만
    up: "#FF4D5A", // 한국식: 상승 빨강
    down: "#4D8DFF", // 하락 파랑
    text: "#F4F4F5",
    textDim: "rgba(255,255,255,0.72)",
    line: "rgba(255,214,10,0.35)",
    glow: "rgba(255,214,10,0.45)",
    paper: "#FAF8F2",
  },
  font: "Pretendard, 'Noto Sans CJK KR', sans-serif",
  ease: {
    out: Easing.bezier(0.16, 1, 0.3, 1), // 등장
    inOut: Easing.bezier(0.83, 0, 0.17, 1), // 이동
    in: Easing.bezier(0.7, 0, 0.84, 0), // 퇴장
  },
  spring: {
    snappy: { damping: 14, stiffness: 160, mass: 0.6 },
    smooth: { damping: 20, stiffness: 90, mass: 1 },
    bouncy: { damping: 11, stiffness: 170, mass: 0.7 },
  },
} as const;

export const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
