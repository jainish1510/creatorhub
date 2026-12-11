import { useQuery } from "@tanstack/react-query";
import { Captions, Download, Plus, Trash2, Wand2 } from "lucide-react";
import React, { useRef, useState } from "react";
import { AssetPicker, CopyButton, JobStatus, ModelBanner, ResultAssets } from "@/components/common";
import { Badge, Button, Field, Input, Select, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { dur, timecode } from "@/lib/format";
import { useProjects, useStartJob } from "@/lib/hooks";
import * as T from "@/lib/timeline";
import { useApp } from "@/stores/app";
import { runJob, type Studio } from "./useStudio";

const Num = ({ value, onChange, step = 0.1, min = 0, max, label }: { value: number; onChange: (n: number) => void; step?: number; min?: number; max?: number; label: string }) =>
  <Input type="number" aria-label={label} step={step} min={min} max={max} value={Number.isFinite(value) ? Math.round(value * 1000) / 1000 : 0} onChange={(e) => { const n = parseFloat(e.target.value); if (Number.isFinite(n)) onChange(Math.max(min, max != null ? Math.min(max, n) : n)); }} />;
const Range = ({ label, value, min, max, step, onChange, fmt }: { label: string; value: number; min: number; max: number; step: number; onChange: (n: number) => void; fmt?: (n: number) => string }) =>
  <Field label={`${label} ${fmt ? fmt(value) : value}`}><input aria-label={label} type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(+e.target.value)} className="w-full" /></Field>;

