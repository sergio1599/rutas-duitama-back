"""Reader contracts shared by the later audit stages.

Coordinate containers are immutable. Original metadata dictionaries remain
ordinary JSON data; frozen dataclasses do not promise deep metadata immutability.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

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
class OrderedOccurrence:
    """One traversal of a source segment; tuple position is occurrence identity.

    Repeated source IDs in evidence are allowed. ``reverse`` must be an actual
    bool and reverses the complete original coordinate sequence when true.
    """

    source_id: SourceId
    reverse: bool


@dataclass(frozen=True)
class OrderEvidence:
    """Documented order for the exact source bytes, without operational validity.

    A nonempty source_ref identifies the ordered relation version or documented
    review. source_sha256 binds it to SourceDataset.sha256. Every source segment
    must occur at least once; repetitions retain their independent positions.
    """

    source_ref: str
    source_sha256: str
    occurrences: tuple[OrderedOccurrence, ...]


@dataclass(frozen=True)
class NormalizationResult:
    """A historical geometric candidate, never an operationally validated route.

    Incidents are stable codes documented by normalize(). coordinates is None
    for needs_review; supplied occurrences remain ordered, including repeats.
    """

    status: Literal["candidate", "needs_review"]
    incidents: tuple[str, ...]
    occurrences: tuple[OrderedOccurrence, ...]
    coordinates: tuple[Coordinate, ...] | None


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
