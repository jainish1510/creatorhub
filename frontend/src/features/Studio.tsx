import { Crop, Film, Flag, Maximize2, Mic, Music2, Redo2, Scissors, Trash2, Undo2, ZoomIn, ZoomOut, Magnet } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import { AssetPicker } from "@/components/common";
import { isTyping } from "@/components/Shortcuts";
import { Button, Card, Tabs } from "@/components/ui";
import { api } from "@/lib/api";
import { useApp } from "@/stores/app";
import * as T from "@/lib/timeline";
import type { Asset } from "@/lib/types";
import Preview, { type PreviewApi } from "./studio/Preview";
import { CaptionsPanel, ExportPanel, Inspector } from "./studio/Panels";
import TimelineView from "./studio/TimelineView";
import type { Studio as StudioT } from "./studio/useStudio";

type Panel = "clip" | "captions" | "export";

/** The Clip Studio workspace: preview on top, a strip-based multi-track timeline underneath, panels on the right. */
export default function Studio({ s }: { s: StudioT }) {
  const toast = useApp((x) => x.toast);
  const [t, setT] = useState(0); const [playing, setPlaying] = useState(false); const [pps, setPps] = useState(40); const [snapOn, setSnapOn] = useState(true);
  const [panel, setPanel] = useState<Panel>("clip"); const [picker, setPicker] = useState<null | "video" | "voice" | "music">(null);
  const [cropMode, setCropMode] = useState(false); const [capStyle, setCapStyle] = useState("classic"); const [burn, setBurn] = useState(true); const [saveSrt, setSaveSrt] = useState(false);
  const [o, setO] = useState<Record<string, any>>({ aspect: "keep", fit: "crop", focus_x: 0.5, resolution: "source", crf: 21, normalize_audio: false, mute: false, rotate: 0 });
  const aspect = o.aspect !== "keep" && o.fit === "crop" ? { aspect: o.aspect as string, focus: o.focus_x as number } : null;
  const pv = useRef<PreviewApi>(null); const total = T.total(s.doc);
  const proxies = useProxies(s.doc);
  const seek = (x: number) => pv.current?.seek(Math.max(0, Math.min(total, x))) ?? setT(x);
  const selV = s.sel?.kind === "v" ? (s.selected as T.VClip) : null;
  useEffect(() => { if (cropMode && !selV) setCropMode(false); }, [cropMode, selV]);
  useEffect(() => { if (s.sel?.kind === "c") setPanel((p) => (p === "export" ? p : "captions")); else if (s.sel) setPanel("clip"); }, [s.sel?.kind, s.sel?.id]);

  const toggleCrop = () => { if (!selV) return toast("Select a video piece on the timeline first", "info"); pv.current?.pause(); setCropMode((c) => !c); setPanel("clip"); };
  const doSplit = () => { if (!s.split(t)) toast("Move the playhead inside a piece (not at its very edge) to split it", "info"); };
  const move = (dir: -1 | 1) => { if (s.sel?.kind !== "v") return; const i = s.doc.v.findIndex((c) => c.id === s.sel!.id); s.set((d) => T.moveV(d, s.sel!.id, i + dir)); };
  const fit = () => setPps(Math.max(4, Math.min(400, (window.innerWidth * 0.6) / Math.max(T.extent(s.doc), 5))));
  const add = (a: Asset) => {
    if (picker === "video") { s.addVideo(a); if (!s.doc.v.length) setT(0); }
    else if (a.duration) s.addSound(a, Math.min(t, Math.max(total - 0.2, 0)), picker === "music" ? 1 : 0);
    else toast("That file has no length, so it can't go on the timeline", "bad");
  };

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.defaultPrevented) return; const ctrl = e.ctrlKey || e.metaKey; const key = e.key.toLowerCase();
      if (ctrl && key === "z") { e.preventDefault(); e.shiftKey ? s.redo() : s.undo(); return; }
      if (ctrl || e.altKey) return;
      if (key === " ") { e.preventDefault(); pv.current?.toggle(); }
      else if (key === "j") seek(t - 5); else if (key === "l") seek(t + 5);
      else if (e.key === "ArrowLeft") { e.preventDefault(); seek(t - (e.shiftKey ? 1 : 1 / 30)); } else if (e.key === "ArrowRight") { e.preventDefault(); seek(t + (e.shiftKey ? 1 : 1 / 30)); }
      else if (key === "home") seek(0); else if (key === "end") seek(total);
      else if (key === "s") doSplit(); else if (key === "m") s.addMarker(t);
      else if (key === "c") toggleCrop();
      else if (key === "=" || key === "+") setPps((p) => Math.min(400, p * 1.25)); else if (key === "-") setPps((p) => Math.max(4, p / 1.25));
      else if ((e.key === "Delete" || e.key === "Backspace") && s.sel) { e.preventDefault(); s.remove(s.sel); }
    };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  });

  return <div className="space-y-3">
    <div className="grid gap-4 xl:grid-cols-[1fr_360px]">
      <div className="min-w-0"><Preview ref={pv} doc={s.doc} t={t} setT={setT} proxies={proxies} cropMode={cropMode} cropClipId={selV?.id ?? null} onCrop={(c) => selV && s.set((d) => T.patchV(d, selV.id, { crop: c }))} capStyle={capStyle} guide={aspect} onPlaying={setPlaying} /></div>
      <Card className="min-w-0 space-y-3 p-4"><Tabs value={panel} onChange={setPanel} tabs={[{ id: "clip", label: "Selected" }, { id: "captions", label: "Captions" }, { id: "export", label: "Export" }]} />
        {panel === "clip" && <Inspector s={s} t={t} onCrop={toggleCrop} cropMode={cropMode} onMove={move} />}
        {panel === "captions" && <CaptionsPanel s={s} t={t} onSeek={seek} style={capStyle} setStyle={setCapStyle} burn={burn} setBurn={setBurn} saveSrt={saveSrt} setSaveSrt={setSaveSrt} />}
        {panel === "export" && <ExportPanel s={s} t={t} o={o} setO={setO} caption={{ style: capStyle, burn, saveSrt }} onTotal={total} />}
      </Card>
    </div>
    <div className="flex flex-wrap items-center gap-1.5" role="toolbar" aria-label="Timeline tools">
      <Button size="sm" variant="primary" icon={<Film className="size-3.5" />} onClick={() => setPicker("video")}>Add video</Button>
      <Button size="sm" icon={<Mic className="size-3.5" />} onClick={() => setPicker("voice")}>Add voice / SFX</Button>
      <Button size="sm" icon={<Music2 className="size-3.5" />} onClick={() => setPicker("music")}>Add music</Button>
      <span className="mx-1 h-5 w-px bg-line" aria-hidden />
      <Button size="sm" icon={<Scissors className="size-3.5" />} disabled={!s.doc.v.length} onClick={doSplit} title="Split at playhead (S)">Split</Button>
      <Button size="sm" icon={<Trash2 className="size-3.5" />} disabled={!s.sel} onClick={() => s.remove(s.sel)} title="Delete selected (Del)">Delete</Button>
      <Button size="sm" variant={cropMode ? "primary" : "secondary"} icon={<Crop className="size-3.5" />} disabled={!selV} onClick={toggleCrop} title="Crop (C)">Crop</Button>
      <Button size="sm" icon={<Flag className="size-3.5" />} disabled={!s.doc.v.length} onClick={() => s.addMarker(t)} title="Add marker (M)">Marker</Button>
      <Button size="sm" variant={snapOn ? "primary" : "secondary"} aria-pressed={snapOn} icon={<Magnet className="size-3.5" />} onClick={() => setSnapOn((b) => !b)} title="Snap to edges, markers and the playhead">Snap</Button>
      <span className="mx-1 h-5 w-px bg-line" aria-hidden />
      <Button size="sm" aria-label="Undo" icon={<Undo2 className="size-3.5" />} disabled={!s.canUndo} onClick={s.undo} /><Button size="sm" aria-label="Redo" icon={<Redo2 className="size-3.5" />} disabled={!s.canRedo} onClick={s.redo} />
      <div className="ml-auto flex items-center gap-1.5"><Button size="sm" aria-label="Zoom out" icon={<ZoomOut className="size-3.5" />} onClick={() => setPps((p) => Math.max(4, p / 1.25))} />
        <input aria-label="Zoom" type="range" min={4} max={400} step={1} value={Math.round(pps)} onChange={(e) => setPps(+e.target.value)} className="w-28" />
        <Button size="sm" aria-label="Zoom in" icon={<ZoomIn className="size-3.5" />} onClick={() => setPps((p) => Math.min(400, p * 1.25))} /><Button size="sm" aria-label="Fit timeline" icon={<Maximize2 className="size-3.5" />} onClick={fit}>Fit</Button>
        <Button size="sm" variant="ghost" disabled={!s.doc.v.length && !s.doc.s.length} onClick={() => { if (confirm("Clear the whole timeline? You can still undo.")) { s.clear(); setT(0); } }}>Clear</Button></div>
    </div>
    <TimelineView s={s} t={t} onSeek={seek} pps={pps} setPps={setPps} snapOn={snapOn} playing={playing} />
    {!s.doc.v.length && <Card className="p-5 text-center text-[13px] text-muted">Your timeline is empty. <button className="font-medium text-ink underline" onClick={() => setPicker("video")}>Add a video</button>, or use <b>AI clips</b> to find the best moments and send them here. Imported originals are never changed.</Card>}
    <AssetPicker open={!!picker} onClose={() => setPicker(null)} kinds={picker === "video" ? ["video"] : ["audio", "video"]} title={picker === "video" ? "Add a video" : picker === "music" ? "Add music" : "Add voice or sound effect"} onPick={(a) => a[0] && add(a[0])} />
  </div>;
}

/** Big files stutter while editing, so each source over 720p gets a small preview copy (exports always use the original). */
function useProxies(doc: T.Doc): Record<number, boolean> {
  const [ready, setReady] = useState<Record<number, boolean>>({}); const started = useRef(new Set<number>());
  const big = [...new Map(doc.v.filter((c) => (c.asset.height ?? 0) > 720).map((c) => [c.asset.id, c.asset.id])).keys()];
  const key = big.join(",");
  useEffect(() => {
    let dead = false; const timers: number[] = [];
    const check = async (id: number) => {
      try {
        const st = await api.get<any>(`/assets/${id}/proxy-status`);
        if (st.ready) { if (!dead) setReady((r) => ({ ...r, [id]: true })); return; }
        if (!started.current.has(id)) { started.current.add(id); await api.post(`/assets/${id}/proxy`).catch(() => {}); }
        timers.push(window.setTimeout(() => check(id), 2500));
      } catch { /* the original file still plays */ }
    };
    big.filter((id) => !ready[id]).forEach(check);
    return () => { dead = true; timers.forEach(clearTimeout); };
  }, [key]);
  return ready;
}