// ------------------------------------------------------------------ inspector
export function Inspector({ s, t, onCrop, cropMode, onMove }: { s: Studio; t: number; onCrop: () => void; cropMode: boolean; onMove: (dir: -1 | 1) => void }) {
  const sel = s.selected as any; const k = s.sel?.kind;
  if (!sel || !k) return <div className="space-y-2 text-[13px] text-muted"><p>Click a piece on the timeline to edit it. Drag pieces to reorder, drag their edges to trim.</p>
    <ul className="list-inside list-disc space-y-1 text-[12.5px]"><li><b>Space</b> play/pause · <b>S</b> split · <b>M</b> marker</li><li><b>Delete</b> remove selected · <b>C</b> crop</li><li><b>Ctrl/⌘+Z</b> undo · <b>Shift</b>+<b>Z</b> redo</li><li><b>+ / −</b> zoom · <b>Ctrl</b>+scroll zooms too</li></ul></div>;
  if (k === "v") { const c = sel as T.VClip; const i = s.doc.v.findIndex((x) => x.id === c.id); const up = (p: Partial<T.VClip>) => s.set((d) => T.patchV(d, c.id, p)); const ratioBtn = (label: string, r: number | null) => <Button key={label} size="sm" onClick={() => up({ crop: r == null ? null : T.cropForAspect(r, c.asset.width || 16, c.asset.height || 9) })}>{label}</Button>;
    return <div className="space-y-3"><div className="text-[13px] font-semibold">Piece {i + 1} · {c.asset.name}</div><div className="text-[12px] text-muted">{timecode(c.start)} → {timecode(c.end)} of the source · {dur((c.end - c.start) / c.speed)} on the timeline</div>
      <Range label="Speed" value={c.speed} min={0.25} max={4} step={0.25} onChange={(n) => up({ speed: n })} fmt={(n) => `${n}×`} /><Range label="Volume" value={c.volume} min={0} max={2} step={0.05} onChange={(n) => up({ volume: n })} fmt={(n) => `${Math.round(n * 100)}%`} />
      <div className="grid grid-cols-2 gap-2"><Field label="Fade in (s)"><Num label="Fade in" value={c.fadeIn} min={0} max={10} step={0.5} onChange={(n) => up({ fadeIn: n })} /></Field><Field label="Fade out (s)"><Num label="Fade out" value={c.fadeOut} min={0} max={10} step={0.5} onChange={(n) => up({ fadeOut: n })} /></Field></div>
      <Field label="Crop this piece" hint="Drag the box on the preview, or pick a shape."><div className="flex flex-wrap gap-1.5"><Button size="sm" variant={cropMode ? "primary" : "secondary"} onClick={onCrop}>{cropMode ? "Done" : "Adjust on preview"}</Button>{ratioBtn("9:16", 9 / 16)}{ratioBtn("1:1", 1)}{ratioBtn("4:5", 4 / 5)}{ratioBtn("16:9", 16 / 9)}{ratioBtn("Reset", null)}</div></Field>
      <div className="flex gap-2"><Button size="sm" disabled={i === 0} onClick={() => onMove(-1)}>Move earlier</Button><Button size="sm" disabled={i === s.doc.v.length - 1} onClick={() => onMove(1)}>Move later</Button></div></div>; }
  if (k === "s") { const c = sel as T.SClip; const up = (p: Partial<T.SClip>) => s.set((d) => T.patchS(d, c.id, p));
    return <div className="space-y-3"><div className="text-[13px] font-semibold">{c.lane === 0 ? "Voice / sound effect" : "Music"} · {c.asset.name}</div>
      <Field label="Track"><Select aria-label="Track" value={c.lane} onChange={(e) => up({ lane: +e.target.value as 0 | 1 })}><option value={0}>Voice / SFX</option><option value={1}>Music</option></Select></Field>
      <div className="grid grid-cols-3 gap-2"><Field label="Starts at (s)"><Num label="Starts at" value={c.at} onChange={(n) => up({ at: n })} /></Field><Field label="From (s)"><Num label="Source start" value={c.start} max={c.end - 0.1} onChange={(n) => up({ start: n })} /></Field><Field label="To (s)"><Num label="Source end" value={c.end} min={c.start + 0.1} max={c.asset.duration || undefined} onChange={(n) => up({ end: n })} /></Field></div>
      <Range label="Volume" value={c.volume} min={0} max={2} step={0.05} onChange={(n) => up({ volume: n })} fmt={(n) => `${Math.round(n * 100)}%`} />
      <div className="grid grid-cols-2 gap-2"><Field label="Fade in (s)"><Num label="Fade in" value={c.fadeIn} max={30} step={0.5} onChange={(n) => up({ fadeIn: n })} /></Field><Field label="Fade out (s)"><Num label="Fade out" value={c.fadeOut} max={30} step={0.5} onChange={(n) => up({ fadeOut: n })} /></Field></div>
      <Switch checked={c.duck} onChange={(b) => up({ duck: b })} label="Lower this sound while someone speaks" /><p className="text-[12px] text-muted">Plays from {dur(c.at)} to {dur(c.at + c.end - c.start)}. Anything past the end of the picture is cut.</p></div>; }
  if (k === "c") { const c = sel as T.CCue; const up = (p: Partial<T.CCue>) => s.set((d) => ({ ...d, cues: d.cues.map((x) => (x.id === c.id ? { ...x, ...p } : x)) }));
    return <div className="space-y-3"><div className="text-[13px] font-semibold">Caption</div><Field label="Text"><Textarea aria-label="Caption text" rows={3} value={c.text} onChange={(e) => up({ text: e.target.value.slice(0, 500), words: undefined })} /></Field>
      <div className="grid grid-cols-2 gap-2"><Field label="Start (s)"><Num label="Caption start" value={c.start} max={c.end - 0.2} onChange={(n) => up({ start: n, words: undefined })} /></Field><Field label="End (s)"><Num label="Caption end" value={c.end} min={c.start + 0.2} onChange={(n) => up({ end: n, words: undefined })} /></Field></div></div>; }
  const m = sel as T.Marker; const up = (p: Partial<T.Marker>) => s.set((d) => ({ ...d, markers: d.markers.map((x) => (x.id === m.id ? { ...x, ...p } : x)) }));
  return <div className="space-y-3"><div className="text-[13px] font-semibold">Marker</div><Field label="Label"><Input aria-label="Marker label" maxLength={80} value={m.label} onChange={(e) => up({ label: e.target.value })} /></Field><Field label="Time (s)"><Num label="Marker time" value={m.t} onChange={(n) => up({ t: n })} /></Field>
    <Field label="Chapters" hint="Markers become YouTube-style chapter lines. The first one is always at 0:00."><div className="flex items-center gap-2"><CopyButton text={T.chapters(s.doc.markers)} label="Copy chapters" /><span className="text-[12px] text-muted">{s.doc.markers.length} marker(s)</span></div></Field></div>;
}

