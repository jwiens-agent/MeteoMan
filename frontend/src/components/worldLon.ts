/**
 * The copy of a longitude (shifted by a multiple of 360°) that lies nearest `ref`, so a
 * station at -179.9 is drawn next to a point at 179.9 (as 180.1) instead of a world away.
 */
export function nearestWorldLon(lon: number, ref: number): number {
  return lon + 360 * Math.round((ref - lon) / 360);
}
