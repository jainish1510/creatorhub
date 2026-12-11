import { useQuery } from "@tanstack/react-query";
import { Clapperboard, Film, Plus, Redo2, Scissors, Trash2, Undo2 } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AssetField, JobStatus, ModelBanner, Player, ResultAssets } from "@/components/common";
import { Badge, Button, Card, Disclosure, EmptyState, Field, Input, PageHeader, Select, Switch, Tabs } from "@/components/ui";
import { api, proxyUrl } from "@/lib/api";
import { useHistory } from "@/lib/history";
import { isTyping } from "@/components/Shortcuts";
import TextEdit from "./TextEdit";
import { cn, dur, timecode } from "@/lib/format";
import { useJob, useProjects, useStartJob } from "@/lib/hooks";
import type { Asset } from "@/lib/types";
import { useApp } from "@/stores/app";

type Tab = "editor" | "text" | "clips" | "tools";
export default function Video() {
  const [sp, setSp] = useSearchParams(); const tab = (sp.get("tab") as Tab) || "editor";
  return <div><PageHeader title="Video Studio" subtitle="Edit, caption and export. Your imported originals are never changed — every result is a new file." tabs={<Tabs value={tab} onChange={(t) => setSp({ tab: t })} tabs={[{ id: "editor", label: "Editor" }, { id: "text", label: "Edit by text" }, { id: "clips", label: "Clip finder" }, { id: "tools", label: "Utilities" }]} />} />
    {tab === "editor" && <Editor />}{tab === "text" && <TextEdit />}{tab === "clips" && <ClipFinder />}{tab === "tools" && <VideoTools />}</div>;
}

