import type { components, paths } from "./types";

export type ConfigOut = components["schemas"]["ConfigOut"];
export type JobRequest = components["schemas"]["JobRequest"];
export type JobStatus = components["schemas"]["JobStatus"];
/** The 202 answer of POST /api/jobs, derived from the generated `paths`. */
export type JobCreated =
  paths["/api/jobs"]["post"]["responses"]["202"]["content"]["application/json"];

/** A non-2xx answer from the API. `detail` is the server's `detail` field when it sent one. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;
  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : `request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

/** Read a response: parse JSON (or keep text) and throw `ApiError` with the server's `detail` when not ok. */
export async function readResponse<T>(res: Response): Promise<T> {
  const text = await res.text();
  let body: unknown = undefined;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  if (!res.ok) {
    const detail =
      typeof body === "object" && body !== null && "detail" in body
        ? (body as { detail: unknown }).detail
        : body;
    throw new ApiError(res.status, detail);
  }
  return body as T;
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return readResponse<T>(await fetch(path, init));
}

export const api = {
  health: () => request<Record<string, string>>("/api/health"),
  config: () => request<ConfigOut>("/api/config"),
  createJob: (req: JobRequest) =>
    request<JobCreated>("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    }),
  job: (id: string) => request<JobStatus>(`/api/jobs/${encodeURIComponent(id)}`),
};
