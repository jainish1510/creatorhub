import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AudioLines, Mic, ShieldCheck } from "lucide-react";
import React, { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AssetField, JobStatus, ModelBanner, ResultAssets } from "@/components/common";
import { Badge, Button, Card, EmptyState, Field, Input, KV, PageHeader, Select, Switch, Tabs, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useProjects, useStartJob } from "@/lib/hooks";
import type { Asset } from "@/lib/types";
import { useApp } from "@/stores/app";

type Tab = "tts" | "stt" | "tools" | "sync" | "voices";
export default function Audio() {
  const [sp, setSp] = useSearchParams(); const tab = (sp.get("tab") as Tab) || "tts"; const st = useQuery({ queryKey: ["audio-status"], queryFn: () => api.get<any>("/audio/status") });
  return <div><PageHeader title="Audio Studio" subtitle="Voiceovers, transcripts and audio clean-up — all processed locally." tabs={<Tabs value={tab} onChange={(t) => setSp({ tab: t })} tabs={[{ id: "tts", label: "Voiceover" }, { id: "stt", label: "Transcribe" }, { id: "tools", label: "Audio tools" }, { id: "sync", label: "Sync subtitles" }, { id: "voices", label: "Voices & consent" }]} />} />
    {tab === "tts" && <TTS st={st.data} />}{tab === "stt" && <STT st={st.data} />}{tab === "tools" && <Tools />}{tab === "sync" && <Sync />}{tab === "voices" && <Voices st={st.data} />}</div>;
}
function TTS({ st }: { st: any }) {
  const [text, setText] = useState(""); const [speed, setSpeed] = useState(1); const [voice, setVoice] = useState(""); const [name, setName] = useState("voiceover"); const job = useStartJob("/tts"); const projects = useProjects(); const [project, setProject] = useState("");
  const run = () => job.start({ text, speed, voice_id: voice ? +voice : null, name, project_id: project ? +project : null });
  return <div><ModelBanner task="text_to_speech" label="A voice" body="Install a Piper voice from Model Center. Voices are small (about 60 MB)." />{st && !st.tts.engine && <Card className="mb-4 bg-warn/10 p-4 text-[13px]">The Piper speech engine isn’t installed. Run <span className="font-mono">pip install piper-tts</span> in the Creator Hub environment (see the README), then reload.</Card>}
    <div className="grid gap-6 lg:grid-cols-[1fr_340px]"><Card className="space-y-4 p-5"><Field label="Script"><Textarea rows={12} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste or type the narration…" /></Field><div className="text-[12px] text-muted">{text.split(/\s+/).filter(Boolean).length} words · about {Math.max(1, Math.round(text.split(/\s+/).filter(Boolean).length / 150 / speed))} min</div></Card>
      <div className="space-y-4"><Card className="space-y-4 p-5"><Field label="Voice"><Select value={voice} onChange={(e) => setVoice(e.target.value)}><option value="">Default voice</option>{st?.tts.voices.map((v: any) => <option key={v.id} value={v.id}>{v.name}</option>)}</Select></Field>
        <Field label={`Speed ${speed.toFixed(2)}×`}><input type="range" min={0.5} max={2} step={0.05} value={speed} onChange={(e) => setSpeed(+e.target.value)} className="w-full accent-[var(--accent)]" /></Field>
        <Field label="File name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field><Field label="Project"><Select value={project} onChange={(e) => setProject(e.target.value)}><option value="">None</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
        <Button variant="primary" className="w-full" disabled={!text.trim() || job.running} loading={job.starting} icon={<AudioLines className="size-4" />} onClick={run}>Create voiceover</Button></Card>
        <p className="text-[12px] text-faint">Voices here are standard synthetic voices. Cloning a real person’s voice isn’t offered.</p></div></div>
    <div className="mt-4 space-y-3"><JobStatus j={job} onRetry={run} />{job.done && <ResultAssets ids={[job.result.asset_id]} />}</div></div>;
}
function STT({ st }: { st: any }) {
  const [asset, setAsset] = useState<Asset | null>(null); const [lang, setLang] = useState(""); const job = useStartJob("/transcribe");
  return <div><ModelBanner task="speech_recognition" label="A speech-recognition model" body="Install a faster-whisper model (tiny or base is fine for 8 GB RAM)." />{st && !st.stt.engine && <Card className="mb-4 bg-warn/10 p-4 text-[13px]">The faster-whisper engine isn’t installed. Run <span className="font-mono">pip install faster-whisper</span> in the Creator Hub environment, then reload.</Card>}
    <Card className="max-w-2xl space-y-4 p-5"><Field label="Video or audio file"><AssetField kinds={["video", "audio"]} value={asset} onChange={setAsset} /></Field><Field label="Language" hint="Leave blank to detect automatically."><Input value={lang} onChange={(e) => setLang(e.target.value)} placeholder="en" /></Field>
      <Button variant="primary" disabled={!asset || job.running} loading={job.starting} icon={<Mic className="size-4" />} onClick={() => job.start({ asset_id: asset!.id, language: lang || null })}>Transcribe</Button><JobStatus j={job} onRetry={() => job.start({ asset_id: asset!.id, language: lang || null })} />
      {job.done && <><p className="text-[13px] text-good">Done{job.result.cached ? " (reused your earlier transcript of this file)" : ""} — transcript and subtitles saved to your library.</p><TranscriptPreview id={job.result.subtitle_asset_id} /></>}</Card></div>;
}
export function TranscriptPreview({ id }: { id: number }) {
  const t = useQuery({ queryKey: ["text", id], queryFn: () => api.get<any>(`/assets/${id}/text`) });
  return <><pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-subtle p-3 font-mono text-[12px]">{t.data?.content ?? "Loading…"}</pre><ResultAssets ids={[id]} /></>;
}
const OPS = [
  { id: "audio_normalize", label: "Normalize loudness", fields: ["lufs"] }, { id: "audio_cleanup", label: "Reduce background noise", fields: [] }, { id: "audio_remove_silence", label: "Remove silences", fields: ["noise_db", "min_duration"] },
  { id: "audio_trim", label: "Trim", fields: ["start", "end"] }, { id: "audio_convert", label: "Convert format", fields: ["format"] }, { id: "audio_merge", label: "Merge with another file", fields: ["other"] }, { id: "audio_mix_music", label: "Add background music (auto-ducking)", fields: ["other", "volume"] }, { id: "video_extract_audio", label: "Extract audio from video", fields: ["format"] },
];
function Tools() {
  const [op, setOp] = useState(OPS[0].id); const [asset, setAsset] = useState<Asset | null>(null); const [other, setOther] = useState<Asset | null>(null); const [p, setP] = useState<any>({ lufs: -16, noise_db: -35, min_duration: 0.5, volume: 0.18, format: "mp3" }); const job = useStartJob("/media/op");
  const o = OPS.find((x) => x.id === op)!; const set = (k: string, v: any) => setP({ ...p, [k]: v });
  const run = () => job.start({ op, asset_id: asset!.id, other_asset_id: other?.id ?? null, ...(o.fields.includes("lufs") ? { lufs: +p.lufs } : {}), ...(o.fields.includes("noise_db") ? { noise_db: +p.noise_db, min_duration: +p.min_duration } : {}), ...(o.fields.includes("start") ? { start: +p.start || 0, end: p.end ? +p.end : null } : {}), ...(o.fields.includes("format") ? { format: p.format } : {}), ...(o.fields.includes("volume") ? { volume: +p.volume } : {}) });
  return <Card className="max-w-2xl space-y-4 p-5"><Field label="Tool"><Select value={op} onChange={(e) => { setOp(e.target.value); job.reset(); }}>{OPS.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</Select></Field>
    <Field label="File"><AssetField kinds={op.startsWith("video") ? ["video"] : ["audio", "video"]} value={asset} onChange={setAsset} /></Field>
    {o.fields.includes("other") && <Field label={op === "audio_mix_music" ? "Music track" : "Second file"}><AssetField kinds={["audio"]} value={other} onChange={setOther} /></Field>}
    {o.fields.includes("lufs") && <Field label="Target loudness (LUFS)" hint="−16 is a common level for online video."><Input type="number" value={p.lufs} onChange={(e) => set("lufs", e.target.value)} /></Field>}
    {o.fields.includes("noise_db") && <div className="grid grid-cols-2 gap-3"><Field label="Silence threshold (dB)"><Input type="number" value={p.noise_db} onChange={(e) => set("noise_db", e.target.value)} /></Field><Field label="Minimum silence (s)"><Input type="number" step="0.1" value={p.min_duration} onChange={(e) => set("min_duration", e.target.value)} /></Field></div>}
    {o.fields.includes("start") && <div className="grid grid-cols-2 gap-3"><Field label="Start (s)"><Input type="number" value={p.start ?? ""} onChange={(e) => set("start", e.target.value)} /></Field><Field label="End (s)"><Input type="number" value={p.end ?? ""} onChange={(e) => set("end", e.target.value)} /></Field></div>}
    {o.fields.includes("format") && <Field label="Format"><Select value={p.format} onChange={(e) => set("format", e.target.value)}>{["mp3", "wav", "flac", "m4a", "ogg"].map((f) => <option key={f}>{f}</option>)}</Select></Field>}
    {o.fields.includes("volume") && <Field label={`Music level ${Math.round(p.volume * 100)}%`}><input type="range" min={0.02} max={1} step={0.02} value={p.volume} onChange={(e) => set("volume", +e.target.value)} className="w-full" /></Field>}
    <Button variant="primary" disabled={!asset || (o.fields.includes("other") && !other) || job.running} loading={job.starting} onClick={run}>Run</Button><JobStatus j={job} onRetry={run} />{job.done && <ResultAssets ids={[job.result.asset_id]} />}
    <p className="text-[12px] text-faint">Your original file is never changed — results are saved as new files.</p></Card>;
}
function Sync() {
  const [asset, setAsset] = useState<Asset | null>(null); const [script, setScript] = useState(""); const job = useStartJob("/audio/sync-subtitles");
  return <div><ModelBanner task="speech_recognition" label="A speech-recognition model" body="Syncing aligns your script’s words to the audio, so it needs a Whisper model." /><Card className="max-w-3xl space-y-4 p-5"><p className="text-[13px] text-muted">Have a script and a recording? Get accurate subtitle timing without retyping.</p><Field label="Audio or video"><AssetField kinds={["audio", "video"]} value={asset} onChange={setAsset} /></Field><Field label="Script text"><Textarea rows={8} value={script} onChange={(e) => setScript(e.target.value)} /></Field>
    <Button variant="primary" disabled={!asset || script.trim().length < 3 || job.running} loading={job.starting} onClick={() => job.start({ asset_id: asset!.id, script })}>Sync</Button><JobStatus j={job} />{job.done && <><p className="text-[13px] text-good">Matched {job.result.matched} of {job.result.total} lines to the audio.</p><TranscriptPreview id={job.result.asset_id} /></>}</Card></div>;
}
function Voices({ st }: { st: any }) {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast); const [name, setName] = useState(""); const [ok, setOk] = useState(false); const [ref, setRef] = useState<Asset | null>(null);
  return <div className="grid gap-6 lg:grid-cols-2"><Card className="space-y-3 p-5"><div className="flex items-center gap-2"><ShieldCheck className="size-5 text-accent" /><h3 className="font-semibold">Voice cloning</h3><Badge tone="warn">Not available</Badge></div><p className="text-[13px] text-muted">{st?.voice_cloning.reason}</p><p className="text-[13px] text-muted">If a cloning engine is ever added, it will only work for voices that have a recorded consent below. Synthetic voiceovers from installed Piper voices need no consent.</p></Card>
    <Card className="space-y-3 p-5"><h3 className="font-semibold">Consent records</h3><Field label="Speaker’s name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field><Field label="Reference recording (optional)"><AssetField kinds={["audio"]} value={ref} onChange={setRef} /></Field>
      <label className="flex items-start gap-2 text-[13px]"><input type="checkbox" className="mt-0.5" checked={ok} onChange={(e) => setOk(e.target.checked)} />This speaker has given explicit permission for their voice to be reproduced.</label>
      <Button disabled={name.trim().length < 2 || !ok} onClick={async () => { try { await api.post("/voice/consents", { speaker_name: name, confirm: ok, reference_asset_id: ref?.id ?? null }); setName(""); setOk(false); qc.invalidateQueries({ queryKey: ["audio-status"] }); toast("Consent recorded", "good"); } catch (e: any) { toast(e.message, "bad"); } }}>Record consent</Button>
      {st?.consents.map((c: any) => <KV key={c.id} k={c.speaker_name} v={new Date(c.created_at).toLocaleDateString()} />)}{!st?.consents.length && <p className="text-[12.5px] text-muted">No records yet.</p>}</Card></div>;
}