type EClip = { key: number; start: number; end: number; speed: number; volume: number; fade_in: number; fade_out: number };
let KEY = 1;
function Editor() {
  const [asset, setAsset] = useState<Asset | null>(null); const hist = useHistory<EClip[]>([]); const clips = hist.state; const setClips = hist.set; const [sel, setSel] = useState<number | null>(null); const vref = useRef<HTMLVideoElement>(null); const [t, setT] = useState(0);
  const presets = useQuery({ queryKey: ["presets"], queryFn: () => api.get<any[]>("/video/presets") }); const projects = useProjects(); const job = useStartJob("/video/render"); const toast = useApp((s) => s.toast);
  const [o, setO] = useState<any>({ aspect: "keep", fit: "crop", focus_x: 0.5, resolution: "source", crf: 21, normalize_audio: false, mute: false, rotate: 0 }); const [music, setMusic] = useState<Asset | null>(null); const [mvol, setMvol] = useState(0.2); const [duck, setDuck] = useState(true);
  const [subs, setSubs] = useState<Asset | null>(null); const [subStyle, setSubStyle] = useState("classic"); const [name, setName] = useState("export"); const [project, setProject] = useState(""); const [preset, setPreset] = useState("");
  const set = (k: string, v: any) => setO((x: any) => ({ ...x, [k]: v }));
  useEffect(() => { if (asset?.duration) { const c = { key: KEY++, start: 0, end: asset.duration, speed: 1, volume: 1, fade_in: 0, fade_out: 0 }; hist.reset([c]); setSel(c.key); setName(asset.name.replace(/\.[^.]+$/, "") + "_edit"); } else hist.reset([]); }, [asset?.id]);
  useEffect(() => { const v = vref.current; if (!v) return; const h = () => setT(v.currentTime); v.addEventListener("timeupdate", h); return () => v.removeEventListener("timeupdate", h); }, [asset?.id]);
  useEffect(() => { if (clips.length && !clips.some((c) => c.key === sel)) setSel(clips[0].key); }, [clips, sel]);
  const total = clips.reduce((s, c) => s + (c.end - c.start) / c.speed, 0); const cur = clips.find((c) => c.key === sel);
  const upd = (k: number, p: Partial<EClip>) => setClips((cs) => cs.map((c) => (c.key === k ? { ...c, ...p } : c)));
  const split = () => { const v = vref.current; if (!v || !cur) return; const at = v.currentTime; if (at <= cur.start + 0.1 || at >= cur.end - 0.1) return toast("Move the playhead inside the selected piece first", "info"); const n = { ...cur, key: KEY++, start: at }; setClips((cs) => cs.flatMap((c) => (c.key === cur.key ? [{ ...c, end: at }, n] : [c]))); setSel(n.key); };
  const applyPreset = (id: string) => { setPreset(id); const p = presets.data?.find((x) => x.id === id); if (p) setO((x: any) => ({ ...x, aspect: p.aspect, resolution: p.resolution, crf: p.crf, fit: p.fit ?? x.fit })); };
  const edl = (cs: EClip[], extra: any = {}) => ({ clips: cs.map((c) => ({ asset_id: asset!.id, start: c.start, end: c.end, speed: c.speed, volume: c.volume, fade_in: c.fade_in, fade_out: c.fade_out })), ...o, crf: +o.crf, music: music ? { asset_id: music.id, volume: mvol, duck } : null, subtitles: subs ? { asset_id: subs.id, style: subStyle, burn: true } : null, ...extra });
  const render = () => job.start({ name, preset: preset || null, project_id: project ? +project : null, edl: edl(clips) });
  // quick low-quality sample of the next 5 seconds so settings can be judged before a full render
  const pjob = useStartJob("/video/render");
  const preview = () => { if (!cur) return; const at = Math.min(Math.max(t, cur.start), cur.end - 0.5); pjob.start({ name: "preview", project_id: null, edl: edl([{ ...cur, start: at, end: Math.min(cur.end, at + 5), fade_in: 0, fade_out: 0 }], { resolution: "480p", crf: 32, normalize_audio: false }) }); };
  const est = useQuery({ queryKey: ["estimate", Math.round(total)], queryFn: () => api.get<any>(`/video/estimate?seconds=${total}`), enabled: total > 0, staleTime: 30000 });
  // fast preview copy: big files stutter while editing, so editing uses a small copy; exports always use the original
  const proxy = useQuery({ queryKey: ["proxy", asset?.id], queryFn: () => api.get<any>(`/assets/${asset!.id}/proxy-status`), enabled: !!asset, refetchInterval: (q) => (q.state.data?.ready ? false : 2500) });
  const [proxyJob, setProxyJob] = useState<number | null>(null); const pj = useJob(proxyJob);
  const needProxy = !!asset && (asset.height ?? 0) > 720;
  useEffect(() => { if (asset && needProxy && proxy.data && !proxy.data.ready && !proxyJob) api.post<any>(`/assets/${asset.id}/proxy`).then((r) => r.job_id && setProxyJob(r.job_id)).catch(() => {}); }, [asset?.id, proxy.data?.ready, needProxy]);
  useEffect(() => { setProxyJob(null); }, [asset?.id]);
  const useProxy = !!proxy.data?.ready && needProxy;
  const seek = (to: number) => { const v = vref.current; if (v) { v.currentTime = Math.max(0, Math.min(asset?.duration ?? 0, to)); setT(v.currentTime); } };
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (isTyping(e.target) || !asset) return; const v = vref.current; const ctrl = e.ctrlKey || e.metaKey;
      if (ctrl && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? hist.redo() : hist.undo(); return; }
      if (ctrl || e.altKey) return;
      const key = e.key.toLowerCase();
      if (key === " " && v) { e.preventDefault(); v.paused ? v.play() : v.pause(); }
      else if (key === "j") seek((v?.currentTime ?? 0) - 5); else if (key === "l") seek((v?.currentTime ?? 0) + 5);
      else if (e.key === "ArrowLeft") { e.preventDefault(); seek((v?.currentTime ?? 0) - (e.shiftKey ? 1 : 1 / 30)); } else if (e.key === "ArrowRight") { e.preventDefault(); seek((v?.currentTime ?? 0) + (e.shiftKey ? 1 : 1 / 30)); }
      else if (key === "s") split(); else if (key === "i" && cur && v) upd(cur.key, { start: Math.min(v.currentTime, cur.end - 0.2) }); else if (key === "o" && cur && v) upd(cur.key, { end: Math.max(v.currentTime, cur.start + 0.2) });
      else if ((e.key === "Delete" || e.key === "Backspace") && cur && clips.length > 1) { setClips((cs) => cs.filter((c) => c.key !== cur.key)); setSel(null); }
    };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  });
  if (!asset) return <Card className="max-w-xl p-6"><EmptyState icon={<Film />} title="Choose a video to edit" body="Import one or pick from your library." action={<div className="w-64"><AssetField kinds={["video"]} value={asset} onChange={setAsset} placeholder="Choose a video…" /></div>} /></Card>;
  const dtot = asset.duration ?? 1;
  return <div className="grid gap-6 xl:grid-cols-[1fr_340px]"><div className="space-y-4 min-w-0">
    <div className="flex items-center gap-2"><div className="w-72"><AssetField kinds={["video"]} value={asset} onChange={setAsset} /></div><Badge>{dur(total)} result</Badge><div className="flex-1" /><Button size="sm" icon={<Undo2 className="size-3.5" />} disabled={!hist.canUndo} onClick={hist.undo} aria-label="Undo" /><Button size="sm" icon={<Redo2 className="size-3.5" />} disabled={!hist.canRedo} onClick={hist.redo} aria-label="Redo" /></div>
    {needProxy && <p className="text-[12px] text-muted">{useProxy ? "Playing a small preview copy so editing stays smooth. Exports use your original file." : pj.running ? `Preparing a small preview copy for smooth editing… ${Math.round(pj.progress * 100)}%` : proxy.data ? "Preparing a preview copy…" : null}</p>}
    <div className="overflow-hidden rounded-xl bg-black"><Player asset={asset} videoRef={vref} src={useProxy ? proxyUrl(asset.id) : undefined} className="mx-auto max-h-[46vh]" /></div>
    <div className="flex flex-wrap items-center gap-2"><Button size="sm" icon={<Scissors className="size-3.5" />} onClick={split}>Split at playhead</Button><Button size="sm" disabled={!cur} onClick={() => vref.current && cur && upd(cur.key, { start: Math.min(vref.current.currentTime, cur.end - 0.2) })}>Set start here</Button><Button size="sm" disabled={!cur} onClick={() => vref.current && cur && upd(cur.key, { end: Math.max(vref.current.currentTime, cur.start + 0.2) })}>Set end here</Button><Button size="sm" variant="ghost" icon={<Trash2 className="size-3.5" />} disabled={!cur || clips.length < 2} onClick={() => { setClips((cs) => cs.filter((c) => c.key !== sel)); setSel(null); }}>Remove piece</Button><span className="ml-auto font-mono text-[12px] text-muted">{timecode(t)}</span></div>
    <Card className="p-3"><div className="relative flex h-14 gap-0.5 rounded-lg bg-subtle p-1">{clips.map((c, i) => <button key={c.key} onClick={() => { setSel(c.key); if (vref.current) vref.current.currentTime = c.start; }} style={{ width: `${((c.end - c.start) / c.speed / Math.max(total, 0.1)) * 100}%` }} className={cn("min-w-[24px] overflow-hidden rounded-md px-2 text-left text-[11px] font-medium", sel === c.key ? "bg-accent-fill text-white" : "bg-accent/25 text-accent hover:bg-accent/35")}>{i + 1}<div>{dur(c.end - c.start)}</div></button>)}</div>
      <input type="range" min={0} max={dtot} step={0.05} value={t} onChange={(e) => { setT(+e.target.value); if (vref.current) vref.current.currentTime = +e.target.value; }} className="mt-3 w-full" aria-label="Playhead" />
      <p className="mt-1 text-[11.5px] text-faint">Pieces play in order. Reorder with the arrows in the piece settings.</p></Card>
    {cur && <Card className="grid gap-4 p-4 sm:grid-cols-3"><div className="text-[13px] font-semibold sm:col-span-3">Piece {clips.findIndex((c) => c.key === cur.key) + 1} · {timecode(cur.start)} → {timecode(cur.end)}</div>
      <Field label={`Speed ${cur.speed}×`}><input type="range" min={0.25} max={4} step={0.25} value={cur.speed} onChange={(e) => upd(cur.key, { speed: +e.target.value })} className="w-full" /></Field><Field label={`Volume ${Math.round(cur.volume * 100)}%`}><input type="range" min={0} max={2} step={0.05} value={cur.volume} onChange={(e) => upd(cur.key, { volume: +e.target.value })} className="w-full" /></Field>
      <div className="grid grid-cols-2 gap-2"><Field label="Fade in (s)"><Input type="number" min={0} step={0.5} value={cur.fade_in} onChange={(e) => upd(cur.key, { fade_in: +e.target.value })} /></Field><Field label="Fade out (s)"><Input type="number" min={0} step={0.5} value={cur.fade_out} onChange={(e) => upd(cur.key, { fade_out: +e.target.value })} /></Field></div>
      <div className="flex gap-2 sm:col-span-3"><Button size="sm" disabled={clips[0]?.key === cur.key} onClick={() => setClips((cs) => { const i = cs.findIndex((c) => c.key === cur.key); const n = [...cs]; [n[i - 1], n[i]] = [n[i], n[i - 1]]; return n; })}>Move earlier</Button><Button size="sm" disabled={clips[clips.length - 1]?.key === cur.key} onClick={() => setClips((cs) => { const i = cs.findIndex((c) => c.key === cur.key); const n = [...cs]; [n[i + 1], n[i]] = [n[i], n[i + 1]]; return n; })}>Move later</Button></div></Card>}
  </div>
    <div className="space-y-4"><Card className="space-y-4 p-4"><div className="font-semibold">Export</div>
      <Field label="Preset"><Select value={preset} onChange={(e) => applyPreset(e.target.value)}><option value="">Custom</option>{presets.data?.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</Select></Field>
      <div className="grid grid-cols-2 gap-3"><Field label="Aspect"><Select value={o.aspect} onChange={(e) => set("aspect", e.target.value)}>{["keep", "16:9", "9:16", "1:1", "4:5", "4:3"].map((a) => <option key={a}>{a}</option>)}</Select></Field><Field label="Fit"><Select value={o.fit} onChange={(e) => set("fit", e.target.value)}><option value="crop">Crop to fill</option><option value="pad">Add bars</option></Select></Field></div>
      {o.aspect !== "keep" && o.fit === "crop" && <Field label={`Crop focus (left ↔ right) ${Math.round(o.focus_x * 100)}%`}><input type="range" min={0} max={1} step={0.01} value={o.focus_x} onChange={(e) => set("focus_x", +e.target.value)} className="w-full" /></Field>}
      <div className="grid grid-cols-2 gap-3"><Field label="Resolution"><Select value={o.resolution} onChange={(e) => set("resolution", e.target.value)}>{["source", "480p", "720p", "1080p", "1440p", "2160p"].map((a) => <option key={a}>{a}</option>)}</Select></Field><Field label="Rotate"><Select value={o.rotate} onChange={(e) => set("rotate", +e.target.value)}>{[0, 90, 180, 270].map((a) => <option key={a} value={a}>{a}°</option>)}</Select></Field></div>
      <Field label={`Quality (CRF ${o.crf})`} hint="Lower is better quality and a bigger file."><input type="range" min={14} max={35} value={o.crf} onChange={(e) => set("crf", +e.target.value)} className="w-full" /></Field>
      <Disclosure label="Captions"><div className="mt-2 space-y-3"><Field label="Subtitle file (SRT/VTT)" hint="Transcribe in Audio Studio to create one."><AssetField kinds={["subtitle"]} value={subs} onChange={setSubs} /></Field><Field label="Style"><Select value={subStyle} onChange={(e) => setSubStyle(e.target.value)}>{["classic", "minimal", "bold", "highlight"].map((s) => <option key={s}>{s}</option>)}</Select></Field></div></Disclosure>
      <Disclosure label="Music & audio"><div className="mt-2 space-y-3"><Field label="Background music"><AssetField kinds={["audio"]} value={music} onChange={setMusic} /></Field>{music && <><Field label={`Music level ${Math.round(mvol * 100)}%`}><input type="range" min={0.02} max={1} step={0.02} value={mvol} onChange={(e) => setMvol(+e.target.value)} className="w-full" /></Field><Switch checked={duck} onChange={setDuck} label="Lower music while someone speaks" /></>}<Switch checked={o.normalize_audio} onChange={(b) => set("normalize_audio", b)} label="Normalize loudness" /><Switch checked={o.mute} onChange={(b) => set("mute", b)} label="Mute original audio" /></div></Disclosure>
      <Field label="File name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field><Field label="Project"><Select value={project} onChange={(e) => setProject(e.target.value)}><option value="">None</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
      <div className="flex gap-2"><Button className="flex-1" disabled={!cur || pjob.running} loading={pjob.starting} onClick={preview}>Preview 5 s</Button><Button variant="primary" className="flex-1" disabled={!clips.length || job.running} loading={job.starting} icon={<Film className="size-4" />} onClick={render}>Render</Button></div>
      <p className="text-[12px] text-muted">{est.data?.seconds != null ? `Estimated render time: about ${est.data.seconds < 90 ? Math.round(est.data.seconds) + " s" : Math.round(est.data.seconds / 60) + " min"}. ` : ""}{est.data?.basis}</p></Card>
      <JobStatus j={pjob} onRetry={preview} />{pjob.done && <div><div className="mb-1 text-[12px] font-medium text-muted">5-second preview (low quality, final will look better)</div><ResultAssets ids={[pjob.result.asset_id]} /></div>}
      <JobStatus j={job} onRetry={render} />{job.done && <ResultAssets ids={[job.result.asset_id]} />}</div></div>;
}

