from pyproj import Transformer

# always_xy: inputs and outputs are (x, y) = (easting, northing) / (longitude, latitude).
_TO_WGS84 = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)


def bng_to_lonlat(easting, northing):
    lon, lat = _TO_WGS84.transform(easting, northing)
    return (lon, lat)


def _position(pos):
    if len(pos) != 2:
        raise ValueError(f"expected [easting, northing], got {pos!r}")
    return list(bng_to_lonlat(pos[0], pos[1]))


def _ring(ring):
    return [_position(p) for p in ring]


def reproject_geometry(geometry):
    """A Polygon or MultiPolygon in British National Grid -> the same shape in [lon, lat]."""
    kind = geometry["type"]
    if kind == "Polygon":
        coordinates = [_ring(r) for r in geometry["coordinates"]]
    elif kind == "MultiPolygon":
        coordinates = [[_ring(r) for r in polygon] for polygon in geometry["coordinates"]]
    else:
        raise ValueError(f"unsupported geometry type {kind!r}")
    return {"type": kind, "coordinates": coordinates}
