import { describe, it, expect } from "vitest";
import { toggle, active, flags } from "./types";
describe("workspace state", () => {
  it("keeps multiple ligand selections distinct", () => {
    expect(toggle(toggle(["a"], "b"), "a")).toEqual(["b"]);
  });
  it("ends polling after cancellation and partial completion", () => {
    expect(["running", "queued", "partial", "cancelled"].map(active)).toEqual([
      true,
      true,
      false,
      false,
    ]);
  });
  it("separates unavailable checks from failed checks", () => {
    expect(
      flags({
        clashes: 1,
        bonds: 0,
        overlaps: 0,
        validation: { a: false, b: null, c: true },
      }),
    ).toBe(2);
  });
});
