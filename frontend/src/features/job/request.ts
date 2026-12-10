import type { ConfigOut, JobRequest } from "../../api/client";
import type { LocationSelection } from "../location/LocationStep";

export type Product = JobRequest["product"];
type Defaults = ConfigOut["defaults"];
type Limits = ConfigOut["limits"];
type Options = NonNullable<JobRequest["options"]>;

/** Fewer years than this blocks a TMY/DDY run; fewer than WARN_YEARS shows a warning. */
export const WARN_YEARS = 10;
/** How many complete years TMY and DDY use by default (SPEC). */
export const DEFAULT_YEARS = 15;

export const PRODUCTS: { id: Product; label: string; help: string }[] = [
  { id: "amy", label: "AMY – actual meteorological year", help: "Real weather for the dates you choose." },
  { id: "tmy", label: "TMY – typical meteorological year", help: "One typical year built from several years of history." },
  { id: "ddy", label: "DDY – design days", help: "Design days from several years of history." },
  { id: "ddy_upload", label: "DDY from an uploaded EPW", help: "Design days from an EPW file you upload." },
];

/** Everything the user can type in the options panel, as text. */
export interface OptionsForm {
  shortGapHours: string;
  maxFillShare: string;
  clearness: string;
  cooling: string;
  heating: string;
  weights: Record<string, string>;
}

export interface Form {
  product: Product;
  amyStart: string;
  amyEnd: string;
  startYear: string;
  endYear: string;
  options: OptionsForm;
}

export function optionsFromDefaults(d: Defaults): OptionsForm {
  return {
    shortGapHours: String(d.short_gap_hours),
    maxFillShare: String(d.max_fill_share),
    clearness: String(d.clearness),
    cooling: d.cooling_percentiles.join(", "),
    heating: d.heating_percentiles.join(", "),
    weights: Object.fromEntries(Object.entries(d.tmy_weights).map(([k, v]) => [k, String(v)])),
  };
}

/** The form's starting values: the last complete calendar year (AMY) or last 15 (TMY/DDY). */
export function defaultForm(d: Defaults, now: Date): Form {
  const last = now.getFullYear() - 1;
  return {
    product: "amy",
    amyStart: `${last}-01-01`,
    amyEnd: `${last}-12-31`,
    startYear: String(last - DEFAULT_YEARS + 1),
    endYear: String(last),
    options: optionsFromDefaults(d),
  };
}

/** Which options each product reads. */
export function relevantOptions(product: Product): {
  gaps: boolean;
  weights: boolean;
  percentiles: boolean;
} {
  return {
    gaps: product !== "ddy_upload",
    weights: product === "tmy",
    percentiles: product === "ddy" || product === "ddy_upload",
  };
}

function parseList(text: string): number[] | null {
  const parts = text
    .split(/[,\s]+/)
    .map((p) => p.trim())
    .filter(Boolean);
  if (parts.length === 0) return null;
  const nums = parts.map(Number);
  return nums.every((n) => Number.isFinite(n)) ? nums : null;
}

function sameList(a: number[], b: number[]): boolean {
  return a.length === b.length && a.every((v, i) => v === b[i]);
}

function parseNumber(text: string): number | null {
  if (text.trim() === "") return null;
  const n = Number(text);
  return Number.isFinite(n) ? n : null;
}

/** Percentile list problems, or null when fine. */
function percentileError(label: string, text: string): string | null {
  const list = parseList(text);
  if (!list) return `${label} percentiles must be numbers separated by commas.`;
  if (list.length > 12) return `${label} percentiles: at most 12 values.`;
  if (!list.every((p) => p > 0 && p < 100)) return `${label} percentiles must be between 0 and 100 (exclusive).`;
  if (new Set(list).size !== list.length) return `${label} percentiles must not repeat.`;
  return null;
}

/**
 * The options that differ from the server defaults, for the given product.
 * Unchanged values are left out so the server's documented defaults apply.
 */
