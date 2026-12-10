// Run: node tide/extremes.test.mjs
import assert from "node:assert/strict";
import { findExtremes, nextExtreme, tideState, TIDE_PERIOD_MS } from "./extremes.js";

const MIN = 60e3, H = 3600e3;
const start = Date.UTC(2026, 0, 1);
// 28 h of minutely data: sine with a flat top clipped at 690 to mimic Buxtehude's long high-water plateau.
const points = [];
for (let t = start - 2 * H; t <= start + 26 * H; t += MIN) {
  const v = 610 + 90 * Math.sin((2 * Math.PI * (t - start)) / TIDE_PERIOD_MS);
  points.push({ t, v: Math.min(Math.round(v), 690) });
}

const ex = findExtremes(points);
assert.deepEqual(ex.map((e) => e.type), ["HW", "NW", "HW", "NW"]);
const expectedHW = start + TIDE_PERIOD_MS / 4;
assert.ok(Math.abs(ex[0].t - expectedHW) < 5 * MIN, "HW at middle of plateau");
assert.ok(Math.abs(ex[1].t - (start + (3 * TIDE_PERIOD_MS) / 4)) < 2 * MIN, "NW at trough");
assert.equal(ex[1].v, 520);

const now = start + 26 * H;
const nextHW = nextExtreme(ex, "HW", now);
assert.ok(nextHW > now && nextHW - now <= TIDE_PERIOD_MS);
assert.ok(Math.abs(nextHW - (expectedHW + 2 * TIDE_PERIOD_MS)) < 5 * MIN);
assert.equal(nextExtreme([], "HW", now), null);
assert.deepEqual(findExtremes([]), []);

// Two separated peaks with no trough between them collapse into the higher one.
const twin = [];
for (let m = 0; m <= 16 * 60; m++) {
  const v = m === 4 * 60 ? 700 : m === 10 * 60 ? 705 : 600;
  twin.push({ t: start + m * MIN, v });
}
const twinEx = findExtremes(twin, 3 * H).filter((e) => e.type === "HW");
assert.equal(twinEx.length, 1);
assert.equal(twinEx[0].v, 705);

// State at cut-offs in the second tide, so each series covers a full range (HW ~start+15.5 h, NW ~start+21.7 h).
const upTo = (t) => points.filter((p) => p.t <= t);
assert.equal(tideState(upTo(start + 13.4 * H)), "rising");
assert.equal(tideState(upTo(start + 15.5 * H)), "HW");
assert.equal(tideState(upTo(start + 18.6 * H)), "falling");
assert.equal(tideState(upTo(start + 21.7 * H)), "NW");

console.log("ok");
