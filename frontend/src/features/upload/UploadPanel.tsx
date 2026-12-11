import { useState } from "react";
import { errorText } from "../job/api";
import { uploadEpw, type UploadOut } from "./api";

export const TYPICAL_YEAR_WARNING =
  "This file looks like a typical year (TMY). Design days taken from a typical year understate extremes. You can still generate them, but do not use them as extreme design conditions.";

interface Props {
  /** The size limit from `/api/config` (`limits.upload_max_bytes`). */
  maxBytes: number;
  /**
   * The current upload, when the parent keeps it (controlled). Leave it out and the panel
   * keeps its own result.
   */
  value?: UploadOut | null;
  /** Called with the validated upload, or null when it is cleared, removed or fails. */
  onChange?: (upload: UploadOut | null) => void;
  /** The upload call; tests pass a mock. */
  upload?: (file: File) => Promise<UploadOut>;
}

/** Upload an EPW (SPEC W3, D1), show the validation result and the typical-year warning. */
export default function UploadPanel({ maxBytes, value, onChange, upload = uploadEpw }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [own, setOwn] = useState<UploadOut | null>(null);
  // Changing the key empties the file input, so the same file can be chosen again.
  const [inputKey, setInputKey] = useState(0);
  const result = value !== undefined ? value : own;

  function set(r: UploadOut | null) {
    setOwn(r);
    onChange?.(r);
  }

  function remove() {
    setError(null);
    setInputKey((k) => k + 1);
    set(null);
  }

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    set(null);
    if (file.size > maxBytes) {
      setError(`The file is larger than the ${Math.floor(maxBytes / 1024 / 1024)} MB limit.`);
      return;
    }
    setBusy(true);
    try {
      set(await upload(file));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Upload an EPW">
      <label>
        EPW file{" "}
        <input
          key={inputKey}
          type="file"
          accept=".epw"
          onChange={(e) => void onFile(e)}
          disabled={busy}
        />
      </label>
      <p>
        <small>
          At most {Math.floor(maxBytes / 1024 / 1024)} MB. An upload that no job uses is deleted
          after 24 hours.
        </small>
      </p>
      {busy && <p role="status">Checking the file…</p>}
      {error && <p role="alert">Upload failed: {error}</p>}
      {result && (
        <div>
          <p role="status">
            File accepted: {result.site.name || "(unnamed)"}, {result.site.country} (lat{" "}
            {result.site.lat}, lon {result.site.lon}, {result.site.elevation_m} m). Years:{" "}
            {result.years.join(", ")}.{" "}
            <button type="button" onClick={remove}>
              Remove file
            </button>
          </p>
          {result.typical.is_typical && (
            <div
              role="alert"
              style={{ border: "3px solid #b45309", background: "#fef3c7", padding: "0.75rem" }}
            >
              <strong>Warning: typical-year file.</strong> {TYPICAL_YEAR_WARNING}
              {result.typical.reasons.length > 0 && (
                <ul>
                  {result.typical.reasons.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
