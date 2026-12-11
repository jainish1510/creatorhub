import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderPlus, History, Save, Star, Trash2 } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { AssetThumb, ModelBanner as _ } from "@/components/common";
import { Badge, Button, Card, EmptyState, Field, Input, Modal, PageHeader, Section, Select, Spinner, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, bytes, dur } from "@/lib/format";
import { useBrandKits } from "@/lib/hooks";
import { useApp } from "@/stores/app";

export default function Projects() {
  const { id } = useParams(); if (id) return <ProjectDetail id={+id} />; return <ProjectList />;
}

function ProjectList() {
  const [sp, setSp] = useSearchParams(); const nav = useNavigate(); const qc = useQueryClient(); const toast = useApp((s) => s.toast);
  const [open, setOpen] = useState(sp.get("new") === "1"); const [name, setName] = useState(""); const [kind, setKind] = useState("video"); const [brand, setBrand] = useState<string>("");
  const list = useQuery({ queryKey: ["projects"], queryFn: () => api.get<any[]>("/projects") }); const kits = useBrandKits();
  const create = useMutation({ mutationFn: () => api.post("/projects", { name, kind, brand_kit_id: brand ? +brand : null }), onSuccess: (p: any) => { qc.invalidateQueries({ queryKey: ["projects"] }); nav(`/projects/${p.id}`); }, onError: (e: Error) => toast(e.message, "bad") });
  return <div><PageHeader title="Projects" subtitle="A project keeps media, scripts, clips and exports together in one folder on your disk." actions={<Button variant="primary" icon={<FolderPlus className="size-3.5" />} onClick={() => setOpen(true)}>New project</Button>} />
    {list.isLoading ? <Spinner /> : !list.data?.length ? <Card><EmptyState icon={<FolderPlus />} title="Start your first project" body="Projects autosave and keep a version history. Imported originals are never overwritten." action={<Button variant="primary" onClick={() => setOpen(true)}>New project</Button>} /></Card> :
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{list.data.map((p) => <Link key={p.id} to={`/projects/${p.id}`}><Card className="p-4 transition hover:shadow-pop"><div className="flex items-start justify-between"><div className="text-[15px] font-semibold">{p.name}</div>{p.favorite && <Star className="size-4 fill-warn text-warn" />}</div><div className="mt-1 text-[12.5px] text-muted">{p.kind} · updated {ago(p.updated_at)}</div><div className="mt-3 truncate font-mono text-[11.5px] text-faint">{p.folder}</div></Card></Link>)}</div>}
    <Modal open={open} onClose={() => { setOpen(false); setSp({}); }} title="New project" footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" disabled={!name.trim()} loading={create.isPending} onClick={() => create.mutate()}>Create</Button></>}>
      <div className="space-y-3"><Field label="Name"><Input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Podcast episode 12" onKeyDown={(e) => e.key === "Enter" && name.trim() && create.mutate()} /></Field>
        <Field label="Type"><Select value={kind} onChange={(e) => setKind(e.target.value)}>{["video", "short-form", "podcast", "blog", "campaign", "general"].map((k) => <option key={k}>{k}</option>)}</Select></Field>
        <Field label="Brand kit"><Select value={brand} onChange={(e) => setBrand(e.target.value)}><option value="">None</option>{kits.data?.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</Select></Field></div></Modal></div>;
}

function ProjectDetail({ id }: { id: number }) {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast); const nav = useNavigate();
  const q = useQuery({ queryKey: ["project", id], queryFn: () => api.get<any>(`/projects/${id}`) });
  const versions = useQuery({ queryKey: ["versions", id], queryFn: () => api.get<any[]>(`/projects/${id}/versions`) });
  const [notes, setNotes] = useState<string | null>(null); const [status, setStatus] = useState("");
  const timer = useRef<any>();
  useEffect(() => { if (q.data && notes === null) setNotes(q.data.notes); }, [q.data]);
  const save = (v: string) => { setNotes(v); setStatus("Saving…"); clearTimeout(timer.current); timer.current = setTimeout(async () => { await api.patch(`/projects/${id}`, { notes: v }); setStatus("Saved"); qc.invalidateQueries({ queryKey: ["versions", id] }); }, 800); };
  if (q.isLoading) return <Spinner />; const p = q.data; if (!p) return <EmptyState title="Project not found" />;
  return <div><PageHeader title={p.name} subtitle={<>{p.kind} · folder <span className="font-mono text-[12px]">{p.folder}</span></>}
    actions={<><Button variant={p.favorite ? "primary" : "secondary"} icon={<Star className="size-3.5" />} onClick={async () => { await api.patch(`/projects/${id}`, { favorite: !p.favorite }); qc.invalidateQueries({ queryKey: ["project", id] }); }}>Favorite</Button>
      <Button variant="danger" icon={<Trash2 className="size-3.5" />} onClick={async () => { if (confirm("Remove this project from the app? Files stay on disk.")) { await api.del(`/projects/${id}`); qc.invalidateQueries({ queryKey: ["projects"] }); nav("/projects"); } }}>Remove</Button></>} />
    <div className="grid gap-6 lg:grid-cols-3"><div className="space-y-6 lg:col-span-2">
      <Section title="Notes" action={<span className="text-[12px] text-muted">{status || "Autosaves as you type"}</span>}><Textarea rows={6} value={notes ?? ""} onChange={(e) => save(e.target.value)} placeholder="Ideas, links, to-dos…" /></Section>
      <Section title={`Files (${p.assets.length})`}>{!p.assets.length ? <Card><p className="p-5 text-[13px] text-muted">No files yet. Open a studio and choose this project, or import in the <Link className="text-accent" to="/library">Library</Link>.</p></Card> :
        <div className="grid grid-cols-3 gap-3 sm:grid-cols-4">{p.assets.map((a: any) => <div key={a.id}><AssetThumb asset={a} className="aspect-video w-full" /><div className="mt-1 truncate text-[12.5px] font-medium">{a.name}</div><div className="text-[11.5px] text-muted">{a.origin} · {bytes(a.size)}</div></div>)}</div>}</Section>
      <Section title={`Content (${p.drafts.length})`}><Card className="divide-y">{!p.drafts.length ? <p className="p-5 text-[13px] text-muted">Drafts saved from Create or Repurpose appear here.</p> : p.drafts.map((d: any) => <div key={d.id} className="px-4 py-2.5"><div className="flex justify-between"><span className="text-[13.5px] font-medium">{d.title || d.kind}</span><Badge>{d.status}</Badge></div><p className="line-clamp-2 text-[12.5px] text-muted">{d.body}</p></div>)}</Card></Section>
    </div>
      <div className="space-y-6"><Section title="Version history" action={<Button size="sm" icon={<Save className="size-3.5" />} onClick={async () => { await api.post(`/projects/${id}/versions`, { label: "Manual save" }); qc.invalidateQueries({ queryKey: ["versions", id] }); toast("Version saved", "good"); }}>Save version</Button>}>
        <Card className="max-h-80 divide-y overflow-y-auto">{versions.data?.map((v) => <div key={v.id} className="flex items-center justify-between px-4 py-2 text-[13px]"><div><div className="font-medium">v{v.version_no} · {v.label || "Version"}</div><div className="text-[12px] text-muted">{ago(v.created_at)} · {v.drafts} drafts · {v.assets} files</div></div>
          <Button size="sm" variant="ghost" icon={<History className="size-3.5" />} onClick={async () => { if (confirm("Restore notes and drafts from this version? Your current state is saved first.")) { await api.post(`/projects/${id}/versions/${v.id}/restore`); setNotes(null); qc.invalidateQueries(); toast("Restored", "good"); } }}>Restore</Button></div>)}</Card></Section>
        <Section title="Exports"><Card className="divide-y">{!p.exports.length ? <p className="p-5 text-[13px] text-muted">No exports yet.</p> : p.exports.map((e: any) => <div key={e.id} className="flex justify-between px-4 py-2 text-[13px]"><span>{e.preset || e.kind}</span><span className="text-muted">{ago(e.created_at)}</span></div>)}</Card></Section>
        <Section title="Edit history"><Card className="max-h-60 divide-y overflow-y-auto">{!p.history.length ? <p className="p-5 text-[13px] text-muted">Edits made with studio tools are recorded here.</p> : p.history.map((h: any) => <div key={h.id} className="flex justify-between px-4 py-2 text-[13px]"><span>{h.op.replace(/_/g, " ")}</span><span className="text-muted">{ago(h.created_at)}</span></div>)}</Card></Section></div></div></div>;
}
