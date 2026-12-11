import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Download, FlaskConical, Pause, Play, Search, Star, Trash2, X } from "lucide-react";
import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { JobStatus } from "@/components/common";
import { Badge, Button, Card, Disclosure, EmptyState, Field, Input, KV, Modal, PageHeader, Progress, Select, Spinner, Tabs } from "@/components/ui";
import { api } from "@/lib/api";
import { bytes, mb, ago } from "@/lib/format";
import { useDebounced, useJob } from "@/lib/hooks";
import { useApp } from "@/stores/app";

type Tab = "catalog" | "search" | "installed" | "downloads" | "local";
const LIC: Record<string, "good" | "warn" | "neutral"> = { permissive: "good", copyleft: "warn", restricted: "warn", unknown: "neutral" };

export default function Models() {
  const [sp, setSp] = useSearchParams(); const [tab, setTab] = useState<Tab>("catalog");
  const [plan, setPlan] = useState<{ repo: string; task: string; preselect?: RegExp } | null>(() => { const r = sp.get("install"), t = sp.get("task"); return r && t ? { repo: r, task: t, preselect: sp.get("pattern") ? new RegExp(sp.get("pattern")!, "i") : undefined } : null; });
  useEffect(() => { if (sp.get("install")) setSp({}, { replace: true }); }, []);
  const dl = useQuery({ queryKey: ["downloads"], queryFn: () => api.get<any[]>("/models/downloads"), refetchInterval: (q) => (q.state.data?.some((d: any) => ["running", "queued"].includes(d.state)) ? 1000 : 6000) });
  const active = dl.data?.filter((d) => ["running", "queued", "paused"].includes(d.state)).length ?? 0;
  return <div><PageHeader title="Model Center" subtitle="Find, check and install the AI models you want. Nothing downloads until you review the size, license and hardware fit and confirm."
    tabs={<Tabs value={tab} onChange={setTab} tabs={[{ id: "catalog", label: "Recommended" }, { id: "search", label: "Search Hugging Face" }, { id: "installed", label: "Installed" }, { id: "downloads", label: <>Downloads{active ? <span className="ml-1.5 rounded-full bg-accent px-1.5 text-[11px] text-white">{active}</span> : null}</> }, { id: "local", label: "Add existing" }]} />} />
    {tab === "catalog" && <Catalog onPlan={(repo, task, re) => setPlan({ repo, task, preselect: re })} />}
    {tab === "search" && <SearchTab onPlan={(repo, task) => setPlan({ repo, task })} />}
    {tab === "installed" && <Installed />}
    {tab === "downloads" && <Downloads rows={dl.data ?? []} />}
    {tab === "local" && <Local />}
    {plan && <PlanModal {...plan} onClose={() => setPlan(null)} onStarted={() => { setPlan(null); setTab("downloads"); }} />}
  </div>;
}

function Catalog({ onPlan }: { onPlan: (r: string, t: string, re?: RegExp) => void }) {
  const q = useQuery({ queryKey: ["catalog"], queryFn: () => api.get<any>("/models/catalog") });
  const hw = useQuery({ queryKey: ["hardware"], queryFn: () => api.get<any>("/system/hardware") });
  if (q.isLoading) return <Spinner />;
  const entries: any[] = q.data?.entries ?? q.data ?? [];
  const tasks = [...new Set(entries.map((e) => e.task))];
  return <div className="space-y-8">
    <Card className="p-4 text-[13px] text-muted">Recommendations are ranked for <b className="text-ink">{hw.data?.gpus?.[0]?.name ?? "your CPU"}</b> ({hw.data ? Math.round(hw.data.ram_total_mb / 1024) : "?"} GB RAM{hw.data?.gpus?.[0] ? `, ${Math.round(hw.data.gpus[0].vram_total_mb / 1024)} GB VRAM` : ""}). They’re starting points — sizes are approximate until you open the repository, and fit is an estimate, not a guarantee.</Card>
    {tasks.map((t) => <section key={t}><h2 className="mb-3 text-[15px] font-semibold capitalize">{t.replace(/_/g, " ")}</h2>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{entries.filter((e) => e.task === t).map((e) => <Card key={e.id} className="flex flex-col p-4">
        <div className="flex items-start justify-between gap-2"><div className="text-[14.5px] font-semibold">{e.label}</div>{e.recommended && <Badge tone="good">Best quality that runs</Badge>}</div>
        <p className="mt-1 flex-1 text-[12.5px] text-muted">{e.blurb}</p>
        <div className="mt-3 flex flex-wrap gap-1.5"><Badge>{mb(e.approx_mb)}</Badge><Badge tone={e.fit === "good" ? "good" : e.fit === "ok" ? "warn" : "bad"}>{e.fit === "good" ? "Fits your GPU" : e.fit === "ok" ? "Runs, slower" : "Probably too big"}</Badge>{e.estimate?.vram_mb ? <Badge>~{mb(e.estimate.vram_mb)} VRAM</Badge> : null}</div>
        <Button className="mt-3" variant={e.installed ? "secondary" : "primary"} disabled={e.installed} icon={<Download className="size-3.5" />} onClick={() => onPlan(e.repo, e.task, e.file_pattern ? new RegExp(e.file_pattern, "i") : undefined)}>{e.installed ? "Installed" : "Review & install"}</Button></Card>)}</div></section>)}
  </div>;
}

