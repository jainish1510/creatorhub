import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, FolderPlus, Heart, Pencil, Trash2, Upload, X } from "lucide-react";
import React, { useRef, useState } from "react";
import { AssetThumb, Player } from "@/components/common";
import { Badge, Button, Card, Chips, EmptyState, Field, Input, Modal, PageHeader, Select, Spinner, KV } from "@/components/ui";
import { api, downloadUrl } from "@/lib/api";
import { bytes, cn, dur } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import type { Asset } from "@/lib/types";
import { useApp } from "@/stores/app";

const KINDS = ["all", "video", "image", "audio", "subtitle", "text", "font"];

export default function Library() {
  const [q, setQ] = useState(""); const dq = useDebounced(q); const [kind, setKind] = useState("all"); const [origin, setOrigin] = useState(""); const [fav, setFav] = useState(false); const [coll, setColl] = useState<number | null>(null); const [sort, setSort] = useState("new");
  const [sel, setSel] = useState<Asset | null>(null); const [drag, setDrag] = useState(false); const fileRef = useRef<HTMLInputElement>(null);
  const qc = useQueryClient(); const toast = useApp((s) => s.toast);
  const params = new URLSearchParams({ sort, limit: "300" }); if (dq) params.set("q", dq); if (kind !== "all") params.set("kind", kind); if (origin) params.set("origin", origin); if (fav) params.set("favorite", "true"); if (coll) params.set("collection_id", String(coll));
  const list = useQuery({ queryKey: ["assets", "lib", params.toString()], queryFn: () => api.get<{ total: number; items: Asset[] }>(`/assets?${params}`) });
  const colls = useQuery({ queryKey: ["collections"], queryFn: () => api.get<any[]>("/collections") });
  const usage = useQuery({ queryKey: ["storage"], queryFn: () => api.get<any>("/storage") });
  const upload = useMutation({ mutationFn: async (files: File[]) => { for (const f of files) await api.upload(f, f.name); }, onSuccess: () => { qc.invalidateQueries({ queryKey: ["assets"] }); qc.invalidateQueries({ queryKey: ["storage"] }); toast("Imported. Originals are copied and kept read-only.", "good"); }, onError: (e: Error) => toast(e.message, "bad") });
  const onDrop = (e: React.DragEvent) => { e.preventDefault(); setDrag(false); if (e.dataTransfer.files.length) upload.mutate([...e.dataTransfer.files]); };
  return <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={onDrop} className="relative">
    <PageHeader title="Asset Library" subtitle={`${list.data?.total ?? 0} files · ${bytes(usage.data?.assets_total ?? 0)} used. Imported originals are never modified.`}
      actions={<><input ref={fileRef} type="file" multiple hidden onChange={(e) => e.target.files && upload.mutate([...e.target.files])} /><Button variant="primary" loading={upload.isPending} icon={<Upload className="size-3.5" />} onClick={() => fileRef.current?.click()}>Import files</Button></>} />
    <div className="mb-4 flex flex-wrap items-center gap-2">
      <Input placeholder="Search names and tags" value={q} onChange={(e) => setQ(e.target.value)} className="!w-64" />
      <div className="flex gap-1">{KINDS.map((k) => <button key={k} onClick={() => setKind(k)} className={cn("rounded-full px-3 py-1 text-[12.5px] font-medium capitalize", kind === k ? "bg-ink text-bg" : "bg-ink/6 text-muted hover:text-ink")}>{k}</button>)}</div>
      <Select aria-label="Source" value={origin} onChange={(e) => setOrigin(e.target.value)} className="!w-36"><option value="">All sources</option><option value="imported">Imported</option><option value="generated">Generated</option><option value="export">Exports</option><option value="derived">Derived</option></Select>
      <Select aria-label="Sort by" value={sort} onChange={(e) => setSort(e.target.value)} className="!w-32"><option value="new">Newest</option><option value="old">Oldest</option><option value="name">Name</option><option value="size">Largest</option></Select>
      <Button variant={fav ? "primary" : "secondary"} size="sm" icon={<Heart className="size-3.5" />} onClick={() => setFav(!fav)}>Favorites</Button>
      <Select aria-label="Collection" value={coll ?? ""} onChange={(e) => setColl(e.target.value ? +e.target.value : null)} className="!w-40"><option value="">All collections</option>{colls.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select>
      <Button size="sm" icon={<FolderPlus className="size-3.5" />} onClick={async () => { const n = prompt("Collection name"); if (n) { await api.post("/collections", { name: n }); qc.invalidateQueries({ queryKey: ["collections"] }); } }}>New collection</Button>
    </div>
    {drag && <div className="pointer-events-none absolute inset-0 z-10 grid place-items-center rounded-2xl border-2 border-dashed border-accent bg-accent/5 text-[15px] font-medium text-accent">Drop files to import</div>}
    {list.isLoading ? <div className="flex justify-center py-20"><Spinner /></div> : !list.data?.items.length ? <Card><EmptyState icon={<Upload />} title="Your library is empty" body="Drag files here, or use Import files. Videos, images, audio, subtitles, fonts and text are supported." /></Card> :
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-6">{list.data.items.map((a) => <button key={a.id} onClick={() => setSel(a)} className="group text-left"><div className="relative"><AssetThumb asset={a} className="aspect-video w-full transition group-hover:shadow-pop" />{a.favorite && <Heart className="absolute right-1.5 top-1.5 size-4 fill-bad text-bad" />}{a.duration ? <span className="absolute bottom-1.5 right-1.5 rounded bg-black/65 px-1.5 text-[11px] font-medium text-white">{dur(a.duration)}</span> : null}</div>
        <div className="mt-1.5 truncate text-[13px] font-medium">{a.name}</div><div className="text-[12px] text-muted">{a.kind} · {bytes(a.size)}</div></button>)}</div>}
    {sel && <Detail asset={sel} onClose={() => setSel(null)} colls={colls.data ?? []} />}
  </div>;
}

