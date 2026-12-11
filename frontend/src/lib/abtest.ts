export type Variant = { label: string; text?: string; asset_id?: number | null; impressions: number; clicks: number };
const z = 1.96;
export const ctr = (v: Variant) => (v.impressions > 0 ? v.clicks / v.impressions : 0);

/** Wilson score interval for a rate. */
export function wilson(clicks: number, n: number): [number, number] {
  if (n <= 0) return [0, 0];
  const p = clicks / n, d = 1 + (z * z) / n, c = p + (z * z) / (2 * n), m = z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n));
  return [Math.max(0, (c - m) / d), Math.min(1, (c + m) / d)];
}
const erf = (x: number) => { const t = 1 / (1 + 0.3275911 * Math.abs(x)); const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x); return x >= 0 ? y : -y; };
const normCdf = (x: number) => 0.5 * (1 + erf(x / Math.SQRT2));

/** Two-sided two-proportion z-test p-value. */
export function pValue(a: Variant, b: Variant): number {
  const n1 = a.impressions, n2 = b.impressions; if (n1 <= 0 || n2 <= 0) return 1;
  const p = (a.clicks + b.clicks) / (n1 + n2), se = Math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2)); if (se === 0) return 1;
  return 2 * (1 - normCdf(Math.abs((a.clicks / n1 - b.clicks / n2) / se)));
}
export const MIN_IMPRESSIONS = 1000;

export type Verdict = { kind: "none" | "too_little" | "no_difference" | "likely"; message: string; leader?: number; p?: number };
/** Honest read-out: only calls a winner with enough data and p < 0.05, and says what that does and doesn't mean. */
export function verdict(vs: Variant[]): Verdict {
  const live = vs.map((v, i) => ({ v, i })).filter((x) => x.v.impressions > 0);
  if (live.length < 2) return { kind: "none", message: "Enter impressions and clicks for at least two variants." };
  if (live.some((x) => x.v.clicks > x.v.impressions)) return { kind: "none", message: "Clicks can’t be higher than impressions — check the numbers." };
  const small = live.filter((x) => x.v.impressions < MIN_IMPRESSIONS);
  if (small.length) return { kind: "too_little", message: `Too few impressions to conclude anything (${small.map((x) => x.v.label).join(", ")} under ${MIN_IMPRESSIONS}). Keep collecting data.` };
  const sorted = [...live].sort((a, b) => ctr(b.v) - ctr(a.v)); const p = pValue(sorted[0].v, sorted[1].v);
  if (p < 0.05) return { kind: "likely", leader: sorted[0].i, p, message: `“${sorted[0].v.label}” has a higher click-through rate than “${sorted[1].v.label}”, and the gap is unlikely to be chance (p = ${p.toFixed(3)}). That describes this test only; it doesn’t guarantee future results.` };
  return { kind: "no_difference", p, message: `No reliable difference yet (p = ${p.toFixed(2)}). The variants perform about the same so far, or you need more data.` };
}
