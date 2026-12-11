import { useQuery } from "@tanstack/react-query";
import { Captions, Film, Flag, Music2, Mic, Crop as CropIcon } from "lucide-react";
import React, { useEffect, useMemo, useRef, useState } from "react";
import { api, assetUrl } from "@/lib/api";
import { cn, dur } from "@/lib/format";
import * as T from "@/lib/timeline";
import type { Studio } from "./useStudio";

const GUTTER = 92, RULER = 30, ROW = { v: 62, a0: 44, a1: 44, c: 36 } as const;
const STEPS = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800];
type Props = { s: Studio; t: number; onSeek: (t: number) => void; pps: number; setPps: (n: number) => void; snapOn: boolean; playing: boolean };

/** Runs `move` for every pointer move until release. `moved` tells whether the pointer travelled more than a click's worth. */
function track(e: React.PointerEvent, move: (dx: number, dy: number) => void, end?: (moved: boolean) => void) {
  e.preventDefault(); e.stopPropagation();
  const x0 = e.clientX, y0 = e.clientY; let moved = false;
  const m = (ev: PointerEvent) => { const dx = ev.clientX - x0, dy = ev.clientY - y0; if (Math.abs(dx) + Math.abs(dy) > 3) moved = true; if (moved) move(dx, dy); };
  const u = () => { window.removeEventListener("pointermove", m); window.removeEventListener("pointerup", u); end?.(moved); };
  window.addEventListener("pointermove", m); window.addEventListener("pointerup", u);
}

