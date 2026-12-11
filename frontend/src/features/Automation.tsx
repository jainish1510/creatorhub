import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Play, Plus, Save, Trash2 } from "lucide-react";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactFlow, { addEdge, Background, Controls, Handle, MarkerType, Position, ReactFlowProvider, useEdgesState, useNodesState, type Connection, type NodeProps } from "reactflow";
import "reactflow/dist/style.css";
import { AssetField } from "@/components/common";
import { Badge, Button, Card, EmptyState, Field, Input, Modal, PageHeader, Select, Spinner, Switch, Tabs, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, cn } from "@/lib/format";
import { useProjects } from "@/lib/hooks";
import { useApp } from "@/stores/app";

type NT = { label: string; cat: string; inputs: Record<string, string>; outputs: Record<string, string>; params: any[] };
const TYPE_COLOR: Record<string, string> = { text: "#0071e3", asset: "#34c759", assets: "#30b0c7", transcript: "#ff9f0a", clips: "#af52de", any: "#8e8e93" };
const STATUS_TONE: Record<string, any> = { succeeded: "good", done: "good", approved: "good", running: "accent", waiting_approval: "warn", failed: "bad", queued: "neutral", paused: "warn" };
let NT_CACHE: Record<string, NT> = {};

function StepNode({ id, data, selected }: NodeProps) {
  const nt = NT_CACHE[data.type]; if (!nt) return <div className="rounded-lg bg-bad/10 p-2 text-[12px]">Unknown node</div>;
  const ins = Object.entries(nt.inputs); const outs = Object.entries(nt.outputs);
  return <div className={cn("w-[210px] rounded-xl bg-surface shadow-card hairline", selected && "ring-2 ring-accent", data.status === "failed" && "ring-2 ring-bad", data.status === "waiting_approval" && "ring-2 ring-warn")}>
    <div className="flex items-center justify-between rounded-t-xl bg-subtle px-3 py-1.5"><span className="text-[12.5px] font-semibold">{nt.label}</span>{data.status && <Badge tone={STATUS_TONE[data.status] ?? "neutral"}>{data.status.replace("_", " ")}</Badge>}</div>
    <div className="space-y-1 px-3 py-2 text-[11.5px] text-muted">{ins.map(([k, t], i) => <div key={k} className="relative flex items-center"><Handle type="target" position={Position.Left} id={k} style={{ background: TYPE_COLOR[t] ?? "#888", width: 10, height: 10, left: -17 }} />{k} <span className="ml-1 text-faint">({t})</span></div>)}
      {outs.map(([k, t]) => <div key={k} className="relative flex items-center justify-end">{k} <span className="ml-1 text-faint">({t})</span><Handle type="source" position={Position.Right} id={k} style={{ background: TYPE_COLOR[t] ?? "#888", width: 10, height: 10, right: -17 }} /></div>)}</div>
    {data.error && <div className="rounded-b-xl bg-bad/10 px-3 py-1.5 text-[11.5px] text-bad">{data.error}</div>}</div>;
}
const nodeTypes = { step: StepNode };

export default function Automation() {
  const [tab, setTab] = useState<"recipes" | "workflows" | "runs">("recipes"); const [editId, setEditId] = useState<number | null>(null);
  const nts = useQuery({ queryKey: ["node-types"], queryFn: () => api.get<Record<string, NT>>("/workflows/node-types") }); if (nts.data) NT_CACHE = nts.data;
  if (!nts.data) return <Spinner />;
  if (editId) return <ReactFlowProvider><Editor id={editId} nts={nts.data} onBack={() => setEditId(null)} /></ReactFlowProvider>;
  return <div><PageHeader title="Automation Studio" subtitle="Chain steps into a workflow. Anything that saves files waits for your approval first. Workflows run only when you press Run." tabs={<Tabs value={tab} onChange={setTab} tabs={[{ id: "recipes", label: "Recipes" }, { id: "workflows", label: "My workflows" }, { id: "runs", label: "Runs" }]} />} />
    {tab === "recipes" ? <Recipes /> : tab === "workflows" ? <List onOpen={setEditId} /> : <Runs />}</div>;
}

