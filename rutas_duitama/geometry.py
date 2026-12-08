"""Directed historical line geometry, with occurrence-preserving positions."""
from dataclasses import dataclass
import math

from .domain import Pattern, Point, Position

EARTH_RADIUS_M = 6371008.8
_METRE_TOLERANCE = 1e-6


@dataclass(frozen=True)
class CandidatePositions:
    positions: tuple[Position, ...]
    limited: bool


def _validate_point(point: Point) -> None:
    if not (math.isfinite(point.lat) and math.isfinite(point.lon)
            and -90 <= point.lat <= 90 and -180 <= point.lon <= 180):
        raise ValueError('invalid geographic point')


def distance_m(a: Point, b: Point) -> float:
    """Great-circle distance using the same radius as catalog chainages."""
    _validate_point(a)
    _validate_point(b)
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    h = (math.sin((lat2-lat1)/2)**2
         + math.cos(lat1)*math.cos(lat2)*math.sin(math.radians(b.lon-a.lon)/2)**2)
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(min(1, max(0, h))))


def _validate_pattern(pattern: Pattern) -> None:
    if len(pattern.points) < 2 or len(pattern.points) != len(pattern.cumulative_m):
        raise ValueError('invalid pattern')
    if pattern.cumulative_m[0] != 0:
        raise ValueError('invalid chainage')
    for point in pattern.points:
        _validate_point(point)
    for i, value in enumerate(pattern.cumulative_m):
        if not math.isfinite(value) or value < 0:
            raise ValueError('invalid chainage')
        if i and not math.isclose(value-pattern.cumulative_m[i-1], distance_m(pattern.points[i-1], pattern.points[i]), rel_tol=1e-10, abs_tol=_METRE_TOLERANCE):
            raise ValueError('inconsistent chainage')


def position_at(pattern: Pattern, index: int, fraction: float) -> Position:
    a, b = pattern.points[index:index+2]
    point = a if fraction == 0 else b if fraction == 1 else Point(
        a.lat+(b.lat-a.lat)*fraction, a.lon+(b.lon-a.lon)*fraction)
    return Position(index, fraction, pattern.cumulative_m[index] + fraction*(pattern.cumulative_m[index+1]-pattern.cumulative_m[index]), point)


def candidate_positions(pattern: Pattern, point: Point, radius_m: int) -> CandidatePositions:
    """Vertices and nearest segment projections ranked by geodesic walking bound.

    Shared endpoints use the outgoing segment (last vertex uses the incoming
    one). Distinct vertex occurrences, including zero-length segments, survive.
    """
    _validate_pattern(pattern)
    _validate_point(point)
    if type(radius_m) is not int or radius_m < 0:
        raise ValueError('invalid radius')
    candidates = {}
    for vertex_index, vertex in enumerate(pattern.points):
        index = min(vertex_index, len(pattern.points)-2)
        fraction = 1.0 if vertex_index == len(pattern.points)-1 else 0.0
        gap = distance_m(point, vertex)
        if gap <= radius_m + _METRE_TOLERANCE:
            candidates[(index, fraction)] = (gap, position_at(pattern, index, fraction))
    for i, (a, b) in enumerate(zip(pattern.points, pattern.points[1:])):
        # Equirectangular plane centred on this segment's midpoint.
        centre_lat, centre_lon = (a.lat+b.lat)/2, (a.lon+b.lon)/2
        scale = math.cos(math.radians(centre_lat))
        ax, ay = (a.lon-centre_lon)*scale, a.lat-centre_lat
        dx, dy = (b.lon-a.lon)*scale, b.lat-a.lat
        qx, qy = (point.lon-centre_lon)*scale, point.lat-centre_lat
        length_squared = dx*dx+dy*dy
        fraction = min(1.0, max(0.0, ((qx-ax)*dx+(qy-ay)*dy)/length_squared)) if length_squared else 0.0
        if fraction <= 1e-12:
            fraction = 0.0
        elif fraction >= 1-1e-12:
            fraction = 1.0
        if fraction == 1 and i < len(pattern.points)-2:
            index, fraction = i+1, 0.0
        else:
            index = i
        position = position_at(pattern, index, fraction)
        gap = distance_m(point, position.point)
        if gap <= radius_m + _METRE_TOLERANCE:
            candidates[(index, fraction)] = (gap, position)
    ranked = sorted(candidates.values(), key=lambda item: (item[0], item[1].distance_m, item[1].segment_index, item[1].fraction))
    return CandidatePositions(tuple(position for _, position in ranked[:6]), len(ranked) > 6)


def _validate_position(pattern: Pattern, position: Position) -> None:
    if (type(position.segment_index) is not int or not 0 <= position.segment_index < len(pattern.points)-1
            or not math.isfinite(position.fraction) or not 0 <= position.fraction <= 1
            or not math.isfinite(position.distance_m)):
        raise ValueError('invalid position')
    expected = position_at(pattern, position.segment_index, position.fraction)
    if (not math.isclose(expected.distance_m, position.distance_m, rel_tol=0, abs_tol=_METRE_TOLERANCE)
            or distance_m(expected.point, position.point) > _METRE_TOLERANCE):
        raise ValueError('position does not belong to pattern')


def clip_pattern(pattern: Pattern, start: Position, end: Position) -> tuple[Point, ...]:
    """Interpolate endpoints and preserve every historical intervening vertex."""
    _validate_pattern(pattern)
    _validate_position(pattern, start)
    _validate_position(pattern, end)
    start_offset = start.segment_index + start.fraction
    end_offset = end.segment_index + end.fraction
    if end_offset <= start_offset or end.distance_m <= start.distance_m:
        raise ValueError('end must follow start with positive distance')
    start_point = position_at(pattern, start.segment_index, start.fraction).point
    end_point = position_at(pattern, end.segment_index, end.fraction).point
    interior = pattern.points[math.floor(start_offset)+1:math.ceil(end_offset)]
    return (start_point, *interior, end_point)