function ClipFinder() {
  const [video, setVideo] = useState<Asset | null>(null); const [tr, setTr] = useState<Asset | null>(null); const [step, setStep] = useState(1);
  const tjob = useStartJob("/transcribe"); const ajob = useStartJob("/video/clips/analyze"); const rjob = useStartJob("/video/clips/render"); const toast = useApp((s) => s.toast);
  const [p, setP] = useState<any>({ n: 5, min_duration: 20, max_duration: 60, aspect: "9:16", use_llm: true }); const [clips, setClips] = useState<any[]>([]); const [ro, setRo] = useState<any>({ captions: true, caption_style: "highlight", aspect: "9:16", resolution: "1080p", normalize: true }); const [pick, setPick] = useState<Record<number, boolean>>({});
  useEffect(() => { if (tjob.done && tjob.result.transcript_asset_id) { api.get<Asset>(`/assets/${tjob.result.transcript_asset_id}`).then(setTr); } }, [tjob.done]);
  useEffect(() => { if (ajob.done) { setClips(ajob.result.clips ?? []); setPick(Object.fromEntries((ajob.result.clips ?? []).map((_: any, i: number) => [i, true]))); setStep(3); } }, [ajob.done]);
  const analyze = () => ajob.start({ asset_id: video!.id, transcript_asset_id: tr!.id, ...p, n: +p.n, min_duration: +p.min_duration, max_duration: +p.max_duration });
  const sel = clips.map((c, i) => ({ ...c, i })).filter((c) => pick[c.i]);
  const render = () => rjob.start({ asset_id: video!.id, transcript_asset_id: tr?.id ?? null, clips: sel.map((c) => ({ start: +c.start, end: +c.end, focus_x: c.focus_x ?? null, name: c.title || undefined })), options: { ...ro, aspect: p.aspect } });
  const edit = (i: number, k: string, v: number) => setClips((cs) => cs.map((c, j) => (j === i ? { ...c, [k]: v } : c)));
  return <div className="max-w-4xl space-y-5"><ModelBanner task="speech_recognition" label="A speech-recognition model" body="Finding clips needs a transcript. Install a Whisper model, or import an existing SRT/VTT file instead." />
    <Card className="space-y-4 p-5"><div className="flex items-center gap-2"><Badge tone="accent">1</Badge><span className="font-semibold">Pick a video and its transcript</span></div>
      <div className="grid gap-4 md:grid-cols-2"><Field label="Video"><AssetField kinds={["video", "audio"]} value={video} onChange={(a) => { setVideo(a); setTr(null); }} /></Field><Field label="Transcript" hint="An SRT/VTT, or a JSON transcript created here."><AssetField kinds={["subtitle", "text"]} value={tr} onChange={setTr} /></Field></div>
      <div className="flex flex-wrap items-center gap-2"><Button disabled={!video || tjob.running} loading={tjob.starting} icon={<Clapperboard className="size-3.5" />} onClick={() => tjob.start({ asset_id: video!.id })}>Transcribe this video with Whisper</Button><span className="text-[12.5px] text-muted">or choose a transcript file above</span></div><JobStatus j={tjob} onRetry={() => tjob.start({ asset_id: video!.id })} />{tjob.done && <p className="text-[13px] text-good">Transcript ready.</p>}</Card>
    <Card className="space-y-4 p-5"><div className="flex items-center gap-2"><Badge tone="accent">2</Badge><span className="font-semibold">Find candidate moments</span></div>
      <div className="grid gap-3 sm:grid-cols-4"><Field label="How many"><Input type="number" min={1} max={20} value={p.n} onChange={(e) => setP({ ...p, n: e.target.value })} /></Field><Field label="Min length (s)"><Input type="number" value={p.min_duration} onChange={(e) => setP({ ...p, min_duration: e.target.value })} /></Field><Field label="Max length (s)"><Input type="number" value={p.max_duration} onChange={(e) => setP({ ...p, max_duration: e.target.value })} /></Field><Field label="Shape"><Select value={p.aspect} onChange={(e) => setP({ ...p, aspect: e.target.value })}><option>9:16</option><option>1:1</option><option>16:9</option></Select></Field></div>
      <Switch checked={p.use_llm} onChange={(b) => setP({ ...p, use_llm: b })} label="Also ask my local writing model to rate candidates (slower, optional)" />
      <Button variant="primary" disabled={!video || !tr || ajob.running} loading={ajob.starting} onClick={analyze}>Find clips</Button><JobStatus j={ajob} onRetry={analyze} /></Card>
    {step >= 3 && <Card className="space-y-4 p-5"><div className="flex items-center gap-2"><Badge tone="accent">3</Badge><span className="font-semibold">Review, adjust and render</span></div>
      <p className="rounded-lg bg-subtle p-3 text-[12.5px] text-muted">{ajob.result.disclaimer} {ajob.result.note}</p>
      {!clips.length ? <EmptyState title="No suitable moments found" body="Try a longer video, a shorter minimum length, or a better transcript." /> : <div className="space-y-3">{clips.map((c, i) => <div key={i} className={cn("rounded-xl p-4 hairline", pick[i] ? "bg-accent/[.04]" : "opacity-60")}><div className="flex items-start gap-3"><input type="checkbox" className="mt-1" checked={!!pick[i]} onChange={() => setPick({ ...pick, [i]: !pick[i] })} /><div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2"><span className="text-[14px] font-semibold">{c.title || `Moment ${i + 1}`}</span><Badge tone="accent">Heuristic score {Number(c.final).toFixed(1)}/10</Badge>{c.llm_score != null && <Badge>Model {c.llm_score}/10</Badge>}</div>
        <p className="mt-1 line-clamp-3 text-[13px] text-muted">{c.text}</p>{c.reason && <p className="mt-1 text-[12.5px] text-muted">Why: {c.reason}</p>}
        <div className="mt-2 flex flex-wrap items-end gap-2"><Field label="Start (s)"><Input type="number" step="0.1" className="!w-24" value={c.start} onChange={(e) => edit(i, "start", +e.target.value)} /></Field><Field label="End (s)"><Input type="number" step="0.1" className="!w-24" value={c.end} onChange={(e) => edit(i, "end", +e.target.value)} /></Field><span className="pb-2 text-[12.5px] text-muted">{dur(c.end - c.start)}</span>{c.focus_x != null && <Badge>speaker at {Math.round(c.focus_x * 100)}%</Badge>}</div></div></div></div>)}</div>}
      <div className="grid gap-3 border-t pt-4 sm:grid-cols-3"><Field label="Caption style"><Select value={ro.caption_style} onChange={(e) => setRo({ ...ro, caption_style: e.target.value })}>{["highlight", "bold", "classic", "minimal"].map((s) => <option key={s}>{s}</option>)}</Select></Field><Field label="Resolution"><Select value={ro.resolution} onChange={(e) => setRo({ ...ro, resolution: e.target.value })}>{["720p", "1080p"].map((s) => <option key={s}>{s}</option>)}</Select></Field><div className="space-y-2 pt-6"><Switch checked={ro.captions} onChange={(b) => setRo({ ...ro, captions: b })} label="Burn captions" /></div></div>
      <Button variant="primary" disabled={!sel.length || rjob.running} loading={rjob.starting} onClick={render}>Render {sel.length} clip{sel.length === 1 ? "" : "s"}</Button><JobStatus j={rjob} onRetry={render} />{rjob.done && <ResultAssets ids={rjob.result.asset_ids ?? []} />}</Card>}</div>;
}

