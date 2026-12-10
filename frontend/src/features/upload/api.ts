import { ApiError } from "../../api/client";
import type { components } from "../../api/types";

/** The answer of POST /api/uploads, from the generated types. */
export type UploadOut = components["schemas"]["UploadOut"];

/** Upload one EPW file. Throws `ApiError` with the server's message (413 too large, 422 not an EPW). */
export async function uploadEpw(file: File): Promise<UploadOut> {
  const body = new FormData();
  body.append("file", file);
  const res = await fetch("/api/uploads", { method: "POST", body });
  const text = await res.text();
  let parsed: unknown = undefined;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }
  if (!res.ok) {
    const detail =
      typeof parsed === "object" && parsed !== null && "detail" in parsed
        ? (parsed as { detail: unknown }).detail
        : parsed;
    throw new ApiError(res.status, detail);
  }
  return parsed as UploadOut;
}
