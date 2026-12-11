export type Note = { id: number; title: string; data: { source?: string; text: string; tags?: string[] } };
const STOP = new Set("a an the and or but of to in on at for with from by is are was were be it its this that as not i you we they my your our their can will just very about into more than".split(" "));
export const tokens = (s: string) => s.toLowerCase().match(/[a-z0-9']{2,}/g)?.filter((w) => !STOP.has(w)) ?? [];

/** Simple local keyword ranking (term frequency, title weighted). No embeddings, no network. */
export function search(notes: Note[], query: string): (Note & { score: number; snippet: string })[] {
  const q = [...new Set(tokens(query))]; if (!q.length) return notes.map((n) => ({ ...n, score: 0, snippet: n.data.text.slice(0, 160) }));
  return notes.map((n) => {
    const body = tokens(n.data.text), title = tokens(n.title), tags = (n.data.tags ?? []).flatMap(tokens);
    const tf = (w: string) => body.filter((x) => x === w).length / Math.sqrt(body.length + 1) + 3 * title.filter((x) => x === w).length + 2 * tags.filter((x) => x === w).length;
    const score = q.reduce((s, w) => s + tf(w), 0);
    const low = n.data.text.toLowerCase(); const hit = q.map((w) => low.indexOf(w)).filter((i) => i >= 0).sort((a, b) => a - b)[0] ?? 0;
    return { ...n, score, snippet: (hit > 40 ? "…" : "") + n.data.text.slice(Math.max(0, hit - 40), hit + 180).replace(/\s+/g, " ") };
  }).filter((n) => n.score > 0).sort((a, b) => b.score - a.score);
}

/** Excerpts handed to the writing model, clearly labelled as the user's own material. */
export function researchBrief(notes: Note[], query: string, budget = 5500): string {
  const ranked = query ? search(notes, query) : notes.map((n) => ({ ...n, score: 0, snippet: "" }));
  let out = "USER-PROVIDED RESEARCH. Use only facts stated here when you cite specifics, and say 'according to your notes'. Do not invent details beyond it.\n";
  for (const n of ranked) { const head = `\n[${n.title}${n.data.source ? " — " + n.data.source : ""}]\n`; const room = budget - out.length - head.length; if (room < 200) break; out += head + n.data.text.slice(0, Math.min(room, 1800)); }
  return out;
}
