import assert from "node:assert/strict";
import { duration } from "./display.js";
import test from "node:test";
test("durations", () => {
  assert.equal(duration(0), "—");
  assert.equal(duration(61), "01:01");
  assert.equal(duration(3601), "01:00:01");
});
import { qualityGroups, qualityName, supports } from "./display.js";
test("one choice per quality with all underlying streams", () => {
  const groups = qualityGroups(
    [
      [4320, 60, "av1"],
      [2160, 60, "vp9"],
      [2160, 60, "vp9"],
      [2160, 60, "av1"],
      [720, 60, "h264"],
      [720, 30, "av1"],
    ].map(([height, fps, family]) => ({ height, fps, family })),
  );
  assert.deepEqual(
    groups.map((g) => qualityName(g[0])),
    ["8K · 60 FPS", "4K · 60 FPS", "HD (720p) · 60 FPS", "HD (720p) · 30 FPS"],
  );
  assert.equal(groups[1].length, 3);
  assert.equal(groups[1].find((x) => supports(x, "MP4")).family, "av1");
});