export default function TimelineView({ s, t, onSeek, pps, setPps, snapOn, playing }: Props) {
  const { doc, sel, setSel, set } = s;
  const scroller = useRef<HTMLDivElement>(null);
  const placed = useMemo(() => T.layout(doc.v), [doc.v]);
  const ext = Math.max(T.extent(doc), 10);
  const width = Math.max(ext * pps + 240, 600);
  const [dragV, setDragV] = useState<{ id: number; dx: number; to: number } | null>(null);
  const dragRef = useRef<{ id: number; dx: number; to: number } | null>(null);
  const snapT = (v: number, ex: { kind: "v" | "s" | "c"; id: number } | null) => (snapOn ? T.snap(v, T.snapPoints(doc, ex, t), 8 / pps) : v);

  // keep the playhead in view while playing
  useEffect(() => { const el = scroller.current; if (!el || !playing) return; const x = t * pps; if (x > el.scrollLeft + el.clientWidth - 60 || x < el.scrollLeft) el.scrollLeft = Math.max(0, x - 80); }, [t, playing, pps]);
  const onWheel = (e: React.WheelEvent) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); setPps(Math.max(4, Math.min(400, pps * (e.deltaY < 0 ? 1.15 : 1 / 1.15)))); } };
  const timeAt = (clientX: number) => { const el = scroller.current!; return Math.max(0, (clientX - el.getBoundingClientRect().left + el.scrollLeft) / pps); };
  const seekDrag = (e: React.PointerEvent) => { e.preventDefault(); onSeek(timeAt(e.clientX)); const mv = (ev: PointerEvent) => onSeek(Math.min(T.total(doc), timeAt(ev.clientX))); const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); }; window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up); };
  const bgClick = (e: React.PointerEvent) => { setSel(null); onSeek(Math.min(T.total(doc), timeAt(e.clientX))); };

  const step = STEPS.find((x) => x * pps >= 70) ?? 3600;
  const ticks = Array.from({ length: Math.floor(ext / step) + 2 }, (_, i) => i * step);

  const rowTop = { v: RULER, a0: RULER + ROW.v, a1: RULER + ROW.v + ROW.a0, c: RULER + ROW.v + ROW.a0 + ROW.a1 };
  const height = rowTop.c + ROW.c;

  return <div className="overflow-hidden rounded-xl bg-surface hairline" role="group" aria-label="Timeline">
    <div className="flex">
      <div className="shrink-0 border-r border-line/60 bg-subtle/60 text-[11px] font-medium text-muted" style={{ width: GUTTER }}>
        <div style={{ height: RULER }} />
        {[["Video", ROW.v, <Film key="v" className="size-3.5" />], ["Voice · SFX", ROW.a0, <Mic key="a" className="size-3.5" />], ["Music", ROW.a1, <Music2 key="m" className="size-3.5" />], ["Captions", ROW.c, <Captions key="c" className="size-3.5" />]].map(([l, h, i]: any) => <div key={l} className="flex items-center gap-1.5 border-t border-line/40 px-2" style={{ height: h }}>{i}<span className="truncate">{l}</span></div>)}
      </div>
      <div ref={scroller} className="relative flex-1 overflow-x-auto overflow-y-hidden" onWheel={onWheel}>
        <div className="relative" style={{ width, height }}>
          {/* ruler */}
          <div className="absolute inset-x-0 top-0 cursor-col-resize border-b border-line/50 bg-subtle/40" style={{ height: RULER }} onPointerDown={seekDrag} aria-label="Ruler: click or drag to move the playhead" role="presentation">
            {ticks.map((x) => <div key={x} className="absolute top-0 h-full border-l border-line/60 pl-1 pt-0.5 text-[10px] tabular-nums text-muted" style={{ left: x * pps }}>{dur(x)}</div>)}
            {doc.markers.map((m) => <button key={m.id} aria-label={`Marker ${m.label || dur(m.t)}`} title={m.label || "Marker"} onPointerDown={(e) => { setSel({ kind: "m", id: m.id }); const t0 = m.t; track(e, (dx) => set((d) => ({ ...d, markers: d.markers.map((x) => (x.id === m.id ? { ...x, t: Math.max(0, Math.round((t0 + dx / pps) * 100) / 100) } : x)) })), (moved) => { if (!moved) onSeek(m.t); }); }}
              className={cn("absolute bottom-0 flex -translate-x-1/2 items-center gap-0.5 rounded-sm px-1 text-[10px] font-medium", sel?.kind === "m" && sel.id === m.id ? "bg-warn text-black" : "bg-warn/80 text-black")} style={{ left: m.t * pps }}><Flag className="size-3" />{m.label && <span className="max-w-[90px] truncate">{m.label}</span>}</button>)}
          </div>
          {/* row backgrounds */}
          {(["v", "a0", "a1", "c"] as const).map((r) => <div key={r} className="absolute inset-x-0 border-t border-line/40" style={{ top: rowTop[r], height: ROW[r] }} onPointerDown={bgClick} />)}

          {/* video pieces */}
          {placed.map((p, i) => {
            const c = p.clip; const isSel = sel?.kind === "v" && sel.id === c.id; const w = Math.max(8, (p.t1 - p.t0) * pps);
            const dragging = dragV?.id === c.id;
            return <div key={c.id} role="button" tabIndex={0} aria-label={`Video piece ${i + 1}: ${c.asset.name}, ${dur(p.t1 - p.t0)}`} aria-pressed={isSel}
              onKeyDown={(e) => { if (e.key === "Enter") setSel({ kind: "v", id: c.id }); }}
              onPointerDown={(e) => { setSel({ kind: "v", id: c.id }); track(e, (dx) => { const v = { id: c.id, dx, to: T.dropIndex(doc, c.id, p.t0 + (p.t1 - p.t0) / 2 + dx / pps) }; dragRef.current = v; setDragV(v); }, (moved) => { const v = dragRef.current; dragRef.current = null; setDragV(null); if (moved && v) set((x) => T.moveV(x, v.id, v.to)); }); }}
              className={cn("absolute overflow-hidden rounded-md text-left text-[11px] font-medium text-white shadow-sm outline-none", isSel ? "ring-2 ring-accent" : "ring-1 ring-black/40", dragging && "z-20 opacity-80")}
              style={{ left: p.t0 * pps, top: RULER + 4, width: w, height: ROW.v - 8, transform: dragging ? `translateX(${dragV!.dx}px)` : undefined, backgroundImage: `linear-gradient(rgba(0,0,0,.15), rgba(0,0,0,.55)), url(${assetUrl(c.asset.id, "thumb")})`, backgroundSize: "auto 100%", backgroundRepeat: "repeat-x", backgroundColor: "#1b2a3d" }}>
              <div className="pointer-events-none flex items-center gap-1 px-2 pt-1 [text-shadow:0_1px_2px_#000]"><span className="truncate">{c.asset.name}</span>{!T.isFullCrop(c.crop) && <CropIcon className="size-3 shrink-0" aria-label="cropped" />}</div>
              <div className="pointer-events-none px-2 text-[10px] [text-shadow:0_1px_2px_#000]">{dur(p.t1 - p.t0)}{c.speed !== 1 ? ` · ${c.speed}×` : ""}</div>
              <Handle side="l" onDown={(e) => { const o = c.start; track(e, (dx) => set((d) => T.trimV(d, c.id, "start", o + (dx / pps) * c.speed))); }} />
              <Handle side="r" onDown={(e) => { const o = c.end; track(e, (dx) => set((d) => T.trimV(d, c.id, "end", o + (dx / pps) * c.speed))); }} />
            </div>;
          })}
          {dragV && <div className="absolute z-30 w-0.5 bg-accent" style={{ left: dropX(placed, dragV.id, dragV.to) * pps, top: RULER, height: ROW.v }} aria-hidden />}

          {/* sounds */}
          {doc.s.map((c) => { const len = c.end - c.start; const isSel = sel?.kind === "s" && sel.id === c.id; const row = c.lane === 0 ? "a0" : "a1";
            return <div key={c.id} role="button" tabIndex={0} aria-label={`Sound: ${c.asset.name}, starts at ${dur(c.at)}`} aria-pressed={isSel} onKeyDown={(e) => { if (e.key === "Enter") setSel({ kind: "s", id: c.id }); }}
              onPointerDown={(e) => { setSel({ kind: "s", id: c.id }); const o = { at: c.at, lane: c.lane }; track(e, (dx, dy) => { const at = Math.max(0, snapT(o.at + dx / pps, { kind: "s", id: c.id })); const lane = Math.max(0, Math.min(1, o.lane + Math.round(dy / ROW.a0))) as 0 | 1; set((d) => T.patchS(d, c.id, { at, lane })); }); }}
              className={cn("absolute overflow-hidden rounded-md text-[10.5px] font-medium outline-none", "text-white [text-shadow:0_1px_2px_rgba(0,0,0,.7)]", isSel ? "ring-2 ring-accent" : "ring-1 ring-black/30")}
              style={{ backgroundColor: c.lane === 0 ? "#0b6b5f" : "#5b34b8", left: c.at * pps, top: rowTop[row] + 3, width: Math.max(8, len * pps), height: ROW[row] - 6 }}>
              <Wave id={c.asset.id} from={c.start} to={c.end} dur={c.asset.duration} w={Math.max(8, len * pps)} h={ROW[row] - 6} />
              <div className="pointer-events-none absolute left-1.5 top-0.5 max-w-full truncate drop-shadow">{c.asset.name}{c.duck ? " · ducks" : ""}</div>
              <Handle side="l" onDown={(e) => { track(e, (dx) => set((d) => T.trimS(d, c.id, "start", snapT(c.at + dx / pps, { kind: "s", id: c.id })))); }} />
              <Handle side="r" onDown={(e) => { const e0 = c.at + len; track(e, (dx) => set((d) => T.trimS(d, c.id, "end", snapT(e0 + dx / pps, { kind: "s", id: c.id })))); }} />
            </div>; })}

          {/* captions */}
          {doc.cues.map((c) => { const isSel = sel?.kind === "c" && sel.id === c.id;
            return <div key={c.id} role="button" tabIndex={0} aria-label={`Caption: ${c.text}`} aria-pressed={isSel} onKeyDown={(e) => { if (e.key === "Enter") setSel({ kind: "c", id: c.id }); }}
              onPointerDown={(e) => { setSel({ kind: "c", id: c.id }); const o = { s: c.start, e: c.end }; track(e, (dx) => { const st = Math.max(0, snapT(o.s + dx / pps, { kind: "c", id: c.id })); set((d) => ({ ...d, cues: d.cues.map((x) => (x.id === c.id ? { ...x, start: st, end: st + (o.e - o.s), words: undefined } : x)) })); }); }}
              className={cn("absolute overflow-hidden whitespace-nowrap rounded bg-[#0b5c91] px-1.5 text-[10.5px] leading-[26px] text-white outline-none", isSel ? "ring-2 ring-accent" : "ring-1 ring-black/30")} style={{ left: c.start * pps, top: rowTop.c + 4, width: Math.max(8, (c.end - c.start) * pps), height: ROW.c - 8 }}>
              <span className="pointer-events-none">{c.text}</span>
              <Handle side="l" onDown={(e) => { const o = c.start; track(e, (dx) => set((d) => ({ ...d, cues: d.cues.map((x) => (x.id === c.id ? { ...x, start: Math.max(0, Math.min(x.end - 0.2, snapT(o + dx / pps, { kind: "c", id: c.id }))), words: undefined } : x)) }))); }} />
              <Handle side="r" onDown={(e) => { const o = c.end; track(e, (dx) => set((d) => ({ ...d, cues: d.cues.map((x) => (x.id === c.id ? { ...x, end: Math.max(x.start + 0.2, snapT(o + dx / pps, { kind: "c", id: c.id })), words: undefined } : x)) }))); }} />
            </div>; })}

          {/* playhead */}
          <div className="pointer-events-none absolute top-0 z-40 w-px bg-red-500" style={{ left: t * pps, height }} aria-hidden><span className="absolute -left-[5px] top-0 size-[11px] rounded-b-sm bg-red-500 [clip-path:polygon(0_0,100%_0,50%_100%)]" /></div>
        </div>
      </div>
    </div>
  </div>;
}

