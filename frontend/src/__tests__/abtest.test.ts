import { describe, expect, it } from "vitest";
import { pValue, verdict, wilson } from "@/lib/abtest";
import { researchBrief, search } from "@/lib/research";

const V = (label: string, impressions: number, clicks: number) => ({ label, impressions, clicks });
describe("A/B verdicts are honest", () => {
  it("refuses to conclude with little data", () => { expect(verdict([V("A", 200, 20), V("B", 180, 5)]).kind).toBe("too_little"); });
  it("needs two variants", () => { expect(verdict([V("A", 5000, 100)]).kind).toBe("none"); });
  it("rejects impossible numbers", () => { expect(verdict([V("A", 100, 500), V("B", 100, 5)]).kind).toBe("none"); });
  it("calls a clear difference", () => { const v = verdict([V("A", 10000, 300), V("B", 10000, 450)]); expect(v.kind).toBe("likely"); expect(v.leader).toBe(1); expect(v.message).toMatch(/doesn’t guarantee/); });
  it("does not call near-ties", () => { expect(verdict([V("A", 5000, 250), V("B", 5000, 255)]).kind).toBe("no_difference"); });
  it("p-value and interval are sane", () => { expect(pValue(V("A", 1000, 50), V("B", 1000, 50))).toBeCloseTo(1, 1); const [lo, hi] = wilson(50, 1000); expect(lo).toBeLessThan(0.05); expect(hi).toBeGreaterThan(0.05); });
});
describe("local research search", () => {
  const notes = [{ id: 1, title: "Sleep study", data: { text: "Adults who sleep seven hours focus better on creative tasks.", source: "my reading" } }, { id: 2, title: "Camera gear", data: { text: "The mirrorless camera has great autofocus for video." } }];
  it("ranks relevant notes first and hides unrelated ones", () => { const r = search(notes, "better focus after sleep"); expect(r.map((n) => n.id)).toEqual([1]); expect(r[0].snippet).toContain("focus"); });
  it("labels the brief as user-provided", () => { const b = researchBrief(notes, ""); expect(b).toContain("USER-PROVIDED RESEARCH"); expect(b).toContain("my reading"); });
  it("keeps the brief inside the budget", () => { expect(researchBrief([{ id: 3, title: "Big", data: { text: "x ".repeat(20000) } }], "", 1000).length).toBeLessThanOrEqual(1100); });
});
