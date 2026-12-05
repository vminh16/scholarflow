import assert from "node:assert/strict";
import { test } from "node:test";
import { visibleReaderRange } from "./readingRange.ts";

test("reader range includes blocks clipped at both edges and updates when only the bottom changes", () => {
  const blocks = [
    { top: 0, bottom: 20 },
    { top: 30, bottom: 80 },
    { top: 90, bottom: 120 },
    { top: 130, bottom: 200 },
  ];
  const rect = (i: number) => blocks[i];
  assert.deepEqual(visibleReaderRange(blocks.length, rect, 40, 100), { first: 1, last: 2 });
  assert.deepEqual(visibleReaderRange(blocks.length, rect, 40, 150), { first: 1, last: 3 });
  assert.equal(visibleReaderRange(blocks.length, rect, 80, 90), null);
  assert.equal(visibleReaderRange(blocks.length, rect, 200, 230), null);
});
