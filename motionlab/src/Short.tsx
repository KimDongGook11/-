// 경제원픽 세로 쇼츠 전체 화면 (1080×1920) — 배경 영상 없이 화면 전체를 모션 그래픽으로 (2026-12-01 사용자 결정)
// 층(아래→위): 배경(움직이는 빛 + 격자) → 상단 제목 → 가운데 장면(Card: 숫자·타일·막대·계기판·헤드라인·핵심 문구)
//            → 말에 맞춘 자막 → 출처·진행 바 → 색 보정 → 필름 입자·비네트
// 처음 HOOK초는 큰 제목 인트로, 마지막 OUTRO초는 구독 아웃트로. 내레이션·효과음은 props로 받은 파일.
import React from "react";
import "pretendard/dist/web/static/pretendard.css";
import { AbsoluteFill, Audio, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Card, Scene } from "./Card";
import { theme, clamp } from "./theme";

const C = theme.colors;

export type Word = [number, number, string, number]; // [시작초, 끝초, 단어, 문장번호]
export type ShortProps = {
  total: number; hook: number; outro: number;
  title: string; tag: string; series: string; date: string; brand: string;
  card?: { kw: string; hit?: string; sub?: string }; // 화면 제목 = 키워드 카드 (주제어 / 핵심 숫자 / 보조)
  scenes: Scene[]; words: Word[]; sources: string[];
  question?: string; slogan?: string;
  audio?: string; sfx?: string; bgm?: string;
};

const sec = (s: number, fps: number) => Math.round(s * fps);

// [대괄호] 부분만 강조색
const Hl: React.FC<{ t: string; color?: string }> = ({ t, color = C.hero }) => (
  <>{t.split(/(\[[^\]]+\])/).filter(Boolean).map((p, i) =>
    p.startsWith("[") ? <span key={i} style={{ color }}>{p.slice(1, -1)}</span> : <span key={i}>{p}</span>)}</>
);

// ① 배경: 천천히 움직이는 빛 두 개 + 은은한 격자 (단색 배경 금지)
const BgMesh: React.FC = () => {
  const f = useCurrentFrame();
  const d1 = Math.sin(f / 55) * 60, d2 = Math.cos(f / 70) * 50;
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      <div style={{ position: "absolute", width: 1300, height: 1300, borderRadius: "50%", top: -520, left: -380 + d1, filter: "blur(60px)",
        background: `radial-gradient(circle, ${C.hero}22, transparent 62%)` }} />
      <div style={{ position: "absolute", width: 1100, height: 1100, borderRadius: "50%", bottom: -480, right: -360 - d2, filter: "blur(70px)",
        background: `radial-gradient(circle, ${C.down}26, transparent 65%)` }} />
      <AbsoluteFill style={{ backgroundImage: "linear-gradient(rgba(255,255,255,0.035) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.035) 1px, transparent 1px)",
        backgroundSize: "54px 54px", transform: `translateY(${(f * 0.25) % 54}px)` }} />
    </AbsoluteFill>
  );
};

// ④ 색 보정 ⑤ 입자·비네트 (맨 위)
const Grade: React.FC = () => (
  <AbsoluteFill style={{ pointerEvents: "none" }}>
    <AbsoluteFill style={{ backgroundColor: C.hero, mixBlendMode: "soft-light", opacity: 0.06 }} />
    <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(0,0,0,0.25), transparent 22%, transparent 80%, rgba(0,0,0,0.35))" }} />
  </AbsoluteFill>
);
const Grain: React.FC = () => {
  const f = useCurrentFrame();
  const noise = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/%3E%3C/filter%3E%3Crect width='220' height='220' filter='url(%23n)' opacity='0.5'/%3E%3C/svg%3E")`;
  return <AbsoluteFill style={{ pointerEvents: "none", backgroundImage: noise, backgroundSize: "220px",
    backgroundPosition: `${(f * 7) % 220}px ${(f * 13) % 220}px`, opacity: 0.07, mixBlendMode: "overlay" }} />;
};
const Vignette: React.FC = () => (
  <AbsoluteFill style={{ pointerEvents: "none", background: "radial-gradient(ellipse at center, transparent 58%, rgba(0,0,0,0.38) 100%)" }} />
);

const cardOf = (p: ShortProps) => p.card && p.card.kw ? p.card
  : { kw: p.title.replace(/[\[\]]/g, ""), hit: "", sub: "" };