function VideoTools() {
  const [tool, setTool] = useState("silence"); const [asset, setAsset] = useState<Asset | null>(null); const [p, setP] = useState<any>({ noise_db: -35, min_duration: 0.5, crf: 26, target_mb: "", format: "mp4", resolution: "720p", time: 1, best_frame: true }); const job = useStartJob("/media/op"); const [det, setDet] = useState<any>(null); const toast = useApp((s) => s.toast);
  const set = (k: string, v: any) => setP({ ...p, [k]: v });
  const opMap: Record<string, string> = { silence: "video_remove_silence", compress: "video_compress", convert: "video_convert", thumb: "video_thumbnail", audio: "video_extract_audio", resize: "video_resize" };
  const body = () => ({ op: opMap[tool], asset_id: asset!.id, ...(tool === "silence" ? { noise_db: +p.noise_db, min_duration: +p.min_duration } : {}), ...(tool === "compress" ? (p.target_mb ? { target_mb: +p.target_mb } : { crf: +p.crf }) : {}), ...(tool === "convert" || tool === "audio" ? { format: tool === "audio" ? p.aformat ?? "mp3" : p.format } : {}), ...(tool === "thumb" ? { time: +p.time, best_frame: p.best_frame } : {}), ...(tool === "resize" ? { resolution: p.resolution } : {}) });
  return <Card className="max-w-2xl space-y-4 p-5"><Field label="Utility"><Select value={tool} onChange={(e) => { setTool(e.target.value); setDet(null); job.reset(); }}><option value="silence">Remove silences</option><option value="compress">Compress</option><option value="convert">Convert format</option><option value="resize">Change resolution</option><option value="thumb">Extract thumbnail</option><option value="audio">Extract audio</option></Select></Field>
    <Field label="Video"><AssetField kinds={["video"]} value={asset} onChange={(a) => { setAsset(a); setDet(null); }} /></Field>
    {tool === "silence" && <><div className="grid grid-cols-2 gap-3"><Field label="Threshold (dB)"><Input type="number" value={p.noise_db} onChange={(e) => set("noise_db", e.target.value)} /></Field><Field label="Min silence (s)"><Input type="number" step="0.1" value={p.min_duration} onChange={(e) => set("min_duration", e.target.value)} /></Field></div><Button disabled={!asset} onClick={async () => { try { setDet(await api.post("/video/silence", { asset_id: asset!.id, noise_db: +p.noise_db, min_duration: +p.min_duration })); } catch (e: any) { toast(e.message, "bad"); } }}>Preview what would be removed</Button>{det && <p className="text-[13px]">{det.segments.length} silent parts · {dur(det.total_silence)} would be removed.</p>}</>}
    {tool === "compress" && <div className="grid grid-cols-2 gap-3"><Field label="Target size (MB)" hint="Optional. Overrides quality."><Input type="number" value={p.target_mb} onChange={(e) => set("target_mb", e.target.value)} /></Field><Field label={`Quality (CRF ${p.crf})`}><input type="range" min={18} max={35} value={p.crf} onChange={(e) => set("crf", +e.target.value)} className="mt-2 w-full" /></Field></div>}
    {tool === "convert" && <Field label="Format"><Select value={p.format} onChange={(e) => set("format", e.target.value)}>{["mp4", "mov", "mkv", "webm"].map((f) => <option key={f}>{f}</option>)}</Select></Field>}
    {tool === "audio" && <Field label="Format"><Select value={p.aformat ?? "mp3"} onChange={(e) => set("aformat", e.target.value)}>{["mp3", "wav", "m4a", "flac"].map((f) => <option key={f}>{f}</option>)}</Select></Field>}
    {tool === "resize" && <Field label="Resolution"><Select value={p.resolution} onChange={(e) => set("resolution", e.target.value)}>{["480p", "720p", "1080p", "1440p"].map((f) => <option key={f}>{f}</option>)}</Select></Field>}
    {tool === "thumb" && <div className="grid grid-cols-2 gap-3"><Field label="Time (s)"><Input type="number" step="0.5" value={p.time} onChange={(e) => set("time", e.target.value)} /></Field><div className="pt-6"><Switch checked={p.best_frame} onChange={(b) => set("best_frame", b)} label="Pick the sharpest nearby frame" /></div></div>}
    <Button variant="primary" disabled={!asset || job.running} loading={job.starting} onClick={() => job.start(body())}>Run</Button><JobStatus j={job} onRetry={() => job.start(body())} />{job.done && <>{job.result.removed_seconds != null && <p className="text-[13px] text-good">Removed {job.result.removed_seconds}s of silence.</p>}<ResultAssets ids={[job.result.asset_id]} /></>}</Card>;
}
