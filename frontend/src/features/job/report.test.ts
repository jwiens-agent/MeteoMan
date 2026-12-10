import { describe, expect, it } from "vitest";
import { parseReport } from "./report";

describe("parseReport licensing (T32)", () => {
  it("reads the licensing section", () => {
    const r = parseReport({
      licensing: {
        non_us_rule: true,
        switched_to_reanalysis: true,
        restricted: [{ variable: "dry_bulb_c", hours: 12 }, 5],
        excluded_357: [{ variable: "wind_speed_ms", hours: 3 }],
        cc_by_providers: [{ code: 158, name: "Met Éireann" }, "junk"],
      },
    });
    expect(r?.licensing).toEqual({
      nonUsRule: true,
      switchedToReanalysis: true,
      restricted: [{ variable: "dry_bulb_c", hours: 12 }],
      excluded357: [{ variable: "wind_speed_ms", hours: 3 }],
      ccByProviders: [{ code: 158, name: "Met Éireann" }],
    });
  });

  it("is null when the report has none", () => {
    expect(parseReport({})?.licensing).toBeNull();
  });
});
