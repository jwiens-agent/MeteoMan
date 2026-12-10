import { describe, expect, it } from "vitest";
import { config, pointSel, stationSel } from "./fixtures";
import { defaultForm, optionsFromDefaults, validate, weightsSum, type Form } from "./request";

const NOW = new Date("2026-12-10T12:00:00");
const base = (over: Partial<Form> = {}): Form => ({ ...defaultForm(config.defaults, NOW), ...over });

describe("defaultForm", () => {
  it("uses the last complete year for AMY and the last 15 complete years for TMY/DDY", () => {
    const f = defaultForm(config.defaults, NOW);
    expect(f.amyStart).toBe("2025-01-01");
    expect(f.amyEnd).toBe("2025-12-31");
    expect(f.startYear).toBe("2011");
    expect(f.endYear).toBe("2025");
  });
});

describe("validate builds the JobRequest", () => {
  it("AMY at a station", () => {
    const v = validate(base({ product: "amy" }), stationSel, null, config);
    expect(v.errors).toEqual([]);
    expect(v.request).toEqual({
      product: "amy",
      mode: "station",
      location: { station_id: "USW00094846" },
      period: { start: "2025-01-01", end: "2025-12-31" },
    });
  });

  it("TMY at a point uses reanalysis mode and year period", () => {
    const v = validate(base({ product: "tmy" }), pointSel, null, config);
    expect(v.request).toEqual({
      product: "tmy",
      mode: "reanalysis",
      location: { lat: 48.1, lon: 11.6 },
      period: { start_year: 2011, end_year: 2025 },
    });
  });

  it("DDY with changed percentiles and clearness sends only what changed", () => {
    const f = base({ product: "ddy" });
    f.options = { ...f.options, cooling: "0.4, 1", clearness: "0.9" };
    const v = validate(f, stationSel, null, config);
    expect(v.request).toEqual({
      product: "ddy",
      mode: "station",
      location: { station_id: "USW00094846" },
      period: { start_year: 2011, end_year: 2025 },
      options: { cooling_percentiles: [0.4, 1], clearness: 0.9 },
    });
  });

  it("TMY weights and gap settings are sent when changed", () => {
    const f = base({ product: "tmy" });
    f.options = {
      ...f.options,
      shortGapHours: "12",
      maxFillShare: "0.2",
      weights: { ...base().options.weights, ghi: "0.3", dni: "0.2" },
    };
    const v = validate(f, stationSel, null, config);
    expect(v.request?.options).toEqual({
      short_gap_hours: 12,
      max_fill_share: 0.2,
      tmy_weights: { ...config.defaults.tmy_weights, ghi: 0.3, dni: 0.2 },
    });
  });

  it("DDY from upload sends only upload_id (no location or period)", () => {
    const id = "a".repeat(32);
    const v = validate(base({ product: "ddy_upload" }), null, id, config);
    expect(v.errors).toEqual([]);
    expect(v.request).toEqual({ product: "ddy_upload", upload_id: id });
  });

  it("DDY from upload needs an upload", () => {
    const v = validate(base({ product: "ddy_upload" }), null, null, config);
    expect(v.request).toBeNull();
    expect(v.errors.join(" ")).toMatch(/Upload an EPW/);
  });

  it("needs a location for AMY/TMY/DDY", () => {
    const v = validate(base({ product: "amy" }), null, null, config);
    expect(v.request).toBeNull();
    expect(v.errors.join(" ")).toMatch(/Choose a location/);
  });
});

