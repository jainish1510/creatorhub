import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, assetUrl } from "@/lib/api";
import { bytes, cn, dur, mb, timecode } from "@/lib/format";
import { useApp } from "@/stores/app";

describe("format", () => {
  it("formats sizes", () => { expect(bytes(512)).toBe("512 B"); expect(bytes(2 ** 20 * 1.5)).toBe("1.5 MB"); expect(bytes(2 ** 30 * 4)).toBe("4.0 GB"); expect(mb(1024)).toBe("1.0 GB"); });
  it("formats durations", () => { expect(dur(65)).toBe("1:05"); expect(dur(null)).toBe("–"); expect(timecode(61.5)).toBe("01:01.5"); });
  it("joins class names", () => { expect(cn("a", false, null, "b")).toBe("a b"); });
});

describe("api client", () => {
  afterEach(() => { vi.restoreAllMocks(); document.head.innerHTML = ""; });
  it("sends the per-launch token from the page", async () => {
    document.head.innerHTML = '<meta name="ch-token" content="abc123">';
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    expect(await api.get("/health")).toEqual({ ok: true });
    expect((f.mock.calls[0][1]!.headers as any)["X-CH-Token"]).toBe("abc123");
    expect(assetUrl(5)).toContain("token=abc123");
  });
  it("turns error responses into ApiError with code and details", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ error: { message: "No model", code: "model_missing", details: { task: "instruction" } } }), { status: 409 }));
    await expect(api.post("/x", {})).rejects.toMatchObject({ message: "No model", code: "model_missing", status: 409, details: { task: "instruction" } });
    expect(new ApiError("m")).toBeInstanceOf(Error);
  });
  it("formats FastAPI validation errors readably", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: [{ loc: ["body", "topic"], msg: "too short" }] }), { status: 422 }));
    await expect(api.post("/x", {})).rejects.toThrow("topic: too short");
  });
});

describe("store", () => {
  it("queues and dismisses toasts", () => { useApp.getState().toast("hello", "good"); const t = useApp.getState().toasts; expect(t[t.length - 1]?.text).toBe("hello"); useApp.getState().dismiss(t[t.length - 1]!.id); expect(useApp.getState().toasts.find((x) => x.text === "hello")).toBeUndefined(); });
  it("toggles the command palette", () => { useApp.getState().setPalette(true); expect(useApp.getState().paletteOpen).toBe(true); useApp.getState().setPalette(false); });
});
