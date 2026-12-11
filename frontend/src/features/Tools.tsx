import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Search, Star } from "lucide-react";
import React, { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AssetField, CopyButton, JobStatus } from "@/components/common";
import { Badge, Button, Card, EmptyState, Field, Input, Modal, PageHeader, Select, Textarea } from "@/components/ui";
import { api, downloadUrl } from "@/lib/api";
import { useJob } from "@/lib/hooks";
import { cn } from "@/lib/format";
import { useApp } from "@/stores/app";

type Tool = { id: string; label: string; cat: string; kind: string; favorite: boolean; note?: string; accept?: string; fields: { name: string; label: string; type: string; default?: any; options?: string[]; accept?: string }[] };

export default function Tools() {
  const [sp, setSp] = useSearchParams(); const qc = useQueryClient();
  const q = useQuery({ queryKey: ["tools"], queryFn: () => api.get<Tool[]>("/tools") });
  const [search, setSearch] = useState(""); const [cat, setCat] = useState("All"); const open = sp.get("open");
  const tools = q.data ?? []; const cats = ["All", ...new Set(tools.map((t) => t.cat))];
  const shown = useMemo(() => tools.filter((t) => (cat === "All" || t.cat === cat) && t.label.toLowerCase().includes(search.toLowerCase())), [tools, cat, search]);
  const sel = tools.find((t) => t.id === open);
  const fav = async (t: Tool) => { await api.post(`/tools/${t.id}/favorite`); qc.invalidateQueries({ queryKey: ["tools"] }); qc.invalidateQueries({ queryKey: ["dashboard"] }); };
  return <div><PageHeader title="Tools" subtitle={`${tools.length} small utilities. Most run instantly on your PC; AI tools use your local model.`} />
    <div className="mb-4 flex flex-wrap items-center gap-2"><div className="relative"><Search className="absolute left-2.5 top-2.5 size-4 text-faint" /><Input className="!w-64 !pl-8" placeholder="Find a tool" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
      {cats.map((c) => <button key={c} onClick={() => setCat(c)} className={cn("rounded-full px-3 py-1 text-[12.5px] font-medium", cat === c ? "bg-ink text-bg" : "bg-ink/6 text-muted hover:text-ink")}>{c}</button>)}</div>
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">{shown.map((t) => <Card key={t.id} className="flex cursor-pointer flex-col p-4 transition hover:shadow-pop" onClick={() => setSp({ open: t.id })}>
      <div className="flex items-start justify-between gap-2"><span className="text-[14px] font-semibold">{t.label}</span><button aria-label="Favorite" onClick={(e) => { e.stopPropagation(); fav(t); }}><Star className={cn("size-4", t.favorite ? "fill-warn text-warn" : "text-faint hover:text-muted")} /></button></div>
      <div className="mt-2 flex gap-1.5"><Badge>{t.cat}</Badge>{t.kind === "llm" && <Badge tone="accent">Uses AI model</Badge>}</div></Card>)}</div>
    {!shown.length && !q.isLoading && <Card><EmptyState title="No tools match" /></Card>}
    {sel && <Runner tool={sel} onClose={() => setSp({})} />}</div>;
}

