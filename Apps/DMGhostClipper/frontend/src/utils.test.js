import test from "node:test";
import assert from "node:assert/strict";
import { bytes, duration, validateFile } from "./utils.js";

test("accepted extensions and empty / oversized input", () => {
  for (const name of ["clip.mp4", "clip.MKV", "clip.mov"])
    assert.equal(validateFile({ name, size: 10 }, 20), null);
  assert.ok(validateFile({ name: "clip.exe", size: 10 }, 20));
  assert.ok(validateFile({ name: "clip.mp4", size: 0 }, 20));
  assert.ok(validateFile({ name: "clip.mp4", size: 21 }, 20));
});
test("metadata missing is not invented", () => {
  assert.equal(bytes(undefined), "—");
  assert.equal(duration(null), "—");
  assert.equal(duration(3661), "01:01:01");
  assert.equal(bytes(1024 ** 3), "1.0 GB");
});
