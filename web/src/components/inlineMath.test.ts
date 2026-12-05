import assert from "node:assert/strict";
import { test } from "node:test";
import { inlineMathHtml, needsSourceForMath } from "./inlineMath.ts";
import type { Span } from "../api/types.ts";

const math: Span = {
  kind: "m",
  value: "x^2",
  source: { page: 0, bbox: [0.1, 0.1, 0.2, 0.2], uncertain: false },
};

test("inline math uses KaTeX only for a confident, renderable span", () => {
  assert.match(inlineMathHtml(math)!, /class="katex"/);
  assert.equal(inlineMathHtml({ ...math, value: "\\notACommand" }), null);
  assert.equal(inlineMathHtml({ ...math, source: { ...math.source!, uncertain: true } }), null);
  assert.equal(inlineMathHtml({ ...math, value: "" }), null);
});

test("only final math tag failures replace a translation with its source", () => {
  const t = { id: "p0b1", text: "translation", status: "flagged" as const };
  for (const issue of ["missing <m1/>", "extra <m1/>", "extra <m2/>"]) {
    assert.ok(needsSourceForMath({ ...t, issues: [issue] }));
  }
  assert.ok(!needsSourceForMath({ ...t, issues: ["missing <c1/>", 'glossary: "word" must be "<m1/>"'] }));
  assert.ok(!needsSourceForMath({ ...t, status: "running", issues: ["missing <m1/>"] }));
  assert.ok(!needsSourceForMath(undefined));
});
