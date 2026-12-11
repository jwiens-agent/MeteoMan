import { api, ApiError, type JobCreated, type JobRequest, type JobStatus } from "../../api/client";

/** The job calls the job feature needs. Tests pass a mock of this. */
export interface JobApi {
  createJob: (req: JobRequest) => Promise<JobCreated>;
  job: (id: string) => Promise<JobStatus>;
  /** The parsed `report.json` of a finished job. */
  report: (id: string) => Promise<unknown>;
}

export const fileUrl = (id: string, name: string): string =>
  `/api/jobs/${encodeURIComponent(id)}/files/${encodeURIComponent(name)}`;
export const bundleUrl = (id: string): string => `/api/jobs/${encodeURIComponent(id)}/bundle.zip`;

export const jobApi: JobApi = {
  createJob: api.createJob,
  job: api.job,
  report: async (id) => {
    const res = await fetch(fileUrl(id, "report.json"));
    if (!res.ok) throw new ApiError(res.status, `report.json is not available (${res.status})`);
    return (await res.json()) as unknown;
  },
};

/** Turn an `ApiError` (or anything thrown) into text for the user, verbatim where the server sent text. */
export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    const d = e.detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) {
      const msgs = d
        .map((x: unknown) =>
          typeof x === "object" && x !== null && "msg" in x
            ? String((x as { msg: unknown }).msg)
            : typeof x === "string"
              ? x
              : "",
        )
        .filter(Boolean);
      if (msgs.length > 0) return msgs.join("; ");
    }
    return e.message;
  }
  return e instanceof Error ? e.message : String(e);
}