function buildOptions(
  product: Product,
  o: OptionsForm,
  d: Defaults,
  errors: string[],
): Options | null {
  const rel = relevantOptions(product);
  const out: Options = {};
  if (rel.gaps) {
    const gap = parseNumber(o.shortGapHours);
    if (gap === null || !Number.isInteger(gap) || gap < 0 || gap > 168) {
      errors.push("Short-gap hours must be a whole number from 0 to 168.");
    } else if (gap !== d.short_gap_hours) out.short_gap_hours = gap;
    const share = parseNumber(o.maxFillShare);
    if (share === null || share < 0 || share > 1) {
      errors.push("Maximum fill share must be a number from 0 to 1.");
    } else if (share !== d.max_fill_share) out.max_fill_share = share;
  }
  if (rel.weights) {
    const weights: Record<string, number> = {};
    let ok = true;
    for (const [k, text] of Object.entries(o.weights)) {
      const n = parseNumber(text);
      if (n === null || n < 0) {
        errors.push(`TMY weight "${k}" must be a number, zero or more.`);
        ok = false;
      } else weights[k] = n;
    }
    if (ok && Object.entries(d.tmy_weights).some(([k, v]) => weights[k] !== v)) {
      out.tmy_weights = weights;
    }
  }
  if (rel.percentiles) {
    const cErr = percentileError("Cooling", o.cooling);
    if (cErr) errors.push(cErr);
    else {
      const l = parseList(o.cooling)!;
      if (!sameList(l, d.cooling_percentiles)) out.cooling_percentiles = l;
    }
    const hErr = percentileError("Heating", o.heating);
    if (hErr) errors.push(hErr);
    else {
      const l = parseList(o.heating)!;
      if (!sameList(l, d.heating_percentiles)) out.heating_percentiles = l;
    }
    const clear = parseNumber(o.clearness);
    if (clear === null || clear < 0 || clear > 1.2) {
      errors.push("Clearness must be a number from 0 to 1.2.");
    } else if (clear !== d.clearness) out.clearness = clear;
  }
  return Object.keys(out).length > 0 ? out : null;
}

export interface Validation {
  /** Problems that block the run. */
  errors: string[];
  /** Notes that do not block the run. */
  warnings: string[];
  /** The request to send, or null when `errors` is not empty. */
  request: JobRequest | null;
}

function dateYear(text: string): number | null {
  return /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(Date.parse(text))
    ? Number(text.slice(0, 4))
    : null;
}

/** Number of years in a TMY/DDY range as the form holds it, or null when it is not a range. */
export function yearCount(form: Pick<Form, "startYear" | "endYear">): number | null {
  const a = parseNumber(form.startYear);
  const b = parseNumber(form.endYear);
  if (a === null || b === null || !Number.isInteger(a) || !Number.isInteger(b)) return null;
  return b - a + 1;
}

/** Check the form and build the `JobRequest` (PLAN §4). */
export function validate(
  form: Form,
  selection: LocationSelection,
  uploadId: string | null,
  config: Pick<ConfigOut, "defaults" | "limits">,
): Validation {
  const errors: string[] = [];
  const warnings: string[] = [];
  const limits: Limits = config.limits;
  const { product } = form;
  const options = buildOptions(product, form.options, config.defaults, errors);

  if (product === "ddy_upload") {
    if (!uploadId) errors.push("Upload an EPW file first.");
    if (errors.length > 0) return { errors, warnings, request: null };
    const request: JobRequest = { product, upload_id: uploadId! };
    if (options) request.options = options;
    return { errors, warnings, request };
  }

  if (!selection) errors.push("Choose a location first (steps 1 and 2).");

  let period: JobRequest["period"] = null;
  if (product === "amy") {
    const sy = dateYear(form.amyStart);
    const ey = dateYear(form.amyEnd);
    if (sy === null || ey === null) errors.push("Enter a first and a last day.");
    else if (form.amyEnd < form.amyStart) errors.push("The last day is before the first day.");
    else if (ey - sy + 1 > limits.amy_max_years) {
      errors.push(`An AMY request covers at most ${limits.amy_max_years} calendar years.`);
    } else period = { start: form.amyStart, end: form.amyEnd };
  } else {
    const n = yearCount(form);
    const first = parseNumber(form.startYear);
    const last = parseNumber(form.endYear);
    const max = product === "tmy" ? limits.tmy_max_years : limits.ddy_max_years;
    const name = product.toUpperCase();
    if (n === null || first === null || last === null) {
      errors.push("Enter a first and a last year.");
    } else if (n < 1) {
      errors.push("The last year is before the first year.");
    } else if (n < limits.tmy_min_years) {
      errors.push(
        `A ${name} needs at least ${limits.tmy_min_years} years of data; this range has ${n}. Choose a longer range.`,
      );
    } else if (n > max) {
      errors.push(`A ${name} request covers at most ${max} years.`);
    } else {
      period = { start_year: first, end_year: last };
      if (n < WARN_YEARS) {
        warnings.push(
          `Only ${n} years selected. Fewer than ${WARN_YEARS} years can give a ${name} that is not representative.`,
        );
      }
    }
  }

  if (errors.length > 0 || !selection || !period) return { errors, warnings, request: null };
  const request: JobRequest =
    selection.mode === "station"
      ? { product, mode: "station", location: { station_id: selection.station.id }, period }
      : {
          product,
          mode: "reanalysis",
          location: { lat: selection.lat, lon: selection.lon },
          period,
        };
  if (options) request.options = options;
  return { errors, warnings, request };
}
