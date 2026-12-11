/** Pure timeline logic for the Clip Studio (no React): layout, editing operations, caption remapping, EDL export. */
export type Crop = { x: number; y: number; w: number; h: number };
export type AssetRef = { id: number; name: string; duration: number; width?: number | null; height?: number | null };
export type VClip = { id: number; asset: AssetRef; start: number; end: number; speed: number; volume: number; fadeIn: number; fadeOut: number; crop: Crop | null };
export type SClip = { id: number; asset: AssetRef; start: number; end: number; at: number; volume: number; fadeIn: number; fadeOut: number; lane: 0 | 1; duck: boolean };
export type Word = { start: number; end: number; word: string };
export type CCue = { id: number; start: number; end: number; text: string; words?: Word[] };
export type Marker = { id: number; t: number; label: string };
export type Doc = { v: VClip[]; s: SClip[]; cues: CCue[]; markers: Marker[] };

export const MIN_LEN = 0.1;
export const emptyDoc = (): Doc => ({ v: [], s: [], cues: [], markers: [] });
let ID = Date.now() % 1_000_000;
export const nid = () => ++ID;
const clamp = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x));
const r3 = (x: number) => Math.round(x * 1000) / 1000;

export const vDur = (c: VClip) => (c.end - c.start) / c.speed;
export type Placed = { clip: VClip; t0: number; t1: number };
export function layout(v: VClip[]): Placed[] {
  let t = 0;
  return v.map((clip) => { const t0 = t; t += vDur(clip); return { clip, t0, t1: t }; });
}
const last = <X,>(a: X[]): X | undefined => a[a.length - 1];
export const total = (d: Doc) => last(layout(d.v))?.t1 ?? 0;
/** What the timeline shows: the picture length, or further if a sound or caption extends past it. */
export const extent = (d: Doc) => Math.max(total(d), ...d.s.map((s) => s.at + (s.end - s.start)), ...d.cues.map((c) => c.end), 0);

export function newV(asset: AssetRef, start = 0, end = asset.duration): VClip {
  return { id: nid(), asset, start: r3(start), end: r3(Math.min(end, asset.duration || end)), speed: 1, volume: 1, fadeIn: 0, fadeOut: 0, crop: null };
}
export function newS(asset: AssetRef, at: number, lane: 0 | 1, start = 0, end = asset.duration): SClip {
  return { id: nid(), asset, start, end: r3(Math.min(end, asset.duration || end)), at: r3(at), volume: lane === 1 ? 0.35 : 1, fadeIn: 0, fadeOut: 0, lane, duck: lane === 1 };
}

/** Which video piece is under timeline time t (the last piece owns its end). */
export function at(d: Doc, t: number): Placed | null {
  const L = layout(d.v);
  return L.find((p) => t >= p.t0 && t < p.t1) ?? (L.length && t >= last(L)!.t1 ? last(L)! : null);
}
/** Timeline time -> source time inside a placed piece. */
export const toSource = (p: Placed, t: number) => p.clip.start + clamp(t - p.t0, 0, p.t1 - p.t0) * p.clip.speed;

export function splitV(d: Doc, t: number): { doc: Doc; newId: number | null } {
  const p = layout(d.v).find((x) => t > x.t0 + MIN_LEN && t < x.t1 - MIN_LEN);
  if (!p) return { doc: d, newId: null };
  const cut = r3(toSource(p, t));
  const a = { ...p.clip, end: cut };
  const b = { ...p.clip, id: nid(), start: cut, fadeIn: 0 };
  a.fadeOut = 0;
  return { doc: { ...d, v: d.v.flatMap((c) => (c.id === p.clip.id ? [a, b] : [c])) }, newId: b.id };
}