// ------------------------------------------------------------------ captions
export function CaptionsPanel({ s, t, onSeek, style, setStyle, burn, setBurn, saveSrt, setSaveSrt }: { s: Studio; t: number; onSeek: (t: number) => void; style: string; setStyle: (v: string) => void; burn: boolean; setBurn: (b: boolean) => void; saveSrt: boolean; setSaveSrt: (b: boolean) => void }) {
  const toast = useApp((x) => x.toast); const [busy, setBusy] = useState<{ label: string; p: number } | null>(null); const [picker, setPicker] = useState(false); const stopFlag = useRef({ cancelled: false });
  const assets = [...new Map(s.doc.v.map((c) => [c.asset.id, c.asset])).values()];
  const generate = async () => {
    stopFlag.current = { cancelled: false }; let tr = { ...s.transcripts };
    try {
      for (const [i, a] of assets.entries()) {
        if (tr[a.id]) continue;
        setBusy({ label: `Listening to ${a.name} (${i + 1}/${assets.length})`, p: 0 });
        const r = await runJob<any>("/transcribe", { asset_id: a.id }, (p) => setBusy({ label: `Listening to ${a.name} (${i + 1}/${assets.length})`, p }), stopFlag.current);
        const c = await api.get<{ cues: T.Transcript[] }>(`/video/cues?asset_id=${r.transcript_asset_id}`);
        tr = { ...tr, [a.id]: c.cues };
      }
      s.setTranscripts(tr); s.set((d) => ({ ...d, cues: T.remapCues(tr, d.v) }));
      toast("Captions added to the timeline. Edit any caption by clicking it.", "good");
    } catch (e: any) { if (e.message !== "Cancelled") toast(e.code === "no_model" || /model/i.test(e.message) ? "Install a speech-recognition model in Model Center first." : e.message, "bad"); } finally { setBusy(null); }
  };
  const resync = () => { s.set((d) => ({ ...d, cues: T.remapCues(s.transcripts, d.v) })); toast("Captions rebuilt from the speech, following your edits.", "good"); };
  const importFile = async (a: any) => { try { const c = await api.get<{ cues: T.Transcript[] }>(`/video/cues?asset_id=${a.id}`); s.set((d) => ({ ...d, cues: c.cues.map((x) => ({ id: T.nid(), start: x.start, end: x.end, text: x.text })) })); } catch (e: any) { toast(e.message, "bad"); } };
  const cues = [...s.doc.cues].sort((a, b) => a.start - b.start);
  const hasTr = assets.some((a) => s.transcripts[a.id]);
  return <div className="space-y-3">
    <ModelBanner task="speech_recognition" label="A speech-recognition model" body="Automatic captions need a Whisper model. You can still import a subtitle file or type captions by hand." />
    <div className="flex flex-wrap gap-2"><Button variant="primary" icon={<Wand2 className="size-3.5" />} disabled={!s.doc.v.length || !!busy} onClick={generate}>Auto-caption</Button>{hasTr && <Button disabled={!!busy} onClick={resync}>Re-sync after edits</Button>}<Button disabled={!!busy} onClick={() => setPicker(true)}>Import SRT / VTT</Button><Button icon={<Plus className="size-3.5" />} onClick={() => s.addCue(t)}>Add at playhead</Button></div>
    {busy && <div className="space-y-1"><div className="flex justify-between text-[12px] text-muted"><span>{busy.label}</span><button className="text-accent underline" onClick={() => (stopFlag.current.cancelled = true)}>Cancel</button></div><div className="h-1.5 overflow-hidden rounded bg-ink/10"><div className="h-full bg-accent-fill transition-all" style={{ width: `${Math.round(busy.p * 100)}%` }} /></div></div>}
    <p className="text-[12px] text-muted">Captions are built from what is said in each video and follow your cuts, reordering and speed changes. Re-sync replaces captions you typed by hand.</p>
    <div className="grid grid-cols-2 gap-3"><Field label="Style"><Select aria-label="Caption style" value={style} onChange={(e) => setStyle(e.target.value)}>{["classic", "minimal", "bold", "highlight"].map((x) => <option key={x}>{x}</option>)}</Select></Field><div className="space-y-2 pt-6"><Switch checked={burn} onChange={setBurn} label="Burn into video" /></div></div>
    <Switch checked={saveSrt} onChange={setSaveSrt} label="Also save an .srt file when rendering" />
    <div className="max-h-64 space-y-1.5 overflow-y-auto pr-1" role="list" aria-label="Caption list">{cues.length === 0 ? <p className="rounded-lg bg-subtle p-3 text-[12.5px] text-muted">No captions yet.</p> : cues.map((c) => <div role="listitem" key={c.id} className={`flex items-start gap-2 rounded-lg p-1.5 hairline ${s.sel?.kind === "c" && s.sel.id === c.id ? "bg-accent/10" : ""}`}>
      <button className="mt-1.5 shrink-0 font-mono text-[11px] text-muted hover:text-accent" onClick={() => { s.setSel({ kind: "c", id: c.id }); onSeek(c.start); }} aria-label={`Go to ${timecode(c.start)}`}>{timecode(c.start)}</button>
      <Input aria-label={`Caption at ${timecode(c.start)}`} className="!h-8 flex-1" value={c.text} onChange={(e) => s.set((d) => ({ ...d, cues: d.cues.map((x) => (x.id === c.id ? { ...x, text: e.target.value.slice(0, 500), words: undefined } : x)) }))} onFocus={() => s.setSel({ kind: "c", id: c.id })} />
      <Button size="sm" variant="ghost" aria-label="Delete caption" icon={<Trash2 className="size-3.5" />} onClick={() => s.remove({ kind: "c", id: c.id })} /></div>)}</div>
    <AssetPicker open={picker} onClose={() => setPicker(false)} kinds={["subtitle"]} onPick={(a) => importFile(a[0])} />
  </div>;
}

