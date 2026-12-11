export class ApiError extends Error {
  code: string; details: Record<string, any>; status: number;
  constructor(message: string, code = "error", status = 500, details: Record<string, any> = {}) { super(message); this.code = code; this.status = status; this.details = details; }
}

export function token(): string {
  const meta = document.querySelector('meta[name="ch-token"]')?.getAttribute("content");
  return meta || (import.meta as any).env?.VITE_DEV_TOKEN || "dev-token";
}

async function req<T>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  const res = await fetch("/api" + path, {
    method,
    headers: { "X-CH-Token": token(), ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
    body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
  });
  const text = await res.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { /* non-JSON */ }
  if (!res.ok) {
    const e = data?.error;
    const msg = e?.message ?? (Array.isArray(data?.detail) ? data.detail.map((d: any) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ") : res.statusText);
    throw new ApiError(msg, e?.code, res.status, e?.details);
  }
  return data as T;
}

export const api = {
  get: <T = any>(p: string) => req<T>("GET", p),
  post: <T = any>(p: string, b: unknown = {}) => req<T>("POST", p, b),
  put: <T = any>(p: string, b: unknown = {}) => req<T>("PUT", p, b),
  patch: <T = any>(p: string, b: unknown = {}) => req<T>("PATCH", p, b),
  del: <T = any>(p: string) => req<T>("DELETE", p),
  upload: <T = any>(file: File | Blob, name: string, projectId?: number | null, tags = "") => {
    const f = new FormData();
    f.append("file", file, name);
    if (projectId) f.append("project_id", String(projectId));
    if (tags) f.append("tags", tags);
    return req<T>("POST", "/assets/upload", undefined, f);
  },
};

/** URL usable in <img>/<video>/<audio>: the token goes in the query because media elements cannot set headers. */
export const assetUrl = (id: number, what: "file" | "thumb" = "file") => `/api/assets/${id}/${what}?token=${encodeURIComponent(token())}`;
export const proxyUrl = (id: number) => `/api/assets/${id}/proxy?token=${encodeURIComponent(token())}`;
export const downloadUrl = (id: number) => `/api/assets/${id}/file?download=true&token=${encodeURIComponent(token())}`;

export function wsUrl() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/ws?token=${encodeURIComponent(token())}`;
}
