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
import Studio from "./Studio";
import { useStudio } from "./studio/useStudio";
import { cn, dur, timecode } from "@/lib/format";
import { useJob, useProjects, useStartJob } from "@/lib/hooks";
import type { Asset } from "@/lib/types";
import { useApp } from "@/stores/app";

type Tab = "editor" | "text" | "clips" | "tools";
export default function Video() {
  const [sp, setSp] = useSearchParams(); const raw = sp.get("tab"); const tab = (raw === "clips" || raw === "text" || raw === "tools" ? raw : "editor") as Tab;
  const studio = useStudio();
  const go = (t: Tab) => setSp(t === "editor" ? {} : { tab: t });
  return <div><PageHeader title="Clip Studio" subtitle="Find clips with AI, caption them, and edit on a timeline. Your imported originals are never changed — every result is a new file." tabs={<Tabs value={tab} onChange={go} tabs={[{ id: "editor", label: "Timeline" }, { id: "clips", label: "AI clips" }, { id: "text", label: "Edit by text" }, { id: "tools", label: "Utilities" }]} />} />
    {tab === "editor" && <Studio s={studio} />}{tab === "text" && <TextEdit />}{tab === "clips" && <ClipFinder onAdd={(a, r) => { studio.addRanges(a, r); go("editor"); }} />}{tab === "tools" && <VideoTools />}</div>;
}

function ClipFinder({ onAdd }: { onAdd: (a: Asset, ranges: { start: number; end: number; title?: string }[]) => void }) {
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
      <div className="flex flex-wrap gap-2"><Button variant="primary" disabled={!sel.length || rjob.running} loading={rjob.starting} onClick={render}>Render {sel.length} clip{sel.length === 1 ? "" : "s"} as shorts</Button><Button disabled={!sel.length || !video} onClick={() => onAdd(video!, sel.map((c) => ({ start: +c.start, end: +c.end, title: c.title })))}>Add {sel.length} to the timeline to edit</Button></div><JobStatus j={rjob} onRetry={render} />{rjob.done && <ResultAssets ids={rjob.result.asset_ids ?? []} />}</Card>}</div>;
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