/** Trim a piece's edge to a source time. Everything after it moves up (the timeline is gap-free). */
export function trimV(d: Doc, id: number, edge: "start" | "end", srcTime: number): Doc {
  return { ...d, v: d.v.map((c) => {
    if (c.id !== id) return c;
    if (edge === "start") return { ...c, start: r3(clamp(srcTime, 0, c.end - MIN_LEN)) };
    return { ...c, end: r3(clamp(srcTime, c.start + MIN_LEN, c.asset.duration || srcTime)) };
  }) };
}
export function moveV(d: Doc, id: number, toIndex: number): Doc {
  const i = d.v.findIndex((c) => c.id === id); if (i < 0) return d;
  const v = [...d.v]; const [c] = v.splice(i, 1); v.splice(clamp(toIndex, 0, v.length), 0, c);
  return { ...d, v };
}
/** Index a dragged piece should take if dropped with its centre at timeline time t (others keep their order). */
export function dropIndex(d: Doc, draggedId: number, t: number): number {
  let idx = 0, acc = 0;
  for (const c of d.v) { if (c.id === draggedId) continue; const w = vDur(c); if (t > acc + w / 2) idx++; acc += w; }
  return idx;
}
export function removeV(d: Doc, id: number): Doc { return { ...d, v: d.v.filter((c) => c.id !== id) }; }
export function patchV(d: Doc, id: number, p: Partial<VClip>): Doc { return { ...d, v: d.v.map((c) => (c.id === id ? { ...c, ...p } : c)) }; }
export function patchS(d: Doc, id: number, p: Partial<SClip>): Doc { return { ...d, s: d.s.map((c) => (c.id === id ? { ...c, ...p, at: Math.max(0, p.at ?? c.at) } : c)) }; }
export function splitS(d: Doc, id: number, t: number): { doc: Doc; newId: number | null } {
  const s = d.s.find((x) => x.id === id); if (!s) return { doc: d, newId: null };
  const len = s.end - s.start; const off = t - s.at;
  if (off <= MIN_LEN || off >= len - MIN_LEN) return { doc: d, newId: null };
  const a = { ...s, end: r3(s.start + off), fadeOut: 0 }; const b = { ...s, id: nid(), start: r3(s.start + off), at: r3(t), fadeIn: 0 };
  return { doc: { ...d, s: d.s.flatMap((x) => (x.id === id ? [a, b] : [x])) }, newId: b.id };
}
export function trimS(d: Doc, id: number, edge: "start" | "end", t: number): Doc {
  return { ...d, s: d.s.map((s) => {
    if (s.id !== id) return s;
    if (edge === "end") return { ...s, end: r3(clamp(s.start + (t - s.at), s.start + MIN_LEN, s.asset.duration || Infinity)) };
    const delta = clamp(t - s.at, -s.start, s.end - s.start - MIN_LEN);   // dragging the left edge: later start, same place on the timeline
    return { ...s, start: r3(s.start + delta), at: r3(s.at + delta) };
  }) };
}

// ---------------------------------------------------------------- snapping
export function snapPoints(d: Doc, exclude: { kind: "v" | "s" | "c"; id: number } | null, playhead: number): number[] {
  const pts = new Set<number>([0, r3(playhead), ...d.markers.map((m) => m.t)]);
  for (const p of layout(d.v)) { if (!(exclude?.kind === "v" && exclude.id === p.clip.id)) { pts.add(r3(p.t0)); pts.add(r3(p.t1)); } }
  for (const s of d.s) if (!(exclude?.kind === "s" && exclude.id === s.id)) { pts.add(r3(s.at)); pts.add(r3(s.at + s.end - s.start)); }
  for (const c of d.cues) if (!(exclude?.kind === "c" && exclude.id === c.id)) { pts.add(c.start); pts.add(c.end); }
  return [...pts].sort((a, b) => a - b);
}
export function snap(t: number, points: number[], threshold: number): number {
  let best = t, bd = threshold;
  for (const p of points) { const dd = Math.abs(p - t); if (dd <= bd) { best = p; bd = dd; } }
  return best;
}

