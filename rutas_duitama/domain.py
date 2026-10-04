"""Immutable planner types, independent of the HTTP framework."""
from dataclasses import dataclass
from typing import Literal

Outcome = Literal['ready', 'no_direct', 'outside_coverage', 'points_too_close']
Coverage = tuple[float, float, float, float]  # min_lon, min_lat, max_lon, max_lat

@dataclass(frozen=True)
class Point:
    lat: float
    lon: float

@dataclass(frozen=True)
class Position:
    segment_index: int
    fraction: float
    distance_m: float
    point: Point

@dataclass(frozen=True)
class Pattern:
    id: str
    route_code: str
    direction: int
    operator: str | None
    points: tuple[Point, ...]
    cumulative_m: tuple[float, ...]
    source_sha256: str
    geometry_sha256: str

@dataclass(frozen=True)
class StopRule:
    pattern_id: str
    start_m: float
    end_m: float
    boarding_prohibited: bool
    alighting_prohibited: bool

@dataclass(frozen=True)
class Walk:
    points: tuple[Point, ...]
    distance_m: float
    provider: str

@dataclass(frozen=True)
class Place:
    id: str
    label: str
    point: Point

@dataclass(frozen=True)
class DirectQuery:
    origin: Point
    destination: Point
    max_walk_m: int

@dataclass(frozen=True)
class CandidatePair:
    pattern_id: str
    boarding: Position
    alighting: Position
    lower_walk_m: float

@dataclass(frozen=True)
class JourneyAlternative:
    id: str
    pattern_id: str
    route_code: str
    direction: int
    operator: str | None
    boarding: Position
    alighting: Position
    walk_in: Walk
    bus_points: tuple[Point, ...]
    bus_distance_m: float
    walk_out: Walk
    boarding_gap_m: float
    alighting_gap_m: float
    source_sha256: str
    geometry_sha256: str

@dataclass(frozen=True)
class CatalogSnapshot:
    patterns: tuple[Pattern, ...]
    catalog_sha256: str
    source_commit: str
    coverage: Coverage

@dataclass(frozen=True)
class PlanResult:
    outcome: Outcome
    alternatives: tuple[JourneyAlternative, ...]
    search_limited: bool
    provider_incomplete: bool