// ------------------------------------------------------------------ export
export function ExportPanel({ s, t, o, setO, caption, onTotal }: { s: Studio; t: number; o: Record<string, any>; setO: React.Dispatch<React.SetStateAction<Record<string, any>>>; caption: { style: string; burn: boolean; saveSrt: boolean }; onTotal: number }) {
  const presets = useQuery({ queryKey: ["presets"], queryFn: () => api.get<any[]>("/video/presets") }); const projects = useProjects(); const toast = useApp((x) => x.toast);
  const job = useStartJob("/video/render"); const pjob = useStartJob("/video/render");
  const [preset, setPreset] = useState(""); const [name, setName] = useState(""); const [project, setProject] = useState("");
  const set = (k: string, v: any) => setO((x) => ({ ...x, [k]: v }));
  const total = onTotal; const err = T.validate(s.doc);
  const est = useQuery({ queryKey: ["estimate", Math.round(total)], queryFn: () => api.get<any>(`/video/estimate?seconds=${total}`), enabled: total > 0, staleTime: 30000 });
  const applyPreset = (id: string) => { setPreset(id); const p = presets.data?.find((x) => x.id === id); if (p) setO((x) => ({ ...x, aspect: p.aspect, resolution: p.resolution, crf: p.crf, fit: p.fit ?? x.fit })); };
  const fname = name || (s.doc.v[0]?.asset.name.replace(/\.[^.]+$/, "") ?? "export") + "_edit";
  const render = async () => {
    if (err) return toast(err, "bad");
    await job.start({ name: fname, preset: preset || null, project_id: project ? +project : null, edl: T.toEdl(s.doc, o, caption) });
    if (caption.saveSrt && s.doc.cues.length) { try { await api.post("/assets/text", { content: T.srt([...s.doc.cues].sort((a, b) => a.start - b.start)), name: `${fname}.srt`, kind: "subtitle", project_id: project ? +project : null }); } catch { /* the video is the main result */ } }
  };
  const preview = () => { const a = Math.min(Math.max(0, t), Math.max(0, total - 0.5)); const w = T.sliceDoc(s.doc, a, Math.min(total, a + 5)); const e = T.validate(w); if (e) return toast(e, "bad"); pjob.start({ name: "preview", project_id: null, edl: T.toEdl(w, { ...o, resolution: "480p", crf: 32, normalize_audio: false }, caption) }); };
  return <div className="space-y-3">
    <Field label="Preset"><Select aria-label="Preset" value={preset} onChange={(e) => applyPreset(e.target.value)}><option value="">Custom</option>{presets.data?.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</Select></Field>
    <div className="grid grid-cols-2 gap-3"><Field label="Aspect"><Select aria-label="Aspect" value={o.aspect} onChange={(e) => set("aspect", e.target.value)}>{["keep", "16:9", "9:16", "1:1", "4:5", "4:3"].map((a) => <option key={a}>{a}</option>)}</Select></Field><Field label="Fit"><Select aria-label="Fit" value={o.fit} onChange={(e) => set("fit", e.target.value)}><option value="crop">Crop to fill</option><option value="pad">Add bars</option></Select></Field></div>
    {o.aspect !== "keep" && o.fit === "crop" && <Range label="Crop focus (left ↔ right)" value={o.focus_x} min={0} max={1} step={0.01} onChange={(n) => set("focus_x", n)} fmt={(n) => `${Math.round(n * 100)}%`} />}
    <div className="grid grid-cols-2 gap-3"><Field label="Resolution"><Select aria-label="Resolution" value={o.resolution} onChange={(e) => set("resolution", e.target.value)}>{["source", "480p", "720p", "1080p", "1440p", "2160p"].map((a) => <option key={a}>{a}</option>)}</Select></Field><Field label="Rotate"><Select aria-label="Rotate" value={o.rotate} onChange={(e) => set("rotate", +e.target.value)}>{[0, 90, 180, 270].map((a) => <option key={a} value={a}>{a}°</option>)}</Select></Field></div>
    <Range label="Quality (CRF" value={o.crf} min={14} max={35} step={1} onChange={(n) => set("crf", n)} fmt={(n) => `${n})`} />
    <Switch checked={o.normalize_audio} onChange={(b) => set("normalize_audio", b)} label="Normalize loudness" /><Switch checked={o.mute} onChange={(b) => set("mute", b)} label="Mute original audio" />
    <Field label="File name"><Input aria-label="File name" value={name} placeholder={fname} onChange={(e) => setName(e.target.value)} /></Field>
    <Field label="Project"><Select aria-label="Project" value={project} onChange={(e) => setProject(e.target.value)}><option value="">None</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
    <div className="flex gap-2"><Button className="flex-1" disabled={!!err || pjob.running} loading={pjob.starting} onClick={preview}>Preview 5 s</Button><Button variant="primary" className="flex-1" disabled={!!err || job.running} loading={job.starting} icon={<Download className="size-4" />} onClick={render}>Render</Button></div>
    <p className="text-[12px] text-muted">{err ?? `${dur(total)} result. `}{est.data?.seconds != null ? `Estimated render time: about ${est.data.seconds < 90 ? Math.round(est.data.seconds) + " s" : Math.round(est.data.seconds / 60) + " min"}. ` : ""}{est.data?.basis}</p>
    <JobStatus j={pjob} onRetry={preview} />{pjob.done && <div><div className="mb-1 text-[12px] font-medium text-muted">5-second preview from the playhead (low quality; the final will look better)</div><ResultAssets ids={[pjob.result.asset_id]} /></div>}
    <JobStatus j={job} onRetry={render} />{job.done && <ResultAssets ids={[job.result.asset_id]} />}
    {s.doc.markers.length > 0 && <div className="flex items-center gap-2 border-t pt-3 text-[12.5px]"><Badge>{s.doc.markers.length} markers</Badge><CopyButton text={T.chapters(s.doc.markers)} label="Copy chapters for YouTube" /></div>}
  </div>;
}