function SearchTab({ onPlan }: { onPlan: (r: string, t: string) => void }) {
  const tasks = useQuery({ queryKey: ["model-tasks"], queryFn: () => api.get<any[]>("/models/tasks") });
  const [q, setQ] = useState(""); const dq = useDebounced(q, 500); const [task, setTask] = useState("instruction"); const [lic, setLic] = useState(""); const [sort, setSort] = useState("downloads"); const [maxB, setMaxB] = useState("");
  const params = new URLSearchParams({ q: dq, task, sort }); if (lic) params.set("license", lic); if (maxB) params.set("max_params_b", maxB);
  const r = useQuery({ queryKey: ["hf-search", params.toString()], queryFn: () => api.get<any[]>(`/models/search?${params}`), retry: false });
  const t = tasks.data?.find((x) => x.id === task);
  return <div>
    <div className="mb-4 flex flex-wrap gap-2"><div className="relative"><Search className="absolute left-2.5 top-2.5 size-4 text-faint" /><Input className="!w-72 !pl-8" placeholder="Search models" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      <Select className="!w-56" value={task} onChange={(e) => setTask(e.target.value)}>{tasks.data?.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</Select>
      <Select className="!w-40" value={lic} onChange={(e) => setLic(e.target.value)}><option value="">Any license</option>{["apache-2.0", "mit", "llama3.2", "gemma", "cc-by-4.0", "openrail"].map((l) => <option key={l}>{l}</option>)}</Select>
      <Select className="!w-36" value={sort} onChange={(e) => setSort(e.target.value)}><option value="downloads">Most downloaded</option><option value="likes">Most liked</option><option value="updated">Recently updated</option></Select>
      <Select className="!w-36" value={maxB} onChange={(e) => setMaxB(e.target.value)}><option value="">Any size</option>{[1, 3, 4, 8, 13].map((n) => <option key={n} value={n}>≤ {n}B params</option>)}</Select></div>
    {t?.note && <p className="mb-3 text-[12.5px] text-muted">{t.note}</p>}
    {r.isLoading ? <Spinner /> : r.error ? <Card><EmptyState icon={<AlertTriangle />} title="Couldn’t reach Hugging Face" body={(r.error as Error).message + " You can still install models you already have using “Add existing”."} /></Card> :
      !r.data?.length ? <Card><EmptyState title="No models found" body="Try a different search or filter." /></Card> :
        <div className="grid gap-3 md:grid-cols-2">{r.data.map((m) => <Card key={m.repo_id} className="flex flex-col p-4">
          <div className="break-all text-[14px] font-semibold">{m.repo_id}</div>
          <div className="mt-1.5 flex flex-wrap gap-1.5"><Badge tone={LIC[m.license_info?.class] ?? "neutral"}>{m.license || "no license"}</Badge>{m.gated && <Badge tone="warn">gated</Badge>}{m.params_b ? <Badge>{m.params_b}B</Badge> : null}<Badge>↓ {Intl.NumberFormat("en", { notation: "compact" }).format(m.downloads)}</Badge></div>
          {m.fit_hint && <p className="mt-2 text-[12.5px] text-muted">{m.fit_hint}</p>}
          <div className="mt-3 flex-1" /><Button onClick={() => onPlan(m.repo_id, task)} icon={<Download className="size-3.5" />}>Choose files…</Button></Card>)}</div>}
  </div>;
}

function PlanModal({ repo, task, preselect, onClose, onStarted }: { repo: string; task: string; preselect?: RegExp; onClose: () => void; onStarted: () => void }) {
  const toast = useApp((s) => s.toast); const qc = useQueryClient();
  const info = useQuery({ queryKey: ["hf-info", repo], queryFn: () => api.get<any>(`/models/info?repo=${encodeURIComponent(repo)}&task=${task}`), retry: false });
  const [sel, setSel] = useState<string[] | null>(null); const [plan, setPlan] = useState<any>(null); const [ack, setAck] = useState(false); const [busy, setBusy] = useState(false);
  useEffect(() => { if (!info.data || sel) return; const d: string[] = info.data.default_files; if (d?.length) return setSel(d); const m = preselect && info.data.files.find((f: any) => preselect.test(f.path)); setSel(m ? [m.path] : []); }, [info.data]);
  const review = async () => { setBusy(true); try { setPlan(await api.post("/models/downloads/plan", { repo, task, files: sel })); } catch (e: any) { toast(e.message, "bad"); } setBusy(false); };
  const start = async () => { setBusy(true); try { await api.post("/models/downloads", { repo, task, files: sel, confirm_token: plan.confirm_token }); qc.invalidateQueries({ queryKey: ["downloads"] }); toast("Download started", "good"); onStarted(); } catch (e: any) { toast(e.message, "bad"); setBusy(false); } };
  const files: any[] = (info.data?.files ?? []).filter((f: any) => /\.(gguf|safetensors|onnx|bin|json|model|txt|yaml|ckpt|pt)$/i.test(f.path) && (!sel || true));
  const gguf = files.some((f) => f.path.toLowerCase().endsWith(".gguf"));
  const pick = (p: string) => { setPlan(null); setAck(false); setSel((s) => (gguf ? [p] : s?.includes(p) ? s.filter((x) => x !== p) : [...(s ?? []), p])); };
  return <Modal open onClose={onClose} wide title={plan ? "Review before downloading" : repo} footer={plan ? <><Button onClick={() => setPlan(null)}>Back</Button><div className="flex-1" /><Button variant="primary" disabled={!ack || !!plan.blocking.length} loading={busy} icon={<Download className="size-3.5" />} onClick={start}>Download {bytes(plan.total_bytes)}</Button></> : <><Button onClick={onClose}>Cancel</Button><div className="flex-1" /><Button variant="primary" disabled={!sel?.length} loading={busy} onClick={review}>Review download</Button></>}>
    {info.isLoading ? <Spinner /> : info.error ? <EmptyState icon={<AlertTriangle />} title="Couldn’t load this repository" body={(info.error as Error).message} /> : plan ? <div className="space-y-4">
      <div className="rounded-lg bg-subtle p-3"><KV k="Repository" v={plan.repo_id} /><KV k="Download size" v={bytes(plan.total_bytes)} /><KV k="Free disk space" v={bytes(plan.free_bytes)} /><KV k="Saved to" v={<span className="break-all font-mono text-[11.5px]">{plan.dest}</span>} /><KV k="Files" v={plan.files.length} /></div>
      <div className={`rounded-lg p-3 text-[13px] ${plan.license.class === "permissive" ? "bg-good/10" : "bg-warn/10"}`}><div className="mb-0.5 font-medium">License: {plan.license.id ?? "not declared"}</div><p className="text-muted">{plan.license.message}</p></div>
      {plan.files.map((f: any) => <div key={f.path} className="flex justify-between text-[12.5px]"><span className="break-all font-mono">{f.path}</span><span className="ml-3 shrink-0 text-muted">{bytes(f.size)}</span></div>)}
      {plan.warnings.map((w: string, i: number) => <div key={i} className="flex gap-2 rounded-lg bg-warn/10 p-3 text-[13px]"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" /><span>{w}</span></div>)}
      {!!files.length && (() => { const f = info.data.files.find((x: any) => x.path === plan.files[0].path); const e = f?.estimate; return e ? <div className="rounded-lg bg-subtle p-3 text-[13px]"><div className="mb-1 font-medium">Estimated needs on this PC <span className="font-normal text-muted">(estimates)</span></div>
        {e.vram_mb ? <KV k="GPU memory" v={mb(e.vram_mb)} /> : null}{e.ram_mb ? <KV k="System memory" v={mb(e.ram_mb)} /> : null}{e.speed ? <KV k="Expected speed" v={e.speed} /> : null}{e.notes?.map?.((n: string, i: number) => <p key={i} className="mt-1 text-muted">{n}</p>)}</div> : null; })()}
      <label className="flex items-start gap-2 text-[13px]"><input type="checkbox" className="mt-0.5" checked={ack} onChange={(e) => setAck(e.target.checked)} /><span>I’ve reviewed the size, license and hardware notes and want to download these files{info.data.gated ? ". I understand this repository is gated and needs my Hugging Face token in Settings" : ""}.</span></label>
    </div> : <div className="space-y-4">
      <div className="flex flex-wrap gap-1.5"><Badge tone={LIC[info.data.license.class] ?? "neutral"}>{info.data.license.id ?? "no license"}</Badge>{info.data.gated && <Badge tone="warn">gated</Badge>}<Badge>↓ {Intl.NumberFormat("en", { notation: "compact" }).format(info.data.downloads)}</Badge></div>
      <p className="text-[13px] text-muted">{info.data.license.message}</p>
      <div><div className="mb-2 text-[13px] font-medium">{gguf ? "Choose one quantization" : "Files to download"}</div>
        <div className="max-h-72 divide-y overflow-y-auto rounded-lg hairline">{files.map((f) => <label key={f.path} className="flex cursor-pointer items-center gap-3 px-3 py-2 text-[13px] hover:bg-subtle"><input type={gguf ? "radio" : "checkbox"} checked={!!sel?.includes(f.path)} onChange={() => pick(f.path)} disabled={f.pickle_risk} /><span className="min-w-0 flex-1 break-all font-mono text-[12px]">{f.path}</span>{f.quant && <Badge>{f.quant}</Badge>}{f.pickle_risk && <Badge tone="warn">pickle</Badge>}{f.estimate?.vram_mb ? <span className="text-[12px] text-muted">~{mb(f.estimate.vram_mb)} VRAM</span> : null}<span className="w-20 text-right text-muted">{bytes(f.size)}</span></label>)}</div></div>
      <Disclosure label="Model card"><pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-subtle p-3 text-[12px]">{info.data.card || "No model card."}</pre></Disclosure>
    </div>}</Modal>;
}

function Downloads({ rows }: { rows: any[] }) {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast);
  const act = async (id: number, a: string) => { try { await api.post(`/models/downloads/${id}/${a}`); qc.invalidateQueries({ queryKey: ["downloads"] }); } catch (e: any) { toast(e.message, "bad"); } };
  if (!rows.length) return <Card><EmptyState icon={<Download />} title="No downloads" body="Downloads you confirm appear here. They can be paused and resumed, and are verified by checksum." /></Card>;
  return <Card className="divide-y">{rows.map((d) => <div key={d.id} className="px-4 py-3"><div className="flex items-center justify-between gap-3"><div className="min-w-0"><div className="truncate text-[14px] font-medium">{d.repo_id}</div><div className="text-[12px] text-muted">{d.task.replace(/_/g, " ")} · {bytes(d.bytes_done)} of {bytes(d.bytes_total)} · {d.state}{d.meta?.speed ? ` · ${bytes(d.meta.speed)}/s` : ""}{d.meta?.stage ? ` · ${d.meta.stage}` : ""}</div></div>
    <div className="flex gap-1.5">{["running", "queued"].includes(d.state) && <Button size="sm" icon={<Pause className="size-3.5" />} onClick={() => act(d.id, "pause")}>Pause</Button>}{["paused", "failed"].includes(d.state) && <Button size="sm" icon={<Play className="size-3.5" />} onClick={() => act(d.id, "resume")}>Resume</Button>}{["running", "queued", "paused"].includes(d.state) && <Button size="sm" variant="ghost" icon={<X className="size-3.5" />} onClick={() => act(d.id, "cancel")}>Cancel</Button>}{["done", "failed", "cancelled"].includes(d.state) && <Button size="sm" variant="ghost" onClick={async () => { await api.del(`/models/downloads/${d.id}`); qc.invalidateQueries({ queryKey: ["downloads"] }); }}>Clear</Button>}</div></div>
    {["running", "queued", "paused"].includes(d.state) && <Progress className="mt-2" value={d.bytes_total ? d.bytes_done / d.bytes_total : 0} />}{d.error && <p className="mt-1.5 text-[12.5px] text-bad">{d.error}</p>}</div>)}</Card>;
}

function Installed() {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast); const [testId, setTestId] = useState<number | null>(null); const [testModel, setTestModel] = useState<number | null>(null); const test = useJob(testId);
  const q = useQuery({ queryKey: ["models", "installed"], queryFn: () => api.get<any[]>("/models/installed") });
  const inv = () => { qc.invalidateQueries({ queryKey: ["models"] }); qc.invalidateQueries({ queryKey: ["dashboard"] }); };
  if (q.isLoading) return <Spinner />; if (!q.data?.length) return <Card><EmptyState icon={<Download />} title="No models installed" body="Pick a recommended model, search Hugging Face, or add a file you already have." /></Card>;
  const tasks = [...new Set(q.data.map((m) => m.task))];
  return <div className="space-y-6">{tasks.map((t) => <section key={t}><h2 className="mb-2 text-[14px] font-semibold capitalize">{t.replace(/_/g, " ")}</h2><Card className="divide-y">{q.data!.filter((m) => m.task === t).map((m) => <div key={m.id} className="flex items-center gap-3 px-4 py-3">
    <div className="min-w-0 flex-1"><div className="flex items-center gap-2"><span className="truncate text-[14px] font-medium">{m.name}</span>{m.is_default && <Badge tone="good">Default</Badge>}{m.status !== "ready" && <Badge tone="warn">{m.status}</Badge>}</div>
      <div className="mt-0.5 text-[12px] text-muted">{[m.format, m.quantization, bytes(m.size_bytes), m.license || "license unknown"].filter(Boolean).join(" · ")}</div>
      {testId && testModel === m.id && <div className="mt-2"><JobStatus j={test} />{test.done && <p className="mt-1 text-[12.5px] text-good">{test.result.message ?? "Works."}{test.result.seconds ? ` (${test.result.seconds}s)` : ""}</p>}</div>}</div>
    <Button size="sm" icon={<FlaskConical className="size-3.5" />} onClick={async () => { const r = await api.post<any>(`/models/${m.id}/test`); setTestModel(m.id); setTestId(r.job_id); }}>Test</Button>
    {!m.is_default && <Button size="sm" icon={<Star className="size-3.5" />} onClick={async () => { await api.post(`/models/${m.id}/default`); inv(); }}>Make default</Button>}
    <Button size="sm" variant="ghost" icon={<Trash2 className="size-3.5" />} onClick={async () => { if (confirm(`Delete ${m.name} and free ${bytes(m.size_bytes)}?`)) { await api.del(`/models/${m.id}`); inv(); toast("Deleted", "good"); } }} /></div>)}</Card></section>)}</div>;
}

function Local() {
  const tasks = useQuery({ queryKey: ["model-tasks"], queryFn: () => api.get<any[]>("/models/tasks") });
  const oll = useQuery({ queryKey: ["ollama"], queryFn: () => api.get<any[]>("/models/ollama"), retry: false });
  const qc = useQueryClient(); const toast = useApp((s) => s.toast);
  const [path, setPath] = useState(""); const [task, setTask] = useState("instruction"); const [name, setName] = useState("");
  const add = useMutation({ mutationFn: () => api.post("/models/import-local", { path, task, name: name || null }), onSuccess: () => { toast("Model registered. The file stays where it is.", "good"); setPath(""); qc.invalidateQueries({ queryKey: ["models"] }); }, onError: (e: Error) => toast(e.message, "bad") });
  return <div className="grid gap-6 lg:grid-cols-2"><Card className="space-y-3 p-5"><h3 className="font-semibold">Use a file already on this PC</h3><p className="text-[13px] text-muted">Type the full path to a model file or folder. It’s registered in place — not copied or modified.</p>
    <Field label="Path"><Input value={path} onChange={(e) => setPath(e.target.value)} placeholder="C:\Models\llama-3.2-3b-q4_k_m.gguf" /></Field>
    <Field label="Used for"><Select value={task} onChange={(e) => setTask(e.target.value)}>{tasks.data?.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</Select></Field>
    <Field label="Name (optional)"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field><Button variant="primary" disabled={!path.trim()} loading={add.isPending} onClick={() => add.mutate()}>Add model</Button></Card>
    <Card className="space-y-3 p-5"><h3 className="font-semibold">Ollama</h3>{oll.isLoading ? <Spinner /> : !oll.data?.length ? <p className="text-[13px] text-muted">Ollama wasn’t found on this PC, or it has no models. Ollama is optional.</p> : oll.data.map((m) => <div key={m.name} className="flex items-center justify-between text-[13px]"><span>{m.name} <span className="text-muted">{bytes(m.size)}</span></span><Button size="sm" onClick={async () => { try { await api.post("/models/ollama/import", { name: m.name, task: "instruction" }); qc.invalidateQueries({ queryKey: ["models"] }); toast("Added", "good"); } catch (e: any) { toast(e.message, "bad"); } }}>Use for writing</Button></div>)}</Card></div>;
}
