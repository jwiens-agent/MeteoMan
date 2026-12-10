export type Parsed = { ok: true; lat: number; lon: number } | { ok: false; error: string };

function num(text: string): number {
  const t = text.trim();
  // Plain decimals only: Number() would also take "0x1A" and "1e1".
  return /^[+-]?(\d+\.?\d*|\.\d+)$/.test(t) ? Number(t) : NaN;
}

/** Parse the lat/lon entry fields. Latitude −90..90, longitude −180..180. */
export function parseLatLon(latText: string, lonText: string): Parsed {
  const lat = num(latText);
  const lon = num(lonText);
  if (!Number.isFinite(lat)) return { ok: false, error: "Latitude must be a number." };
  if (!Number.isFinite(lon)) return { ok: false, error: "Longitude must be a number." };
  if (lat < -90 || lat > 90) return { ok: false, error: "Latitude must be between -90 and 90." };
  if (lon < -180 || lon > 180)
    return { ok: false, error: "Longitude must be between -180 and 180." };
  return { ok: true, lat, lon };
}

/** SPEC F3: shown whenever reanalysis mode is chosen. */
export const REANALYSIS_WARNING =
  "Reanalysis (ERA5) smooths local extremes, which matters for design days.";
