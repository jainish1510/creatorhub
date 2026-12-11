import { Pause, Play, SkipBack } from "lucide-react";
import React, { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { assetUrl, proxyUrl } from "@/lib/api";
import { timecode } from "@/lib/format";
import * as T from "@/lib/timeline";

export type PreviewApi = { seek: (t: number) => void; toggle: () => void; pause: () => void; playing: () => boolean };
type Props = { doc: T.Doc; t: number; setT: (t: number) => void; proxies: Record<number, boolean>; cropMode: boolean; cropClipId: number | null; onCrop: (c: T.Crop) => void; capStyle: string; guide: { aspect: string; focus: number } | null; onPlaying: (p: boolean) => void };

/** Plays the whole timeline: swaps the video source piece by piece, keeps sounds in sync, shows captions and the crop. */
const Preview = forwardRef<PreviewApi, Props>(function Preview({ doc, t, setT, proxies, cropMode, cropClipId, onCrop, capStyle, guide, onPlaying }, apiRef) {
  const vref = useRef<HTMLVideoElement>(null);
  const audios = useRef<Record<number, HTMLAudioElement | null>>({});
  const [playing, setPlaying] = useState(false);
  const docRef = useRef(doc); docRef.current = doc;
  const tRef = useRef(t); tRef.current = t;
  const playRef = useRef(false);
  const pending = useRef<{ aid: number; src: number } | null>(null);
  const total = T.total(doc);
  const placed = T.at(doc, t);
  const clip = placed?.clip ?? null;

  const srcFor = (id: number) => (proxies[id] ? proxyUrl(id) : assetUrl(id));
  const load = (p: T.Placed, time: number, andPlay: boolean) => {
    const v = vref.current; if (!v) return;
    const want = srcFor(p.clip.asset.id); const srcT = T.toSource(p, time);
    v.playbackRate = p.clip.speed; v.volume = Math.min(1, p.clip.volume);
    if (v.dataset.src !== want) {
      v.dataset.src = want; pending.current = { aid: p.clip.asset.id, src: srcT }; v.src = want;
      v.onloadedmetadata = () => { if (pending.current) { v.currentTime = pending.current.src; pending.current = null; if (andPlay) v.play().catch(() => {}); } };
    } else { v.currentTime = srcT; if (andPlay && v.paused) v.play().catch(() => {}); }
  };
  const syncAudio = (time: number, play: boolean) => {
    for (const s of docRef.current.s) {
      const a = audios.current[s.id]; if (!a) continue;
      const len = s.end - s.start; const inside = time >= s.at && time < s.at + len;
      a.volume = Math.min(1, s.volume);
      if (play && inside) {
        const want = s.start + (time - s.at);
        if (a.paused || Math.abs(a.currentTime - want) > 0.3) a.currentTime = want;
        if (a.paused) a.play().catch(() => {});
      } else if (!a.paused) a.pause();
    }
  };
  const stop = () => { playRef.current = false; setPlaying(false); onPlaying(false); vref.current?.pause(); syncAudio(tRef.current, false); };
  const seek = (time: number) => {
    const d = docRef.current; const tt = Math.max(0, Math.min(T.total(d), time)); const p = T.at(d, tt);
    setT(tt); tRef.current = tt;
    if (p) load(p, tt, playRef.current);
    syncAudio(tt, playRef.current);
  };
  const start = () => {
    const d = docRef.current; if (!d.v.length) return;
    let tt = tRef.current; if (tt >= T.total(d) - 0.05) tt = 0;
    playRef.current = true; setPlaying(true); onPlaying(true); seek(tt);
  };
  useImperativeHandle(apiRef, () => ({ seek, toggle: () => (playRef.current ? stop() : start()), pause: stop, playing: () => playRef.current }));

  // playback clock: the video element is the master, the timeline time is derived from it
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    const tick = () => {
      const d = docRef.current; const v = vref.current; const cur = T.at(d, tRef.current);
      if (v && cur) {
        const c = cur.clip; let tl = cur.t0 + (v.currentTime - c.start) / c.speed;
        if (pending.current) tl = tRef.current;
        if (v.currentTime >= c.end - 0.03 || tl >= cur.t1 - 0.01) {
          const L = T.layout(d.v); const i = L.findIndex((x) => x.clip.id === c.id); const next = L[i + 1];
          if (!next) { setT(cur.t1); tRef.current = cur.t1; stop(); return; }
          tl = next.t0; tRef.current = tl; setT(tl); load(next, tl, true);
        } else { tRef.current = tl; setT(tl); }
        syncAudio(tRef.current, true);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing]);
  // when paused and the playhead was moved from outside (timeline click, undo), show that frame
  const lastSeen = useRef("");
  useEffect(() => { const key = `${t}|${clip?.id}|${clip?.start}|${clip?.speed}|${clip?.asset.id}|${proxies[clip?.asset.id ?? 0]}`; if (!playRef.current && lastSeen.current !== key) { lastSeen.current = key; const p = T.at(doc, t); if (p) load(p, t, false); } });
  useEffect(() => () => { vref.current?.pause(); }, []);

  const cue = useMemo(() => T.activeCue(doc.cues, t), [doc.cues, t]);
  const crop = !cropMode && clip && !T.isFullCrop(clip.crop) ? clip.crop! : null;
  const w = clip?.asset.width || 16, h = clip?.asset.height || 9;
  const boxRatio = crop ? (crop.w * w) / (crop.h * h) : w / h;
  const capCls = capStyle === "bold" || capStyle === "highlight" ? "font-extrabold uppercase" : capStyle === "minimal" ? "bg-black/55 px-2 rounded text-[0.8em]" : "font-semibold";

  return <div className="space-y-2">
    <div className="relative mx-auto flex max-h-[44vh] items-center justify-center overflow-hidden rounded-xl bg-black" style={{ minHeight: 180 }}>
      {!doc.v.length ? <div className="grid h-[220px] place-items-center text-[13px] text-muted">Add a video to start your timeline</div> :
        <div className="relative overflow-hidden" style={{ aspectRatio: String(boxRatio), maxHeight: "44vh", width: `min(100%, calc(44vh * ${boxRatio}))` }}>
          <video ref={vref} playsInline preload="auto" className="absolute bg-black" style={crop ? { width: `${100 / crop.w}%`, height: `${100 / crop.h}%`, left: `${(-crop.x / crop.w) * 100}%`, top: `${(-crop.y / crop.h) * 100}%` } : { inset: 0, width: "100%", height: "100%" }} aria-label="Timeline preview" />
          {cropMode && clip && cropClipId === clip.id && <CropEditor crop={clip.crop ?? { x: 0, y: 0, w: 1, h: 1 }} onChange={onCrop} ratio={w / h} />}
          {guide && guide.aspect !== "keep" && !cropMode && <AspectGuide aspect={guide.aspect} focus={guide.focus} ratio={boxRatio} />}
          {cue && <div className="pointer-events-none absolute inset-x-0 bottom-[8%] flex justify-center px-4"><span className={`max-w-[90%] whitespace-pre-line text-center text-[clamp(11px,2.2vw,22px)] leading-tight text-white [text-shadow:0_1px_3px_#000,0_0_2px_#000] ${capCls}`}>{cue.text}</span></div>}
        </div>}
      {doc.v.length > 0 && !cropMode && <button aria-label={playing ? "Pause" : "Play"} onClick={() => (playing ? stop() : start())} className="absolute inset-0 grid place-items-center opacity-0 transition hover:opacity-100 focus-visible:opacity-100"><span className="grid size-14 place-items-center rounded-full bg-black/55 text-white">{playing ? <Pause className="size-6" /> : <Play className="size-6" />}</span></button>}
    </div>
    <div className="flex items-center justify-center gap-3">
      <Button size="sm" variant="ghost" aria-label="Back to start" icon={<SkipBack className="size-3.5" />} onClick={() => seek(0)} />
      <Button size="sm" variant="primary" aria-label={playing ? "Pause" : "Play"} icon={playing ? <Pause className="size-3.5" /> : <Play className="size-3.5" />} onClick={() => (playing ? stop() : start())}>{playing ? "Pause" : "Play"}</Button>
      <span className="font-mono text-[12.5px] tabular-nums text-muted" aria-live="off">{timecode(t)} / {timecode(total)}</span>
    </div>
    {doc.s.map((s) => <audio key={s.id} ref={(el) => { audios.current[s.id] = el; }} src={assetUrl(s.asset.id)} preload="auto" className="hidden" />)}
  </div>;
});
export default Preview;

function AspectGuide({ aspect, focus, ratio }: { aspect: string; focus: number; ratio: number }) {
  const [a, b] = aspect.split(":").map(Number); const target = a / b;
  const wFrac = target < ratio ? target / ratio : 1; const hFrac = target < ratio ? 1 : ratio / target;
  return <div className="pointer-events-none absolute border-2 border-dashed border-white/80 shadow-[0_0_0_9999px_rgba(0,0,0,.45)]" style={{ width: `${wFrac * 100}%`, height: `${hFrac * 100}%`, left: `${(1 - wFrac) * focus * 100}%`, top: `${(1 - hFrac) * 50}%` }} aria-hidden><span className="absolute left-1 top-1 rounded bg-black/60 px-1 text-[10px] text-white">{aspect} export</span></div>;
}

/** Drag the box to move it, drag a handle to resize. Values are fractions of the frame. */
function CropEditor({ crop, onChange, ratio }: { crop: T.Crop; onChange: (c: T.Crop) => void; ratio: number }) {
  const box = useRef<HTMLDivElement>(null);
  const begin = (mode: string) => (e: React.PointerEvent) => {
    e.preventDefault(); e.stopPropagation();
    const r = box.current!.getBoundingClientRect(); const start = { ...crop }; const x0 = e.clientX, y0 = e.clientY;
    const move = (ev: PointerEvent) => {
      const dx = (ev.clientX - x0) / r.width, dy = (ev.clientY - y0) / r.height; let c = { ...start };
      if (mode === "move") { c.x = start.x + dx; c.y = start.y + dy; }
      if (mode.includes("l")) { c.x = start.x + dx; c.w = start.w - dx; }
      if (mode.includes("r")) c.w = start.w + dx;
      if (mode.includes("t")) { c.y = start.y + dy; c.h = start.h - dy; }
      if (mode.includes("b")) c.h = start.h + dy;
      if (mode !== "move") { if (c.w < 0.05) { if (mode.includes("l")) c.x = start.x + start.w - 0.05; c.w = 0.05; } if (c.h < 0.05) { if (mode.includes("t")) c.y = start.y + start.h - 0.05; c.h = 0.05; } }
      onChange(T.clampCrop(c));
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  const H = ({ m, cls }: { m: string; cls: string }) => <span onPointerDown={begin(m)} className={`absolute size-3.5 rounded-sm border-2 border-white bg-accent ${cls}`} style={{ cursor: m === "tl" || m === "br" ? "nwse-resize" : m === "tr" || m === "bl" ? "nesw-resize" : m === "l" || m === "r" ? "ew-resize" : "ns-resize" }} />;
  return <div ref={box} className="absolute inset-0" aria-label="Crop area">
    <div onPointerDown={begin("move")} className="absolute cursor-move border-2 border-white shadow-[0_0_0_9999px_rgba(0,0,0,.55)]" style={{ left: `${crop.x * 100}%`, top: `${crop.y * 100}%`, width: `${crop.w * 100}%`, height: `${crop.h * 100}%` }}>
      <span className="pointer-events-none absolute inset-0 grid grid-cols-3 grid-rows-3">{Array.from({ length: 9 }).map((_, i) => <i key={i} className="border border-white/25" />)}</span>
      <H m="tl" cls="-left-2 -top-2" /><H m="tr" cls="-right-2 -top-2" /><H m="bl" cls="-bottom-2 -left-2" /><H m="br" cls="-bottom-2 -right-2" />
      <H m="t" cls="left-1/2 -top-2 -translate-x-1/2" /><H m="b" cls="left-1/2 -bottom-2 -translate-x-1/2" /><H m="l" cls="-left-2 top-1/2 -translate-y-1/2" /><H m="r" cls="-right-2 top-1/2 -translate-y-1/2" />
    </div></div>;
}
