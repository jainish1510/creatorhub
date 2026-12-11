import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Clapperboard, Image as ImageIcon, Mic, PenLine } from "lucide-react";
import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Badge, Button, Modal, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { bytes, cn } from "@/lib/format";
import { useApp } from "@/stores/app";

const GOALS = [["writing", "Write scripts, posts and captions", PenLine], ["video", "Edit video and make short clips", Clapperboard], ["voice", "Create voiceovers", Mic], ["images", "Generate images", ImageIcon]] as const;

/** First-run guide: asks what you make, then proposes the smallest set of downloads. Nothing is downloaded from here. */
export default function Onboarding() {
  const open = useApp((s) => s.onboardingOpen); const setOpen = useApp((s) => s.setOnboarding); const nav = useNavigate(); const qc = useQueryClient();
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get<any>("/settings") });
  const [goals, setGoals] = useState<string[]>([]); const [step, setStep] = useState(0);
  useEffect(() => { if (settings.data && settings.data.values.onboarded === false && !sessionStorage.getItem("ch.onboard.skip")) setOpen(true); }, [settings.data]);
  const plan = useQuery({ queryKey: ["onboarding", goals.join(",")], queryFn: () => api.get<any>(`/onboarding/plan?goals=${goals.join(",")}`), enabled: open && step === 1 });
  const finish = async () => { await api.put("/settings", { values: { onboarded: true } }); qc.invalidateQueries({ queryKey: ["settings"] }); setOpen(false); };
  const skip = () => { sessionStorage.setItem("ch.onboard.skip", "1"); setOpen(false); };
  const install = (e: any) => { setOpen(false); nav(`/models?install=${encodeURIComponent(e.repo)}&task=${e.task}${e.file_pattern ? `&pattern=${encodeURIComponent(e.file_pattern)}` : ""}`); };
  if (!open) return null;
  const p = plan.data;
  return <Modal open onClose={skip} wide title={step === 0 ? "Welcome — what will you make?" : step === 1 ? "Your starter setup" : "You’re set"}
    footer={<>{step < 2 && <Button variant="ghost" onClick={skip}>Not now</Button>}<div className="flex-1" />{step === 1 && <Button onClick={() => setStep(0)}>Back</Button>}{step === 0 && <Button variant="primary" disabled={!goals.length} onClick={() => setStep(1)}>Continue</Button>}{step === 1 && <Button variant="primary" onClick={() => setStep(2)}>Continue</Button>}{step === 2 && <Button variant="primary" onClick={finish}>Start creating</Button>}</>}>
    {step === 0 && <div><p className="mb-4 text-[13.5px] text-muted">Pick everything that applies. We’ll check your computer and suggest the smallest models that do the job. Nothing downloads until you confirm each one.</p>
      <div className="grid gap-2.5 sm:grid-cols-2">{GOALS.map(([id, label, Icon]) => { const on = goals.includes(id); return <button key={id} onClick={() => setGoals(on ? goals.filter((g) => g !== id) : [...goals, id])} aria-pressed={on} className={cn("flex items-center gap-3 rounded-xl p-4 text-left transition hairline", on ? "bg-accent/10 ring-2 ring-accent" : "hover:bg-subtle")}><Icon className="size-5 text-accent" /><span className="flex-1 text-[14px] font-medium">{label}</span>{on && <Check className="size-4 text-accent" />}</button>; })}</div>
      <p className="mt-4 text-[12.5px] text-muted">Editing, thumbnails, the planner and most tools work with no AI model at all.</p></div>}
    {step === 1 && (plan.isLoading || !p ? <div className="flex justify-center py-10"><Spinner /></div> : <div className="space-y-4">
      <div className="rounded-lg bg-subtle p-3 text-[13px]"><b className="font-medium">Your computer:</b> {p.hardware.gpu ? `${p.hardware.gpu} (${Math.round(p.hardware.vram_mb / 1024)} GB VRAM)` : "no NVIDIA GPU detected (CPU mode)"} · {Math.round(p.hardware.ram_mb / 1024)} GB RAM. {!p.tools.ffmpeg && <span className="text-warn"> FFmpeg wasn’t found; video and audio features need it.</span>}</div>
      {p.steps.map((s: any) => <div key={s.task} className="rounded-xl p-4 hairline"><div className="flex items-center justify-between gap-3"><div className="min-w-0"><div className="text-[12px] font-medium uppercase tracking-wide text-muted">{s.task.replace(/_/g, " ")}</div>{s.pick ? <><div className="text-[14.5px] font-semibold">{s.pick.label}</div><p className="mt-0.5 text-[12.5px] text-muted">{s.pick.blurb}</p><div className="mt-1.5 flex gap-1.5"><Badge>{bytes(s.pick.approx_mb * 2 ** 20)}</Badge><Badge tone={s.pick.fit === "good" ? "good" : "warn"}>{s.pick.fit === "good" ? "Fits your GPU" : "Runs, may be slow"}</Badge></div></> : <p className="text-[13px] text-muted">{s.note}</p>}</div>
        {s.installed ? <Badge tone="good">Installed</Badge> : s.pick && <Button size="sm" variant="primary" onClick={() => install(s.pick)}>Review & install</Button>}</div></div>)}
      <p className="text-[12.5px] text-muted">Total if you install everything above: {bytes(p.download_bytes)} · free on this drive: {bytes(p.free_bytes)}. You’ll see license and size again before each download.</p></div>)}
    {step === 2 && <div className="space-y-3 text-[13.5px]"><p>You can change any of this later in <b className="font-medium">Model Center</b> and <b className="font-medium">Settings</b>. Good places to start:</p>
      <ul className="list-disc space-y-1 pl-5 text-muted"><li>Press <kbd className="rounded bg-ink/10 px-1">Ctrl K</kbd> to search every page and tool.</li><li>Press <kbd className="rounded bg-ink/10 px-1">?</kbd> for keyboard shortcuts.</li><li>Try <b className="font-medium text-ink">Automation → Recipes</b> for one-click workflows.</li></ul></div>}
  </Modal>;
}
