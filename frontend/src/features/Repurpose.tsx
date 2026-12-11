import { useQuery } from "@tanstack/react-query";
import { Repeat } from "lucide-react";
import React, { useState } from "react";
import { Link } from "react-router-dom";
import { AssetField, CopyButton, JobStatus, ModelBanner } from "@/components/common";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader, Select, Tabs, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useBrandKits, useProjects, useStartJob } from "@/lib/hooks";
import type { Asset } from "@/lib/types";

export default function Repurpose() {
  const meta = useQuery({ queryKey: ["content-types"], queryFn: () => api.get<any>("/content/types") }); const kits = useBrandKits(); const projects = useProjects();
  const outs: any[] = meta.data?.repurpose_outputs ?? [];
  const [src, setSrc] = useState<"text" | "asset">("text"); const [text, setText] = useState(""); const [asset, setAsset] = useState<Asset | null>(null);
  const [counts, setCounts] = useState<Record<string, number>>({}); const [brand, setBrand] = useState(""); const [project, setProject] = useState(""); const [tone, setTone] = useState("");
  const job = useStartJob("/repurpose/run");
  const derived = useQuery({ queryKey: ["derived", job.result?.draft_ids?.length], queryFn: () => api.get<Record<string, any[]>>("/repurpose/derived"), enabled: job.done });
  const chosen = Object.fromEntries(Object.entries(counts).filter(([, n]) => n > 0));
  const ready = Object.keys(chosen).length > 0 && (src === "text" ? text.trim().length > 20 : !!asset);
  const run = () => job.start({ source_text: src === "text" ? text : "", transcript_asset_id: src === "asset" ? asset!.id : null, outputs: chosen, brand_kit_id: brand ? +brand : null, project_id: project ? +project : null, tone: tone || null });
  const mine = job.done ? Object.values(derived.data ?? {}).flat().filter((d: any) => job.result.draft_ids?.includes(d.id)) : [];
  const groups: Record<string, any[]> = {}; mine.forEach((d: any) => (groups[d.kind] ??= []).push(d));
  return <div><PageHeader title="Repurpose" subtitle="Turn one transcript or article into many pieces. Each output is a draft linked back to its source." /><ModelBanner task="instruction" label="A writing model" />
    <div className="grid gap-6 lg:grid-cols-[420px_1fr]"><Card className="space-y-4 p-5">
      <Tabs value={src} onChange={setSrc} tabs={[{ id: "text", label: "Paste text" }, { id: "asset", label: "From library" }]} />
      {src === "text" ? <Textarea rows={9} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste a transcript, article or notes…" /> : <Field label="Transcript or text file" hint={<>Have a video? Transcribe it first in <Link className="text-accent" to="/audio?tab=stt">Audio Studio</Link>.</>}><AssetField kinds={["subtitle", "text"]} value={asset} onChange={setAsset} /></Field>}
      <div><div className="mb-2 text-[13px] font-medium">What to create</div><div className="space-y-1.5">{outs.map((o) => <div key={o.id} className="flex items-center justify-between rounded-lg bg-subtle px-3 py-1.5 text-[13px]"><span>{o.label}</span><Input aria-label={`How many ${o.label}`} type="number" min={0} max={12} className="!h-7 !w-16" value={counts[o.id] ?? 0} onChange={(e) => setCounts({ ...counts, [o.id]: Math.max(0, Math.min(12, +e.target.value)) })} /></div>)}</div></div>
      <div className="grid grid-cols-2 gap-3"><Field label="Brand kit"><Select value={brand} onChange={(e) => setBrand(e.target.value)}><option value="">None</option>{kits.data?.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</Select></Field><Field label="Project"><Select value={project} onChange={(e) => setProject(e.target.value)}><option value="">None</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field></div>
      <Field label="Tone"><Input value={tone} onChange={(e) => setTone(e.target.value)} placeholder="Optional" /></Field>
      <Button variant="primary" className="w-full" disabled={!ready || job.running} loading={job.starting} icon={<Repeat className="size-4" />} onClick={run}>Generate</Button>
      <p className="text-[12px] text-faint">Each item is a separate local generation, so large batches take a while on a small GPU. You can cancel from the queue.</p></Card>
      <div className="space-y-4"><JobStatus j={job} onRetry={run} />{!job.jobId && <Card><EmptyState icon={<Repeat />} title="One source, many drafts" body="Choose outputs and counts. Results are saved as drafts you can edit and schedule in the Planner." /></Card>}
        {job.done && job.result.brief && <Card className="p-4"><div className="mb-1 text-[12px] font-medium text-muted">Source summary the model used</div><p className="whitespace-pre-wrap text-[13px]">{job.result.brief}</p></Card>}
        {Object.entries(groups).map(([k, ds]) => <div key={k}><div className="mb-2 flex items-center gap-2 text-[13px] font-semibold">{outs.find((o) => o.type === k)?.label ?? k}<Badge>{ds.length}</Badge></div><div className="space-y-2">{ds.map((d) => <Card key={d.id} className="flex items-start gap-3 p-3.5"><div className="flex-1 whitespace-pre-wrap text-[13.5px]">{d.body}</div><CopyButton text={d.body} /></Card>)}</div></div>)}
        {job.done && <p className="text-[12.5px] text-muted">Saved as drafts — find them in <Link className="text-accent" to="/planner?tab=drafts">Planner → Drafts</Link>.</p>}</div></div></div>;
}