describe("year limits", () => {
  const tmy = (s: string, e: string) => validate(base({ product: "tmy", startYear: s, endYear: e }), stationSel, null, config);

  it("fewer than 3 years blocks submit", () => {
    const v = tmy("2024", "2025");
    expect(v.request).toBeNull();
    expect(v.errors[0]).toMatch(/at least 3 years/);
  });

  it("3 to 9 years warns but still builds the request", () => {
    const v = tmy("2021", "2025");
    expect(v.errors).toEqual([]);
    expect(v.request).not.toBeNull();
    expect(v.warnings[0]).toMatch(/Only 5 years/);
  });

  it("10 years has no warning", () => {
    expect(tmy("2016", "2025").warnings).toEqual([]);
  });

  it("DDY follows the same rules", () => {
    const f = (s: string, e: string) => validate(base({ product: "ddy", startYear: s, endYear: e }), stationSel, null, config);
    expect(f("2025", "2025").request).toBeNull();
    expect(f("2020", "2025").warnings).toHaveLength(1);
  });

  it("reversed, too long and non-numeric ranges are errors", () => {
    expect(tmy("2025", "2020").errors[0]).toMatch(/before the first/);
    expect(tmy("1970", "2025").errors[0]).toMatch(/at most 40/);
    expect(tmy("", "2025").errors[0]).toMatch(/Enter a first/);
  });

  it("AMY end before start and over the limit are errors", () => {
    expect(validate(base({ amyStart: "2025-05-01", amyEnd: "2025-04-01" }), stationSel, null, config).errors[0]).toMatch(/before the first day/);
    expect(validate(base({ amyStart: "1990-01-01", amyEnd: "2025-12-31" }), stationSel, null, config).errors[0]).toMatch(/at most 30/);
  });
});

describe("option checks", () => {
  it("rejects bad percentiles and clearness", () => {
    const f = base({ product: "ddy" });
    f.options = { ...optionsFromDefaults(config.defaults), cooling: "0, 101", heating: "a", clearness: "5" };
    const v = validate(f, stationSel, null, config);
    expect(v.request).toBeNull();
    expect(v.errors).toHaveLength(3);
  });
});

describe("weights must sum to 1 (follow-up T29-3)", () => {
  const tmy = (weights: Record<string, string>) => {
    const f = base({ product: "tmy" });
    f.options = { ...f.options, weights: { ...f.options.weights, ...weights } };
    return validate(f, stationSel, null, config);
  };

  it("blocks a single changed weight and names the running sum", () => {
    const v = tmy({ ghi: "0.5" });
    expect(v.request).toBeNull();
    expect(v.errors).toContain("TMY weights must sum to 1; they sum to 1.25.");
  });

  it("accepts a changed set that still sums to 1 within the server tolerance", () => {
    expect(tmy({ ghi: "0.3", dni: "0.2" }).errors).toEqual([]);
    expect(tmy({ ghi: "0.25000000001" }).errors).toEqual([]);
    expect(tmy({ ghi: "0.2500001" }).request).toBeNull();
  });

  it("reports a missing number instead of a sum", () => {
    expect(tmy({ ghi: "" }).errors.join(" ")).toMatch(/must be a number/);
  });

  it("weightsSum counts only the configured index names", () => {
    const names = Object.keys(config.defaults.tmy_weights);
    const w = optionsFromDefaults(config.defaults).weights;
    expect(weightsSum(w, names)).toBeCloseTo(1, 12);
    expect(weightsSum({ ...w, extra: "5" }, names)).toBeCloseTo(1, 12);
    expect(weightsSum({ ...w, ghi: "x" }, names)).toBeNull();
  });
});

describe("year bounds 1900–2100 (follow-up T29-7)", () => {
  const years = (startYear: string, endYear: string, product: "tmy" | "ddy" = "tmy") =>
    validate(base({ product, startYear, endYear }), stationSel, null, config);

  it("rejects 1800 and 2200 with a client-side message", () => {
    for (const [a, b] of [["1800", "1820"], ["2090", "2200"], ["1899", "1910"]] as const) {
      const v = years(a, b);
      expect(v.request).toBeNull();
      expect(v.errors).toEqual(["Years must be between 1900 and 2100."]);
    }
    expect(years("1800", "1820", "ddy").request).toBeNull();
  });

  it("accepts the bounds themselves", () => {
    expect(years("1900", "1920").errors).toEqual([]);
    expect(years("2081", "2100").errors).toEqual([]);
  });

  it("does not take exponent or hex forms as years", () => {
    expect(years("2e3", "2020").errors).toEqual(["Enter a first and a last year."]);
    expect(years("0x7E0", "2020").errors).toEqual(["Enter a first and a last year."]);
  });
});