function dropX(placed: T.Placed[], dragged: number, to: number) {
  const others = placed.filter((p) => p.clip.id !== dragged);
  if (to <= 0) return 0;
  return others[Math.min(to, others.length) - 1]?.t1 ?? 0;
}

function Handle({ side, onDown }: { side: "l" | "r"; onDown: (e: React.PointerEvent) => void }) {
  return <span onPointerDown={onDown} className={cn("absolute top-0 z-10 h-full w-2 cursor-ew-resize bg-white/0 hover:bg-white/40", side === "l" ? "left-0" : "right-0")} aria-hidden />;
}

function Wave({ id, from, to, dur: d, w, h }: { id: number; from: number; to: number; dur: number; w: number; h: number }) {
  const q = useQuery({ queryKey: ["wave", id], queryFn: () => api.get<{ peaks: number[]; duration: number }>(`/assets/${id}/waveform?points=1200`), staleTime: Infinity, retry: 0 });
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current; const peaks = q.data?.peaks; if (!cv || !peaks?.length) return;
    const W = Math.min(2400, Math.round(w)); cv.width = W; cv.height = h; const g = cv.getContext("2d")!; g.clearRect(0, 0, W, h); g.fillStyle = "rgba(255,255,255,.75)";
    const total = q.data!.duration || d || 1; const a = Math.floor((from / total) * peaks.length), b = Math.max(a + 1, Math.ceil((to / total) * peaks.length));
    for (let x = 0; x < W; x++) { const i = a + Math.floor(((x / W) * (b - a))); const p = Math.min(1, Math.abs(peaks[Math.min(peaks.length - 1, i)] ?? 0)); const bh = Math.max(1, p * (h - 4)); g.fillRect(x, (h - bh) / 2, 1, bh); }
  }, [q.data, from, to, w, h, d]);
  return <canvas ref={ref} className="pointer-events-none absolute inset-0 size-full opacity-80" aria-hidden />;
}