function List({ onOpen }: { onOpen: (id: number) => void }) {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast); const q = useQuery({ queryKey: ["workflows"], queryFn: () => api.get<any[]>("/workflows") });
  const create = async () => { const w: any = await api.post("/workflows", { name: "New workflow", graph: { nodes: [], edges: [] } }); qc.invalidateQueries({ queryKey: ["workflows"] }); onOpen(w.id); };
  return <div><div className="mb-4"><Button variant="primary" icon={<Plus className="size-3.5" />} onClick={create}>New workflow</Button></div><div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">{q.data?.map((w) => <Card key={w.id} className="flex flex-col p-4"><div className="flex items-start justify-between"><div className="text-[14.5px] font-semibold">{w.name}</div>{w.builtin && <Badge>Template</Badge>}</div><p className="mt-1 flex-1 text-[12.5px] text-muted">{w.description || `${w.graph.nodes.length} steps`}</p>
    <div className="mt-3 flex gap-2"><Button size="sm" variant="primary" onClick={() => w.builtin ? api.post<any>(`/workflows/${w.id}/duplicate`).then((n) => { qc.invalidateQueries({ queryKey: ["workflows"] }); onOpen(n.id); toast("Copied so you can edit it", "good"); }) : onOpen(w.id)}>{w.builtin ? "Use template" : "Open"}</Button>{!w.builtin && <Button size="sm" variant="ghost" icon={<Trash2 className="size-3.5" />} onClick={async () => { if (confirm("Delete this workflow and its run history?")) { await api.del(`/workflows/${w.id}`); qc.invalidateQueries({ queryKey: ["workflows"] }); } }} />}</div></Card>)}</div></div>;
}

