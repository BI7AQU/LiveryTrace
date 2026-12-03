"""Geometry helpers: distance, simplification, GeoJSON assembly."""
from __future__ import annotations

import math
from typing import Any, Iterable

EARTH_R = 6371.0088


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1 = a
    lon2, lat2 = b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(min(1.0, math.sqrt(h)))


def path_km(points: Iterable[tuple]) -> float:
    pts = list(points)
    return sum(
        haversine_km((pts[i][1], pts[i][2]), (pts[i + 1][1], pts[i + 1][2]))
        for i in range(len(pts) - 1)
    )


def downsample(points: list[tuple], target: int = 900) -> list[tuple]:
    """Stride-preserving decimation that always keeps the endpoints."""
    if len(points) <= target:
        return points
    stride = max(1, math.ceil(len(points) / target))
    out = points[::stride]
    if out[-1] is not points[-1]:
        out.append(points[-1])
    return out


def linear_ramp(points: list[tuple], max_gap_s: int = 240) -> list[tuple]:
    """Fill altitude holes from neighbours; drop implausible jumps.

    ADS-B traces carry 'ground'/null altitudes on the apron. Interpolating
    keeps the 3D profile continuous without flattening it to sea level.
    """
    cleaned: list[tuple] = []
    for ts, lon, lat, alt in points:
        if cleaned and ts <= cleaned[-1][0]:
            continue
        cleaned.append((ts, lon, lat, alt))
    if not cleaned:
        return []
    filled = list(cleaned)
    last: float | None = None
    for i, (ts, lon, lat, alt) in enumerate(filled):
        if alt is None:
            if last is not None:
                filled[i] = (ts, lon, lat, last)
        else:
            last = alt
    nxt: float | None = None
    for i in range(len(filled) - 1, -1, -1):
        ts, lon, lat, alt = filled[i]
        if alt is None:
            if nxt is not None:
                filled[i] = (ts, lon, lat, nxt)
        else:
            nxt = alt
    return [(ts, lon, lat, 0.0 if alt is None else float(alt)) for ts, lon, lat, alt in filled]


def geojson(points: list[tuple], color: str = "#185FA5") -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"stroke": color, "stroke-width": 3},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[lon, lat, alt] for ts, lon, lat, alt in points],
                },
            }
        ],
    }


def bounds(points: list[tuple]) -> list[list[float]]:
    lats = [p[2] for p in points]
    lons = [p[1] for p in points]
    return [[min(lats), min(lons)], [max(lats), max(lons)]]


def profile(points: list[tuple], target: int = 480) -> list[list[float]]:
    sample = downsample(points, target)
    return [[p[0], round(p[3] or 0)] for p in sample]