// ---------------------------------------------------------------- captions
export type Transcript = { start: number; end: number; text: string; words?: Word[] };
/** Maps each asset's transcript onto the edited timeline, so captions follow cuts, reordering and speed changes. */
export function remapCues(transcripts: Record<number, Transcript[]>, v: VClip[]): CCue[] {
  const out: CCue[] = [];
  for (const p of layout(v)) {
    const segs = transcripts[p.clip.asset.id]; if (!segs) continue;
    const map = (s: number) => r3(p.t0 + (s - p.clip.start) / p.clip.speed);
    for (const seg of segs) {
      const a = Math.max(seg.start, p.clip.start), b = Math.min(seg.end, p.clip.end);
      if (b - a < 0.15) continue;
      const words = seg.words?.filter((w) => w.end > p.clip.start && w.start < p.clip.end).map((w) => ({ word: w.word, start: map(Math.max(w.start, p.clip.start)), end: map(Math.min(w.end, p.clip.end)) }));
      const text = seg.words?.length && words?.length && (a > seg.start + 0.01 || b < seg.end - 0.01) ? words.map((w) => w.word.trim()).join(" ") : seg.text.trim();
      if (text) out.push({ id: nid(), start: map(a), end: map(b), text, ...(words?.length ? { words } : {}) });
    }
  }
  return out.sort((a, b) => a.start - b.start);
}
export function srt(cues: { start: number; end: number; text: string }[]): string {
  const ts = (x: number) => { const ms = Math.round(x * 1000); const h = Math.floor(ms / 3600000), m = Math.floor(ms / 60000) % 60, s = Math.floor(ms / 1000) % 60; return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(ms % 1000).padStart(3, "0")}`; };
  return cues.map((c, i) => `${i + 1}\n${ts(c.start)} --> ${ts(c.end)}\n${c.text}\n`).join("\n");
}
export function activeCue(cues: CCue[], t: number): CCue | undefined { return cues.find((c) => t >= c.start && t < c.end); }

// ---------------------------------------------------------------- markers
export function chapters(markers: Marker[]): string {
  const ms = [...markers].sort((a, b) => a.t - b.t);
  if (!ms.length) return "";
  const fmt = (t: number) => { const s = Math.floor(t); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60; return h ? `${h}:${String(m).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}` : `${m}:${String(s % 60).padStart(2, "0")}`; };
  const rows = ms.map((m) => `${fmt(m.t)} ${m.label || "Chapter"}`);
  return (ms[0].t > 0.5 ? ["0:00 Intro", ...rows] : rows).join("\n");   // YouTube needs the first chapter at 0:00
}

// ---------------------------------------------------------------- crop helpers
/** Largest centred crop with the given aspect ratio (w/h) inside a source frame, as fractions. */
export function cropForAspect(ratio: number, srcW: number, srcH: number): Crop {
  const src = srcW / srcH;
  if (Math.abs(src - ratio) < 0.001) return { x: 0, y: 0, w: 1, h: 1 };
  if (src > ratio) { const w = ratio / src; return { x: r3((1 - w) / 2), y: 0, w: r3(w), h: 1 }; }
  const h = src / ratio; return { x: 0, y: r3((1 - h) / 2), w: 1, h: r3(h) };
}
export function clampCrop(c: Crop, minSize = 0.05): Crop {
  const w = clamp(c.w, minSize, 1), h = clamp(c.h, minSize, 1);
  return { w: r3(w), h: r3(h), x: r3(clamp(c.x, 0, 1 - w)), y: r3(clamp(c.y, 0, 1 - h)) };
}
export const isFullCrop = (c: Crop | null) => !c || (c.w >= 0.999 && c.h >= 0.999);

// ---------------------------------------------------------------- export
export function toEdl(d: Doc, o: Record<string, any>, caption?: { style: string; burn: boolean }) {
  const cues = [...d.cues].sort((a, b) => a.start - b.start).map(({ start, end, text, words }) => ({ start, end, text, ...(words?.length ? { words } : {}) }));
  return {
    clips: d.v.map((c) => ({ asset_id: c.asset.id, start: c.start, end: c.end, speed: c.speed, volume: c.volume, fade_in: c.fadeIn, fade_out: c.fadeOut, crop: isFullCrop(c.crop) ? null : c.crop })),
    sounds: d.s.map((s) => ({ asset_id: s.asset.id, start: s.start, end: s.end, at: s.at, volume: s.volume, fade_in: s.fadeIn, fade_out: s.fadeOut, duck: s.duck })),
    subtitles: cues.length && caption?.burn ? { cues, style: caption.style, burn: true } : null,
    ...o, crf: +o.crf,
  };
}
export function validate(d: Doc): string | null {
  if (!d.v.length) return "Add a video to the timeline first.";
  if (d.v.length > 60) return "A timeline can have at most 60 video pieces.";
  if (d.s.length > 40) return "A timeline can have at most 40 sounds.";
  if (d.v.some((c) => c.end - c.start < MIN_LEN)) return "One piece is too short to render.";
  return null;
}

/** The part of the timeline between t0 and t1, as its own document starting at 0 (used for the 5-second preview). */
export function sliceDoc(d: Doc, t0: number, t1: number): Doc {
  const v: VClip[] = [];
  for (const p of layout(d.v)) {
    const a = Math.max(t0, p.t0), b = Math.min(t1, p.t1);
    if (b - a < MIN_LEN) continue;
    v.push({ ...p.clip, id: nid(), start: r3(toSource(p, a)), end: r3(toSource(p, b)), fadeIn: a > p.t0 ? 0 : p.clip.fadeIn, fadeOut: b < p.t1 ? 0 : p.clip.fadeOut });
  }
  const s: SClip[] = [];
  for (const c of d.s) {
    const len = c.end - c.start, a = Math.max(t0, c.at), b = Math.min(t1, c.at + len);
    if (b - a < MIN_LEN) continue;
    s.push({ ...c, id: nid(), start: r3(c.start + (a - c.at)), end: r3(c.start + (b - c.at)), at: r3(a - t0), fadeIn: a > c.at ? 0 : c.fadeIn, fadeOut: b < c.at + len ? 0 : c.fadeOut });
  }
  const cues = d.cues.filter((c) => c.end > t0 && c.start < t1).map((c) => ({ ...c, id: nid(), start: r3(Math.max(c.start, t0) - t0), end: r3(Math.min(c.end, t1) - t0), words: undefined }));
  return { v, s, cues, markers: [] };
}
