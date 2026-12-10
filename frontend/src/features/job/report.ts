/** The parts of `report.json` (PLAN T19 contract) that the summary shows. Read defensively. */
export interface ReportSummary {
  siteName: string | null;
  mode: string | null;
  sources: { name: string; licence: string; attribution: string }[];
  warnings: { code: string; message: string }[];
  tmyMonths: { month: number; sourceYear: number }[];
  excludedMonths: { year: number; month: number; filledShare: number }[];
}

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const str = (v: unknown): string => (typeof v === "string" ? v : "");
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

export function parseReport(raw: unknown): ReportSummary | null {
  if (!isObj(raw)) return null;
  const site = isObj(raw.site) ? raw.site : {};
  const tmy = isObj(raw.tmy) ? raw.tmy : {};
  const out: ReportSummary = {
    siteName: str(site.name) || null,
    mode: str(raw.mode) || null,
    sources: [],
    warnings: [],
    tmyMonths: [],
    excludedMonths: [],
  };
  for (const s of arr(raw.sources)) {
    if (isObj(s)) out.sources.push({ name: str(s.name), licence: str(s.licence), attribution: str(s.attribution) });
  }
  for (const w of arr(raw.warnings)) {
    if (isObj(w)) out.warnings.push({ code: str(w.code), message: str(w.message) });
  }
  for (const m of arr(tmy.months)) {
    if (!isObj(m)) continue;
    const month = num(m.month);
    const sourceYear = num(m.source_year);
    if (month !== null && sourceYear !== null) out.tmyMonths.push({ month, sourceYear });
  }
  for (const m of arr(raw.excluded_months)) {
    if (!isObj(m)) continue;
    const year = num(m.year);
    const month = num(m.month);
    const filledShare = num(m.filled_share);
    if (year !== null && month !== null && filledShare !== null) {
      out.excludedMonths.push({ year, month, filledShare });
    }
  }
  return out;
}
