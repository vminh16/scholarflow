// Run: npm test (node --test, Node >= 22.6 strips the types)
import assert from "node:assert/strict";
import { test } from "node:test";
import { blockAt, contains, mergeLines, normalizeRects, visiblePdfRange, type NRect } from "./coords.ts";

const page = { left: 100, top: 50, width: 200, height: 400 };

test("selection rects are normalized and merged per line", () => {
  const rects = [
    { left: 120, top: 90, right: 180, bottom: 100 }, // line 1, span a
    { left: 180, top: 91, right: 260, bottom: 101 }, // line 1, span b
    { left: 110, top: 110, right: 150, bottom: 120 }, // line 2
    { left: 500, top: 90, right: 600, bottom: 100 }, // right of the page: dropped
  ];
  assert.deepEqual(normalizeRects(rects, page), [
    [0.1, 0.1, 0.8, 0.1275],
    [0.05, 0.15, 0.25, 0.175],
  ]);
});

test("lines that barely touch stay separate", () => {
  assert.equal(mergeLines([[0, 0, 1, 0.1], [0, 0.095, 1, 0.2]]).length, 2);
});

test("blockAt picks the block with the largest overlap on that page", () => {
  const blocks = [
    { id: "a", page: 0, bbox: [0, 0, 1, 0.3] as [number, number, number, number] },
    { id: "b", page: 0, bbox: [0, 0.25, 1, 0.6] as [number, number, number, number] },
    { id: "c", page: 1, bbox: [0, 0, 1, 1] as [number, number, number, number] },
  ];
  assert.equal(blockAt(blocks, 0, [0.1, 0.26, 0.5, 0.4]), "b");
  assert.equal(blockAt(blocks, 0, [0.1, 0.7, 0.5, 0.8]), "");
  assert.ok(contains([0, 0, 0.5, 0.5], 0.5, 0.2));
});

test("PDF range includes partially visible blocks across pages and respects horizontal clipping", () => {
  const blocks = [
    { index: 0, page: 0, bbox: [0, 0, 1, 0.4] as NRect },
    { index: 1, page: 0, bbox: [0.1, 0.4, 0.8, 0.7] as NRect },
    { index: 2, page: 1, bbox: [0, 0, 1, 0.1] as NRect },
    { index: 3, page: 1, bbox: [0.8, 0, 1, 0.1] as NRect },
    { index: 4, page: 1, bbox: [0, 0.1, 1, 0.6] as NRect },
  ];
  const pages = new Map([[0, page], [1, { ...page, top: 460 }]]);
  assert.deepEqual(visiblePdfRange(blocks, { left: 100, top: 210, width: 150, height: 290 }, pages), { first: 1, last: 2 });
  assert.equal(visiblePdfRange(blocks, { left: 100, top: 450, width: 150, height: 10 }, pages), null);
});
