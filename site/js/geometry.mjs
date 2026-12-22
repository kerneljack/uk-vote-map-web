// Geometry helpers that need no map library.

function positions(coordinates, found = []) {
  if (Array.isArray(coordinates) && coordinates.length >= 2 && typeof coordinates[0] !== "object") {
    // [lon, lat] or [lon, lat, altitude]: every number must be real, the altitude is simply not used
    if (!coordinates.every(Number.isFinite)) throw new Error("invalid coordinates");
    found.push(coordinates);
  } else if (Array.isArray(coordinates)) {
    for (const part of coordinates) positions(part, found);
  } else {
    throw new Error("invalid coordinates");
  }
  return found;
}

/** [[west, south], [east, north]] over every vertex of a Polygon or MultiPolygon (what map.fitBounds takes). */
export function bounds(geometry) {
  if (!geometry || (geometry.type !== "Polygon" && geometry.type !== "MultiPolygon")) {
    throw new Error(`unsupported geometry: ${geometry?.type}`);
  }
  const all = positions(geometry.coordinates);
  if (all.length === 0) throw new Error("geometry has no coordinates");
  const lons = all.map((p) => p[0]);
  const lats = all.map((p) => p[1]);
  return [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]];
}