function Detail({ asset, onClose, colls }: { asset: Asset; onClose: () => void; colls: any[] }) {
  const qc = useQueryClient(); const toast = useApp((s) => s.toast);
  const info = useQuery({ queryKey: ["asset", asset.id], queryFn: () => api.get<any>(`/assets/${asset.id}`) });
  const [name, setName] = useState(asset.name); const [tag, setTag] = useState(""); const a = info.data ?? asset;
  const refresh = () => { qc.invalidateQueries({ queryKey: ["asset", asset.id] }); qc.invalidateQueries({ queryKey: ["assets"] }); };
  const patch = async (b: any) => { try { await api.patch(`/assets/${asset.id}`, b); refresh(); } catch (e: any) { toast(e.message, "bad"); } };
  const del = async (force = false) => { try { await api.del(`/assets/${asset.id}?force=${force}`); toast("Moved to trash", "good"); qc.invalidateQueries({ queryKey: ["assets"] }); onClose(); } catch (e: any) { if (e.code === "in_use" && confirm(e.message + "\n\nDelete anyway?")) del(true); else if (e.code !== "in_use") toast(e.message, "bad"); } };
  return <Modal open onClose={onClose} title={a.name} wide footer={<>
    <Button variant="danger" icon={<Trash2 className="size-3.5" />} onClick={() => del()}>Delete</Button>
    <Button icon={<Copy className="size-3.5" />} onClick={async () => { await api.post(`/assets/${asset.id}/duplicate`); refresh(); toast("Duplicated", "good"); }}>Duplicate</Button>
    <a href={downloadUrl(asset.id)}><Button icon={<Download className="size-3.5" />}>Download</Button></a><div className="flex-1" /><Button onClick={onClose}>Done</Button></>}>
    <div className="grid gap-5 md:grid-cols-5"><div className="md:col-span-3">{["video", "audio", "image"].includes(a.kind) ? <Player asset={a} className="max-h-[48vh]" /> : <AssetText id={a.id} kind={a.kind} />}</div>
      <div className="space-y-4 md:col-span-2">
        <Field label="Name"><div className="flex gap-2"><Input value={name} onChange={(e) => setName(e.target.value)} /><Button onClick={() => patch({ name })} icon={<Pencil className="size-3.5" />}>Rename</Button></div></Field>
        <Field label="Tags"><Chips items={a.tags} onRemove={(t) => patch({ tags: a.tags.filter((x: string) => x !== t) })} /><Input className="mt-2" placeholder="Add a tag and press Enter" value={tag} onChange={(e) => setTag(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && tag.trim()) { patch({ tags: [...a.tags, tag.trim()] }); setTag(""); } }} /></Field>
        <div className="flex gap-2"><Button variant={a.favorite ? "primary" : "secondary"} size="sm" icon={<Heart className="size-3.5" />} onClick={() => patch({ favorite: !a.favorite })}>{a.favorite ? "Favorited" : "Favorite"}</Button>
          <Select className="!h-7 !w-44 !py-0 text-[13px]" value="" onChange={async (e) => { if (e.target.value) { await api.post(`/collections/${e.target.value}/assets/${asset.id}`); toast("Added to collection", "good"); } }}><option value="">Add to collection…</option>{colls.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></div>
        <div className="divide-y rounded-lg bg-subtle px-3 text-[13px]"><KV k="Type" v={a.mime} /><KV k="Size" v={bytes(a.size)} />{a.width && <KV k="Dimensions" v={`${a.width}×${a.height}`} />}{a.duration && <KV k="Duration" v={dur(a.duration)} />}{a.meta?.vcodec && <KV k="Codec" v={`${a.meta.vcodec}${a.meta.acodec ? " / " + a.meta.acodec : ""}`} />}{a.meta?.fps && <KV k="Frame rate" v={a.meta.fps} />}<KV k="Source" v={<Badge>{a.origin}{a.is_original ? " · original" : ""}</Badge>} /><KV k="SHA-256" v={<span className="font-mono text-[11px]">{a.sha256?.slice(0, 12)}…</span>} /></div>
        {a.meta?.prompt && <Field label="Prompt"><p className="rounded-lg bg-subtle p-2.5 text-[12.5px]">{a.meta.prompt}</p></Field>}
        {info.data?.references?.length > 0 && <p className="text-[12.5px] text-muted">Used by: {info.data.references.join("; ")}</p>}
        {info.data?.children?.length > 0 && <p className="text-[12.5px] text-muted">{info.data.children.length} file(s) derived from this one.</p>}
      </div></div></Modal>;
}

function AssetText({ id, kind }: { id: number; kind: string }) {
  const t = useQuery({ queryKey: ["text", id], queryFn: () => api.get<any>(`/assets/${id}/text`), enabled: kind === "text" || kind === "subtitle", retry: false });
  if (kind === "font" || kind === "other") return <EmptyState title="No preview" body="This file type can’t be previewed." />;
  return <pre className="max-h-[48vh] overflow-auto whitespace-pre-wrap rounded-lg bg-subtle p-3 font-mono text-[12.5px]">{t.isLoading ? "Loading…" : t.data?.content ?? "Unavailable"}</pre>;
}