function Runs() {
  const q = useQuery({ queryKey: ["executions"], queryFn: () => api.get<any[]>("/workflows/executions/all"), refetchInterval: 3000 }); const [open, setOpen] = useState<number | null>(null);
  return <><Card className="divide-y">{!q.data?.length ? <EmptyState title="No runs yet" body="Open a workflow and press Run." /> : q.data.map((e) => <button key={e.id} onClick={() => setOpen(e.id)} className="flex w-full items-center justify-between px-4 py-3 text-left hover:bg-subtle"><span className="text-[13.5px] font-medium">Run #{e.id}</span><span className="flex items-center gap-3"><Badge tone={STATUS_TONE[e.status] ?? "neutral"}>{e.status.replace("_", " ")}</Badge><span className="text-[12px] text-muted">{ago(e.created_at)}</span></span></button>)}</Card>{open && <RunModal id={open} onClose={() => setOpen(null)} />}</>;
}

function RunModal({ id, onClose }: { id: number; onClose: () => void }) {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast);
  const q = useQuery({ queryKey: ["execution", id], queryFn: () => api.get<any>(`/workflows/executions/${id}`), refetchInterval: (d) => (["running", "queued"].includes(d.state.data?.status) ? 1000 : 3000) });
  const e = q.data; const act = async (a: string) => { try { await api.post(`/workflows/executions/${id}/${a}`); qc.invalidateQueries({ queryKey: ["execution", id] }); } catch (x: any) { toast(x.message, "bad"); } };
  const steps = e ? Object.entries<any>(e.steps) : [];
  return <Modal open onClose={onClose} wide title={`Run #${id}`} footer={e && <>{e.status === "waiting_approval" && <Button variant="primary" onClick={() => act("approve")}>Approve and continue</Button>}{["failed", "paused"].includes(e.status) && <Button variant="primary" onClick={() => act(e.status === "failed" ? "retry" : "resume")}>{e.status === "failed" ? "Retry from failed step" : "Resume"}</Button>}{["running", "queued"].includes(e.status) && <Button onClick={() => act("pause")}>Pause</Button>}<div className="flex-1" /><Button onClick={onClose}>Close</Button></>}>
    {!e ? <Spinner /> : <div className="space-y-3"><Badge tone={STATUS_TONE[e.status] ?? "neutral"}>{e.status.replace("_", " ")}</Badge>
      {e.status === "waiting_approval" && <div className="rounded-lg bg-warn/10 p-3 text-[13px]">{e.graph.nodes.find((n: any) => n.id === e.current)?.params?.message ?? "Review the results before continuing."}</div>}
      {e.graph.nodes.map((n: any) => { const s = e.steps[n.id]; return <div key={n.id} className="rounded-lg hairline p-3"><div className="flex items-center justify-between"><span className="text-[13.5px] font-medium">{NT_CACHE[n.type]?.label ?? n.type}</span><Badge tone={STATUS_TONE[s?.status] ?? "neutral"}>{s?.status ?? "pending"}</Badge></div>
        {s?.error && <p className="mt-1 text-[12.5px] text-bad">{s.error}</p>}{s?.log && <p className="mt-1 text-[12px] text-muted">{Array.isArray(s.log) ? s.log.join(" · ") : String(s.log)}</p>}
        {s?.outputs && <pre className="mt-1.5 max-h-32 overflow-auto rounded bg-subtle p-2 text-[11.5px]">{JSON.stringify(s.outputs, null, 1).slice(0, 1500)}</pre>}</div>; })}</div>}</Modal>;
}

function Editor({ id, nts, onBack }: { id: number; nts: Record<string, NT>; onBack: () => void }) {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast); const projects = useProjects();
  const wf = useQuery({ queryKey: ["workflow", id], queryFn: async () => (await api.get<any[]>("/workflows")).find((w) => w.id === id) });
  const [nodes, setNodes, onNodesChange] = useNodesState([]); const [edges, setEdges, onEdgesChange] = useEdgesState([]); const [name, setName] = useState(""); const [sel, setSel] = useState<string | null>(null); const [errors, setErrors] = useState<string[]>([]); const [runId, setRunId] = useState<number | null>(null); const [project, setProject] = useState(""); const loaded = useRef(false); const [dirty, setDirty] = useState(false);
  useEffect(() => { if (wf.data && !loaded.current) { loaded.current = true; setName(wf.data.name); setNodes(wf.data.graph.nodes.map((n: any) => ({ id: n.id, type: "step", position: n.position, data: { type: n.type, params: n.params ?? {} } }))); setEdges(wf.data.graph.edges.map((e: any) => ({ ...e, markerEnd: { type: MarkerType.ArrowClosed } }))); } }, [wf.data]);
  const graph = () => ({ nodes: nodes.map((n) => ({ id: n.id, type: n.data.type, position: n.position, params: n.data.params })), edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target, sourceHandle: e.sourceHandle, targetHandle: e.targetHandle })) });
  const validate = useCallback(async () => { try { const r = await api.post<any>("/workflows/validate", graph()); setErrors(r.errors); return r.errors as string[]; } catch { return []; } }, [nodes, edges]);
  useEffect(() => { if (!loaded.current) return; const t = setTimeout(validate, 500); return () => clearTimeout(t); }, [nodes.length, edges.length]);
  const onConnect = (c: Connection) => { setEdges((es) => addEdge({ ...c, markerEnd: { type: MarkerType.ArrowClosed } }, es)); setDirty(true); };
  const add = (type: string) => { const n = nts[type]; const params: any = {}; n.params.forEach((p) => p.default !== undefined && (params[p.name] = p.default)); const nid = `n${Date.now().toString(36)}`; setNodes((ns) => [...ns, { id: nid, type: "step", position: { x: 80 + ns.length * 30, y: 80 + ns.length * 30 }, data: { type, params } }]); setSel(nid); setDirty(true); };
  const save = async () => { try { await api.put(`/workflows/${id}`, { name, description: wf.data?.description ?? "", graph: graph() }); qc.invalidateQueries({ queryKey: ["workflows"] }); setDirty(false); toast("Saved", "good"); return true; } catch (e: any) { toast(e.message, "bad"); return false; } };
  const run = async () => { if (!(await save())) return; try { const e: any = await api.post(`/workflows/${id}/run`, { project_id: project ? +project : null }); setRunId(e.id); } catch (e: any) { toast(e.message, "bad"); } };
  const selNode = nodes.find((n) => n.id === sel); const nt = selNode && nts[selNode.data.type];
  const setParam = (k: string, v: any) => { setNodes((ns) => ns.map((n) => (n.id === sel ? { ...n, data: { ...n.data, params: { ...n.data.params, [k]: v } } } : n))); setDirty(true); };
  const cats = useMemo(() => { const g: Record<string, string[]> = {}; Object.entries(nts).forEach(([k, v]) => (g[v.cat] ??= []).push(k)); return g; }, [nts]);
  if (wf.isLoading) return <Spinner />;
  return <div className="-mx-6 -my-6 flex h-[calc(100vh-56px)] flex-col"><div className="flex items-center gap-3 border-b bg-surface px-6 py-2.5"><Button size="sm" variant="ghost" onClick={() => { if (!dirty || confirm("Leave without saving?")) onBack(); }}>← Back</Button><Input className="!w-64 !font-semibold" value={name} onChange={(e) => { setName(e.target.value); setDirty(true); }} /><div className="flex-1" />
    <Select className="!h-8 !w-44" value={project} onChange={(e) => setProject(e.target.value)}><option value="">No project</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select>
    <Button size="sm" icon={<Save className="size-3.5" />} onClick={save}>{dirty ? "Save" : "Saved"}</Button><Button size="sm" variant="primary" icon={<Play className="size-3.5" />} disabled={!!errors.length || !nodes.length} onClick={run}>Run</Button></div>
    {!!errors.length && <div className="border-b bg-warn/10 px-6 py-1.5 text-[12.5px]">{errors[0]}{errors.length > 1 && ` (+${errors.length - 1} more)`}</div>}
    <div className="flex min-h-0 flex-1"><div className="w-52 shrink-0 overflow-y-auto border-r bg-surface p-3"><div className="mb-2 text-[11.5px] font-semibold uppercase tracking-wide text-faint">Add step</div>{Object.entries(cats).map(([c, ks]) => <div key={c} className="mb-3"><div className="mb-1 text-[11.5px] text-muted">{c}</div>{ks.map((k) => <button key={k} onClick={() => add(k)} className="mb-0.5 block w-full rounded-md px-2 py-1 text-left text-[12.5px] hover:bg-subtle">{nts[k].label}</button>)}</div>)}</div>
      <div className="min-w-0 flex-1"><ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} onNodesChange={(c) => { onNodesChange(c); if (c.some((x) => x.type !== "select" && x.type !== "dimensions")) setDirty(true); }} onEdgesChange={(c) => { onEdgesChange(c); setDirty(true); }} onConnect={onConnect} onNodeClick={(_, n) => setSel(n.id)} onPaneClick={() => setSel(null)} fitView deleteKeyCode={["Backspace", "Delete"]}><Background gap={20} /><Controls showInteractive={false} /></ReactFlow></div>
      <div className="w-72 shrink-0 overflow-y-auto border-l bg-surface p-4">{!selNode || !nt ? <p className="text-[12.5px] text-muted">Select a step to edit it. Connect a step’s right dot to another step’s left dot; colors show matching data types. Press Delete to remove a step or connection.</p> : <div className="space-y-3"><div className="text-[14px] font-semibold">{nt.label}</div>
        {nt.params.length === 0 && <p className="text-[12.5px] text-muted">No settings.</p>}
        {nt.params.map((p: any) => <Field key={p.name} label={p.label ?? p.name}>{p.type === "textarea" ? <Textarea rows={5} value={selNode.data.params[p.name] ?? ""} onChange={(e) => setParam(p.name, e.target.value)} /> : p.type === "select" ? <Select value={selNode.data.params[p.name] ?? p.default} onChange={(e) => setParam(p.name, e.target.value)}>{p.options.map((o: string) => <option key={o}>{o}</option>)}</Select> : p.type === "boolean" ? <Switch checked={!!selNode.data.params[p.name]} onChange={(b) => setParam(p.name, b)} /> : p.type === "asset" ? <AssetFieldById value={selNode.data.params[p.name]} onChange={(v) => setParam(p.name, v)} /> : <Input type={p.type === "number" ? "number" : "text"} value={selNode.data.params[p.name] ?? ""} onChange={(e) => setParam(p.name, p.type === "number" ? +e.target.value : e.target.value)} />}</Field>)}
        <Button size="sm" variant="danger" onClick={() => { setNodes((ns) => ns.filter((n) => n.id !== sel)); setEdges((es) => es.filter((e) => e.source !== sel && e.target !== sel)); setSel(null); setDirty(true); }}>Remove step</Button></div>}</div></div>
    {runId && <RunModal id={runId} onClose={() => setRunId(null)} />}</div>;
}
function AssetFieldById({ value, onChange }: { value?: number; onChange: (v: number | null) => void }) {
  const q = useQuery({ queryKey: ["asset", value], queryFn: () => api.get<any>(`/assets/${value}`), enabled: !!value, retry: false });
  return <AssetField value={value ? q.data ?? null : null} onChange={(a) => onChange(a?.id ?? null)} />;
}

