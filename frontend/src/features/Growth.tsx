import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Trash2, X } from "lucide-react";
import React, { useRef, useState } from "react";
import { JobStatus, ModelBanner } from "@/components/common";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader, Select, Tabs, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useStartJob } from "@/lib/hooks";
import { useApp } from "@/stores/app";

type Tab = "titles" | "hook" | "keywords" | "ideas" | "analytics";
export default function Growth() {
  const [tab, setTab] = useState<Tab>("titles");
  return <div><PageHeader title="Growth Lab" subtitle="Practical checks and your own imported analytics. Nothing here predicts views or guarantees growth — scores are simple rules, and AI output is labelled as an estimate."
    tabs={<Tabs value={tab} onChange={setTab} tabs={[{ id: "titles", label: "Title checker" }, { id: "hook", label: "Hook checker" }, { id: "keywords", label: "Keywords & hashtags" }, { id: "ideas", label: "Idea strategist (AI)" }, { id: "analytics", label: "Your analytics" }]} />} />
    {tab === "titles" && <Titles />}{tab === "hook" && <Hook />}{tab === "keywords" && <Keywords />}{tab === "ideas" && <Ideas />}{tab === "analytics" && <Analytics />}</div>;
}
const Checks = ({ checks }: { checks: { ok: boolean; message: string }[] }) => <ul className="mt-2 space-y-1">{checks.map((c, i) => <li key={i} className="flex gap-2 text-[13px]">{c.ok ? <Check className="mt-0.5 size-3.5 shrink-0 text-good" /> : <X className="mt-0.5 size-3.5 shrink-0 text-warn" />}<span className={c.ok ? "text-muted" : ""}>{c.message}</span></li>)}</ul>;

