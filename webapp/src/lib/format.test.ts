import { describe, expect, it } from "vitest";

import { amount, clock, durationParts, money } from "./format";

describe("format", () => {
  it("formats tiyin without floats", () => {
    expect(amount(4_900_000)).toBe("49 000");
    expect(amount(123_456_700)).toBe("1 234 567");
    expect(amount(0)).toBe("0");
    expect(money(10_000_000, "so'm")).toBe("100 000 so'm");
  });

  it("maps days to the natural unit", () => {
    expect(durationParts(30)).toEqual({ n: 1, unit: "month" });
    expect(durationParts(180)).toEqual({ n: 6, unit: "month" });
    expect(durationParts(365)).toEqual({ n: 1, unit: "year" });
    expect(durationParts(7)).toEqual({ n: 7, unit: "day" });
  });

  it("renders a countdown", () => {
    expect(clock(905)).toBe("15:05");
    expect(clock(-3)).toBe("00:00");
  });
});
