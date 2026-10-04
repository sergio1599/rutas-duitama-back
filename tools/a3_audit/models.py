"""Reader contracts shared by the later audit stages.

Coordinate containers are immutable. Original metadata dictionaries remain
ordinary JSON data; frozen dataclasses do not promise deep metadata immutability.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

Coordinate = tuple[float, float]
SourceId = str | int


@dataclass(frozen=True)
class Segment:
    source_id: SourceId
    coordinates: tuple[Coordinate, ...]
    tags: dict[str, Any]


@dataclass(frozen=True)
class PointFeature:
    source_id: SourceId
    coordinates: Coordinate
    tags: dict[str, Any]


@dataclass(frozen=True)
class SourceDataset:
    path: Path
    sha256: str
    timestamp: str | None
    license: str | None
    segments: tuple[Segment, ...]
    points: tuple[PointFeature, ...]
    relations: tuple[dict[str, Any], ...]

    # timestamp is the source's extraction timestamp, never operational validity.
    # license is the source's copyright declaration verbatim, not a legal finding.
    # relations retains distinct complete records; feature tags retain membership.
    # Source feature order is not evidence of route traversal order.
