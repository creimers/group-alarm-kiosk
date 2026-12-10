// Mean semidiurnal tidal period (M2).
export const TIDE_PERIOD_MS = 12.42 * 3600e3;

// High/low waters in a measured series. A point counts if it is the max (or min)
// of everything within ±halfWindow; runs of such points (flat tops) collapse to their midpoint.
// Runs reaching within halfWindow of either end of the data are not confirmed (or cut off) and are dropped.
export function findExtremes(points, halfWindowMs = 3 * 3600e3) {
  const out = [];
  if (points.length < 2) return out;
  const first = points[0].t, last = points[points.length - 1].t;
  for (const type of ["HW", "NW"]) {
    const better = type === "HW" ? (a, b) => a > b : (a, b) => a < b;
    let run = null;
    for (const p of points) {
      const isExtreme = !points.some((q) => Math.abs(q.t - p.t) <= halfWindowMs && better(q.v, p.v));
      if (!isExtreme) continue;
      if (run && p.t - run.end <= halfWindowMs) {
        run.end = p.t;
      } else {
        if (run) out.push(run);
        run = { type, start: p.t, end: p.t, v: p.v };
      }
    }
    if (run) out.push(run);
  }
  return out
    .filter((r) => r.start - halfWindowMs >= first && r.end + halfWindowMs <= last)
    .map(({ type, start, end, v }) => ({ type, t: (start + end) / 2, v }))
    .sort((a, b) => a.t - b.t)
    .reduce((acc, e) => {
      // Two HWs without an NW between them (a dip on the flat top): keep the more extreme one.
      const prev = acc.at(-1);
      if (prev?.type !== e.type) acc.push(e);
      else if (e.type === "HW" ? e.v > prev.v : e.v < prev.v) acc[acc.length - 1] = e;
      return acc;
    }, []);
}

// shortcut: projects the last measured extreme by one mean tidal period, ignoring wind/surge; switch to BSH predictions if that is too rough.
export function nextExtreme(extremes, type, now) {
  const lastOfType = extremes.filter((e) => e.type === type).at(-1);
  if (!lastOfType) return null;
  let t = lastOfType.t;
  while (t <= now) t += TIDE_PERIOD_MS;
  return t;
}

// "HW" / "NW" when the level is in the top / bottom `band` of the series' range. In between, the
// direction follows the band the water last left (NW → rising, HW → falling), so wiggles cannot flip it.
export function tideState(points, band = 0.15) {
  const vs = points.map((p) => p.v);
  const lo = Math.min(...vs), hi = Math.max(...vs);
  const zone = (v) => ((v - lo) / (hi - lo || 1) >= 1 - band ? "HW" : (v - lo) / (hi - lo || 1) <= band ? "NW" : null);
  const current = zone(vs.at(-1));
  if (current) return current;
  const lastBand = zone(vs.findLast((v) => zone(v)) ?? NaN);
  return lastBand === "HW" ? "falling" : "rising";
}
