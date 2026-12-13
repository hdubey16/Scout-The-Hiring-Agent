/** Typed REST client. The frontend only ever talks to our backend (no keys here). */
import type { GraphJson, Health, RunCreateBody, SearchPlan, Snapshot } from "./types";

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

function describe(status: number, detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail) {
    const d = detail as { message: string; problems?: string[] };
    return [d.message, ...(d.problems ?? [])].join(" ");
  }
  if (Array.isArray(detail)) return "Some fields are invalid. Please check your input.";
  if (status === 0) return "Can't reach the Scout server. Is the backend running?";
  return `Request failed (HTTP ${status}).`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, describe(0, null));
  }
  if (!res.ok) {
    let detail: unknown = null;
    try {
      detail = (await res.json()).detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, describe(res.status, detail), detail);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<Health>("/api/health"),
  graph: () => request<GraphJson>("/api/graph"),
  createRun: (body: RunCreateBody) =>
    request<{ thread_id: string }>("/api/runs", { method: "POST", body: JSON.stringify(body) }),
  snapshot: (id: string) => request<Snapshot>(`/api/runs/${encodeURIComponent(id)}`),
  answer: (id: string, answers: string[]) =>
    request<{ ok: true }>(`/api/runs/${encodeURIComponent(id)}/resume`, {
      method: "POST",
      body: JSON.stringify({ answers }),
    }),
  approvePlan: (id: string, plan?: Partial<SearchPlan>) =>
    request<{ ok: true }>(`/api/runs/${encodeURIComponent(id)}/resume`, {
      method: "POST",
      body: JSON.stringify(plan ? { plan } : { approve: true }),
    }),
  retry: (id: string) =>
    request<{ ok: true }>(`/api/runs/${encodeURIComponent(id)}/retry`, { method: "POST" }),
  cancel: (id: string) =>
    request<{ ok: true }>(`/api/runs/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
  downloadUrl: (id: string, ext: "json" | "md" | "csv") =>
    `/api/runs/${encodeURIComponent(id)}/brief.${ext}`,
  eventsUrl: (id: string, after: number) =>
    `/api/runs/${encodeURIComponent(id)}/events?after=${after}`,
};
