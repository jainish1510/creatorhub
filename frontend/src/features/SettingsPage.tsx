import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileDown, Moon, Sun } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import { JobStatus } from "@/components/common";
import { Badge, Button, Card, Field, Input, KV, PageHeader, Select, Switch, Tabs } from "@/components/ui";
import { api, token } from "@/lib/api";
import { ago, bytes } from "@/lib/format";
import { useStartJob } from "@/lib/hooks";
import { useApp } from "@/stores/app";

type Tab = "general" | "engines" | "performance" | "storage" | "backup" | "logs" | "about";
export default function SettingsPage() {
  const [tab, setTab] = useState<Tab>("general");
  return <div><PageHeader title="Settings" subtitle="Everything is stored on this computer." tabs={<Tabs value={tab} onChange={setTab} tabs={[{ id: "general", label: "General" }, { id: "engines", label: "Engines & performance" }, { id: "performance", label: "Why is it slow?" }, { id: "storage", label: "Storage" }, { id: "backup", label: "Backup" }, { id: "logs", label: "Logs & diagnostics" }, { id: "about", label: "About" }]} />} />
    {tab === "general" && <General />}{tab === "engines" && <Engines />}{tab === "performance" && <Performance />}{tab === "storage" && <Storage />}{tab === "backup" && <Backup />}{tab === "logs" && <Logs />}{tab === "about" && <About />}</div>;
}
function useSettings() {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast);
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get<any>("/settings") });
  const save = async (values: any, msg = "Saved") => { try { await api.put("/settings", { values }); qc.invalidateQueries({ queryKey: ["settings"] }); toast(msg, "good"); } catch (e: any) { toast(e.message, "bad"); } };
  return { ...q, v: q.data?.values ?? {}, save };
}
function General() {
  const { v, save } = useSettings(); const [tok, setTok] = useState(""); const ref = useRef<HTMLInputElement>(null); const toast = useApp((s) => s.toast);
  return <div className="grid gap-6 lg:grid-cols-2"><Card className="space-y-5 p-5"><h3 className="font-semibold">Language & limits</h3>
    <Field label="Default content language"><Input defaultValue={v.default_language} key={v.default_language} onBlur={(e) => e.target.value !== v.default_language && save({ default_language: e.target.value })} /></Field>
    <Field label="Upload size limit (GB)"><Input type="number" defaultValue={v.max_upload_gb} key={v.max_upload_gb} onBlur={(e) => save({ max_upload_gb: +e.target.value })} /></Field></Card>
    <Card className="space-y-5 p-5"><h3 className="font-semibold">Privacy & offline</h3>
      <Switch checked={!!v.offline_mode} onChange={(b) => save({ offline_mode: b })} label={<><b className="font-medium">Offline mode</b><span className="block text-[12.5px] text-muted">Blocks all Hugging Face access. Installed models keep working.</span></>} />
      <Field label="Hugging Face token" hint="Only needed for gated models. Stored on this PC, never shown again, never logged."><div className="flex gap-2"><Input type="password" placeholder={v.hf_token ? "Token saved — enter a new one to replace" : "hf_…"} value={tok} onChange={(e) => setTok(e.target.value)} /><Button disabled={!tok} onClick={async () => { await save({ hf_token: tok }, "Token saved"); setTok(""); }}>Save</Button>{v.hf_token && <Button variant="ghost" onClick={() => save({ hf_token: "" }, "Token removed")}>Remove</Button>}</div></Field>
      <p className="text-[12.5px] text-muted">Creator Hub never sends your content, prompts or files to any cloud AI service. The only outbound requests are model searches and downloads you start from Model Center.</p></Card>
    <Card className="space-y-3 p-5 lg:col-span-2"><h3 className="font-semibold">Settings file</h3><p className="text-[13px] text-muted">Move your preferences between computers. Secrets such as your token are never exported.</p>
      <div className="flex gap-2"><Button icon={<FileDown className="size-3.5" />} onClick={async () => { const d = await api.get("/settings/export"); const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: "application/json" })); a.download = "creatorhub-settings.json"; a.click(); }}>Export</Button>
        <input ref={ref} type="file" accept="application/json" hidden onChange={async (e) => { const f = e.target.files?.[0]; if (!f) return; try { await api.post("/settings/import", JSON.parse(await f.text())); toast("Imported", "good"); location.reload(); } catch (er: any) { toast(er.message, "bad"); } }} /><Button onClick={() => ref.current?.click()}>Import</Button></div></Card></div>;
}
function Engines() {
  const { v, save } = useSettings(); const hw = useQuery({ queryKey: ["hardware"], queryFn: () => api.get<any>("/system/hardware") });
  const field = (k: string, label: string, hint: string, ph = "") => <Field label={label} hint={hint}><Input defaultValue={v[k]} key={String(v[k])} placeholder={ph} onBlur={(e) => e.target.value !== (v[k] ?? "") && save({ [k]: e.target.value })} /></Field>;
  return <div className="grid gap-6 lg:grid-cols-2"><Card className="space-y-5 p-5"><h3 className="font-semibold">Performance</h3>
    <Switch checked={!!v.low_memory} onChange={(b) => save({ low_memory: b })} label={<><b className="font-medium">Low-memory mode</b><span className="block text-[12.5px] text-muted">One job at a time, smaller contexts, models unloaded after each task. Use this on 8 GB RAM.</span></>} />
    {hw.data && <Field label="Graphics card" hint={hw.data.gpus.length ? "Which NVIDIA GPU engines may use. Applies the next time a model loads." : "No NVIDIA GPU detected, so everything runs on the CPU."}><Select value={v.gpu_index ?? -1} disabled={!hw.data.gpus.length} onChange={(e) => save({ gpu_index: +e.target.value })}><option value={-1}>Automatic</option>{hw.data.gpus.map((g: any) => <option key={g.index} value={g.index}>{g.index}: {g.name} ({Math.round(g.vram_total_mb / 1024)} GB)</option>)}</Select></Field>}
    <Field label="Compute device"><Select value={v.device} onChange={(e) => save({ device: e.target.value })}><option value="auto">Automatic</option><option value="gpu">Prefer GPU</option><option value="cpu">CPU only</option></Select></Field>
    <Field label="Quality preset" hint="Controls image steps, speech-recognition size and context length."><Select value={v.quality} onChange={(e) => save({ quality: e.target.value })}><option value="fast">Fast</option><option value="balanced">Balanced</option><option value="quality">Best quality</option></Select></Field>
    <Field label="Keep model loaded after use (minutes)" hint="0 unloads immediately and frees memory."><Input type="number" defaultValue={v.keep_warm_minutes} key={v.keep_warm_minutes} onBlur={(e) => save({ keep_warm_minutes: +e.target.value })} /></Field>
    <Field label="Parallel CPU jobs (1–4)"><Input type="number" min={1} max={4} defaultValue={v.cpu_concurrency} key={v.cpu_concurrency} onBlur={(e) => save({ cpu_concurrency: +e.target.value })} /></Field></Card>
    <Card className="space-y-5 p-5"><h3 className="font-semibold">Engines</h3>
      <Field label="Writing engine"><Select value={v.llm_engine} onChange={(e) => save({ llm_engine: e.target.value })}><option value="auto">Automatic</option><option value="llama.cpp">llama.cpp (built in)</option><option value="ollama">Ollama</option><option value="external">External server</option></Select></Field>
      {field("llm_base_url", "External OpenAI-compatible server", "Must be on this computer (127.0.0.1 or localhost).", "http://127.0.0.1:8080")}{field("ollama_url", "Ollama URL", "Local only.")}{field("comfyui_path", "ComfyUI folder", "The folder containing ComfyUI’s main.py, so Creator Hub can start it when you generate.", "C:\\ComfyUI")}{field("comfyui_url", "ComfyUI URL", "Local only. Required for image generation.")}
      <div className="rounded-lg bg-subtle p-3 text-[13px]"><div className="mb-1 font-medium">Detected on this PC</div>{hw.data && Object.entries({ FFmpeg: hw.data.tools.ffmpeg, "llama-server": hw.data.tools.llama_server, Ollama: hw.data.tools.ollama, ComfyUI: hw.data.tools.comfyui, "faster-whisper": hw.data.tools.faster_whisper, Piper: hw.data.tools.piper, "NVENC": hw.data.tools.nvenc }).map(([k, x]) => <div key={k} className="flex items-center gap-2 py-0.5"><span className={`size-1.5 rounded-full ${x ? "bg-good" : "bg-faint"}`} />{k}<span className="text-muted">{x ? "available" : "not found"}</span></div>)}</div></Card></div>;
}
function Storage() {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast); const s = useQuery({ queryKey: ["settings"], queryFn: () => api.get<any>("/settings") }); const u = useQuery({ queryKey: ["storage"], queryFn: () => api.get<any>("/storage") });
  const [p, setP] = useState<Record<string, string>>({});
  return <div className="grid gap-6 lg:grid-cols-2"><Card className="space-y-4 p-5"><h3 className="font-semibold">Folders</h3>{["models_dir", "projects_dir", "library_dir", "backups_dir"].map((k) => <Field key={k} label={k.replace("_dir", "").replace(/^./, (c) => c.toUpperCase())}><Input value={p[k] ?? s.data?.paths[k] ?? ""} onChange={(e) => setP({ ...p, [k]: e.target.value })} /></Field>)}
    <Button variant="primary" disabled={!Object.keys(p).length} onClick={async () => { try { const r = await api.put<any>("/settings/paths", p); toast(r.note, "good"); setP({}); qc.invalidateQueries({ queryKey: ["settings"] }); } catch (e: any) { toast(e.message, "bad"); } }}>Save folders</Button><p className="text-[12.5px] text-muted">New files use the new locations. Existing files stay where they are.</p></Card>
    <Card className="p-5"><h3 className="mb-2 font-semibold">Disk usage</h3>{u.data && Object.entries<number>({ "Library files": u.data.assets_total, Models: u.data.models, Projects: u.data.projects, "Temporary files": u.data.tmp, Trash: u.data.trash }).map(([k, x]) => <KV key={k} k={k} v={bytes(x)} />)}{u.data && <KV k="Free on this drive" v={bytes(u.data.disk_free)} />}
      <Button className="mt-3" variant="danger" onClick={async () => { if (confirm("Permanently delete everything in the trash?")) { await api.post("/storage/empty-trash"); qc.invalidateQueries({ queryKey: ["storage"] }); toast("Trash emptied", "good"); } }}>Empty trash</Button></Card></div>;
}
function Backup() {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast); const [media, setMedia] = useState(false); const job = useStartJob("/backups");
  const list = useQuery({ queryKey: ["backups"], queryFn: () => api.get<any[]>("/backups") }); useEffect(() => { if (job.done) qc.invalidateQueries({ queryKey: ["backups"] }); }, [job.done]);
  return <div className="grid gap-6 lg:grid-cols-2"><Card className="space-y-4 p-5"><h3 className="font-semibold">Create a backup</h3><p className="text-[13px] text-muted">Saves your database, projects metadata and settings. Models are never included.</p><Switch checked={media} onChange={setMedia} label="Include media files (can be large)" /><Button variant="primary" loading={job.running} onClick={() => job.start({ include_media: media })} icon={<Download className="size-3.5" />}>Create backup</Button><JobStatus j={job} />{job.done && <p className="text-[13px] text-good">Backup created.</p>}</Card>
    <Card className="divide-y">{!list.data?.length ? <p className="p-5 text-[13px] text-muted">No backups yet.</p> : list.data.map((b) => <div key={b.name} className="flex items-center justify-between px-4 py-3"><div><div className="text-[13.5px] font-medium">{b.name}</div><div className="text-[12px] text-muted">{bytes(b.size)} · {ago(b.created_at)}</div></div><Button size="sm" onClick={async () => { if (confirm("Restore this backup? It’s applied the next time Creator Hub starts, and your current data is kept as a copy.")) { try { const r = await api.post<any>(`/backups/${encodeURIComponent(b.name)}/restore`); toast(r.message, "good"); } catch (e: any) { toast(e.message, "bad"); } } }}>Restore</Button></div>)}</Card></div>;
}
function Logs() {
  const [level, setLevel] = useState(""); const q = useQuery({ queryKey: ["logs", level], queryFn: () => api.get<any[]>(`/logs?limit=200${level ? `&level=${level}` : ""}`) }); const [rep, setRep] = useState<any>(null);
  return <div className="space-y-4"><div className="flex gap-2"><Select className="!w-40" value={level} onChange={(e) => setLevel(e.target.value)}><option value="">All levels</option><option>ERROR</option><option>WARNING</option><option>INFO</option></Select><Button onClick={async () => setRep(await api.post("/logs/report"))}>Create diagnostic report</Button></div>
    {rep && <Card className="p-4 text-[13px]">Report saved to <span className="font-mono">{rep.path}</span>. It contains hardware, versions and recent errors — tokens and file paths in your home folder are redacted. Review it before sharing.<pre className="mt-2 max-h-48 overflow-auto rounded bg-subtle p-2 text-[11.5px]">{rep.preview}</pre></Card>}
    <Card className="max-h-[60vh] divide-y overflow-y-auto font-mono text-[12px]">{q.data?.map((l) => <div key={l.id} className="flex gap-3 px-3 py-1.5"><span className="shrink-0 text-faint">{l.created_at?.slice(11, 19)}</span><span className={l.level === "ERROR" ? "text-bad" : l.level === "WARNING" ? "text-warn" : "text-muted"}>{l.level}</span><span className="break-all">{l.message}</span></div>)}</Card></div>;
}
function About() {
  const s = useQuery({ queryKey: ["settings"], queryFn: () => api.get<any>("/settings") });
  return <Card className="max-w-xl space-y-3 p-6"><h3 className="text-[17px] font-semibold">Creator Hub {s.data?.version}</h3><p className="text-[13.5px] text-muted">A free, local-first AI content studio. No accounts, no cloud AI, no telemetry. Models you install carry their own licenses — check each model card before commercial use.</p>
    <p className="text-[13px] text-muted">Creator Hub never posts to social platforms for you, and its clip and title scores are simple rules, not predictions of views.</p><p className="text-[12px] text-faint">Session token is held in memory by this tab only: {token() ? "active" : "missing"}.</p></Card>;
}