const TASK_LABEL: Record<string, string> = { instruction: "a writing model", speech_recognition: "a speech-recognition model", text_to_speech: "a voice", image_generation: "an image model" };
function Recipes() {
  const q = useQuery({ queryKey: ["recipes"], queryFn: () => api.get<any[]>("/workflows/recipes") }); const toast = useApp((s) => s.toast); const projects = useProjects();
  const [vals, setVals] = useState<Record<string, any>>({}); const [busy, setBusy] = useState<string | null>(null); const [runId, setRunId] = useState<number | null>(null); const [project, setProject] = useState("");
  const run = async (r: any) => { setBusy(r.id); try { const v = vals[r.id]; const e: any = await api.post(`/workflows/recipes/${r.id}/run`, { value: r.needs === "asset" ? v?.id : v, project_id: project ? +project : null }); setRunId(e.id); } catch (er: any) { toast(er.message, "bad"); } setBusy(null); };
  return <div><p className="mb-4 max-w-2xl text-[13.5px] text-muted">Ready-made automations. Fill in one thing and press Run. Each recipe pauses for your approval before saving anything, and you can see every step. Want to change one? Open it under “My workflows”.</p>
    <div className="mb-4 w-56"><Select aria-label="Project" value={project} onChange={(e) => setProject(e.target.value)}><option value="">No project</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></div>
    <div className="grid gap-4 md:grid-cols-2">{q.data?.map((r) => { const v = vals[r.id]; const ready = r.needs === "asset" ? !!v : (v ?? "").trim().length > 10; return <Card key={r.id} className="flex flex-col space-y-3 p-5"><div><div className="text-[15px] font-semibold">{r.label}</div><p className="mt-0.5 text-[13px] text-muted">{r.blurb}</p></div>
      {r.needs === "asset" ? <Field label={r.input_label}><AssetField kinds={["video"]} value={v ?? null} onChange={(a) => setVals({ ...vals, [r.id]: a })} /></Field> : <Field label={r.input_label}><Textarea rows={4} value={v ?? ""} onChange={(e) => setVals({ ...vals, [r.id]: e.target.value })} /></Field>}
      {r.missing.length > 0 && <div className="rounded-lg bg-warn/10 p-2.5 text-[12.5px]">Needs {r.missing.map((t: string) => TASK_LABEL[t] ?? t).join(", ")} — <a className="font-medium text-ink underline" href="/models">Open Model Center</a></div>}
      <div className="flex-1" /><Button variant="primary" disabled={!ready || r.missing.length > 0} loading={busy === r.id} icon={<Play className="size-3.5" />} onClick={() => run(r)}>Run</Button></Card>; })}</div>
    {runId && <RunModal id={runId} onClose={() => setRunId(null)} />}</div>;
}
