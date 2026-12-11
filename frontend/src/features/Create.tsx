import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Save, Sparkles, Wand2 } from "lucide-react";
import React, { useMemo, useState } from "react";
import { CopyButton, JobStatus, ModelBanner } from "@/components/common";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader, Select, Tabs, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useBrandKits, useProjects, useStartJob } from "@/lib/hooks";
import { researchBrief, search as searchNotes, type Note } from "@/lib/research";
import { cn } from "@/lib/format";
import { useApp } from "@/stores/app";

type CT = { id: string; label: string; platform: string; group: string };
const TONES = ["", "friendly", "professional", "funny", "bold", "calm", "educational", "inspiring", "storytelling"];
const LENGTHS = ["short", "medium", "long"];

export default function Create() {
  const [tab, setTab] = useState<"write" | "assist">("write");
  return <div><PageHeader title="Create" subtitle="Write with a language model running on your computer. Every variation is a real generation — nothing is pre-written." tabs={<Tabs value={tab} onChange={setTab} tabs={[{ id: "write", label: "Content studio" }, { id: "assist", label: "Writing assistant" }]} />} />
    <ModelBanner task="instruction" label="A writing model" />
    {tab === "write" ? <Studio /> : <Assistant />}</div>;
}

function Studio() {
  const meta = useQuery({ queryKey: ["content-types"], queryFn: () => api.get<{ types: CT[] }>("/content/types") });
  const kits = useBrandKits(); const projects = useProjects(); const qc = useQueryClient(); const toast = useApp((s) => s.toast);
  const [f, setF] = useState<any>({ type: "youtube_script", topic: "", audience: "", tone: "", length: "medium", language: "", cta: "", variations: 1, brand_kit_id: "", project_id: "", hashtags: "none" });
  const set = (k: string, v: any) => setF((x: any) => ({ ...x, [k]: v }));
  const notes = useQuery({ queryKey: ["research"], queryFn: () => api.get<Note[]>("/growth/items?kind=research") }); const [useNotes, setUseNotes] = useState<number[]>([]);
  const job = useStartJob("/content/generate");
  const live = useApp((s) => (job.jobId ? s.tokens[job.jobId] : undefined));
  const [edits, setEdits] = useState<Record<number, string>>({}); const [saved, setSaved] = useState<Record<number, boolean>>({});
  const groups = useMemo(() => { const g: Record<string, CT[]> = {}; meta.data?.types.forEach((t) => (g[t.group] ??= []).push(t)); return g; }, [meta.data]);
  const variants: string[] = job.done ? job.result.variants ?? [] : Object.keys(live ?? {}).sort().map((k) => live![+k]);
  const text = (i: number) => edits[i] ?? variants[i] ?? "";
  const run = () => { setEdits({}); setSaved({}); const chosen = (notes.data ?? []).filter((n) => useNotes.includes(n.id)); job.start({ ...f, source_text: chosen.length ? researchBrief(chosen, f.topic) : null, variations: +f.variations, brand_kit_id: f.brand_kit_id ? +f.brand_kit_id : null, project_id: f.project_id ? +f.project_id : null, audience: f.audience || null, tone: f.tone || null, language: f.language || null, cta: f.cta || null }); };
  const ct = meta.data?.types.find((t) => t.id === f.type);
  const save = async (i: number) => { await api.post("/drafts", { title: f.topic.slice(0, 80), body: text(i), platform: ct?.platform ?? "", kind: f.type, project_id: f.project_id ? +f.project_id : null, ai_generated: true, variant_group: String(job.jobId) }); setSaved((s) => ({ ...s, [i]: true })); qc.invalidateQueries({ queryKey: ["dashboard"] }); toast("Saved as draft", "good"); };
  return <div className="grid gap-6 lg:grid-cols-[380px_1fr]">
    <Card className="space-y-4 p-5 lg:sticky lg:top-4 lg:self-start">
      <Field label="What to create"><Select value={f.type} onChange={(e) => set("type", e.target.value)}>{Object.entries(groups).map(([g, ts]) => <optgroup key={g} label={g}>{ts.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</optgroup>)}</Select></Field>
      <Field label="Topic or brief"><Textarea rows={4} value={f.topic} onChange={(e) => set("topic", e.target.value)} placeholder="e.g. Five mistakes beginners make when learning guitar" /></Field>
      <div className="grid grid-cols-2 gap-3"><Field label="Tone"><Select value={f.tone} onChange={(e) => set("tone", e.target.value)}>{TONES.map((t) => <option key={t} value={t}>{t || "Default"}</option>)}</Select></Field>
        <Field label="Length"><Select value={f.length} onChange={(e) => set("length", e.target.value)}>{LENGTHS.map((t) => <option key={t}>{t}</option>)}</Select></Field></div>
      <Field label="Audience"><Input value={f.audience} onChange={(e) => set("audience", e.target.value)} placeholder="Optional" /></Field>
      <div className="grid grid-cols-2 gap-3"><Field label="Language"><Input value={f.language} onChange={(e) => set("language", e.target.value)} placeholder="English" /></Field>
        <Field label="Variations"><Select value={f.variations} onChange={(e) => set("variations", e.target.value)}>{[1, 2, 3, 4].map((n) => <option key={n}>{n}</option>)}</Select></Field></div>
      <Field label="Call to action"><Input value={f.cta} onChange={(e) => set("cta", e.target.value)} placeholder="Optional" /></Field>
      <Field label="Brand kit" hint="Adds your tone and audience to the brief."><Select value={f.brand_kit_id} onChange={(e) => set("brand_kit_id", e.target.value)}><option value="">None</option>{kits.data?.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</Select></Field>
      {!!notes.data?.length && <Field label="Use my research" hint="Your own notes from Growth Lab → Research notebook are given to the model as context."><div className="max-h-28 space-y-1 overflow-y-auto rounded-lg p-2 hairline">{notes.data.map((n) => <label key={n.id} className="flex items-center gap-2 text-[12.5px]"><input type="checkbox" checked={useNotes.includes(n.id)} onChange={() => setUseNotes(useNotes.includes(n.id) ? useNotes.filter((x) => x !== n.id) : [...useNotes, n.id])} /><span className="truncate">{n.title}</span></label>)}</div></Field>}
      <Field label="Project"><Select value={f.project_id} onChange={(e) => set("project_id", e.target.value)}><option value="">None</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
      <Button variant="primary" size="lg" className="w-full" disabled={f.topic.trim().length < 3 || job.running} loading={job.starting} icon={<Sparkles className="size-4" />} onClick={run}>Generate</Button>
      <p className="text-[12px] text-faint">More variations take proportionally longer on a small GPU. Output is a draft — review it before you use it.</p>
    </Card>
    <div className="space-y-4">
      <JobStatus j={job} onRetry={run} />
      {!job.jobId && <Card><EmptyState icon={<Sparkles />} title="Your drafts appear here" body="Describe what you want on the left. Text streams in as the model writes it." /></Card>}
      <div className={cn("grid gap-4", variants.length > 1 && "xl:grid-cols-2")}>{variants.map((_, i) => <Card key={i} className="flex flex-col p-4">
        <div className="mb-2 flex items-center justify-between"><Badge tone="accent">Variation {i + 1}</Badge><span className="text-[12px] text-muted">{text(i).split(/\s+/).filter(Boolean).length} words · {text(i).length} chars</span></div>
        <Textarea className="min-h-[260px] flex-1 !text-[14px] !leading-relaxed" value={text(i)} readOnly={job.running} onChange={(e) => setEdits((x) => ({ ...x, [i]: e.target.value }))} />
        {job.result.warnings?.filter((w: any) => w.variant === i).map((w: any, k: number) => <p key={k} className="mt-2 text-[12.5px] text-warn">{w.message}</p>)}
        <div className="mt-3 flex gap-2"><CopyButton text={text(i)} /><Button size="sm" disabled={!job.done || saved[i]} icon={saved[i] ? <Check className="size-3.5" /> : <Save className="size-3.5" />} onClick={() => save(i)}>{saved[i] ? "Saved" : "Save draft"}</Button></div></Card>)}</div>
      {job.done && <p className="text-[12px] text-faint">Generated locally with {job.result.model}. Settings are logged on the Dashboard so you can reproduce this.</p>}
    </div></div>;
}

function Assistant() {
  const meta = useQuery({ queryKey: ["content-types"], queryFn: () => api.get<any>("/content/types") });
  const [task, setTask] = useState("hook"); const [text, setText] = useState(""); const [opt, setOpt] = useState<Record<string, string>>({});
  const job = useStartJob("/content/assist"); const live = useApp((s) => (job.jobId ? s.tokens[job.jobId]?.[0] : undefined)); const items = useApp((s) => (job.jobId ? s.items[job.jobId] : undefined));
  const t = meta.data?.assist.find((a: any) => a.id === task);
  const out: string[] = job.done ? job.result.variants ?? [] : t?.list ? items ?? [] : live ? [live] : [];
  const go = () => job.start({ task, text, options: opt });
  return <div className="grid gap-6 lg:grid-cols-[380px_1fr]">
    <Card className="space-y-4 p-5"><Field label="Task"><Select value={task} onChange={(e) => { setTask(e.target.value); job.reset(); }}>{meta.data?.assist.map((a: any) => <option key={a.id} value={a.id}>{a.label}</option>)}</Select></Field>
      <Field label={t?.input ?? "Input"}><Textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} /></Field>
      {t?.options?.includes("tone") && <Field label="Tone"><Select value={opt.tone ?? ""} onChange={(e) => setOpt({ ...opt, tone: e.target.value })}>{TONES.map((x) => <option key={x} value={x}>{x || "Default"}</option>)}</Select></Field>}
      {t?.options?.includes("platform") && <Field label="Platform"><Input value={opt.platform ?? ""} onChange={(e) => setOpt({ ...opt, platform: e.target.value })} placeholder="e.g. LinkedIn" /></Field>}
      <Button variant="primary" className="w-full" disabled={!text.trim() || job.running} loading={job.starting} icon={<Wand2 className="size-4" />} onClick={go}>Run</Button></Card>
    <div className="space-y-3"><JobStatus j={job} onRetry={go} />
      {!out.length && !job.jobId && <Card><EmptyState icon={<Wand2 />} title="Pick a task" body="Hooks, titles, captions, SEO, rewrites, summaries and more — all produced by your local model." /></Card>}
      {out.map((o, i) => <Card key={i} className="flex items-start gap-3 p-4"><div className="flex-1 whitespace-pre-wrap text-[14px] leading-relaxed">{o}</div><CopyButton text={o} /></Card>)}</div></div>;
}
