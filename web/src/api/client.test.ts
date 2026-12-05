import assert from "node:assert/strict";
import { test } from "node:test";
import { postFocus } from "./client.ts";

test("focus requests carry both viewport bounds, or a single hover pin", async (t) => {
  const requests: unknown[] = [];
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    assert.equal(url, "/api/focus");
    assert.equal(init.method, "POST");
    requests.push(JSON.parse(init.body as string));
    return new Response();
  });

  await postFocus({ first: 2, last: 7 });
  await postFocus({ pin: 9 });
  await postFocus(null);
  assert.deepEqual(requests, [{ index: 2, last: 7 }, { index: 9, pin: true }, { index: null }]);
});