function Runner({ tool, onClose }: { tool: Tool; onClose: () => void }) {
  const toast = useApp((s) => s.toast);
  const [v, setV] = useState<Record<string, any>>(() => Object.fromEntries(tool.fields.map((f) => [f.name, f.default ?? (f.type === "select" ? f.options?.[0] : "")])));
  const [assets, setAssets] = useState<Record<string, any>>({}); const [batch, setBatch] = useState<any[]>([]); const [result, setResult] = useState<any>(null); const [jobId, setJobId] = useState<number | null>(null); const [busy, setBusy] = useState(false);
  const job = useJob(jobId); const items = useApp((s) => (jobId ? s.items[jobId] : undefined));
  useEffect(() => { setResult(null); setJobId(null); }, [tool.id]);
  const run = async () => {
    setBusy(true); setResult(null); setJobId(null);
    try { const params = { ...v }; for (const [k, a] of Object.entries(assets)) if (a) params[k] = a.id;
      const r = await api.post<any>(`/tools/${tool.id}/run`, { params, asset_ids: batch.map((a) => a.id) });
      if (r.job_id) setJobId(r.job_id); else if (r.job_ids) { toast(`${r.job_ids.length} jobs queued — see the queue panel`, "good"); } else setResult(r.result);
    } catch (e: any) { toast(e.message, "bad"); } setBusy(false);
  };
  const out = job.done ? job.result : null; const list: string[] | undefined = job.done ? job.result.variants : items;
  return <Modal open onClose={onClose} wide title={tool.label} footer={<><Button onClick={onClose}>Close</Button><div className="flex-1" /><Button variant="primary" loading={busy || job.running} onClick={run}>Run</Button></>}>
    <div className="space-y-4">{tool.note && <p className="rounded-lg bg-subtle p-3 text-[12.5px] text-muted">{tool.note}</p>}
      {tool.kind === "batch" && <Field label="Files"><BatchPick kind={tool.accept} files={batch} onChange={setBatch} /></Field>}
      {tool.fields.map((f) => <Field key={f.name} label={f.label}>{f.type === "textarea" ? <Textarea rows={6} value={v[f.name]} onChange={(e) => setV({ ...v, [f.name]: e.target.value })} /> : f.type === "select" ? <Select value={v[f.name]} onChange={(e) => setV({ ...v, [f.name]: e.target.value })}>{f.options?.map((o) => <option key={o}>{o}</option>)}</Select> : f.type === "asset" ? <AssetField kinds={f.accept?.split(",")} value={assets[f.name] ?? null} onChange={(a) => setAssets({ ...assets, [f.name]: a })} /> : f.type === "color" ? <input type="color" value={v[f.name]} onChange={(e) => setV({ ...v, [f.name]: e.target.value })} className="h-9 w-16" /> : <Input type={f.type === "number" ? "number" : "text"} value={v[f.name]} onChange={(e) => setV({ ...v, [f.name]: e.target.value })} />}</Field>)}
      <JobStatus j={job} onRetry={run} />
      {job.done && out?.asset_id && <div className="flex items-center gap-2 rounded-lg bg-good/10 p-3 text-[13px]">Done — saved to your library. <a className="text-accent" href={downloadUrl(out.asset_id)}>Download</a></div>}
      {list && list.length > 0 && <div className="space-y-2">{list.map((l, i) => <div key={i} className="flex items-start gap-3 rounded-lg bg-subtle p-3 text-[13.5px]"><span className="flex-1 whitespace-pre-wrap">{l}</span><CopyButton text={l} /></div>)}</div>}
      {result !== null && <Result r={result} />}</div></Modal>;
}

function BatchPick({ kind, files, onChange }: { kind?: string; files: any[]; onChange: (a: any[]) => void }) {
  const [open, setOpen] = useState(false);
  const { AssetPicker } = require_common();
  return <><Button size="sm" onClick={() => setOpen(true)}>{files.length ? `${files.length} selected` : "Choose files…"}</Button><AssetPicker open={open} multiple kinds={kind ? [kind] : undefined} onClose={() => setOpen(false)} onPick={(a: any[]) => { onChange(a); setOpen(false); }} /></>;
}
import * as common from "@/components/common";
const require_common = () => common;

function Result({ r }: { r: any }) {
  if (typeof r === "string") return <Pre text={r} />;
  const strs = Object.entries(r).filter(([, x]) => typeof x === "string" && (x as string).length > 60);
  return <div className="space-y-3">{strs.map(([k, x]) => <div key={k}><div className="mb-1 text-[12px] font-medium capitalize text-muted">{k.replace(/_/g, " ")}</div><Pre text={x as string} /></div>)}
    {r.colors && Array.isArray(r.colors) && <div className="flex flex-wrap gap-2">{r.colors.map((c: any, i: number) => { const hex = typeof c === "string" ? c : c.hex; return <div key={i} className="text-center"><div className="size-12 rounded-lg hairline" style={{ background: hex }} /><div className="mt-1 font-mono text-[11px]">{hex}</div></div>; })}</div>}
    <Pre text={JSON.stringify(Object.fromEntries(Object.entries(r).filter(([k, x]) => !strs.some(([s]) => s === k) && k !== "colors")), null, 2)} /></div>;
}
const Pre = ({ text }: { text: string }) => <div className="relative"><pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-subtle p-3 font-mono text-[12px]">{text}</pre><div className="absolute right-2 top-2"><CopyButton text={text} /></div></div>;
