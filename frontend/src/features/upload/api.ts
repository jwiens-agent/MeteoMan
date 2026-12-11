import { readResponse } from "../../api/client";
import type { components } from "../../api/types";

/** The answer of POST /api/uploads, from the generated types. */
export type UploadOut = components["schemas"]["UploadOut"];

/** Upload one EPW file. Throws `ApiError` with the server's message (413 too large, 422 not an EPW). */
export async function uploadEpw(file: File): Promise<UploadOut> {
  const body = new FormData();
  body.append("file", file);
  return readResponse<UploadOut>(await fetch("/api/uploads", { method: "POST", body }));
}
