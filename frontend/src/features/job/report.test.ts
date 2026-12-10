import { describe, expect, it } from "vitest";
import { parseReport } from "./report";

describe("parseReport licensing (T32)", () => {
  it("reads the licensing section", () => {
    const r = parseReport({
      licensing: {
        non_us_rule: true,
        replaced: [{ variable: "dry_bulb_c", restricted: 12, excluded: 3 }],
        cc_by_providers: [{ code: 158, name: "Met Éireann" }, "junk"],
      },
    });
    expect(r?.licensing).toEqual({
      nonUsRule: true,
      replaced: [{ variable: "dry_bulb_c", restricted: 12, excluded: 3 }],
      ccByProviders: [{ code: 158, name: "Met Éireann" }],
    });
  });

  it("is null when the report has none", () => {
    expect(parseReport({})?.licensing).toBeNull();
  });
});