// 인트로: 꼬리표 → 주제어 → 핵심 숫자(가장 크게, 노랑) → 보조, 각자 차례로. 끝에서 빠르게 퇴장
const Intro: React.FC<{ p: ShortProps; len: number }> = ({ p, len }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const c = cardOf(p);
  const pill = spring({ frame: f, fps, config: theme.spring.bouncy });
  const a = spring({ frame: f - 3, fps, config: theme.spring.snappy });
  const b = spring({ frame: f - 8, fps, config: theme.spring.bouncy });
  const d = spring({ frame: f - 13, fps, config: theme.spring.smooth });
  const out = interpolate(f, [len - 9, len - 1], [0, 1], { ...clamp, easing: theme.ease.in });
  const hitSize = (c.hit || "").length > 7 ? 150 : 190;
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", padding: "0 70px", fontFamily: theme.font, textAlign: "center",
      opacity: 1 - out, transform: `scale(${1 + out * 0.08})` }}>
      <div style={{ background: C.hero, color: "#111", fontSize: 44, fontWeight: 900, padding: "10px 32px", borderRadius: 999,
        transform: `scale(${0.4 + 0.6 * pill})`, opacity: pill, marginBottom: 40 }}>{p.tag}</div>
      <div style={{ color: C.text, fontSize: c.hit ? 110 : 150, fontWeight: 900, letterSpacing: -3, lineHeight: 1.05, wordBreak: "keep-all",
        opacity: a, transform: `translateY(${interpolate(a, [0, 1], [50, 0])}px)` }}>{c.kw}</div>
      {c.hit ? <div style={{ color: C.hero, fontSize: hitSize, fontWeight: 900, letterSpacing: -6, lineHeight: 1.05, marginTop: 6, whiteSpace: "nowrap",
        opacity: b, transform: `scale(${interpolate(b, [0, 1], [0.6, 1])})`, textShadow: `0 0 60px ${C.glow}` }}>{c.hit}</div> : null}
      {c.sub ? <div style={{ color: C.textDim, fontSize: 64, fontWeight: 800, marginTop: 18, letterSpacing: -1,
        opacity: d, transform: `translateY(${interpolate(d, [0, 1], [24, 0])}px)` }}>{c.sub}</div> : null}
      <div style={{ marginTop: 40, color: "rgba(255,255,255,0.5)", fontSize: 34, fontWeight: 700,
        opacity: interpolate(f, [14, 24], [0, 1], { ...clamp, easing: theme.ease.out }) }}>{p.date}</div>
    </AbsoluteFill>
  );
};

// 상단 고정: 꼬리표·날짜 줄 + 키워드 제목 한 줄 (주제어 · 핵심 숫자 · 보조). 인트로가 끝나면 위에서 내려옴
const Header: React.FC<{ p: ShortProps }> = ({ p }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const c = cardOf(p);
  const s = spring({ frame: f, fps, config: theme.spring.smooth });
  const breathe = Math.sin(f / 30) * 2;
  const long = (c.kw + (c.hit || "") + (c.sub || "")).length > 16;
  return (
    <div style={{ position: "absolute", left: 80, right: 80, top: 200, fontFamily: theme.font,
      opacity: s, transform: `translateY(${interpolate(s, [0, 1], [-40, 0]) + breathe}px)` }}>
      <div style={{ display: "flex", alignItems: "center", gap: 18, marginBottom: 16 }}>
        <div style={{ background: C.up, color: "#fff", fontSize: 32, fontWeight: 900, padding: "6px 20px", borderRadius: 10 }}>{p.tag}</div>
        <div style={{ color: C.textDim, fontSize: 32, fontWeight: 700 }}>{p.series} · {p.date}</div>
      </div>
      <div style={{ display: "flex", alignItems: "baseline", flexWrap: "wrap", columnGap: 22, rowGap: 0, fontWeight: 900, letterSpacing: -2, lineHeight: 1.1 }}>
        <span style={{ color: C.text, fontSize: long ? 76 : 88 }}>{c.kw}</span>
        {c.hit ? <span style={{ color: C.hero, fontSize: long ? 76 : 88 }}>{c.hit}</span> : null}
        {c.sub ? <span style={{ color: C.textDim, fontSize: long ? 52 : 58, fontWeight: 800 }}>{c.sub}</span> : null}
      </div>
    </div>
  );
};

// 말에 맞춘 자막: 한 문장 안에서 2~4단어씩 묶어 보여 주고, 지금 말하는 단어만 노랑
type Page = { start: number; end: number; words: Word[] };
const pages = (words: Word[]): Page[] => {
  const out: Page[] = [];
  let cur: Word[] = [];
  const push = () => { if (cur.length) out.push({ start: cur[0][0], end: cur[cur.length - 1][1], words: cur }); cur = []; };
  for (const w of words) {
    const len = cur.reduce((a, x) => a + x[2].length, 0);
    if (cur.length && (cur[0][3] !== w[3] || cur.length >= 4 || len + w[2].length > 15)) push();
    cur.push(w);
  }
  push();
  for (let i = 0; i < out.length - 1; i++) out[i].end = Math.min(Math.max(out[i].end, out[i + 1].start - 0.05), out[i + 1].start);
  return out;
};
const Captions: React.FC<{ words: Word[]; from: number; until: number }> = ({ words, from, until }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = f / fps;
  const ps = pages(words.filter((w) => w[0] < until));
  const pg = ps.find((x) => t >= x.start && t < x.end + 0.08);
  if (!pg || t < from || t >= until) return null;
  const pf = sec(pg.start, fps);
  const s = spring({ frame: f - pf, fps, config: theme.spring.snappy });
  return (
    <div style={{ position: "absolute", left: 60, right: 60, top: 1390, display: "flex", justifyContent: "center", flexWrap: "wrap",
      columnGap: 18, fontFamily: theme.font, opacity: s, transform: `translateY(${interpolate(s, [0, 1], [24, 0])}px) scale(${interpolate(s, [0, 1], [0.94, 1])})` }}>
      {pg.words.map((w, i) => {
        const on = t >= w[0] && t < w[1] + 0.05;
        return <span key={i} style={{ fontSize: 76, fontWeight: 900, letterSpacing: -1.5, color: on ? C.hero : C.text,
          WebkitTextStroke: "2px rgba(0,0,0,0.55)", textShadow: "0 6px 18px rgba(0,0,0,0.6)" }}>{w[2]}</span>;
      })}
    </div>
  );
};

