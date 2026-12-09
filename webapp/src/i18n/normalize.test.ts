import { describe, expect, it } from "vitest";

import { normalizeLanguage } from "./index";

describe("normalizeLanguage", () => {
  it("falls back to uz", () => {
    expect(normalizeLanguage("ru-RU")).toBe("ru");
    expect(normalizeLanguage("en")).toBe("en");
    expect(normalizeLanguage("de")).toBe("uz");
    expect(normalizeLanguage(undefined)).toBe("uz");
  });
});