function Performance() {
  const q = useQuery({ queryKey: ["performance"], queryFn: () => api.get<any>("/system/performance"), refetchInterval: 5000 }); const d = q.data;
  if (!d) return null;
  return <div className="grid gap-6 lg:grid-cols-2"><Card className="space-y-3 p-5"><h3 className="font-semibold">Right now</h3><KV k="Graphics card" v={d.gpu ?? "None detected (CPU mode)"} /><KV k="Free memory" v={`${Math.round(d.ram_available_mb / 1024 * 10) / 10} of ${Math.round(d.ram_total_mb / 1024 * 10) / 10} GB`} /><KV k="Model in memory" v={d.loaded_model ?? "None"} /><KV k="Jobs waiting" v={d.queued_jobs} /><KV k="Typical wait before a job starts" v={`${d.median_wait_s} s`} /><KV k="Hardware video encoding" v={d.nvenc ? "Available" : "Not available"} />
    <h3 className="pt-2 font-semibold">What to try</h3>{d.tips.length ? <ul className="list-disc space-y-1.5 pl-5 text-[13px]">{d.tips.map((t: string, i: number) => <li key={i}>{t}</li>)}</ul> : <p className="text-[13px] text-muted">Nothing stands out. If something feels slow, check the job list below — heavy jobs like rendering and transcription simply take time.</p>}</Card>
    <Card className="p-5"><h3 className="mb-2 font-semibold">How long jobs take on this PC</h3>{!d.job_stats.length ? <p className="text-[13px] text-muted">Finished jobs will appear here with their typical duration.</p> : <table className="w-full text-[13px]"><thead><tr className="text-left text-muted"><th className="py-1 font-medium">Job</th><th className="font-medium">Runs</th><th className="font-medium">Typical</th><th className="font-medium">Longest</th></tr></thead><tbody>{d.job_stats.map((r: any) => <tr key={r.type} className="border-t"><td className="py-1.5">{r.type}</td><td>{r.runs}</td><td>{r.median_s}s</td><td>{r.max_s}s</td></tr>)}</tbody></table>}</Card></div>;
}