// 출처 + 진행 바
const Footer: React.FC<{ sources: string[]; total: number }> = ({ sources, total }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = Math.min(1, f / (total * fps));
  return (
    <div style={{ position: "absolute", left: 80, right: 80, top: 1600, fontFamily: theme.font }}>
      <div style={{ height: 8, background: "rgba(255,255,255,0.12)", borderRadius: 8, overflow: "hidden" }}>
        <div style={{ width: `${p * 100}%`, height: "100%", background: "rgba(255,255,255,0.7)", borderRadius: 8 }} />
      </div>
      {sources.length ? <div style={{ marginTop: 16, color: "rgba(255,255,255,0.55)", fontSize: 28, fontWeight: 600 }}>
        출처: {sources.slice(0, 3).join(" · ")}</div> : null}
    </div>
  );
};

// 아웃트로: 브랜드 → 구독 버튼(유일한 강조) → 문구
const Outro: React.FC<{ p: ShortProps }> = ({ p }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const a = spring({ frame: f, fps, config: theme.spring.smooth });
  const b = spring({ frame: f - 6, fps, config: theme.spring.bouncy });
  const c = spring({ frame: f - 11, fps, config: theme.spring.smooth });
  const pulse = 1 + Math.sin(f / 5) * 0.025;
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", fontFamily: theme.font, background: "rgba(10,14,24,0.86)" }}>
      <div style={{ color: C.text, fontSize: 120, fontWeight: 900, letterSpacing: -4, opacity: a,
        transform: `translateY(${interpolate(a, [0, 1], [40, 0])}px) scale(${interpolate(a, [0, 1], [0.92, 1])})` }}>{p.brand}</div>
      <div style={{ marginTop: 40, background: C.hero, color: "#111", fontSize: 58, fontWeight: 900, padding: "18px 64px", borderRadius: 999,
        opacity: b, transform: `scale(${(0.5 + 0.5 * b) * pulse})`, boxShadow: `0 0 60px ${C.glow}` }}>구독하고 내일 또 만나요</div>
      {p.slogan ? <div style={{ marginTop: 36, color: C.textDim, fontSize: 38, fontWeight: 700, opacity: c,
        transform: `translateY(${interpolate(c, [0, 1], [20, 0])}px)` }}>{p.slogan}</div> : null}
    </AbsoluteFill>
  );
};

// 가운데 장면 무대 (920×860, 기존 카드 장면 그대로) — 들어올 때 살짝 떠오름
const Stage: React.FC<{ p: ShortProps; len: number }> = ({ p, len }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: f, fps, config: theme.spring.smooth });
  const out = interpolate(f, [len - 8, len], [0, 1], { ...clamp, easing: theme.ease.in });
  return (
    <div style={{ position: "absolute", left: 80, top: 480, width: 920, height: 860, borderRadius: 36, overflow: "hidden",
      boxShadow: "0 40px 80px -20px rgba(0,0,0,0.7)",
      opacity: s * (1 - out), transform: `translateY(${interpolate(s, [0, 1], [60, 0])}px) scale(${interpolate(s, [0, 1], [0.95, 1]) - out * 0.03})` }}>
      <Card scenes={p.scenes} tag={p.tag} total={p.total} />
    </div>
  );
};

export const Short: React.FC<ShortProps> = (p) => {
  const { fps } = useVideoConfig();
  const hook = sec(p.hook, fps), end = sec(p.total, fps), outro = sec(p.outro, fps);
  const body = Math.max(1, end - outro - hook);
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      <BgMesh />
      <Sequence from={0} durationInFrames={hook}><Intro p={p} len={hook} /></Sequence>
      <Sequence from={hook} durationInFrames={body}>
        <Header p={p} />
        <Stage p={p} len={body} />
      </Sequence>
      <Captions words={p.words} from={p.hook} until={p.total - p.outro} />
      <Sequence from={hook} durationInFrames={body}><Footer sources={p.sources} total={(body) / fps} /></Sequence>
      <Sequence from={end - outro} durationInFrames={outro}><Outro p={p} /></Sequence>
      <Grade />
      <Grain />
      <Vignette />
      {p.audio ? <Audio src={staticFile(p.audio)} /> : null}
      {p.sfx ? <Audio src={staticFile(p.sfx)} volume={0.9} /> : null}
      {p.bgm ? <Audio src={staticFile(p.bgm)} volume={0.12} /> : null}
    </AbsoluteFill>
  );
};