function Titles() {
  const [text, setText] = useState(""); const [kw, setKw] = useState("");
  const m = useMutation({ mutationFn: () => api.post<any>("/growth/titles", { titles: text.split("\n").filter(Boolean), keyword: kw }) });
  return <div className="grid gap-6 lg:grid-cols-[380px_1fr]"><Card className="space-y-4 p-5"><Field label="Titles (one per line)"><Textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} /></Field><Field label="Target keyword"><Input value={kw} onChange={(e) => setKw(e.target.value)} placeholder="Optional" /></Field><Button variant="primary" disabled={!text.trim()} loading={m.isPending} onClick={() => m.mutate()}>Check titles</Button></Card>
    <div className="space-y-3">{m.data?.results.map((r: any, i: number) => <Card key={i} className="p-4"><div className="flex items-start justify-between gap-3"><div className="text-[14.5px] font-medium">{r.title}</div><Badge tone={r.rule_score >= 70 ? "good" : "warn"}>{r.rule_score}/100 checklist</Badge></div><Checks checks={r.checks} /></Card>)}
      {m.data && <p className="text-[12px] text-faint">{m.data.results[0]?.disclaimer}</p>}{!m.data && <Card><EmptyState title="Compare title options" body="You get a transparent checklist: length, numbers, clarity words, ALL-CAPS and keyword placement." /></Card>}</div></div>;
}
function Hook() {
  const [text, setText] = useState(""); const m = useMutation({ mutationFn: () => api.post<any>("/growth/hook", { text }) });
  return <div className="grid gap-6 lg:grid-cols-[380px_1fr]"><Card className="space-y-4 p-5"><Field label="Opening line or script"><Textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} /></Field><Button variant="primary" disabled={!text.trim()} loading={m.isPending} onClick={() => m.mutate()}>Check hook</Button></Card>
    <Card className="p-5">{m.data ? <><div className="text-[13px] text-muted">First line</div><p className="text-[15px] font-medium">{m.data.first_line}</p><div className="mt-3"><Badge tone={m.data.passed >= m.data.total / 2 ? "good" : "warn"}>{m.data.passed} of {m.data.total} checks passed</Badge></div><Checks checks={m.data.checks} /></> : <EmptyState title="Check your first line" body="Rule-based review of length, specificity and tension. It’s a writing aid, not a performance predictor." />}</Card></div>;
}
function Keywords() {
  const [text, setText] = useState(""); const kw = useMutation({ mutationFn: () => api.post<any>("/growth/keywords", { text }) }); const ht = useMutation({ mutationFn: () => api.post<any>("/growth/hashtags", { text }) });
  return <div className="grid gap-6 lg:grid-cols-[380px_1fr]"><Card className="space-y-4 p-5"><Field label="Keywords (one per line) or any text"><Textarea rows={10} value={text} onChange={(e) => setText(e.target.value)} /></Field><div className="flex gap-2"><Button variant="primary" disabled={!text.trim()} onClick={() => kw.mutate()}>Group keywords</Button><Button disabled={!text.trim()} onClick={() => ht.mutate()}>Suggest hashtags</Button></div></Card>
    <div className="space-y-4">{kw.data?.groups.map((g: any) => <Card key={g.head_term} className="p-4"><div className="mb-2 text-[13px] font-semibold">{g.head_term}</div><div className="flex flex-wrap gap-1.5">{g.keywords.map((k: string) => <Badge key={k}>{k}</Badge>)}</div></Card>)}
      {ht.data && <Card className="p-4"><div className="flex flex-wrap gap-1.5">{ht.data.hashtags.map((h: string) => <Badge tone="accent" key={h}>{h}</Badge>)}</div><p className="mt-2 text-[12px] text-faint">{ht.data.note}</p></Card>}</div></div>;
}
function Ideas() {
  const [niche, setNiche] = useState(""); const job = useStartJob("/content/assist"); const items = useApp((s) => (job.jobId ? s.items[job.jobId] : undefined));
  const out: string[] = job.done ? job.result.variants ?? [] : items ?? [];
  return <div><ModelBanner task="instruction" label="A writing model" /><Card className="mb-4 bg-warn/5 p-4 text-[13px] text-muted"><b className="text-ink">AI estimate.</b> These ideas come from a local language model. It has no access to current trends or your real audience data, so treat them as brainstorming prompts, not evidence of what will perform.</Card>
    <div className="grid gap-6 lg:grid-cols-[380px_1fr]"><Card className="space-y-4 p-5"><Field label="Niche or theme"><Textarea rows={4} value={niche} onChange={(e) => setNiche(e.target.value)} /></Field><Button variant="primary" disabled={!niche.trim() || job.running} loading={job.starting} onClick={() => job.start({ task: "ideas", text: niche })}>Brainstorm ideas</Button></Card>
      <div className="space-y-2"><JobStatus j={job} />{out.map((o, i) => <Card key={i} className="flex items-start gap-3 p-3.5 text-[14px]"><Badge>AI estimate</Badge><span>{o}</span></Card>)}</div></div></div>;
}
function Analytics() {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast); const ref = useRef<HTMLInputElement>(null);
  const q = useQuery({ queryKey: ["analytics"], queryFn: () => api.get<any[]>("/growth/analytics") });
  const [platform, setPlatform] = useState("");
  const onFile = async (file: File) => { try { const csv = await file.text(); await api.post("/growth/analytics/import", { csv, platform, filename: file.name }); qc.invalidateQueries({ queryKey: ["analytics"] }); toast("Imported", "good"); } catch (e: any) { toast(e.message, "bad"); } };
  return <div className="space-y-4"><Card className="flex flex-wrap items-end gap-3 p-4"><Field label="Platform (optional)"><Input value={platform} onChange={(e) => setPlatform(e.target.value)} placeholder="YouTube" /></Field><input ref={ref} type="file" accept=".csv,text/csv" hidden onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])} /><Button variant="primary" onClick={() => ref.current?.click()}>Import CSV</Button><p className="text-[12.5px] text-muted">Export a CSV from your platform’s analytics page and import it here. Everything shown below is your real data — it stays on this PC.</p></Card>
    {!q.data?.length ? <Card><EmptyState title="No analytics imported" body="Import a CSV to see totals and averages from your own numbers." /></Card> : q.data.map((a) => <Card key={a.id} className="p-5"><div className="mb-3 flex items-center justify-between"><div><span className="font-semibold">{a.filename}</span> <Badge tone="good">Imported data</Badge> {a.platform && <Badge>{a.platform}</Badge>}<span className="ml-2 text-[12.5px] text-muted">{a.n_rows} rows</span></div><Button size="sm" variant="ghost" icon={<Trash2 className="size-3.5" />} onClick={async () => { await api.del(`/growth/analytics/${a.id}`); qc.invalidateQueries({ queryKey: ["analytics"] }); }} /></div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{Object.entries<any>(a.numeric).map(([c, s]) => <div key={c} className="rounded-lg bg-subtle p-3"><div className="truncate text-[12px] text-muted">{c}</div><div className="text-[18px] font-semibold tabular-nums">{s.sum.toLocaleString()}</div><div className="text-[11.5px] text-muted">avg {s.avg.toLocaleString()} · max {s.max.toLocaleString()}</div></div>)}</div>
      <div className="mt-4 overflow-x-auto"><table className="w-full text-[12.5px]"><thead><tr>{a.columns.map((c: string) => <th key={c} className="px-2 py-1 text-left font-medium text-muted">{c}</th>)}</tr></thead><tbody>{a.preview.map((r: any, i: number) => <tr key={i} className="border-t">{a.columns.map((c: string) => <td key={c} className="px-2 py-1">{r[c]}</td>)}</tr>)}</tbody></table></div></Card>)}</div>;
}
