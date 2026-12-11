import { describe, expect, it } from "vitest";
import { nearestWorldLon } from "../../components/worldLon";
import { parseLatLon } from "../location/validate";
import { config, stationSel } from "./fixtures";
import { parseReport } from "./report";
import { defaultForm, roundSum, validate, weightsSum, yearCount } from "./request";

const NOW = new Date("2026-12-10T12:00:00");
const names = Object.keys(config.defaults.tmy_weights);

function tmy(over: Record<string, string>) {
  const f = defaultForm(config.defaults, NOW);
  f.product = "tmy";
  f.options = { ...f.options, weights: { ...f.options.weights, ...over } };
  return f;
}

describe("tester cleanup 6: T28 d1/d2/n2 helpers", () => {
  it("d1: picks the world copy nearest the reference longitude", () => {
    expect(nearestWorldLon(-179.9, 179.9)).toBeCloseTo(180.1, 9);
    expect(nearestWorldLon(179.9, -179.9)).toBeCloseTo(-180.1, 9);
    expect(nearestWorldLon(10, 12)).toBe(10);
    expect(nearestWorldLon(-170, 540)).toBeCloseTo(550, 9);
  });

  it("d2: rejects hex, exponent and empty coordinates, accepts plain decimals", () => {
    expect(parseLatLon("0x1A", "5").ok).toBe(false);
    expect(parseLatLon("5", "1e1").ok).toBe(false);
    expect(parseLatLon("", "5").ok).toBe(false);
    expect(parseLatLon("5", "Infinity").ok).toBe(false);
    expect(parseLatLon("-12.5", ".5")).toEqual({ ok: true, lat: -12.5, lon: 0.5 });
    expect(parseLatLon("90", "-180").ok).toBe(true);
    expect(parseLatLon("90.1", "0").ok).toBe(false);
    expect(parseLatLon("0", "180.1").ok).toBe(false);
  });
});

describe("tester cleanup 6: T29 follow-ups 3, 4, 7, 8, 5", () => {
  it("4: fixture weights are the ten daily indices and sum to 1", () => {
    expect(names).toHaveLength(10);
    const asText = Object.fromEntries(Object.entries(config.defaults.tmy_weights).map(([k, v]) => [k, String(v)]));
    expect(weightsSum(asText, names)).toBeCloseTo(1, 12);
  });

  it("3: running sum and server tolerance", () => {
    expect(weightsSum({ a: "0.5", b: "0.25" }, ["a", "b"])).toBe(0.75);
    expect(weightsSum({ a: "0.5", b: "" }, ["a", "b"])).toBeNull();
    expect(weightsSum({ a: "0.5", b: "x" }, ["a", "b"])).toBeNull();
    // extra keys are ignored: only configured names count
    expect(weightsSum({ a: "1", z: "5" }, ["a"])).toBe(1);
    expect(roundSum(0.1 + 0.2)).toBe(0.3);
  });

  it("3: a bad sum blocks the request and names the sum", () => {
    const v = validate(tmy({ ghi: "0.5" }), stationSel, null, config);
    expect(v.request).toBeNull();
    expect(v.errors.join(" ")).toMatch(/sum to 1.*1\.25/);
  });

  it("3: sum off by 1e-10 passes, off by 1e-6 fails", () => {
    const ok = validate(tmy({ ghi: String(0.25 + 1e-10) }), stationSel, null, config);
    expect(ok.errors).toEqual([]);
    const bad = validate(tmy({ ghi: String(0.25 + 1e-6) }), stationSel, null, config);
    expect(bad.request).toBeNull();
  });

  it("3: an empty weight gives a number error and no request", () => {
    const v = validate(tmy({ ghi: "" }), stationSel, null, config);
    expect(v.request).toBeNull();
    expect(v.errors.join(" ")).toMatch(/must be a number/);
  });

  it("3: weights moved between indices that still sum to 1 are sent", () => {
    const v = validate(tmy({ ghi: "0.3", dni: "0.2" }), stationSel, null, config);
    expect(v.errors).toEqual([]);
    expect(v.request?.options?.tmy_weights?.ghi).toBe(0.3);
  });

  it("7: years outside 1900-2100 and exponent/hex years are rejected", () => {
    const cases: [string, string][] = [["1800", "2020"], ["2000", "2200"], ["1899", "1910"], ["2e3", "2010"], ["0x7E0", "2020"]];
    for (const [s, e] of cases) {
      const f = defaultForm(config.defaults, NOW);
      f.product = "tmy";
      f.startYear = s;
      f.endYear = e;
      const v = validate(f, stationSel, null, config);
      expect(v.request, `${s}-${e}`).toBeNull();
      expect(v.errors.length, `${s}-${e}`).toBeGreaterThan(0);
    }
    expect(yearCount({ startYear: "2e3", endYear: "2010" })).toBeNull();
  });

  it("7: boundary years 1900 and 2100 are not rejected for bounds (DDY too)", () => {
    for (const product of ["tmy", "ddy"] as const) {
      const f = defaultForm(config.defaults, NOW);
      f.product = product;
      f.startYear = "1900";
      f.endYear = "1920";
      const v = validate(f, stationSel, null, config);
      expect(v.errors.join(" "), product).not.toMatch(/between 1900 and 2100/);
    }
    const f = defaultForm(config.defaults, NOW);
    f.product = "tmy";
    f.startYear = "2100";
    f.endYear = "2100";
    expect(validate(f, stationSel, null, config).errors.join(" ")).not.toMatch(/between 1900 and 2100/);
  });

  it("8: report keeps site name and mode; 5: non-objects give null", () => {
    const r = parseReport({ site: { name: "Munich" }, mode: "station" });
    expect(r?.siteName).toBe("Munich");
    expect(r?.mode).toBe("station");
    expect(parseReport(null)).toBeNull();
    expect(parseReport("x")).toBeNull();
    expect(parseReport([1])).toEqual(expect.objectContaining({ siteName: null, mode: null }));
  });
});
