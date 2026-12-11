import { Loader2, X } from "lucide-react";
import React, { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/format";

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger"; size?: "sm" | "md" | "lg"; loading?: boolean; icon?: React.ReactNode };
export const Button = React.forwardRef<HTMLButtonElement, BtnProps>(({ variant = "secondary", size = "md", loading, icon, children, className, disabled, ...p }, ref) => (
  <button ref={ref} disabled={disabled || loading} {...p}
    className={cn("inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition active:scale-[.98] disabled:opacity-45 disabled:pointer-events-none select-none",
      size === "sm" ? "h-7 px-2.5 text-[13px]" : size === "lg" ? "h-10 px-5 text-[15px]" : "h-8 px-3.5 text-[13.5px]",
      variant === "primary" && "bg-accent-fill text-accent-ink hover:brightness-110 shadow-sm",
      variant === "secondary" && "bg-surface text-ink hairline hover:bg-subtle",
      variant === "ghost" && "text-muted hover:bg-ink/5 hover:text-ink",
      variant === "danger" && "bg-bad/10 text-bad hover:bg-bad/15", className)}>
    {loading ? <Loader2 className="size-3.5 animate-spin" /> : icon}{children}
  </button>
));

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(({ className, ...p }, r) => <input ref={r} className={cn("field", className)} {...p} />);
export const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(({ className, ...p }, r) => <textarea ref={r} className={cn("field resize-y leading-relaxed", className)} {...p} />);
export function Select({ className, children, ...p }: React.SelectHTMLAttributes<HTMLSelectElement>) { return <select className={cn("field pr-8 appearance-none bg-[url('data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2212%22 height=%2212%22 fill=%22none%22 stroke=%22%238e8e93%22 stroke-width=%222%22><path d=%22M2 4l4 4 4-4%22/></svg>')] bg-[length:12px] bg-[right_10px_center] bg-no-repeat", className)} {...p}>{children}</select>; }
export function Field({ label, hint, children, className }: { label?: React.ReactNode; hint?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return <label className={cn("block", className)}>{label && <span className="mb-1 block text-[12.5px] font-medium text-muted">{label}</span>}{children}{hint && <span className="mt-1 block text-xs text-faint">{hint}</span>}</label>;
}
export function Card({ className, children, ...p }: React.HTMLAttributes<HTMLDivElement>) { return <div className={cn("rounded-xl bg-surface shadow-card hairline", className)} {...p}>{children}</div>; }
export function Section({ title, action, children, className }: { title?: React.ReactNode; action?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return <section className={className}>{(title || action) && <div className="mb-2.5 flex items-center justify-between"><h2 className="text-[13px] font-semibold uppercase tracking-wide text-muted">{title}</h2>{action}</div>}{children}</section>;
}
const tones = { neutral: "bg-ink/5 text-muted", good: "bg-good/12 text-good", warn: "bg-warn/12 text-warn", bad: "bg-bad/10 text-bad", accent: "bg-accent/10 text-accent" };
export function Badge({ tone = "neutral", children, className }: { tone?: keyof typeof tones; children: React.ReactNode; className?: string }) { return <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11.5px] font-medium", tones[tone], className)}>{children}</span>; }
export function Progress({ value, className, indeterminate }: { value: number; className?: string; indeterminate?: boolean }) {
  return <div className={cn("h-1.5 overflow-hidden rounded-full bg-ink/8", className)}><div className={cn("h-full rounded-full bg-accent transition-all duration-300", indeterminate && "animate-pulse")} style={{ width: `${Math.max(3, Math.min(100, value * 100))}%` }} /></div>;
}
export function Spinner({ className }: { className?: string }) { return <Loader2 className={cn("size-4 animate-spin text-muted", className)} />; }
export function Tabs<T extends string>({ value, onChange, tabs, className }: { value: T; onChange: (v: T) => void; tabs: { id: T; label: React.ReactNode }[]; className?: string }) {
  return <div className={cn("inline-flex rounded-lg bg-ink/[.06] p-0.5", className)} role="tablist">{tabs.map((t) => <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)} className={cn("rounded-md px-3 py-1 text-[13px] font-medium transition", value === t.id ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink")}>{t.label}</button>)}</div>;
}
export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (b: boolean) => void; label?: React.ReactNode }) {
  return <label className="flex cursor-pointer items-center gap-2.5"><button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)} className={cn("relative h-[22px] w-[38px] shrink-0 rounded-full transition", checked ? "bg-good" : "bg-ink/20")}><span className={cn("absolute top-0.5 size-[18px] rounded-full bg-white shadow transition-all", checked ? "left-[18px]" : "left-0.5")} /></button>{label && <span className="text-[13.5px]">{label}</span>}</label>;
}
export function EmptyState({ icon, title, body, action }: { icon?: React.ReactNode; title: string; body?: React.ReactNode; action?: React.ReactNode }) {
  return <div className="flex flex-col items-center justify-center px-6 py-12 text-center">{icon && <div className="mb-3 text-faint [&>svg]:size-8 [&>svg]:stroke-[1.4]">{icon}</div>}<div className="text-[15px] font-semibold">{title}</div>{body && <p className="mt-1 max-w-sm text-[13px] leading-relaxed text-muted">{body}</p>}{action && <div className="mt-4">{action}</div>}</div>;
}
export function PageHeader({ title, subtitle, actions, tabs }: { title: string; subtitle?: React.ReactNode; actions?: React.ReactNode; tabs?: React.ReactNode }) {
  return <header className="mb-5 flex flex-wrap items-end justify-between gap-3"><div><h1 className="text-[26px] font-semibold tracking-tight">{title}</h1>{subtitle && <p className="mt-0.5 max-w-2xl text-[13.5px] text-muted">{subtitle}</p>}</div><div className="flex items-center gap-2">{tabs}{actions}</div></header>;
}
export function Modal({ open, onClose, title, children, footer, wide }: { open: boolean; onClose: () => void; title?: React.ReactNode; children: React.ReactNode; footer?: React.ReactNode; wide?: boolean }) {
  useEffect(() => { if (!open) return; const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [open, onClose]);
  if (!open) return null;
  return createPortal(<div className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 p-4 backdrop-blur-[2px] fade-in" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
    <div role="dialog" aria-modal className={cn("flex max-h-[88vh] w-full flex-col rounded-2xl bg-surface shadow-pop", wide ? "max-w-4xl" : "max-w-lg")}>
      <div className="flex items-center justify-between px-5 pb-2 pt-4"><h3 className="text-[17px] font-semibold">{title}</h3><button onClick={onClose} aria-label="Close" className="rounded-md p-1 text-muted hover:bg-ink/5"><X className="size-4" /></button></div>
      <div className="overflow-y-auto px-5 pb-4 pt-2">{children}</div>{footer && <div className="flex justify-end gap-2 border-t px-5 py-3">{footer}</div>}
    </div></div>, document.body);
}
export const Kbd = ({ children }: { children: React.ReactNode }) => <kbd className="rounded bg-ink/[.07] px-1.5 py-0.5 font-mono text-[11px] text-muted">{children}</kbd>;
export function Meter({ label, used, total, unit = "MB" }: { label: string; used: number; total: number; unit?: string }) {
  const p = total ? used / total : 0;
  return <div><div className="mb-1 flex justify-between text-[11.5px] text-muted"><span>{label}</span><span className="tabular-nums">{Math.round(used / (unit === "GB" ? 1024 : 1) * (unit === "GB" ? 10 : 1)) / (unit === "GB" ? 10 : 1)} / {Math.round(total / (unit === "GB" ? 1024 : 1) * (unit === "GB" ? 10 : 1)) / (unit === "GB" ? 10 : 1)} {unit}</span></div>
    <div className="h-1 overflow-hidden rounded-full bg-ink/10"><div className={cn("h-full rounded-full transition-all", p > 0.9 ? "bg-bad" : p > 0.75 ? "bg-warn" : "bg-accent")} style={{ width: `${Math.min(100, p * 100)}%` }} /></div></div>;
}
export function KV({ k, v }: { k: string; v: React.ReactNode }) { return <div className="flex justify-between gap-4 py-1.5 text-[13px]"><span className="text-muted">{k}</span><span className="text-right font-medium">{v}</span></div>; }
export function Chips({ items, onRemove }: { items: string[]; onRemove?: (s: string) => void }) { return <div className="flex flex-wrap gap-1.5">{items.map((i) => <span key={i} className="inline-flex items-center gap-1 rounded-full bg-ink/6 px-2.5 py-0.5 text-[12px]">{i}{onRemove && <button onClick={() => onRemove(i)} aria-label={`Remove ${i}`}><X className="size-3 text-muted" /></button>}</span>)}</div>; }
export function Disclosure({ label, children, open }: { label: string; children: React.ReactNode; open?: boolean }) { return <details open={open} className="group rounded-lg"><summary className="cursor-pointer list-none text-[13px] font-medium text-muted hover:text-ink">▸ {label}</summary><div className="mt-2">{children}</div></details>; }
export function useClickOutside(ref: React.RefObject<HTMLElement>, fn: () => void) { useEffect(() => { const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && fn(); document.addEventListener("mousedown", h); return () => document.removeEventListener("mousedown", h); }, [ref, fn]); }
