import { describe, expect, it } from "vitest";

import en from "./locales/en.json";
import ru from "./locales/ru.json";
import uz from "./locales/uz.json";

type Tree = { [key: string]: string | Tree };

/** Keys without plural suffixes, so ru's _few/_many don't count as extra keys. */
function flatten(tree: Tree, prefix = ""): Map<string, string> {
  const out = new Map<string, string>();
  for (const [key, value] of Object.entries(tree)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") out.set(path.replace(/_(one|few|many|other)$/, ""), value);
    else for (const [k, v] of flatten(value, path)) out.set(k, v);
  }
  return out;
}

const placeholders = (s: string) => [...s.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]).sort();

describe("locales", () => {
  const base = flatten(uz);
  for (const [name, locale] of Object.entries({ ru, en })) {
    it(`${name} has exactly the uz keys and placeholders`, () => {
      const other = flatten(locale);
      expect([...other.keys()].sort()).toEqual([...base.keys()].sort());
      for (const [key, value] of base)
        expect(placeholders(other.get(key) ?? ""), key).toEqual(placeholders(value));
    });
  }
});
