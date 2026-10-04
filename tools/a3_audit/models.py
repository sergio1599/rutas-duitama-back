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


@dataclass(frozen=True)
class TopologyComponent:
    """Connected coordinate vertices and original segment occurrences.

    Indices reference SourceDataset.segments, never a proposed traversal order.
    IDs are retained per occurrence, including repeated IDs.
    """

    vertices: tuple[Coordinate, ...]
    segment_indices: tuple[int, ...]
    segment_ids: tuple[SourceId, ...]


@dataclass(frozen=True)
class DuplicateId:
    source_id: SourceId
    segment_indices: tuple[int, ...]


@dataclass(frozen=True)
class DuplicateGeometry:
    """Identical coordinate sequences, allowing reversal but no simplification."""

    coordinates: tuple[Coordinate, ...]
    segment_indices: tuple[int, ...]
    segment_ids: tuple[SourceId, ...]


@dataclass(frozen=True)
class TopologyReport:
    """Provisional undirected coordinate graph, without route order or stops.

    Endpoints have one distinct neighbor; branches have more than two. Repeated
    edges do not increase degree. Zero-length edges are flagged and excluded
    from degree, with their isolated vertices retained. Observations are stable
    machine-readable codes documented by analyze_topology.
    """

    components: tuple[TopologyComponent, ...]
    vertices: tuple[Coordinate, ...]
    endpoints: tuple[Coordinate, ...]
    branch_vertices: tuple[Coordinate, ...]
    duplicate_ids: tuple[DuplicateId, ...]
    duplicate_geometries: tuple[DuplicateGeometry, ...]
    observations: tuple[str, ...]
