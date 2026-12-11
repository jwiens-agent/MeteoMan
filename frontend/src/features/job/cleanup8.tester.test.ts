import { describe, expect, it } from "vitest";
import { config, stationSel } from "./fixtures";
import { defaultForm, validate } from "./request";

const NOW = new Date("2026-12-10T12:00:00");

function ddy(first: string, last: string) {
  const f = defaultForm(config.defaults, NOW);
  f.product = "ddy";
  f.startYear = first;
  f.endYear = last;
  return validate(f, stationSel, null, config);
}

describe("tester cleanup 8: UI DDY minimum agrees with the server", () => {
  it("blocks a 2-year DDY with the same wording as the server", () => {
    const v = ddy("2022", "2023");
    expect(v.request).toBeNull();
    expect(v.errors.join(" ")).toContain("A DDY needs at least 3 years of data");
  });
  it("allows 3 years and warns below 10", () => {
    const v = ddy("2021", "2023");
    expect(v.errors).toEqual([]);
    expect(v.request).not.toBeNull();
    expect(v.warnings.length).toBeGreaterThan(0);
  });
  it("5 years warns, 10 years does not", () => {
    expect(ddy("2019", "2023").warnings.length).toBeGreaterThan(0);
    expect(ddy("2014", "2023").warnings).toEqual([]);
  });
});
